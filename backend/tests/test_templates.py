import asyncio
import copy
import json

import pytest
from sqlalchemy import text

from repara.seed.__main__ import DATA, seed
from tests.test_files import add_file

TEMPLATES = json.loads(DATA.read_text(encoding="utf-8"))


@pytest.fixture
async def templates(session):
    await seed(session, TEMPLATES)
    return {
        key: id
        for id, key in await session.execute(
            text("SELECT id, seed_key FROM machines WHERE is_template")
        )
    }


async def snapshot(session):
    tables = ("machines", "issues", "solutions", "steps")
    return [
        (await session.execute(text(f"SELECT * FROM {t} ORDER BY id"))).all()  # noqa: S608
        for t in tables
    ]


async def fork(c, template):
    r = await c.post(f"/api/machines/{template}/fork")
    assert r.status_code == 200
    return r.json()["id"]


async def detail(c, machine):
    return (await c.get(f"/api/machines/{machine}")).json()


async def listing(c, tab="mine"):
    return (await c.get("/api/machines", params={"tab": tab})).json()["items"]


async def test_seed_twice_changes_nothing(session, templates):
    before = await snapshot(session)
    await seed(session, TEMPLATES)
    session.expire_all()
    assert await snapshot(session) == before
    assert len(before[0]) == len(TEMPLATES)
    assert len(before[1]) == sum(len(t["issues"]) for t in TEMPLATES)


async def test_guest_can_browse_templates(ana, templates):
    assert await listing(ana) == []
    assert {m["name"] for m in await listing(ana, "templates")} == {t["name"] for t in TEMPLATES}
    haas = await detail(ana, templates["haas"])
    assert haas["is_template"] and len(haas["issues"]) == 7
    assert haas["issues"][0]["solutions"][0]["steps"][0]["text"].startswith("Ensure that")
    assert (await ana.get(f"/api/issues/{haas['issues'][0]['id']}")).status_code == 200


async def test_forked_template_stays_in_examples_with_its_place(ana, templates):
    ids = await asyncio.gather(*(fork(ana, templates["haas"]) for _ in range(5)))
    assert len(set(ids)) == 1
    mine, available = await listing(ana), await listing(ana, "templates")
    assert [m["name"] for m in mine] == ["Haas VF-2"]
    assert mine[0]["issue_count"] == 7
    assert len(available) == len(TEMPLATES)
    places = {m["name"]: m["used_in"] for m in available if m["used_in"]}
    assert places == {"Haas VF-2": [{"machine_id": ids[0], "org_id": None, "org_name": None}]}
    assert (await detail(ana, templates["haas"]))["used_in"] == places["Haas VF-2"]
    assert mine[0]["used_in"] == [] and mine[0]["can_delete"] and not available[0]["can_delete"]


async def test_fork_inherits_without_copying(ana, templates, session):
    machine = await fork(ana, templates["haas"])
    original, mine = await detail(ana, templates["haas"]), await detail(ana, machine)
    assert [i["id"] for i in mine["issues"]] == [i["id"] for i in original["issues"]]
    assert all(i["inherited"] for i in mine["issues"])
    query = text("SELECT count(*) FROM issues WHERE machine_id = :id")
    assert await session.scalar(query, {"id": machine}) == 0


async def test_editing_an_inherited_issue_copies_it(ana, new_user, templates):
    machine = await fork(ana, templates["haas"])
    luis = await new_user()
    luis_machine = await fork(luis, templates["haas"])
    original = (await detail(ana, machine))["issues"]
    r = await ana.patch(f"/api/issues/{original[1]['id']}", json={"title": "Mi versión"})
    assert r.status_code == 200 and r.json()["id"] != original[1]["id"]

    mine = await detail(ana, machine)
    assert len(mine["issues"]) == 7
    changed = mine["issues"][1]  # conserva su lugar en la lista
    assert (changed["title"], changed["inherited"]) == ("Mi versión", False)
    assert changed["overrides_issue_id"] == original[1]["id"]
    assert changed["description"] == original[1]["description"]
    texts = [[p["text"] for p in s["steps"]] for s in changed["solutions"]]
    assert texts == [[p["text"] for p in s["steps"]] for s in original[1]["solutions"]]
    assert (await detail(ana, templates["haas"]))["issues"][1]["title"] == original[1]["title"]
    assert (await detail(luis, luis_machine))["issues"][1]["title"] == original[1]["title"]
    assert (await listing(ana))[0]["issue_count"] == 7

    # Una segunda edición con el id viejo cae en la misma copia.
    again = await ana.patch(f"/api/issues/{original[1]['id']}", json={"description": "x"})
    assert (again.json()["id"], again.json()["title"]) == (changed["id"], "Mi versión")
    assert (await luis.patch(f"/api/issues/{changed['id']}", json={})).status_code == 404


