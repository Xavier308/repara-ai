import asyncio

import httpx
from sqlalchemy import text

from repara.config import get_settings
from repara.worker import run_once
from tests.test_machines import make_tree

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 50
PDF = b"%PDF-1.7\n" + b"0" * 50


async def presign(c, content=PNG, mime="image/png", **parent):
    body = {"filename": "foto.png", "mime": mime, "size": len(content), **parent}
    return await c.post("/api/files/presign", json=body)


async def send(upload, content=PNG):
    async with httpx.AsyncClient(trust_env=False) as http:
        return await http.post(upload["url"], data=upload["fields"], files={"file": content})


async def add_file(c, content=PNG, mime="image/png", **parent):
    upload = (await presign(c, content, mime, **parent)).json()
    assert (await send(upload, content)).status_code in (200, 204)
    return await c.post(f"/api/files/{upload['file_id']}/complete")


async def run_all_jobs(session):
    await session.execute(text("UPDATE jobs SET run_after = now()"))
    await session.commit()
    while await run_once():
        pass


def keys(s3):
    return [o["Key"] for o in s3.list_objects_v2(Bucket="repara-test").get("Contents", [])]


async def test_upload_and_download(ana, bucket):
    machine, issue, _, steps = await make_tree(ana)
    done = await add_file(ana, machine_id=machine)
    assert done.status_code == 200
    async with httpx.AsyncClient(trust_env=False) as http:
        assert (await http.get(done.json()["url"])).content == PNG
    await add_file(ana, PDF, "application/pdf", machine_id=machine)
    await add_file(ana, issue_id=issue)
    await add_file(ana, step_id=steps[1])

    r = (await ana.get(f"/api/machines/{machine}")).json()
    assert [f["mime"] for f in r["files"]] == ["image/png", "application/pdf"]
    assert len(r["issues"][0]["files"]) == 1
    assert [len(s["files"]) for s in r["issues"][0]["solutions"][0]["steps"]] == [0, 1]
    assert (await ana.get("/api/machines")).json()["items"][0]["thumbnail_url"]


async def test_not_visible_until_confirmed(ana, bucket):
    machine, *_ = await make_tree(ana)
    upload = (await presign(ana, machine_id=machine)).json()
    assert (await ana.post(f"/api/files/{upload['file_id']}/complete")).status_code == 409
    assert (await ana.get(f"/api/machines/{machine}")).json()["files"] == []


async def test_content_must_match_declared_type(ana, bucket, session):
    machine, *_ = await make_tree(ana)
    r = await add_file(ana, b"<script>alert(1)</script>", machine_id=machine)
    assert r.status_code == 422
    assert len(keys(bucket)) == 1
    await run_all_jobs(session)
    assert keys(bucket) == []


async def test_signed_policy_pins_size_and_type(ana, bucket):
    import base64
    import json

    machine, *_ = await make_tree(ana)
    fields = (await presign(ana, machine_id=machine)).json()["fields"]
    conditions = json.loads(base64.b64decode(fields["policy"]))["conditions"]
    assert ["content-length-range", len(PNG), len(PNG)] in conditions
    assert {"Content-Type": "image/png"} in conditions
    assert {"key": fields["key"]} in conditions


async def test_limits(ana, bucket, monkeypatch):
    machine, issue, *_ = await make_tree(ana)
    base = {"filename": "a", "machine_id": machine}

    async def code(**body):
        return (await ana.post("/api/files/presign", json={**base, **body})).status_code

    assert await code(mime="image/png", size=5 * 1024**2 + 1) == 413
    assert await code(mime="application/pdf", size=20 * 1024**2 + 1) == 413
    assert await code(mime="text/html", size=10) == 422
    assert await code(mime="image/png", size=10, issue_id=issue) == 422
    assert await code(mime="application/pdf", size=10, machine_id=None, issue_id=issue) == 422

    monkeypatch.setattr(get_settings(), "max_user_bytes", 25)
    codes = await asyncio.gather(*(code(mime="image/png", size=10) for _ in range(5)))
    assert sorted(codes) == [201, 201, 413, 413, 413]


async def test_other_users_cannot_touch_files(ana, new_user, bucket):
    machine, issue, _, steps = await make_tree(ana)
    file = (await add_file(ana, machine_id=machine)).json()["id"]
    luis = await new_user()
    for parent in ({"machine_id": machine}, {"issue_id": issue}, {"step_id": steps[0]}):
        assert (await presign(luis, **parent)).status_code == 404
    assert (await luis.post(f"/api/files/{file}/complete")).status_code == 404
    assert (await luis.delete(f"/api/files/{file}")).status_code == 404


async def test_deleting_the_machine_empties_the_bucket(ana, bucket, session):
    machine, issue, _, steps = await make_tree(ana)
    await add_file(ana, machine_id=machine)
    await add_file(ana, step_id=steps[0])
    assert len(keys(bucket)) == 2
    await ana.delete(f"/api/machines/{machine}")
    await run_all_jobs(session)
    assert keys(bucket) == []


async def test_abandoned_upload_expires_and_confirmed_one_stays(ana, bucket, session):
    machine, *_ = await make_tree(ana)
    await add_file(ana, machine_id=machine)
    await send((await presign(ana, machine_id=machine)).json())
    assert len(keys(bucket)) == 2
    await run_all_jobs(session)
    await run_all_jobs(session)
    assert len(keys(bucket)) == 1
    assert await session.scalar(text("SELECT count(*) FROM files")) == 1


async def test_without_bucket_answers_503(ana):
    machine, *_ = await make_tree(ana)
    assert (await presign(ana, machine_id=machine)).status_code == 503
