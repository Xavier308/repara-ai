import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from pydantic import SecretStr
from sqlalchemy import text

from repara import llm, pdf, sections
from repara.config import get_settings
from repara.documents import enqueue_reading
from repara.jobs import enqueue
from repara.sections import index_missing, next_window
from tests.test_documents import build, reading, typed, upload
from tests.test_files import run_all_jobs

WORDS = "Texto suficiente para no parecer una hoja escaneada de verdad"


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setattr(get_settings(), "openrouter_api_key", SecretStr("clave"))


@pytest.fixture
def model(key, monkeypatch):
    """Modelo de mentira: devuelve lo que haya en `answers` y guarda lo que se le pidió."""
    calls, answers = [], []

    async def ask_json(system, user, name, schema):
        if name == "manual_check":  # tests/test_manual_check.py
            return {"about": "", "verdict": "unsure"}
        calls.append((name, user))
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return {"sections": answer(user) if callable(answer) else answer}

    monkeypatch.setattr(llm, "ask_json", ask_json)
    return calls, answers


def found(title, page, level=1, summary="Resumen"):
    return {"title": title, "page": page, "level": level, "summary": summary}


async def get(c, id):
    r = await c.get(f"/api/files/{id}/sections")
    assert r.status_code == 200
    return [(s["title"], s["level"], s["page_start"], s["page_end"]) for s in r.json()]


async def test_model_finds_the_sections_by_windows(ana, session, bucket, model, monkeypatch):
    calls, answers = model
    monkeypatch.setattr(sections, "WINDOW_PAGES", 2)
    monkeypatch.setattr(sections, "PARALLEL", 1)
    answers += [
        [found("Alarmas", 2, 2), found("Seguridad", 1), found("Inventada", 9), found(" ", 1)],
        [found("Mantenimiento", 4)],
        [],
    ]
    id = await upload(ana, build([typed([WORDS, f"hoja {n}"]) for n in range(1, 6)]))
    await run_all_jobs(session)

    assert await get(ana, id) == [
        ("Seguridad", 1, 1, 4),
        ("Alarmas", 2, 2, 4),
        ("Mantenimiento", 1, 4, 5),
    ]
    assert [name for name, _ in calls] == ["sections"] * 3
    assert "[page 3]" in calls[1][1] and "[page 2]" not in calls[1][1]
    assert "listed so far is: Alarmas" in calls[1][1]
    result = await reading(ana, id)
    assert (result["index_status"], result["indexed_pages"]) == ("ready", 5)


async def test_pdf_outline_is_only_summarized(ana, session, bucket, model, monkeypatch):
    calls, answers = model
    outline = [(1, "A", 1), (2, "B", 1), (2, "C", 2), (1, "D", 3), (2, "E", 3)]
    real = pdf.read_text

    async def with_outline(path):
        return pdf.Contents((await real(path)).pages, outline)

    monkeypatch.setattr(pdf, "read_text", with_outline)

    def summaries(user):
        ids = [int(line.split(" | ")[0]) for line in user.split("Sections:\n")[1].split("\n")]
        return [{"id": i, "summary": f"De {i}"} for i in ids] + [{"id": 10**9, "summary": "x"}]

    answers.append(summaries)
    id = await upload(ana, build([typed([WORDS])] * 3))
    await run_all_jobs(session)
    assert await get(ana, id) == [
        ("A", 1, 1, 3),
        ("B", 2, 1, 2),
        ("C", 2, 2, 3),
        ("D", 1, 3, 3),
        ("E", 2, 3, 3),
    ]
    assert [name for name, _ in calls] == ["summaries"]
    assert await session.scalar(text("SELECT bool_and(summary <> '') FROM document_sections"))


async def test_failure_resumes_where_it_was(ana, session, bucket, model, monkeypatch):
    calls, answers = model
    monkeypatch.setattr(sections, "WINDOW_PAGES", 1)
    monkeypatch.setattr(sections, "PARALLEL", 2)
    answers += [[found("Uno", 1)], *[llm.LLMError("sin créditos")] * 4]
    id = await upload(ana, build([typed([WORDS])] * 2))
    for _ in range(3):
        await run_all_jobs(session)
    result = await reading(ana, id)
    assert (result["status"], result["index_status"]) == ("ready", "failed")
    assert await get(ana, id) == []  # a medias no se muestra

    answers.append([found("Dos", 2)])
    await index_missing(session)
    await session.commit()
    await run_all_jobs(session)
    assert [s[0] for s in await get(ana, id)] == ["Uno", "Dos"]


