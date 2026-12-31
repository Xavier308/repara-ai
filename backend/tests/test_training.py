from datetime import UTC, datetime, timedelta

import pypdfium2 as pdfium
import pytest
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import text

from repara import assistant, llm
from repara.config import get_settings
from repara.training import add_months
from tests.test_documents import build, needs_ocr, scanned, typed
from tests.test_machines import make_tree
from tests.test_orgs import team  # noqa: F401
from tests.test_repairs import shop  # noqa: F401

TASKS = [
    {"section": "Diario", "text": "Encender el equipo"},
    {"section": "Diario", "text": "Cambiar el fluido de referencia"},
    {"section": "Mensual", "text": "Limpiar el incubador"},
]


@pytest.fixture
async def lab(shop):  # noqa: F811
    shop.url = f"/api/machines/{shop.machine}/training"
    r = await shop.technician.put(shop.url, json={"renew_months": 6, "items": TASKS})
    assert r.status_code == 200, r.text
    shop.items = [i["id"] for i in r.json()["items"]]
    return shop


async def sign(c, lab, trainee, *items):
    body = {"user_id": trainee.id, "item_ids": list(items)}
    return await c.post(f"{lab.url}/signoffs", json=body)


async def age(session, id, **delta):
    await session.execute(
        text("UPDATE signoffs SET created_at = :t WHERE id = :i"),
        {"t": datetime.now(UTC) - timedelta(**delta), "i": id},
    )
    await session.commit()


async def test_signs_what_was_taught(lab):
    r = await sign(lab.technician, lab, lab.learner, *lab.items[:2])
    assert r.status_code == 201
    signed = r.json()["signoffs"]
    assert {s["item_id"] for s in signed} == set(lab.items[:2])
    assert all(s["signed_name"] == "Luis" and s["can_undo"] and s["expires_at"] for s in signed)
    # El aprendiz ve lo suyo y nada de los demás.
    await sign(lab.admin, lab, lab.technician, lab.items[0])
    mine = (await lab.learner.get(lab.url)).json()
    assert [p["name"] for p in mine["people"]] == ["Eva"] and not mine["can_sign"]
    assert len(mine["signoffs"]) == 2 and not any(s["can_undo"] for s in mine["signoffs"])
    assert len((await lab.admin.get(lab.url)).json()["people"]) == 3
    assert (await lab.learner.get(f"{lab.url}/history/{lab.technician.id}")).status_code == 403
    assert len((await lab.learner.get(f"{lab.url}/history/{lab.learner.id}")).json()) == 2


async def test_who_can_sign(lab):
    one = lab.items[0]
    assert (await sign(lab.technician, lab, lab.technician, one)).status_code == 403
    assert (await sign(lab.learner, lab, lab.learner, one)).status_code == 403
    assert (await sign(lab.learner, lab, lab.technician, one)).status_code == 403
    assert (await sign(lab.outsider, lab, lab.learner, one)).status_code == 404
    assert (await sign(lab.admin, lab, lab.outsider, one)).status_code == 404
    assert (await sign(lab.admin, lab, lab.learner, 999_999)).status_code == 409
    body = {"items": TASKS}
    assert (await lab.learner.put(lab.url, json=body)).status_code == 403
    assert (await lab.outsider.put(lab.url, json=body)).status_code == 404
    assert (await lab.outsider.get(lab.url)).status_code == 404
    for path in ("import", "suggest"):
        assert (await lab.learner.post(f"{lab.url}/{path}")).status_code == 403
        assert (await lab.outsider.post(f"{lab.url}/{path}")).status_code == 404


async def test_a_signature_can_be_undone_only_for_a_day(lab, session):
    [first] = (await sign(lab.technician, lab, lab.learner, lab.items[0])).json()["signoffs"]
    url = f"/api/signoffs/{first['id']}"
    for c, status in ((lab.admin, 403), (lab.learner, 403), (lab.outsider, 404)):
        assert (await c.delete(url)).status_code == status
    await age(session, first["id"], hours=25)
    assert (await lab.technician.delete(url)).status_code == 403
    await age(session, first["id"], hours=1)
    assert (await lab.technician.delete(url)).status_code == 204
    assert (await lab.learner.get(lab.url)).json()["signoffs"] == []


async def test_renewing_adds_another_signature(lab, session):
    [old] = (await sign(lab.technician, lab, lab.learner, lab.items[0])).json()["signoffs"]
    await age(session, old["id"], days=400)
    [expired] = (await lab.learner.get(lab.url)).json()["signoffs"]
    assert datetime.fromisoformat(expired["expires_at"]) < datetime.now(UTC)
    [new] = (await sign(lab.admin, lab, lab.learner, lab.items[0])).json()["signoffs"]
    assert new["id"] != old["id"]
    assert datetime.fromisoformat(new["expires_at"]) > datetime.now(UTC)
    history = (await lab.admin.get(f"{lab.url}/history/{lab.learner.id}")).json()
    assert [s["signed_name"] for s in history] == ["Ana", "Luis"]


async def test_editing_the_checklist_keeps_signatures(lab):
    await sign(lab.technician, lab, lab.learner, *lab.items)
    kept = {"id": lab.items[2], "section": "", "text": "Limpiar bien el incubador"}
    body = {"items": [{"text": "Nueva"}, kept]}
    r = (await lab.admin.put(lab.url, json=body)).json()
    assert [i["text"] for i in r["items"]] == ["Nueva", "Limpiar bien el incubador"]
    assert r["renew_months"] is None and r["signoffs"][0]["expires_at"] is None
    [signed] = r["signoffs"]
    assert signed["item_text"] == "Limpiar el incubador"  # lo que se firmó
    history = (await lab.learner.get(f"{lab.url}/history/{lab.learner.id}")).json()
    assert len(history) == 3 and [s["item_id"] for s in history].count(None) == 2
    # Alguien con la página vieja no pisa el cambio.
    old = {"items": [{"id": lab.items[0], "text": "x"}]}
    assert (await lab.admin.put(lab.url, json=old)).status_code == 409


