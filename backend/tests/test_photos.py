import base64
import json
import socket

import jwt
import pytest
from sqlalchemy import text

from repara import llm, photos, web
from repara.config import get_settings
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


def page(image, name="property", body=""):
    head = f"<meta {name}='og:image' content='{image}'>" if image else ""
    return f"<html><head>{head}</head><body>{body}</body>".encode()


@pytest.fixture
def eyes(key, monkeypatch):
    """Modelo de mentira que mira fotos: `eyes.good` son las que enseñan la máquina."""

    class Eyes:
        good, asked = [], []

    eyes = Eyes()
    eyes.good, eyes.asked = [], []

    async def ask_json(system, user, name, schema, models=None):
        assert name == "photos" and models == [get_settings().llm_model]
        eyes.asked.append(user)
        if isinstance(eyes.good, Exception):
            raise eyes.good
        count = sum(part["type"] == "image_url" for part in user)
        shows = ["machine" if n in eyes.good else "other" for n in range(1, count + 1)]
        return {"images": [{"number": n, "shows": s} for n, s in enumerate(shows, 1)]}

    monkeypatch.setattr(llm, "ask_json", ask_json)
    return eyes


def names(eyes):
    """Descripción de cada foto que se le enseñó al modelo."""
    return [p["text"] for p in eyes.asked[0] if p["type"] == "text"][1:]


async def test_offers_only_photos_of_the_machine(internet, eyes):
    """Lo que pasó con la Mission U500: la portada era una gráfica, y otra, una tirilla."""
    inside = """
      <img src="/menu.png" alt="Menu"><img src="/logo-U500.png" alt="U500">
      <img src="data:image/gif;base64,AA" data-src="/fotos/mission-u500.jpg?w=9" alt="Mission U500">
      <img src="/x/strips.jpg" alt="Strips for the U-500">"""
    internet["https://acon.example/u500"] = page("https://acon.example/grafica.png", body=inside)
    internet["https://acon.example/"] = PNG
    eyes.good = [1]
    source = Source(url="https://acon.example/u500", title="T")
    [found] = await photos.find("Mission U500", [source])
    assert found.url == "https://acon.example/fotos/mission-u500.jpg?w=9"
    assert [n.split(".")[1].strip() for n in names(eyes)] == [
        "Caption: Mission U500",  # las que nombran el modelo, primero
        "Caption: Strips for the U-500",
        "Caption:",
    ]
    assert eyes.asked[0][0]["text"] == "MACHINE: Mission U500"
    image = eyes.asked[0][2]["image_url"]["url"]
    assert image == "data:image/png;base64," + base64.b64encode(PNG).decode()


async def test_no_good_photo_is_no_photo(internet, eyes):
    internet[PAGE] = page(PHOTO)
    assert await photos.find("Haas VF-2", [Source(url=PAGE)]) == []
    assert len(eyes.asked) == 1


async def test_does_not_offer_what_cannot_be_copied(internet, eyes):
    internet[PAGE] = page("https://cdn.example/no.png", body=f"<img src='{PHOTO}' alt='VF2'>")
    internet["https://cdn.example/no.png"] = web.WebError("403")
    internet["https://cdn.example/web.png"] = b"<html>"
    eyes.good = [1, 2, 3]
    [found] = await photos.find("Haas VF-2", [Source(url=PAGE)])
    assert found.url == PHOTO


@pytest.mark.parametrize("problem", [llm.LLMError("caído"), TimeoutError()])
async def test_if_nobody_looks_only_named_ones(internet, eyes, problem):
    internet["https://a.example/"] = page("https://a.example/f.png")
    internet["https://a.example/f.png"] = PNG
    internet[PAGE] = page(PHOTO)
    internet["https://a.example/x"] = page("https://a.example/f.png")
    eyes.good = problem
    found = await photos.find("Haas VF-2", [Source(url="https://a.example/x"), Source(url=PAGE)])
    assert [o.url for o in found] == [PHOTO]


async def test_photos_of_the_product_and_free_ones(internet, eyes):
    extra = {
        "Artist": {"value": "<a href='x'>Ana &amp; Co</a>"},
        "LicenseShortName": {"value": "CC BY-SA 4.0"},
        "LicenseUrl": {"value": "https://creativecommons.org/licenses/by-sa/4.0"},
    }
    info = {"thumburl": "https://upload.example/f.jpg", "descriptionurl": "https://c.example/F"}
    item = {"index": 1, "title": "File:Taller.jpg", "imageinfo": [info | {"extmetadata": extra}]}
    internet[photos.COMMONS] = json.dumps({"query": {"pages": {"1": item}}}).encode()
    internet["https://upload.example/"] = PNG
    product = {
        "@graph": [{"@type": ["Product"], "name": "Haas VF-2", "image": [{"url": "/p.png"}]}]
    }
    script = f"<script type='application/ld+json'>{json.dumps({'@graph': [product]})}</script>"
    internet["https://tienda.example/vf2"] = page("", body=script + "<script>{mal</script>")
    internet["https://tienda.example/p.png"] = PNG
    internet["https://roto.example/"] = ValueError("x")
    eyes.good = [1, 2]
    sources = [Source(url=f"https://{s}") for s in ("roto.example/", "tienda.example/vf2")]
    found = await photos.find("Haas VF-2", sources)
    assert [(o.url, o.source.credit) for o in found] == [
        ("https://tienda.example/p.png", "tienda.example"),
        ("https://upload.example/f.jpg", "Ana & Co, Wikimedia Commons"),
    ]
    assert found[1].source.license == "CC BY-SA 4.0"


async def test_shows_few_photos_to_the_model(internet, eyes):
    many = "".join(f"<img src='https://cdn.example/vf2.png?{n}' alt='VF-2'>" for n in range(30))
    sites = [f"https://s{n}.example/" for n in range(8)]
    for site in sites:
        internet[site] = page("", body=many.replace("?", f"?{site[9]}-"))
    eyes.good = list(range(1, 50))
    found = await photos.find("Haas VF-2", [Source(url=site) for site in sites])
    assert len(names(eyes)) == photos.MAX_LOOKED and len(found) == photos.MAX_OPTIONS
    assert len({o.source.page for o in found}) == photos.MAX_OPTIONS  # no todas de una página


@pytest.mark.parametrize(
    ("query", "words"),
    [
        ("Haas VF-2", ["vf2"]),
        ("Mission U500 de ACON", ["u500"]),
        ("Cobas Roche", ["cobas", "roche"]),
        ("3", []),
    ],
)
def test_words_of_the_model(query, words):
    assert photos.model_words(query) == words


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