async def test_repeated_job_does_not_duplicate(ana, session, bucket, model):
    calls, answers = model

    async def twice():
        await sections.index_document({"file_id": id})

    id = await upload(ana, build([typed([WORDS])]))
    answers.append([found("Uno", 1)])
    await run_all_jobs(session)
    await twice()
    assert len(calls) == 1 and len(await get(ana, id)) == 1


async def test_bad_answers_are_errors(model):
    _, answers = model
    answers.append([{"title": "Sin página"}])
    with pytest.raises(llm.LLMError):
        await sections.find("x", None, 1, 1)


async def test_daily_limit_per_user(ana, session, bucket, model, monkeypatch):
    calls, answers = model
    monkeypatch.setattr(sections, "MAX_DAILY", 1)
    answers += [[], []]
    first = await upload(ana, build([typed([WORDS])]))
    await run_all_jobs(session)
    second = await upload(ana, build([typed([WORDS, "otro"])]))
    await run_all_jobs(session)
    assert (await reading(ana, first))["index_status"] == "ready"
    assert (await reading(ana, second))["index_status"] == "none"
    assert len(calls) == 1


async def test_manuals_read_without_key_are_indexed_later(ana, session, bucket, monkeypatch):
    id = await upload(ana, build([typed([WORDS])]))
    await run_all_jobs(session)
    assert (await reading(ana, id))["index_status"] == "none"
    monkeypatch.setattr(get_settings(), "openrouter_api_key", SecretStr("clave"))
    await index_missing(session)
    await session.commit()
    assert (await reading(ana, id))["index_status"] == "processing"


async def test_sections_of_others_are_404(ana, new_user, session, bucket):
    id = await upload(ana, build([typed([WORDS])]))
    assert (await (await new_user()).get(f"/api/files/{id}/sections")).status_code == 404


def test_window_trims_pages_instead_of_dropping_them(monkeypatch):
    monkeypatch.setattr(sections, "WINDOW_CHARS", 100)
    pages = [(1, "a" * 500), (2, "b" * 500), (3, "c")]
    assert [n for n, _ in next_window(pages, 1000)] == [1]  # siempre avanza
    assert [(n, len(t)) for n, t in next_window(pages, 40)] == [(1, 40), (2, 40), (3, 1)]


@pytest.mark.parametrize(
    ("status", "answer", "error"),
    [
        (200, {"choices": [{"finish_reason": "stop", "message": {"content": '{"a": 1}'}}]}, None),
        (200, {"choices": [{"finish_reason": "length", "message": {"content": "{"}}]}, "length"),
        (200, {"error": {"code": 502, "message": "caído"}}, "caído"),
        (402, {"error": {"message": "Insufficient credits"}}, "402"),
    ],
)
async def test_request_to_openrouter(key, monkeypatch, status, answer, error):
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["auth"] = self.headers["Authorization"]
            seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            body = json.dumps(answer).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(llm, "API_URL", f"http://127.0.0.1:{server.server_port}/")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    try:
        if error:
            with pytest.raises(llm.LLMError, match=error):
                await llm.ask_json("s", "u", "n", {})
        else:
            assert await llm.ask_json("s", "u", "n", {}) == {"a": 1}
    finally:
        server.shutdown()
    assert seen["auth"] == "Bearer clave"
    assert len(seen["body"]["models"]) == 2
    assert not any(m.endswith(":free") for m in seen["body"]["models"])


async def test_long_answers_are_split(ana, session, bucket, model):
    calls, answers = model
    answers += [llm.TooLong("length"), [found("Uno", 1)], [found("Tres", 3)]]
    id = await upload(ana, build([typed([WORDS])] * 4))
    await run_all_jobs(session)
    assert [s[0] for s in await get(ana, id)] == ["Uno", "Tres"]
    assert "[page 2]" in calls[1][1] and "[page 3]" not in calls[1][1]
    assert "listed so far is: Uno" in calls[2][1]