async def test_only_for_team_machines(lab):
    personal, *_ = await make_tree(lab.admin)
    assert (await lab.admin.get(f"/api/machines/{personal}/training")).status_code == 409


async def test_goes_to_the_activity(lab):
    await sign(lab.technician, lab, lab.learner, *lab.items[:2])
    items = (await lab.admin.get(f"/api/orgs/{lab.id}/activity")).json()["items"][:2]
    assert [(i["action"], i["subject"], i["value"]) for i in items] == [
        ("sign_training", "Eva", "2"),
        ("edit_training", None, None),
    ]


def test_months():
    assert add_months(datetime(2026, 8, 31), 6) == datetime(2027, 2, 28)
    assert add_months(datetime(2026, 12, 15), 12) == datetime(2027, 12, 15)


async def test_few_queries(lab, count_queries):
    await sign(lab.technician, lab, lab.learner, *lab.items)
    with count_queries() as seen:
        assert (await lab.admin.get(lab.url)).status_code == 200
    assert len(seen) <= 5


# --- Crear el checklist ---


@pytest.fixture
def reader(monkeypatch):
    """Modelo de mentira: contesta `answers[0]` y guarda lo que recibió."""
    calls, answers = [], []
    monkeypatch.setattr(get_settings(), "openrouter_api_key", SecretStr("clave"))

    async def ask_json(system, user, name, schema):
        calls.append((system, user))
        if isinstance(answers[0], Exception):
            raise answers[0]
        return answers[0]

    monkeypatch.setattr(llm, "ask_json", ask_json)
    return calls, answers


FOUND = {
    "items": [
        {"section": " Daily ", "text": "Replace the\nreference fluid"},
        {"section": "Daily", "text": "Replace the reference fluid"},
        {"section": "Daily", "text": " "},
    ]
}
LINES = ["DAILY MAINTENANCE CHECKLIST", "Replace the reference fluid", "Clean the slide path"]


async def left(c, lab):
    return (await c.get(f"/api/machines/{lab.machine}/chat")).json()["remaining"]


async def test_imports_a_pdf_without_saving_it(lab, reader):
    calls, answers = reader
    answers.append(FOUND)
    r = await lab.technician.post(f"{lab.url}/import", content=build([typed(LINES)]))
    assert r.json() == {"items": [{"section": "Daily", "text": "Replace the reference fluid"}]}
    assert "Clean the slide path" in calls[0][1]
    assert len((await lab.admin.get(lab.url)).json()["items"]) == 3
    assert await left(lab.technician, lab) == assistant.DAILY_USER - 1


@needs_ocr
@pytest.mark.parametrize("kind", ["pdf", "png", "jpg"])
async def test_imports_a_photo_or_a_scan(lab, reader, tmp_path, kind):
    calls, answers = reader
    answers.append(FOUND)
    content = build([scanned(LINES)])
    if kind != "pdf":
        path = tmp_path / "foto.pgm"
        pixels = pdfium.PdfDocument(content)[0].render(scale=2, grayscale=True).to_numpy()
        height, width = pixels.shape[:2]
        path.write_bytes(b"P5 %d %d 255\n" % (width, height) + pixels.tobytes())
        content = to_image(path, kind)
    r = await lab.technician.post(f"{lab.url}/import", content=content)
    assert r.status_code == 200 and len(r.json()["items"]) == 1
    assert "reference fluid" in calls[0][1]


def to_image(path, kind):
    out = path.with_suffix(f".{kind}")
    Image.open(path).save(out)
    return out.read_bytes()


async def test_rejects_other_files_and_returns_the_question_if_it_fails(lab, reader):
    calls, answers = reader
    answers.append(llm.LLMError("caído"))
    url = f"{lab.url}/import"
    assert (await lab.admin.post(url, content=b"GIF89a")).status_code == 422
    assert (await lab.admin.post(url, content=b"%PDF-roto")).status_code == 422
    assert (await lab.admin.post(url, content=b"")).status_code == 422
    assert (await lab.admin.post(url, content=build([typed()] * 31))).status_code == 413
    assert calls == []
    assert (await lab.admin.post(url, content=build([typed()]))).status_code == 504
    assert await left(lab.admin, lab) == assistant.DAILY_USER


async def test_suggests_from_the_manual(lab, reader, session):
    calls, answers = reader
    answers.append(FOUND)
    url = f"{lab.url}/suggest?language=es"
    assert (await lab.admin.post(url)).status_code == 409  # sin manual
    file = await session.scalar(
        text(
            "INSERT INTO files (owner_id, machine_id, storage_key, filename, mime, size, status)"
            " VALUES (:u, :m, 'k', 'a.pdf', 'application/pdf', 1, 'ready') RETURNING id"
        ),
        {"u": lab.admin.id, "m": lab.machine},
    )
    await session.execute(
        text("INSERT INTO documents (file_id, status, index_status) VALUES (:f, 'ready', 'ready')"),
        {"f": file},
    )
    await session.execute(
        text(
            "INSERT INTO document_sections (file_id, title, level, page_start, page_end, summary)"
            " VALUES (:f, 'Arranque', 1, 1, 2, 'Cómo encender')"
        ),
        {"f": file},
    )
    await session.commit()
    assert len((await lab.admin.post(url)).json()["items"]) == 1
    assert "Arranque: Cómo encender" in calls[0][1] and "Spanish" in calls[0][1]
