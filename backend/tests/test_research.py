import json

import pytest
from sqlalchemy import text

from repara import llm, photos, research
from tests.test_orgs import team  # noqa: F401

A, B = "https://ortho.example/vitros", "https://foro.example/vitros-250"
MACHINE = {
    "name": "Vitros 250",
    "model": "250",
    "manufacturer": "Ortho",
    "series": "",
    "machine_type": "Analizador",
    "category": "",
    "department": "",
    "description": "Analizador de química seca.",
    "sources": [1],
}
ISSUE = {
    "title": "Error de código de barras",
    "description": "No lee el cartucho.",
    "keywords": ["E-10", "E-10", ""],
    "solution": "Limpiar el lector",
    "steps": ["1. Apagar", "", "Limpiar el lector"],
    "sources": [2, 2, 99],
}


def found(url, title="Página", content="El lector se ensucia."):
    cited = {"url": url, "title": title, "content": content}
    return {"type": "url_citation", "url_citation": cited}


@pytest.fixture
def web(key, monkeypatch):
    """Buscador y modelo de mentira. `web.answer` y `web.results` se pueden cambiar."""

    class Web:
        searched, asked = [], []
        results = {"content": f"Se ensucia {B}", "annotations": [found(A), found(B)]}
        answer = {"found": True, "machine": MACHINE, "issues": [ISSUE]}

    web = Web()
    web.searched, web.asked = [], []

    async def search(system, query):
        web.searched.append(query)
        if isinstance(web.results, Exception):
            raise web.results
        return web.results

    async def ask_json(system, user, name, schema):
        web.asked.append(user)
        if isinstance(web.answer, Exception):
            raise web.answer
        return web.answer

    async def find(query, sources):
        return [photos.option("https://x.example/a.jpg", page=A, credit="ortho.example")]

    monkeypatch.setattr(photos, "find", find)
    monkeypatch.setattr(llm, "search", search)
    monkeypatch.setattr(llm, "ask_json", ask_json)
    return web


async def build(c, query="Ortho Vitros 250"):
    r = await c.post("/api/research", json={"query": query, "language": "es"})
    assert r.status_code == 200, r.text
    return [json.loads(line) for line in r.text.splitlines()]


async def left(c):
    return (await c.get("/api/research")).json()["remaining"]


async def test_prepares_a_draft_without_saving(ana, web):
    assert (await ana.get("/api/research")).json() == {"available": True, "remaining": 1}
    first, *steps, last = await build(ana)
    assert first == {"type": "step", "step": "searching"} and last["type"] == "draft"
    found_pages = [s for s in steps if s.get("step") == "searched"]
    assert sorted(s["topic"] for s in found_pages) == [0, 1, 2]
    assert all(s["pages"] == 2 for s in found_pages)
    [writing] = [s for s in steps if s.get("step") == "writing"]
    assert writing["sites"] == ["ortho.example", "foro.example"]
    assert [p["source"]["credit"] for p in last["draft"]["photos"]] == ["ortho.example"]
    draft = last["draft"]
    assert (draft["name"], draft["series"]) == ("Vitros 250", None)
    assert [s["url"] for s in draft["sources"]] == [A]
    [issue] = draft["issues"]
    assert issue["steps"] == ["Apagar", "Limpiar el lector"] and issue["keywords"] == ["E-10"]
    assert [s["url"] for s in issue["sources"]] == [B]  # sin repetir ni inventar
    assert len(web.searched) == 3 and all("Vitros 250" in q for q in web.searched)
    # El modelo ve las páginas numeradas, y las notas con esos números.
    assert f"[2] Página ({B})\nEl lector se ensucia." in web.asked[0]
    assert "Se ensucia [2]" in web.asked[0] and "Spanish" in web.asked[0]
    assert (await ana.get("/api/machines")).json()["total"] == 0
    assert await left(ana) == 0


async def test_leaves_out_what_has_no_source(ana, web):
    bad = [{"sources": []}, {"sources": [7]}, {"steps": []}, {"solution": " "}, {"sources": None}]
    web.answer = {
        "found": True,
        "machine": MACHINE | {"name": "", "sources": [0, True, "1"]},
        "issues": [ISSUE | change for change in bad] + ["x", ISSUE],
    }
    draft = (await build(ana))[-1]["draft"]
    assert len(draft["issues"]) == 1
    assert draft["name"] == "250" and draft["sources"] == [] and draft["description"] is None


