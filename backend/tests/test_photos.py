import json
import socket

import jwt
import pytest
from sqlalchemy import text

from repara import photos, web
from repara.schemas import Source
from repara.security import jwt_secret
from tests.test_orgs import team  # noqa: F401

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 50
PAGE = "https://haas.example/vf2"
PHOTO = "https://cdn.example/vf2.png"


def token(url=PHOTO):
    return photos.option(url, page=PAGE, credit="haas.example").token


@pytest.fixture
def internet(monkeypatch):
    """Páginas de mentira, por dirección."""
    pages = {PHOTO: PNG}

    def fetch(url, accept, limit, *, cut=False):
        for known, body in pages.items():
            if url.startswith(known):
                if isinstance(body, Exception):
                    raise body
                return web.Page(url, body)
        raise web.WebError("404")

    monkeypatch.setattr(web, "fetch", fetch)
    return pages


def page(image, name="property"):
    return f"<html><head><meta {name}='og:image' content='{image}'></head>".encode()


async def test_finds_previews_and_free_photos(internet):
    extra = {
        "Artist": {"value": "<a href='x'>Ana &amp; Co</a>"},
        "LicenseShortName": {"value": "CC BY-SA 4.0"},
        "LicenseUrl": {"value": "https://creativecommons.org/licenses/by-sa/4.0"},
    }
    info = {"thumburl": "https://upload.example/f.jpg", "descriptionurl": "https://c.example/F"}
    internet[photos.COMMONS] = json.dumps(
        {"query": {"pages": {"1": {"index": 1, "imageinfo": [info | {"extmetadata": extra}]}}}}
    ).encode()
    internet["https://blog.example/"] = page("/fotos/taller.jpg?a=1&amp;b=2", "name")
    internet["https://haas.example/"] = page(PHOTO)
    internet["https://foro.example/"] = page("https://foro.example/logo.png")
    internet["https://roto.example/"] = ValueError("x")
    sites = ("blog.example/x", "haas.example/vf-2", "foro.example/x", "roto.example/", "no.example")
    found = await photos.find("Haas VF-2", [Source(url=f"https://{s}") for s in sites])
    assert [(o.url, o.source.credit) for o in found] == [
        (PHOTO, "haas.example"),  # nombra el modelo
        ("https://blog.example/fotos/taller.jpg?a=1&b=2", "blog.example"),
        ("https://upload.example/f.jpg", "Ana & Co, Wikimedia Commons"),
    ]
    assert found[-1].source.license == "CC BY-SA 4.0"


async def test_no_internet_is_no_photos(internet):
    assert await photos.find("Haas", [Source(url=PAGE)]) == []


async def test_saves_the_chosen_photo_with_its_credit(team, internet, bucket):  # noqa: F811
    url = f"/api/machines/{team.machine}"
    r = await team.technician.post(f"{url}/photos", json={"token": token()})
    assert r.status_code == 201, r.text
    [file] = (await team.learner.get(url)).json()["files"]
    assert file["source"]["page"] == PAGE and file["source"]["credit"] == "haas.example"
    [stored] = bucket.list_objects_v2(Bucket="repara-test")["Contents"]
    assert stored["Size"] == len(PNG)
    assert (await team.admin.delete(f"/api/files/{file['id']}")).status_code == 204


async def test_only_signed_photos(ana, client, internet, bucket):
    machine = (await ana.post("/api/machines", json={"name": "A", "model": "B"})).json()["id"]
    url = f"/api/machines/{machine}/photos"
    claims = {"aud": "photo", "exp": 9_999_999_999, "url": PHOTO, "source": {}}
    session_token = ana.headers["Authorization"].removeprefix("Bearer ")
    for bad in ("x", session_token, jwt.encode(claims, "otra" * 10, algorithm="HS256")):
        assert (await ana.post(url, json={"token": bad})).status_code == 422
    # Y el permiso de una foto no sirve para entrar.
    headers = {"Authorization": f"Bearer {token()}"}
    assert (await client.get("/api/auth/me", headers=headers)).status_code == 401
    # Una página de error no es una foto.
    internet[PHOTO] = b"<html>"
    assert (await ana.post(url, json={"token": token()})).status_code == 424
    internet[PHOTO] = web.WebError("403")
    assert (await ana.post(url, json={"token": token()})).status_code == 424


async def test_finds_for_a_saved_machine(ana, internet, session):
    internet["https://haas.example/"] = page(PHOTO)
    body = {"name": "Haas", "model": "VF-2", "sources": [{"url": PAGE}]}
    machine = (await ana.post("/api/machines", json=body)).json()["id"]
    [found] = (await ana.post(f"/api/machines/{machine}/photos/find")).json()
    assert found["url"] == PHOTO
    assert await session.scalar(text("SELECT count(*) FROM files")) == 0
    assert jwt.decode(found["token"], jwt_secret(), ["HS256"], audience="photo")["url"] == PHOTO


@pytest.mark.parametrize(
    "ip", ["127.0.0.1", "10.0.0.5", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1"]
)
def test_never_reaches_private_servers(monkeypatch, ip):
    def resolve(host, *args):
        # Aunque una de las direcciones sea pública.
        return [(None, None, None, "", (address, 443)) for address in ("8.8.8.8", ip)]

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    with pytest.raises(web.WebError, match="público"):
        web.fetch("https://malo.example/x", "*/*", 100)


@pytest.mark.parametrize(
    "url", ["http://a.example", "file:///etc/passwd", "https://a.example:8000"]
)
def test_only_https(url):
    with pytest.raises(web.WebError):
        web.fetch(url, "*/*", 100)


def test_checks_every_redirect(monkeypatch):
    seen = []

    def open_(url, *args):
        seen.append(url)
        return ("http://127.0.0.1/", b"") if len(seen) == 1 else real(url, *args)

    real = web._open
    monkeypatch.setattr(web, "_open", open_)
    with pytest.raises(web.WebError, match="HTTPS"):
        web.fetch("https://a.example/", "*/*", 100)
    assert len(seen) == 2
    monkeypatch.setattr(web, "_open", lambda url, *args: (url, b""))
    with pytest.raises(web.WebError, match="redirecciones"):
        web.fetch("https://a.example/", "*/*", 100)
