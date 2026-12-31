import asyncio
import json
from datetime import timedelta

import pytest
from pydantic import SecretStr
from sqlalchemy import func, select, text, update

from repara import codes, email
from repara.config import get_settings
from repara.models import EmailCode, User
from repara.worker import run_once

ANA = {"email": "Ana@Example.com", "password": "una-clave-larga"}


def bearer(session):
    return {"Authorization": f"Bearer {session['token']}"}


@pytest.fixture
def outbox(monkeypatch):
    sent = []
    monkeypatch.setattr(get_settings(), "emailit_api_key", SecretStr("clave"))
    monkeypatch.setattr(
        email, "_post", lambda message, key=None: sent.append({**message, "key": key})
    )
    return sent


@pytest.fixture
def get_code(client, session, outbox):
    async def ask(address=ANA["email"], language="es"):
        # Como si hubiera pasado el minuto de espera entre códigos.
        await session.execute(update(EmailCode).values(sent_at=func.now() - timedelta(minutes=2)))
        await session.commit()
        r = await client.post("/api/auth/code", json={"email": address, "language": language})
        assert r.status_code == 204, r.text
        return outbox[-1]["subject"][:6] if language == "es" else outbox[-1]["text"].split()[-1]

    return ask


async def confirm(client, code, password=ANA["password"], address=ANA["email"], **kwargs):
    body = {"email": address, "password": password, "code": code}
    return await client.post("/api/auth/confirm", json=body, **kwargs)


def other(code):
    return f"{(int(code) + 1) % 10**6:06}"


async def test_without_provider_register_works_and_codes_do_not(client):
    assert (await client.get("/api/auth/options")).json() == {"email_codes": False}
    assert (await client.post("/api/auth/code", json={"email": "a@b.com"})).status_code == 503
    assert (await client.post("/api/auth/register", json=ANA)).status_code == 201


async def test_account_exists_only_after_the_code(client, session, outbox, get_code):
    assert (await client.get("/api/auth/options")).json() == {"email_codes": True}
    assert (await client.post("/api/auth/register", json=ANA)).status_code == 403

    code = await get_code()
    assert outbox[0]["to"] == "ana@example.com"
    assert await session.scalar(select(func.count()).select_from(User)) == 0
    assert (await client.post("/api/auth/login", json=ANA)).status_code == 401

    assert (await confirm(client, other(code))).status_code == 400
    r = await confirm(client, code)
    assert r.status_code == 200
    assert r.json()["user"]["email"] == "ana@example.com"
    assert (await client.post("/api/auth/login", json=ANA)).status_code == 200
    assert (await confirm(client, code)).status_code == 400  # no se reutiliza


async def test_new_password_closes_other_sessions(client, get_code):
    old = (await confirm(client, await get_code())).json()
    new = (await confirm(client, await get_code(), "otra-clave-larga")).json()
    assert new["user"]["id"] == old["user"]["id"]
    assert (await client.get("/api/auth/me", headers=bearer(old))).status_code == 401
    assert (await client.get("/api/auth/me", headers=bearer(new))).status_code == 200
    assert (await client.post("/api/auth/login", json=ANA)).status_code == 401
    r = await client.post("/api/auth/login", json={**ANA, "password": "otra-clave-larga"})
    assert r.status_code == 200


async def test_guest_keeps_machines(client, ana, get_code):
    machine = (await ana.post("/api/machines", json={"name": "Torno", "model": "T1"})).json()
    r = await confirm(ana, await get_code())
    assert r.status_code == 200
    assert r.json()["user"]["is_guest"] is False
    login = (await client.post("/api/auth/login", json=ANA)).json()
    r = await client.get(f"/api/machines/{machine['id']}", headers=bearer(login))
    assert r.status_code == 200


async def test_guest_keeps_machines_without_provider(client, ana):
    guest = (await ana.get("/api/auth/me")).json()
    r = await ana.post("/api/auth/register", json=ANA)
    assert r.json()["user"] == {**guest, "email": "ana@example.com", "is_guest": False}


async def test_guest_cannot_take_an_existing_account(client, ana, get_code):
    await confirm(client, await get_code())
    r = await confirm(ana, await get_code(), "otra-clave-larga")
    assert r.status_code == 409
    assert (await client.post("/api/auth/login", json=ANA)).status_code == 200
    assert (await ana.get("/api/auth/me")).json()["is_guest"] is True


async def test_invalid_token_is_not_ignored(client, get_code):
    code = await get_code()
    r = await confirm(client, code, headers={"Authorization": "Bearer basura"})
    assert r.status_code == 401
    assert (await confirm(client, code)).status_code == 200


async def test_only_five_attempts(client, get_code):
    code = await get_code()
    for _ in range(codes.MAX_ATTEMPTS):
        assert (await confirm(client, other(code))).status_code == 400
    assert (await confirm(client, code)).status_code == 400