async def test_simultaneous_edits_make_one_copy(ana, templates):
    machine = await fork(ana, templates["haas"])
    issue = (await detail(ana, machine))["issues"][0]["id"]
    done = await asyncio.gather(
        *(ana.patch(f"/api/issues/{issue}", json={"title": f"t{n}"}) for n in range(5))
    )
    assert {r.status_code for r in done} == {200}
    assert len({r.json()["id"] for r in done}) == 1


async def test_editing_inherited_solutions_and_steps(ana, templates):
    machine = await fork(ana, templates["haas"])
    issues = (await detail(ana, machine))["issues"]

    step = issues[0]["solutions"][1]["steps"][1]
    r = await ana.patch(f"/api/steps/{step['id']}", json={"text": "Mi paso"})
    assert r.status_code == 200 and r.json()["id"] != step["id"]
    solution = issues[2]["solutions"][1]
    r = await ana.patch(f"/api/solutions/{solution['id']}", json={"est_time": "1 h"})
    assert (r.json()["title"], r.json()["est_time"]) == (solution["title"], "1 h")
    order = [p["id"] for p in issues[3]["solutions"][0]["steps"]]
    r = await ana.post(
        f"/api/solutions/{issues[3]['solutions'][0]['id']}/steps", json={"text": "n"}
    )
    assert (r.status_code, r.json()["position"]) == (201, len(order) + 1)
    assert (
        await ana.delete(f"/api/steps/{issues[4]['solutions'][0]['steps'][0]['id']}")
    ).is_success

    mine = (await detail(ana, machine))["issues"]
    assert mine[0]["solutions"][1]["steps"][1]["text"] == "Mi paso"
    assert mine[2]["solutions"][1]["est_time"] == "1 h"
    assert mine[3]["solutions"][0]["steps"][-1]["text"] == "n"
    assert mine[4]["solutions"][0]["steps"] == []
    assert (await detail(ana, templates["haas"]))["issues"] == [
        {**i, "inherited": False} for i in issues
    ]
    # El id viejo de un paso ya copiado no se adivina: se pide recargar.
    assert (await ana.patch(f"/api/steps/{step['id']}", json={"text": "x"})).status_code == 409


async def test_reordering_inherited_steps_by_their_shown_ids(ana, templates):
    machine = await fork(ana, templates["haas"])
    solution = (await detail(ana, machine))["issues"][0]["solutions"][0]
    ids = [p["id"] for p in solution["steps"]][::-1]
    url = f"/api/solutions/{solution['id']}/steps/order"
    r = await ana.put(url, json={"step_ids": ids})
    assert r.status_code == 200
    assert [p["text"] for p in r.json()["steps"]] == [p["text"] for p in solution["steps"]][::-1]


async def test_deleted_inherited_issue_stays_deleted(ana, templates, session):
    machine = await fork(ana, templates["haas"])
    issues = (await detail(ana, machine))["issues"]
    copied = (await ana.patch(f"/api/issues/{issues[0]['id']}", json={"title": "x"})).json()["id"]
    for issue in (copied, issues[1]["id"]):
        assert (await ana.delete(f"/api/issues/{issue}")).status_code == 204
    await seed(session, TEMPLATES)
    left = (await detail(ana, machine))["issues"]
    assert [i["id"] for i in left] == [i["id"] for i in issues[2:]]
    assert (await listing(ana))[0]["issue_count"] == 5
    for issue in (copied, issues[0]["id"], issues[1]["id"]):
        assert (await ana.patch(f"/api/issues/{issue}", json={"title": "y"})).status_code == 404
    assert (await ana.get(f"/api/issues/{copied}")).status_code == 404
    assert len((await detail(ana, templates["haas"]))["issues"]) == 7


