import jwt
import pytest
from sqlalchemy import text

from repara.config import get_settings
from repara.security import client_ip, create_token

ANA = {"email": "Ana@Example.com", "password": "una-clave-larga"}


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


async def test_register_login_and_me(client):
    r = await client.post("/api/auth/register", json=ANA)
    assert r.status_code == 201
    assert r.json()["user"]["email"] == "ana@example.com"
    assert "password" not in r.text

    r = await client.post("/api/auth/login", json={**ANA, "email": "ANA@example.com"})
    assert r.status_code == 200
    me = await client.get("/api/auth/me", headers=bearer(r.json()["token"]))
    assert me.json()["email"] == "ana@example.com"


async def test_email_is_unique_ignoring_case(client):
    await client.post("/api/auth/register", json=ANA)
    r = await client.post("/api/auth/register", json={**ANA, "email": "ana@example.com"})
    assert r.status_code == 409


async def test_wrong_password_and_unknown_email_look_the_same(client):
    await client.post("/api/auth/register", json=ANA)
    wrong = await client.post("/api/auth/login", json={**ANA, "password": "otra-clave-larga"})
    unknown = await client.post("/api/auth/login", json={**ANA, "email": "no@example.com"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


async def test_guest_has_no_credentials(client):
    r = await client.post("/api/auth/guest")
    assert r.status_code == 201
    assert r.json()["user"]["is_guest"] is True
    assert r.json()["user"]["email"] is None


async def test_invalid_tokens_are_rejected(client, session):
    user = (await client.post("/api/auth/guest")).json()["user"]
    secret = get_settings().jwt_secret.get_secret_value()
    bad = [
        "basura",
        jwt.encode({"sub": str(user["id"]), "exp": 9999999999}, "x" * 32, "HS256"),
        jwt.encode({"sub": str(user["id"]), "exp": 1}, secret, "HS256"),
        jwt.encode({"sub": str(user["id"])}, secret, "HS256"),
        jwt.encode({"sub": str(user["id"]), "exp": 9999999999}, None, "none"),
    ]
    for token in bad:
        assert (await client.get("/api/auth/me", headers=bearer(token))).status_code == 401
    assert (await client.get("/api/auth/me")).status_code == 401

    good = create_token(user["id"])
    assert (await client.get("/api/auth/me", headers=bearer(good))).status_code == 200
    await session.execute(text("DELETE FROM users"))
    await session.commit()
    assert (await client.get("/api/auth/me", headers=bearer(good))).status_code == 401


async def test_register_is_limited_per_ip(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "client_ip_header", "x-real-ip")
    codes = [
        (await client.post("/api/auth/register", json={}, headers={"X-Real-IP": "1.2.3.4"}))
        for _ in range(11)
    ]
    assert [r.status_code for r in codes] == [422] * 10 + [429]
    assert int(codes[-1].headers["retry-after"]) > 0
    other = await client.post("/api/auth/register", json=ANA, headers={"X-Real-IP": "1.2.3.5"})
    assert other.status_code == 201


@pytest.mark.parametrize(
    ("header", "expected"),
    [("8.8.8.8", "8.8.8.8"), ("2001:db8::1", "2001:db8::/64"), ("x", "desconocida")],
)
def test_client_ip(monkeypatch, header, expected):
    from starlette.requests import Request

    monkeypatch.setattr(get_settings(), "client_ip_header", "x-real-ip")
    request = Request({"type": "http", "headers": [(b"x-real-ip", header.encode())]})
    assert client_ip(request) == expected


async def test_api_does_not_start_without_secret(monkeypatch):
    from repara.main import app, lifespan

    monkeypatch.setattr(get_settings(), "jwt_secret", None)
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        async with lifespan(app):
            pass
