import os
import subprocess
import sys
from pathlib import Path

import pytest

# Los tests borran datos: solo corren contra una base cuyo nombre termina en _test.
TEST_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://repara:repara@localhost:5432/repara_test"
)
if not TEST_URL.split("?")[0].endswith("_test"):
    raise RuntimeError("TEST_DATABASE_URL debe apuntar a una base que termine en _test")
os.environ["DATABASE_URL"] = TEST_URL
os.environ["JWT_SECRET"] = "solo-para-tests-" * 3
os.environ["MODEL_DIR"] = "/no-existe"  # los tests usan vectores de mentira
os.environ["EMAILIT_API_KEY"] = ""  # ningún test envía emails de verdad
os.environ["OPENROUTER_API_KEY"] = ""  # ni gasta créditos


@pytest.fixture(scope="session", autouse=True)
def migrated() -> None:
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=Path(__file__).parents[1],
        check=True,
    )


@pytest.fixture
async def session(migrated):
    from sqlalchemy import text

    from repara.db import SessionLocal

    async with SessionLocal() as s:
        await s.execute(
            text("TRUNCATE users, organizations, machines, jobs, email_codes, evaluations CASCADE")
        )
        await s.commit()
        yield s


@pytest.fixture
async def client(session, monkeypatch):
    from httpx import ASGITransport, AsyncClient

    from repara import activity, auth, orgs, photos
    from repara.main import app

    for limit in (
        auth.register_limit,
        auth.guest_limit,
        auth.login_limit,
        auth.code_limit,
        auth.confirm_limit,
        orgs.invite_limit,
        photos.photo_limit,
        photos.find_limit,
    ):
        monkeypatch.setattr(limit, "hits", {})
    activity._views.clear()
    async with AsyncClient(transport=ASGITransport(app), base_url="http://test") as c:
        yield c


@pytest.fixture
async def new_user(client):
    """Crea un invitado y devuelve un cliente con su sesión."""
    from httpx import ASGITransport, AsyncClient

    from repara.main import app

    opened = []

    async def create():
        token = (await client.post("/api/auth/guest")).json()["token"]
        c = AsyncClient(
            transport=ASGITransport(app),
            base_url="http://test",
            headers={"Authorization": f"Bearer {token}"},
        )
        opened.append(c)
        return c

    yield create
    for c in opened:
        await c.aclose()


@pytest.fixture
async def ana(new_user):
    return await new_user()


@pytest.fixture
def count_queries():
    from contextlib import contextmanager

    from sqlalchemy import event

    from repara.db import engine

    @contextmanager
    def counter():
        seen: list[str] = []

        def record(conn, cursor, statement, *args):
            seen.append(statement)

        event.listen(engine.sync_engine, "before_cursor_execute", record)
        try:
            yield seen
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", record)

    return counter


@pytest.fixture(scope="session")
def s3_server():
    from moto.server import ThreadedMotoServer

    server = ThreadedMotoServer(ip_address="127.0.0.1", port=0)
    server.start()
    host, port = server.get_host_and_port()
    yield f"http://{host}:{port}"
    server.stop()


@pytest.fixture
def bucket(s3_server, monkeypatch):
    from pydantic import SecretStr

    from repara import storage
    from repara.config import get_settings

    values = {
        "bucket_name": "repara-test",
        "bucket_endpoint": s3_server,
        "bucket_region": "us-east-1",
        "bucket_access_key_id": "test",
        "bucket_secret_access_key": SecretStr("test"),
        "bucket_url_style": "path",
        "bucket_public_endpoint": s3_server.replace("127.0.0.1", "localhost"),
    }
    for name, value in values.items():
        monkeypatch.setattr(get_settings(), name, value)
    storage._client.cache_clear()
    s3 = storage._client()
    s3.create_bucket(Bucket="repara-test")
    for item in s3.list_objects_v2(Bucket="repara-test").get("Contents", []):
        s3.delete_object(Bucket="repara-test", Key=item["Key"])
    yield s3
    storage._client.cache_clear()


@pytest.fixture
def model(monkeypatch):
    """Modelo de mentira: contesta `replies` en orden y guarda lo que recibió."""
    from repara import llm

    calls, replies = [], []

    async def chat(messages, tools, *, use_tools):
        calls.append(([dict(m) for m in messages], use_tools))
        reply = replies.pop(0) if len(replies) > 1 else replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply

    async def no_sections(*args):  # el índice de los manuales que suben los tests
        return {"sections": []}

    monkeypatch.setattr(llm, "chat", chat)
    monkeypatch.setattr(llm, "ask_json", no_sections)
    return calls, replies


@pytest.fixture
def key(monkeypatch):
    from pydantic import SecretStr

    from repara.config import get_settings

    monkeypatch.setattr(get_settings(), "openrouter_api_key", SecretStr("clave"))