async def test_expired_and_replaced_codes(client, session, get_code):
    first = await get_code()
    second = await get_code()
    if first != second:
        assert (await confirm(client, first)).status_code == 400
    await session.execute(text("UPDATE email_codes SET expires_at = now()"))
    await session.commit()
    assert (await confirm(client, second)).status_code == 400


async def test_code_belongs_to_its_email(client, get_code):
    code = await get_code()
    await get_code("bob@example.com")
    r = await confirm(client, code, address="eva@example.com")
    assert r.status_code == 400


async def test_a_code_works_once_even_in_parallel(client, session, get_code):
    code = await get_code()
    results = await asyncio.gather(*(confirm(client, code) for _ in range(4)))
    assert sorted(r.status_code for r in results).count(200) == 1
    assert await session.scalar(select(func.count()).select_from(User)) == 1


async def test_wait_and_daily_limits(client, session, outbox, get_code, monkeypatch):
    await get_code()
    again = await client.post("/api/auth/code", json={"email": "ana@example.com"})
    assert again.status_code == 429
    for _ in range(codes.MAX_PER_EMAIL - 1):
        await get_code()
    await session.execute(text("UPDATE email_codes SET sent_at = now() - interval '2 minutes'"))
    await session.commit()
    r = await client.post("/api/auth/code", json={"email": "ana@example.com"})
    assert r.status_code == 429
    assert len(outbox) == codes.MAX_PER_EMAIL

    monkeypatch.setattr(codes, "MAX_TOTAL", codes.MAX_PER_EMAIL)
    r = await client.post("/api/auth/code", json={"email": "bob@example.com"})
    assert r.status_code == 429

    await session.execute(text("UPDATE email_codes SET created_at = now() - interval '25 hours'"))
    await session.commit()
    r = await client.post("/api/auth/code", json={"email": "ana@example.com"})
    assert r.status_code == 204


async def test_failed_send_can_be_retried_at_once(client, outbox, monkeypatch):
    def fail(message, key=None):
        raise email.EmailError("caído")

    monkeypatch.setattr(email, "_post", fail)
    r = await client.post("/api/auth/code", json={"email": "ana@example.com"})
    assert r.status_code == 503
    monkeypatch.setattr(email, "_post", lambda message, key=None: outbox.append(message))
    r = await client.post("/api/auth/code", json={"email": "ana@example.com"})
    assert r.status_code == 204


@pytest.mark.parametrize("status", [200, 403])
async def test_request_to_emailit(monkeypatch, status):
    """Contra un servidor HTTP real, para comprobar cabeceras, cuerpo y errores."""
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from threading import Thread

    seen = {}

    class Fake(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["auth"] = self.headers["Authorization"]
            seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(status)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Fake)
    Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(email, "API_URL", f"http://127.0.0.1:{server.server_port}/v2/emails")
    monkeypatch.setattr(get_settings(), "emailit_api_key", SecretStr("clave"))
    try:
        if status == 200:
            await email.send_code("ana@example.com", "012345", 15, "en")
        else:
            with pytest.raises(email.EmailError, match="403"):
                await email.send_code("ana@example.com", "012345", 15, "en")
    finally:
        server.shutdown()
    assert seen["auth"] == "Bearer clave"
    assert seen["body"]["from"].endswith("<repara@xavierjcruz.dev>")
    assert "012345" in seen["body"]["text"] and "012345" in seen["body"]["html"]


async def run_jobs():
    while await run_once():
        pass


async def test_welcome_only_for_new_accounts(client, ana, outbox, get_code):
    code = await get_code()
    await client.post("/api/auth/confirm", json={**ANA, "code": code, "language": "es"})
    await run_jobs()
    welcome = outbox[-1]
    assert welcome["to"] == "ana@example.com"
    assert welcome["subject"] == "Tu cuenta de Repara AI está lista"
    assert welcome["key"].startswith("welcome-")
    assert "https://repara.xavierjcruz.dev/ejemplos" in welcome["html"]
    assert "https://repara.xavierjcruz.dev/ejemplos" in welcome["text"]

    await confirm(client, await get_code(), "otra-clave-larga")  # solo cambia la contraseña
    await run_jobs()
    assert len(outbox) == 3

    # Un invitado que guarda su cuenta también es un usuario nuevo.
    await confirm(ana, await get_code("bob@example.com"), address="bob@example.com")
    await run_jobs()
    assert (outbox[-1]["to"], outbox[-1]["subject"]) == (
        "bob@example.com",
        "Your Repara AI account is ready",
    )


async def test_failed_welcome_does_not_affect_the_account(client, outbox, get_code, monkeypatch):
    code = await get_code()

    def fail(message, key=None):
        raise email.EmailError("caído")

    monkeypatch.setattr(email, "_post", fail)
    assert (await confirm(client, code)).status_code == 200
    await run_jobs()
    assert (await client.post("/api/auth/login", json=ANA)).status_code == 200


def test_welcome_escapes_the_address():
    content = email.email_templates.welcome("a&<b>@example.com", "https://x.dev", "en")
    assert "<b>" not in content.html
    assert "a&amp;&lt;b&gt;@example.com" in content.html
