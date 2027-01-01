import asyncio
import zlib

import pypdfium2 as pdfium
import pytest
from sqlalchemy import text

from repara import documents, pdf
from repara.documents import enqueue_reading, retry_failed
from repara.jobs import claim, enqueue
from repara.worker import Worker
from tests.test_files import add_file, run_all_jobs
from tests.test_machines import make_tree
from tests.test_templates import fork

LINES = ["ALARM 102 SERVOS OFF", "Reset the emergency stop button", "Check the hydraulic pressure"]
needs_ocr = pytest.mark.skipif(not pdf.ocr_available(), reason="falta tesseract")


def build(pages: list[tuple[bytes, bytes]]) -> bytes:
    """PDF mínimo: (contenido, recursos) de cada página."""
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(len(pages)))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode(),
    ]
    for i, (content, resources) in enumerate(pages):
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R"
            b" /Resources << %s >> >>" % (4 + 2 * i, resources)
        )
        objects.append(b"<< /Length %d >> stream\n%s\nendstream" % (len(content), content))
    out, offsets = b"%PDF-1.7\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    return out + b"trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (
        len(objects) + 1,
        start,
    )


def typed(lines=LINES) -> tuple[bytes, bytes]:
    shown = b" ".join(b"(%s) Tj 0 -40 Td" % line.encode() for line in lines)
    font = b"/Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >>"
    return b"BT /F1 24 Tf 60 700 Td " + shown + b" ET", font


def scanned(lines=LINES) -> tuple[bytes, bytes]:
    """La misma página, pero como una foto: sin nada de texto dentro."""
    pixels = pdfium.PdfDocument(build([typed(lines)]))[0].render(scale=2, grayscale=True)
    array = pixels.to_numpy()
    height, width = array.shape[:2]
    data = zlib.compress(array.tobytes()).hex().encode() + b">"
    image = b"q 612 0 0 792 0 0 cm BI /W %d /H %d /CS /G /BPC 8 /F [/AHx /Fl] ID %s\nEI Q" % (
        width,
        height,
        data,
    )
    return image, b""


async def upload(c, content, machine=None):
    machine = machine or (await make_tree(c))[0]
    done = await add_file(c, content, "application/pdf", machine_id=machine)
    assert done.status_code == 200
    assert done.json()["reading"]["status"] == "processing"
    return done.json()["id"]


async def reading(c, id):
    r = await c.get(f"/api/files/{id}/reading")
    assert r.status_code == 200
    return r.json()


async def pages(session, id):
    rows = await session.execute(
        text("SELECT source, text FROM document_pages WHERE file_id = :id ORDER BY page_no"),
        {"id": id},
    )
    return rows.all()


async def test_reads_the_text_of_each_page(ana, session, bucket):
    id = await upload(ana, build([typed(), typed(["Second page " * 5])]))
    await run_all_jobs(session)
    assert await reading(ana, id) == {
        "status": "ready",
        "page_count": 2,
        "pages_read": 2,
        "error": None,
        "index_status": "none",  # sin clave de OpenRouter
        "indexed_pages": 0,
        "notify": False,
        "about": None,
        "mismatch": False,
    }
    first, second = await pages(session, id)
    assert first.source == "text" and first.text.split("\n") == LINES
    assert second.text.startswith("Second page")


@needs_ocr
async def test_reads_scanned_pages_with_ocr(ana, session, bucket):
    id = await upload(ana, build([typed(), scanned()]))
    await run_all_jobs(session)
    assert (await reading(ana, id))["pages_read"] == 2
    first, second = await pages(session, id)
    assert (first.source, second.source) == ("text", "ocr")
    assert "ALARM 102" in second.text and "hydraulic pressure" in second.text


@pytest.fixture
def fake_ocr(monkeypatch):
    seen = []

    async def read_scan(path, page):
        seen.append(page)
        return f"página {page}"

    monkeypatch.setattr(pdf, "ocr_available", lambda: True)
    monkeypatch.setattr(pdf, "read_scan", read_scan)
    return seen


async def test_a_long_scan_gives_way_and_continues(ana, session, bucket, fake_ocr, monkeypatch):
    monkeypatch.setattr(documents, "SLICE_SECONDS", 0)
    id = await upload(ana, build([scanned()] * 3))
    await run_all_jobs(session)
    assert fake_ocr == [1, 2, 3]  # ninguna se repite
    assert (await reading(ana, id))["status"] == "ready"
    count = "SELECT count(*) FROM jobs WHERE kind = 'read_document' AND status = 'done'"
    assert await session.scalar(text(count)) == 3


