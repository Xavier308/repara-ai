import pytest
from httpx import ASGITransport, AsyncClient

from repara.config import Settings, get_settings
from repara.main import app


@pytest.fixture
async def client(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("app")
    (dist / "assets" / "x.js").write_text("js")
    (tmp_path / "secreto.txt").write_text("secreto")
    monkeypatch.setattr(get_settings(), "static_dir", dist)
    async with AsyncClient(transport=ASGITransport(app), base_url="http://test") as c:
        yield c


async def test_health_reports_extensions(client):
    r = await client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["extensions"] == ["pg_trgm", "vector"]


async def test_frontend_routes_fall_back_to_index(client):
    assert (await client.get("/")).text == "app"
    assert (await client.get("/machines/12")).text == "app"
    assert "immutable" in (await client.get("/assets/x.js")).headers["cache-control"]


@pytest.mark.parametrize("path", ["/api", "/api/nada", "/assets/viejo.js"])
async def test_missing_api_and_assets_are_404(client, path):
    assert (await client.get(path)).status_code == 404


async def test_files_outside_build_are_not_served(client):
    for path in ("/..%2Fsecreto.txt", "/assets/..%2F..%2Fsecreto.txt"):
        assert "secreto" not in (await client.get(path)).text


@pytest.mark.parametrize("scheme", ["postgres", "postgresql", "postgresql+asyncpg"])
def test_database_url_uses_asyncpg(scheme):
    assert Settings(database_url=f"{scheme}://u:p@h/db").database_url.startswith(
        "postgresql+asyncpg://"
    )
