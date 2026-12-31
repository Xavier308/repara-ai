import pytest
from pydantic import SecretStr
from sqlalchemy import text

from repara import documents, email, llm, manuals, notices, storage
from repara.config import get_settings
from repara.pdf import fix_accents
from repara.seed.__main__ import seed
from tests.test_documents import build, reading, typed
from tests.test_files import presign, run_all_jobs, send
from tests.test_machines import make_tree
from tests.test_template_files import template

WORDS = "Texto suficiente para no parecer una hoja escaneada de verdad"
ANA = {"email": "ana@example.com", "password": "una-clave-larga"}


@pytest.fixture
def outbox(monkeypatch):
    sent = []
    monkeypatch.setattr(email, "_post", lambda message, key=None: sent.append((message, key)))
    return sent


@pytest.fixture
async def owner(client, outbox, monkeypatch):
    """Una cuenta con email, y Emailit y OpenRouter configurados."""
    token = (await client.post("/api/auth/register", json=ANA)).json()["token"]
    client.headers["Authorization"] = f"Bearer {token}"
    monkeypatch.setattr(get_settings(), "emailit_api_key", SecretStr("clave"))
    monkeypatch.setattr(get_settings(), "openrouter_api_key", SecretStr("clave"))
    monkeypatch.setattr(notices, "LONG_SECONDS", 0)

    async def no_sections(*args):
        return {"sections": []}

    monkeypatch.setattr(llm, "ask_json", no_sections)
    return client


async def put(c, language="es", content=None):
    machine = (await make_tree(c))[0]
    content = content or build([typed([WORDS])])
    upload = (await presign(c, content, "application/pdf", machine_id=machine)).json()
    await send(upload, content)
    id = upload["file_id"]
    assert (await c.post(f"/api/files/{id}/complete?language={language}")).status_code == 200
    return machine, id


async def test_emails_the_owner_when_a_long_manual_is_ready(owner, session, bucket, outbox):
    machine, id = await put(owner)
    await run_all_jobs(session)
    [(message, key)] = outbox
    assert message["to"] == ANA["email"] and message["subject"].startswith("Tu manual está listo")
    assert f"/maquinas/{machine}" in message["html"] and f"/maquinas/{machine}" in message["text"]
    assert key == f"manual-{id}-ready"
    assert (await reading(owner, id))["notify"] is False  # ya se avisó


async def test_promises_it_on_screen_only_if_it_will_happen(owner, session, bucket, outbox):
    _, id = await put(owner)
    await documents.read_document({"file_id": id})
    result = await reading(owner, id)
    assert (result["index_status"], result["notify"]) == ("processing", True)
    assert outbox == []


async def test_short_manuals_send_nothing(owner, session, bucket, outbox, monkeypatch):
    monkeypatch.setattr(notices, "LONG_SECONDS", 60)
    await put(owner)
    await run_all_jobs(session)
    assert outbox == []


async def test_guests_get_no_email(ana, owner, session, bucket, outbox):
    _, id = await put(ana)
    await run_all_jobs(session)
    assert outbox == [] and (await reading(ana, id))["index_status"] == "ready"


async def test_says_so_when_the_reading_breaks(owner, session, bucket, outbox, monkeypatch):
    async def broken(*args):
        raise ConnectionError

    monkeypatch.setattr(documents, "read_scans", broken)
    await put(owner, "en")
    for _ in range(3):
        await run_all_jobs(session)
    [(message, key)] = outbox
    assert message["subject"].startswith("We couldn’t read your manual") and "failed" in key


async def test_index_failure_still_says_it_is_ready(owner, session, bucket, outbox, monkeypatch):
    async def broken(*args):
        raise llm.LLMError("caído")

    monkeypatch.setattr(llm, "ask_json", broken)
    await put(owner)
    for _ in range(3):
        await run_all_jobs(session)
    assert [m["subject"][:12] for m, _ in outbox] == ["Tu manual es"]


def test_estimates():
    assert not notices.takes_long(51, 30_000, 0)
    assert notices.takes_long(16, 0, 60)  # todo escaneado


def test_long_estimate_with_index(owner):
    assert notices.takes_long(620, 880_000, 2)


async def test_template_manual_from_an_upload(ana, session, bucket, monkeypatch):
    """Un ejemplo sin url toma el PDF de quien lo subió, y no depende de él."""
    content = build([typed([WORDS])])
    data = template(None)
    import hashlib

    digest = hashlib.sha256(content).hexdigest()
    data["manuals"] = [{"filename": "M.pdf", "url": None, "sha256": digest}]
    monkeypatch.setattr(manuals, "_awaited", lambda: {digest: (data["key"], data["manuals"][0])})
    await seed(session, [data])
    await run_all_jobs(session)
    count = text("SELECT count(*) FROM files WHERE owner_id IS NULL AND mime = 'application/pdf'")
    assert await session.scalar(count) == 0  # todavía no lo ha subido nadie

    _, id = await put(ana, content=content)
    await run_all_jobs(session)  # llega solo, sin otro deploy
    assert await session.scalar(count) == 1
    await ana.delete(f"/api/files/{id}")
    await run_all_jobs(session)
    assert await storage.read_head(f"manuals/{digest[:32]}.pdf") == content[:16]


def test_fix_accents():
    broken = "ï El lÌquido de calibraciÛn, seg˙n el CapÌtulo 2 ó vea la p·gina 3ñ15 ìaÒoî selección"
    assert fix_accents(broken) == (
        "• El líquido de calibración, según el Capítulo 2 — vea la página 3–15 “año” selección"
    )
    for fine in (
        "MODÈLE À VÉRIFIER",
        "50 ó 60 años",
        "col·legi",
        "TM™ – “ok”",
        "Versión CalibraciÓn",
    ):
        assert fix_accents(fine) == fine