async def test_templates_are_read_only(ana, templates, session):
    before = await snapshot(session)
    haas = await detail(ana, templates["haas"])
    issue = haas["issues"][0]
    solution = issue["solutions"][0]
    machine_url, step = f"/api/machines/{haas['id']}", solution["steps"][0]
    calls = [
        ("PATCH", machine_url, {"name": "x"}),
        ("DELETE", machine_url, None),
        ("POST", f"{machine_url}/issues", {"title": "x"}),
        ("PATCH", f"/api/issues/{issue['id']}", {"title": "x"}),
        ("PUT", f"/api/issues/{issue['id']}", {"title": "x"}),
        ("DELETE", f"/api/issues/{issue['id']}", None),
        ("POST", f"/api/issues/{issue['id']}/solutions", {"title": "x"}),
        ("PATCH", f"/api/solutions/{solution['id']}", {"title": "x"}),
        ("DELETE", f"/api/solutions/{solution['id']}", None),
        ("POST", f"/api/solutions/{solution['id']}/steps", {"text": "x"}),
        ("PATCH", f"/api/steps/{step['id']}", {"text": "x"}),
        ("DELETE", f"/api/steps/{step['id']}", None),
    ]
    for parent in ({"machine_id": haas["id"]}, {"issue_id": issue["id"]}, {"step_id": step["id"]}):
        body = {"filename": "a", "mime": "image/png", "size": 9, **parent}
        calls.append(("POST", "/api/files/presign", body))
    for method, url, body in calls:
        assert (await ana.request(method, url, json=body)).status_code == 403, (method, url)
    session.expire_all()
    assert await snapshot(session) == before


async def test_only_templates_can_be_forked(ana, new_user, templates):
    own = (await ana.post("/api/machines", json={"name": "a", "model": "b"})).json()["id"]
    luis = await new_user()
    for c in (ana, luis):
        assert (await c.post(f"/api/machines/{own}/fork")).status_code == 404


async def test_photo_on_inherited_step_goes_to_the_copy(ana, templates, bucket):
    machine = await fork(ana, templates["haas"])
    step = (await detail(ana, machine))["issues"][0]["solutions"][0]["steps"][1]["id"]
    assert (await add_file(ana, step_id=step)).status_code == 200
    steps = (await detail(ana, machine))["issues"][0]["solutions"][0]["steps"]
    assert [len(p["files"]) for p in steps] == [0, 1]
    original = (await detail(ana, templates["haas"]))["issues"][0]["solutions"][0]["steps"]
    assert [len(p["files"]) for p in original] == [0, 0]


async def test_seed_update_reaches_forks_but_keeps_edits(ana, templates, session):
    machine = await fork(ana, templates["haas"])
    issues = (await detail(ana, machine))["issues"]
    await ana.patch(f"/api/issues/{issues[0]['id']}", json={"title": "Mío"})

    new = copy.deepcopy(TEMPLATES)
    haas = next(t for t in new if t["key"] == "haas")
    haas["issues"][0]["title"] = "Nuevo título"
    haas["issues"][1]["solutions"] = [{"title": "Otra", "steps": ["Uno"]}]
    del haas["issues"][2]
    await seed(session, new)
    mine = (await detail(ana, machine))["issues"]
    assert (len(mine), mine[0]["title"]) == (6, "Mío")
    assert mine[1]["id"] == issues[1]["id"]
    assert [s["title"] for s in mine[1]["solutions"]] == ["Otra"]


async def test_query_count_with_forks(ana, templates, count_queries):
    machines = [await fork(ana, t) for t in templates.values()]
    issue = (await detail(ana, machines[0]))["issues"][0]["id"]
    await ana.patch(f"/api/issues/{issue}", json={"title": "x"})
    for url in ("/api/machines", "/api/machines?tab=templates", f"/api/machines/{machines[0]}"):
        with count_queries() as seen:
            assert (await ana.get(url)).status_code == 200
        assert len(seen) <= 5, (url, seen)