@pytest.mark.parametrize(
    "url", ["javascript:alert(1)", "https://", "data:text/html,x", "http://[x"]
)
def test_only_web_addresses(url):
    sources, _ = research.read_sources([{"annotations": [found(url), None, {}, found(A)]}])
    assert [s.url for s in sources] == [A]


async def test_not_found_is_not_returned(ana, web):
    web.answer = {"found": False, "machine": MACHINE, "issues": []}
    assert (await build(ana))[-1] == {"type": "missing"}
    assert await left(ana) == 0  # la búsqueda ya se pagó
    r = await ana.post("/api/research", json={"query": "otra"})
    assert r.status_code == 429


async def test_no_pages_does_not_ask_the_model(ana, web):
    web.results = {"content": "Nada", "annotations": []}
    assert (await build(ana))[-1] == {"type": "missing"} and web.asked == []


@pytest.mark.parametrize("where", ["results", "answer"])
async def test_a_failure_is_returned(ana, web, where):
    setattr(web, where, llm.LLMError("caído"))
    assert (await build(ana))[-1] == {"type": "error"}
    assert await left(ana) == 1


async def test_a_bad_format_is_a_failure(ana, web):
    web.answer = ["x"]
    assert (await build(ana))[-1] == {"type": "error"}


async def test_limit_for_everyone(ana, new_user, web, monkeypatch, session):
    monkeypatch.setattr(research, "DAILY_TOTAL", 1)
    await build(ana)
    other = await new_user()
    assert await left(other) == 0
    assert (await other.post("/api/research", json={"query": "Haas"})).status_code == 429
    # No gasta las preguntas al asistente.
    usage = await session.execute(text("SELECT questions, researches FROM chat_usage"))
    assert usage.all() == [(0, 1)]


async def test_needs_key_and_account(ana, client):
    assert (await ana.get("/api/research")).json()["available"] is False
    assert (await ana.post("/api/research", json={"query": "Haas"})).status_code == 503
    assert (await client.post("/api/research", json={"query": "Haas"})).status_code == 401


NEW = {
    "name": "Vitros 250",
    "model": "250",
    "sources": [{"title": "Ortho", "url": A}],
    "issues": [
        {
            "title": title,
            "solutions": [{"title": "Limpiar", "steps": [{"text": "Uno"}, {"text": "Dos"}]}],
            "sources": [{"title": "Foro", "url": B}],
        }
        for title in ("Primera", "Segunda")
    ],
}


async def test_saves_the_machine_with_its_issues(team):  # noqa: F811
    r = await team.technician.post(f"/api/machines?org_id={team.id}", json=NEW)
    assert r.status_code == 201, r.text
    url = f"/api/machines/{r.json()['id']}"
    machine = (await team.learner.get(url)).json()
    assert machine["sources"] == NEW["sources"]
    assert [i["title"] for i in machine["issues"]] == ["Primera", "Segunda"]
    issue = machine["issues"][0]
    assert [s["text"] for s in issue["solutions"][0]["steps"]] == ["Uno", "Dos"]
    # Editar la falla no borra de dónde salió.
    r = await team.admin.put(f"/api/issues/{issue['id']}", json={"title": "Otra"})
    assert r.json()["sources"] == NEW["issues"][0]["sources"]
    assert (await team.learner.post(f"/api/machines?org_id={team.id}", json=NEW)).status_code == 403
    assert (
        await team.outsider.post(f"/api/machines?org_id={team.id}", json=NEW)
    ).status_code == 404


async def test_all_or_nothing(ana, session):
    bad = {"url": "javascript:alert(1)"}
    for change in ({"sources": [bad]}, {"issues": [NEW["issues"][0], {"title": ""}]}):
        assert (await ana.post("/api/machines", json=NEW | change)).status_code == 422
    assert await session.scalar(text("SELECT count(*) FROM machines")) == 0


async def test_search_request(key, monkeypatch):
    sent = []

    def post(body, seconds, url=None):
        sent.append(body)
        message = {"content": "x", "annotations": [found(A)]}
        return {"choices": [{"message": message, "finish_reason": "stop"}], "usage": {"cost": 0.01}}

    monkeypatch.setattr(llm, "_post", post)
    assert (await llm.search("s", "Vitros"))["annotations"]
    [body] = sent
    assert body["tools"][0]["type"] == "openrouter:web_search" and body["max_tool_calls"] == 2