async def test_scans_over_the_limit_are_reported(ana, session, bucket, fake_ocr, monkeypatch):
    monkeypatch.setattr(documents, "MAX_OCR_PAGES", 2)
    id = await upload(ana, build([scanned()] * 3 + [typed()]))
    await run_all_jobs(session)
    result = await reading(ana, id)
    assert (result["status"], result["pages_read"], result["page_count"]) == ("ready", 3, 4)
    assert [p.source for p in await pages(session, id)] == ["ocr", "ocr", "skipped", "text"]


async def test_repeated_job_changes_nothing(ana, session, bucket, fake_ocr):
    id = await upload(ana, build([typed(), scanned()]))
    enqueue(session, "read_document", {"file_id": id})
    await run_all_jobs(session)
    assert fake_ocr == [2]
    assert (await reading(ana, id))["pages_read"] == 2


async def test_unreadable_pdf_fails_without_retries(ana, session, bucket, monkeypatch):
    damaged = await upload(ana, b"%PDF-1.7 " + b"x" * 1000)
    await run_all_jobs(session)
    result = await reading(ana, damaged)
    assert (result["status"], result["error"]) == ("failed", "damaged")
    attempts = "SELECT max(attempts) FROM jobs WHERE kind = 'read_document'"
    assert await session.scalar(text(attempts)) == 1


async def test_failed_job_marks_the_document_and_deploy_retries(ana, session, bucket, monkeypatch):
    real = documents.storage.download

    async def broken(key, path):
        raise ConnectionError

    monkeypatch.setattr(documents.storage, "download", broken)
    id = await upload(ana, build([typed()]))
    for _ in range(2):
        await run_all_jobs(session)
        assert (await reading(ana, id))["status"] == "processing"
    await run_all_jobs(session)
    result = await reading(ana, id)
    assert (result["status"], result["error"]) == ("failed", "internal")

    monkeypatch.setattr(documents.storage, "download", real)
    await retry_failed(session)
    await run_all_jobs(session)
    assert (await reading(ana, id))["status"] == "ready"


async def test_only_who_sees_the_machine_sees_the_reading(ana, new_user, session, bucket):
    id = await upload(ana, build([typed()]))
    other = await new_user()
    assert (await other.get(f"/api/files/{id}/reading")).status_code == 404
    photo = (await add_file(ana, machine_id=(await make_tree(ana))[0])).json()
    assert photo["reading"] is None
    assert (await ana.get(f"/api/files/{photo['id']}/reading")).status_code == 404

    # El manual de un template lo ve cualquiera, también desde su máquina personalizada.
    template = await session.scalar(
        text("INSERT INTO machines (is_template, name, model) VALUES (true, 'T', 'T') RETURNING id")
    )
    shared = await session.scalar(
        text(
            "INSERT INTO files (machine_id, storage_key, filename, mime, size, status)"
            " VALUES (:m, 'manuals/x.pdf', 'x.pdf', 'application/pdf', 1, 'ready') RETURNING id"
        ),
        {"m": template},
    )
    await enqueue_reading(session, shared)
    await session.commit()
    assert (await reading(other, shared))["status"] == "processing"
    machine = (await other.get(f"/api/machines/{await fork(other, template)}")).json()
    assert machine["files"][0]["reading"]["status"] == "processing"


async def test_deleting_the_file_deletes_its_text(ana, session, bucket):
    id = await upload(ana, build([typed()]))
    await run_all_jobs(session)
    assert (await ana.delete(f"/api/files/{id}")).status_code == 204
    assert await session.scalar(text("SELECT count(*) FROM document_pages")) == 0


async def test_shutdown_returns_the_job_to_the_queue(session, monkeypatch):
    from repara.jobs import HANDLERS

    started = asyncio.Event()

    async def endless(payload):
        started.set()
        await asyncio.sleep(60)

    monkeypatch.setitem(HANDLERS, "endless", endless)
    enqueue(session, "endless")
    await session.commit()
    worker = Worker()
    worker.start()
    await started.wait()
    await worker.stop(max_seconds=0.1)
    job = await claim(session)
    assert (job.kind, job.attempts) == ("endless", 1)


async def test_a_reader_that_hangs_is_killed(tmp_path):
    path = tmp_path / "a.pdf"
    path.write_bytes(build([typed()]))
    with pytest.raises(TimeoutError):
        await pdf.run("text", path, seconds=0.01)


def test_clean_joins_split_words_and_drops_what_postgres_rejects():
    assert pdf.clean("bit\x02\r\nterness\x00  of \r\n\r\n\r\n\r\ncoffee") == (
        "bitterness of\n\ncoffee"
    )


def test_misplaced_chapters_take_the_page_of_their_first_section():
    marks = [(1, "A", 1), (1, "4", 231), (2, "4.1", 231), (1, "5", 311), (2, "5.1", 247)]
    marks += [(2, "5.2", 297), (1, "6", 231), (2, "6.1", 311)]
    fixed = [page for _, _, page in pdf._straighten(marks)]
    assert fixed == [1, 231, 231, 247, 247, 297, 311, 311]
