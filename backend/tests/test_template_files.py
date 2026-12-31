import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pytest
from sqlalchemy import text

from repara import storage
from repara.manuals import DATA, manual_key
from repara.seed.__main__ import seed
from tests.test_files import add_file, keys, run_all_jobs
from tests.test_templates import detail, fork, listing

TEMPLATES = json.loads(DATA.read_text(encoding="utf-8"))
PDF = b"%PDF-1.7 " + b"x" * 1000


@pytest.fixture
def origin():
    """Sirve /ok.pdf y /page.html y cuenta las descargas."""
    hits: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            body = PDF if self.path == "/ok.pdf" else b"<html>"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", hits
    server.shutdown()


def template(url, sha256=None, image="haas.webp"):
    manual = {"filename": "Manual.pdf", "url": url, "sha256": sha256} if url else None
    return {**TEMPLATES[0], "image": image, "manuals": [manual] if manual else []}


async def template_id(session):
    return await session.scalar(text("SELECT id FROM machines WHERE is_template"))


def test_every_template_photo_exists():
    for item in TEMPLATES:
        if item["image"]:
            assert (storage.MEDIA_DIR / item["image"]).is_file()


async def test_photo_works_without_bucket(ana, client, session):
    await seed(session, [template("http://127.0.0.1:1/x.pdf")])
    url = (await listing(ana, "templates"))[0]["thumbnail_url"]
    r = await client.get(url)
    assert (r.status_code, r.headers["content-type"]) == (200, "image/webp")
    assert await session.scalar(text("SELECT count(*) FROM jobs WHERE kind = 'import_manual'")) == 0
    assert (await client.get("/media/..%2Ftemplates.json")).status_code == 404
    assert (await client.get("/media/nada.webp")).status_code == 404


async def test_manual_is_imported_once_and_inherited(ana, session, bucket, origin):
    base, hits = origin
    data = [template(f"{base}/ok.pdf", hashlib.sha256(PDF).hexdigest())]
    await seed(session, data)
    await seed(session, data)
    assert await session.scalar(text("SELECT count(*) FROM jobs WHERE kind = 'import_manual'")) == 1
    await run_all_jobs(session)
    await seed(session, data)
    await run_all_jobs(session)
    assert hits == ["/ok.pdf"]

    machine = await fork(ana, await template_id(session))
    files = (await detail(ana, machine))["files"]
    assert [(f["mime"], f["shared"]) for f in files] == [
        ("image/webp", True),
        ("application/pdf", True),
    ]
    assert files[1]["url"].startswith("http://localhost:")  # la dirección del navegador
    async with httpx.AsyncClient(trust_env=False) as http:
        r = await http.get(files[1]["url"])
    assert r.content == PDF and r.headers["content-type"] == "application/pdf"
    assert (await ana.delete(f"/api/files/{files[1]['id']}")).status_code == 404


async def test_own_photo_replaces_the_shared_one(ana, session, bucket):
    await seed(session, [template(None)])
    machine = await fork(ana, await template_id(session))
    assert (await listing(ana))[0]["thumbnail_url"] == "/media/haas.webp"
    own = (await add_file(ana, machine_id=machine)).json()
    assert own["shared"] is False
    assert (await listing(ana))[0]["thumbnail_url"].startswith("http")
    assert (await detail(ana, machine))["files"][0]["id"] == own["id"]


@pytest.mark.parametrize(("path", "sha256"), [("/page.html", None), ("/ok.pdf", "0" * 64)])
async def test_unexpected_download_is_rejected(session, bucket, origin, path, sha256):
    await seed(session, [template(origin[0] + path, sha256)])
    for _ in range(3):
        await run_all_jobs(session)
    job = text("SELECT status FROM jobs WHERE kind = 'import_manual'")
    assert await session.scalar(job) == "failed"
    assert keys(bucket) == []


async def test_removed_files_leave_the_bucket(session, bucket, origin):
    await seed(session, [template(f"{origin[0]}/ok.pdf")])
    await run_all_jobs(session)
    assert len(keys(bucket)) == 1
    await seed(session, [template(None, image=None)])
    await run_all_jobs(session)
    assert keys(bucket) == []
    assert await session.scalar(text("SELECT count(*) FROM files")) == 0
    assert await session.scalar(text("SELECT count(*) FROM jobs WHERE status <> 'done'")) == 0


async def test_a_template_can_have_several_manuals(ana, session, bucket, origin):
    data = template(f"{origin[0]}/ok.pdf")
    data["manuals"].append(
        {**data["manuals"][0], "filename": "2.pdf", "url": f"{origin[0]}/ok.pdf?2"}
    )
    origin[1].clear()
    await seed(session, [data])
    names = [m["filename"] for m in data["manuals"]]
    keys_expected = {manual_key(m) for m in data["manuals"]}
    assert names == ["Manual.pdf", "2.pdf"] and len(keys_expected) == 2
    jobs = text("SELECT count(*) FROM jobs WHERE kind = 'import_manual'")
    assert await session.scalar(jobs) == 2