async def test_one_manual_at_a_time_shortest_first(ana, session, bucket, key, monkeypatch):
    monkeypatch.setattr(sections, "WINDOW_PAGES", 1)
    monkeypatch.setattr(sections, "PARALLEL", 2)
    seen, together, running = [], 0, 0

    async def ask_json(system, user, name, schema):
        nonlocal together, running
        if name == "manual_check":
            return {"about": "", "verdict": "unsure"}
        running += 1
        together = max(together, running)
        await asyncio.sleep(0.02)
        running -= 1
        seen.append("largo" if "largo" in user else "corto")
        return {"sections": []}

    monkeypatch.setattr(llm, "ask_json", ask_json)
    await upload(ana, build([typed([WORDS, "largo"])] * 6))
    await upload(ana, build([typed([WORDS, "corto"])] * 4))
    await run_all_jobs(session)
    assert seen in (["corto"] * 4 + ["largo"] * 6, ["largo"] * 2 + ["corto"] * 4 + ["largo"] * 4)
    assert together == 2


async def test_numbered_chapters_end_where_the_next_begins(ana, session, bucket, model):
    _, answers = model
    answers.append(
        [found("1.00 - Seguridad", 1), found("1.01 - Paros", 2, 2), found("2.10 – Arranque", 3, 2)]
    )
    id = await upload(ana, build([typed([WORDS])] * 5))
    await run_all_jobs(session)
    assert [s[2:] for s in await get(ana, id)] == [(1, 3), (2, 3), (3, 5)]


async def add_template(session, content, bucket):
    """Manual de ejemplo ya subido, todavía sin leer."""
    bucket.put_object(Bucket="repara-test", Key="manuals/t.pdf", Body=content)
    machine = await session.scalar(
        text("INSERT INTO machines (is_template, name, model) VALUES (true, 'T', 'T') RETURNING id")
    )
    id = await session.scalar(
        text(
            "INSERT INTO files (machine_id, storage_key, filename, mime, size, status)"
            " VALUES (:m, 'manuals/t.pdf', 't.pdf', 'application/pdf', 1, 'ready') RETURNING id"
        ),
        {"m": machine},
    )
    await enqueue_reading(session, id)
    await session.commit()
    return id


async def test_identical_pdf_is_copied_for_free(ana, session, bucket, model, monkeypatch):
    calls, answers = model
    content = build([typed([WORDS])] * 3)
    answers.append([found("Uno", 1), found("Dos", 2, 2), found("Tres", 2, 2)])
    template = await add_template(session, content, bucket)
    await run_all_jobs(session)
    monkeypatch.setattr(sections, "MAX_DAILY", 1)

    copies = [await upload(ana, content) for _ in range(2)]
    await run_all_jobs(session)
    assert len(calls) == 1
    for id in copies:
        assert await get(ana, id) == await get(ana, template) != []
        result = await reading(ana, id)
        assert (result["status"], result["pages_read"], result["indexed_pages"]) == ("ready", 3, 3)

    # Es una copia: borrar una no toca las demás.
    await ana.delete(f"/api/files/{copies[0]}")
    assert len(await get(ana, copies[1])) == 3

    # Un PDF distinto se procesa, y las copias no gastaron el límite del día.
    answers.append([found("Otro", 1)])
    other = await upload(ana, build([typed([WORDS])] * 4))
    await run_all_jobs(session)
    assert len(calls) == 2 and len(await get(ana, other)) == 1


async def test_twin_without_index_is_not_copied(ana, session, bucket, monkeypatch):
    content = build([typed([WORDS])])
    ids = [await upload(ana, content) for _ in range(2)]
    await run_all_jobs(session)
    for id in ids:
        assert (await reading(ana, id))["index_status"] == "none"
    assert await session.scalar(text("SELECT count(*) FROM documents WHERE copied")) == 0


async def test_old_manuals_get_their_fingerprint(ana, session, bucket):
    id = await upload(ana, build([typed([WORDS])]))
    await run_all_jobs(session)
    before = await session.scalar(text("SELECT sha256 FROM documents"))
    await session.execute(text("UPDATE documents SET sha256 = NULL"))
    enqueue(session, "hash_document", {"file_id": id})
    await run_all_jobs(session)
    assert await session.scalar(text("SELECT sha256 FROM documents")) == before is not None
