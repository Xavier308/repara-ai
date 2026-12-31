import asyncio

import pytest
from sqlalchemy import text

HAAS = {"name": "Fresadora", "model": "VF-2", "manufacturer": "Haas"}


async def make_tree(c):
    machine = (await c.post("/api/machines", json=HAAS)).json()["id"]
    issue = (
        await c.post(
            f"/api/machines/{machine}/issues",
            json={"title": "Alarma 108", "keywords": ["servo", "eje X"]},
        )
    ).json()["id"]
    solution = (
        await c.post(
            f"/api/issues/{issue}/solutions",
            json={"title": "Limpiar", "difficulty": "easy", "steps": ["Apagar", "Limpiar"]},
        )
    ).json()
    return machine, issue, solution["id"], [s["id"] for s in solution["steps"]]


async def test_full_tree(ana):
    machine, issue, solution, steps = await make_tree(ana)
    r = (await ana.get(f"/api/machines/{machine}")).json()
    assert r["manufacturer"] == "Haas"
    assert r["issues"][0]["keywords"] == ["servo", "eje X"]
    assert [s["text"] for s in r["issues"][0]["solutions"][0]["steps"]] == ["Apagar", "Limpiar"]
    assert (await ana.get(f"/api/issues/{issue}")).json() == r["issues"][0]


async def test_patch_changes_only_what_was_sent(ana):
    machine, issue, solution, steps = await make_tree(ana)
    r = await ana.patch(f"/api/machines/{machine}", json={"series": " VF ", "manufacturer": None})
    assert (r.json()["name"], r.json()["series"], r.json()["manufacturer"]) == (
        "Fresadora",
        "VF",
        None,
    )
    r = await ana.patch(f"/api/issues/{issue}", json={"description": "Se detiene"})
    assert (r.json()["title"], r.json()["description"]) == ("Alarma 108", "Se detiene")
    assert len(r.json()["solutions"]) == 1
    r = await ana.patch(f"/api/solutions/{solution}", json={"est_time": "20 min"})
    assert (r.json()["difficulty"], r.json()["est_time"]) == ("easy", "20 min")
    r = await ana.patch(f"/api/steps/{steps[0]}", json={"text": "Cortar energía"})
    assert (r.json()["text"], r.json()["position"]) == ("Cortar energía", 1)


@pytest.mark.parametrize(
    "body",
    [
        {"name": None},
        {"name": "   "},
        {"name": "a\x00b"},
        {"owner_id": 1},
        {"is_template": True},
        {"name": "x" * 101},
    ],
)
async def test_invalid_patch_is_rejected(ana, body):
    machine, *_ = await make_tree(ana)
    assert (await ana.patch(f"/api/machines/{machine}", json=body)).status_code == 422


async def test_steps_reorder_append_and_delete(ana):
    _, issue, solution, steps = await make_tree(ana)
    url = f"/api/solutions/{solution}/steps"
    r = await ana.put(f"{url}/order", json={"step_ids": steps[::-1]})
    assert [s["id"] for s in r.json()["steps"]] == steps[::-1]
    for bad in (steps[:1], [steps[0], steps[0]], [*steps, 999999]):
        assert (await ana.put(f"{url}/order", json={"step_ids": bad})).status_code == 422

    await ana.delete(f"/api/steps/{steps[0]}")
    added = await asyncio.gather(*(ana.post(url, json={"text": f"n{i}"}) for i in range(5)))
    assert {r.status_code for r in added} == {201}
    got = (await ana.get(f"/api/issues/{issue}")).json()["solutions"][0]["steps"]
    positions = [s["position"] for s in got]
    assert len(got) == 6 and positions == sorted(set(positions))


async def test_delete_cascades(ana, session):
    machine, issue, *_ = await make_tree(ana)
    assert (await ana.delete(f"/api/machines/{machine}")).status_code == 204
    assert (await ana.get(f"/api/issues/{issue}")).status_code == 404
    assert await session.scalar(text("SELECT count(*) FROM steps")) == 0


async def test_another_user_gets_404_everywhere(ana, new_user):
    machine, issue, solution, steps = await make_tree(ana)
    luis = await new_user()
    m, i, s, p = (
        f"/api/machines/{machine}",
        f"/api/issues/{issue}",
        f"/api/solutions/{solution}",
        f"/api/steps/{steps[0]}",
    )
    calls = [
        ("GET", m, None),
        ("PATCH", m, {"name": "x"}),
        ("DELETE", m, None),
        ("POST", f"{m}/issues", {"title": "x"}),
        ("GET", i, None),
        ("PATCH", i, {"title": "x"}),
        ("PUT", i, {"title": "x"}),
        ("DELETE", i, None),
        ("POST", f"{i}/solutions", {"title": "x"}),
        ("PATCH", s, {"title": "x"}),
        ("DELETE", s, None),
        ("POST", f"{s}/steps", {"text": "x"}),
        ("PUT", f"{s}/steps/order", {"step_ids": steps}),
        ("PATCH", p, {"text": "x"}),
        ("DELETE", p, None),
    ]
    for method, url, body in calls:
        r = await luis.request(method, url, json=body)
        assert r.status_code == 404, (method, url)
    assert (await luis.get("/api/machines")).json()["total"] == 0
    assert (await ana.get(m)).json()["issues"][0]["title"] == "Alarma 108"


async def test_every_data_route_needs_a_session(client):
    from repara.main import app

    public = {"/api/health", "/api/evaluation"} | {
        f"/api/auth/{name}" for name in ("options", "register", "login", "guest", "code", "confirm")
    }
    checked = 0
    for path, operations in app.openapi()["paths"].items():
        for method in operations:
            if path not in public:
                r = await client.request(method, path.replace("{id}", "1"), json={})
                assert r.status_code == 401, (method, path)
                checked += 1
    assert checked >= 18


async def test_list_is_paginated_and_searchable(ana):
    for n in range(25):
        await ana.post("/api/machines", json={"name": f"Máquina {n}", "model": "100%_ok"})
    await ana.post("/api/machines", json=HAAS)
    first = (await ana.get("/api/machines")).json()
    assert (first["total"], len(first["items"]), first["items"][0]["name"]) == (26, 20, "Fresadora")
    second = (await ana.get("/api/machines?page=2")).json()
    assert len(second["items"]) == 6
    assert not {m["id"] for m in first["items"]} & {m["id"] for m in second["items"]}
    assert (await ana.get("/api/machines?q=haas")).json()["total"] == 1
    assert (await ana.get("/api/machines", params={"q": "0%_"})).json()["total"] == 25
    assert (await ana.get("/api/machines", params={"q": "%"})).json()["total"] == 25


async def test_query_count_does_not_grow(ana, count_queries):
    machine, *_ = await make_tree(ana)
    for _ in range(4):
        await make_tree(ana)
    for n in range(10):
        issue = (await ana.post(f"/api/machines/{machine}/issues", json={"title": f"i{n}"})).json()
        await ana.post(
            f"/api/issues/{issue['id']}/solutions", json={"title": "s", "steps": ["a", "b"]}
        )
    with count_queries() as listing:
        r = (await ana.get("/api/machines")).json()
    assert r["items"][-1]["issue_count"] == 11 and "issues" not in r["items"][0]
    assert len(listing) <= 3, listing
    with count_queries() as detail:
        assert len((await ana.get(f"/api/machines/{machine}")).json()["issues"]) == 11
    assert len(detail) <= 5, detail


async def test_huge_ids_are_rejected(ana):
    assert (await ana.get(f"/api/machines/{2**70}")).status_code == 422
