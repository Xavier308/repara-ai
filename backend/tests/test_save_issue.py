from sqlalchemy import text

from tests.test_files import add_file
from tests.test_machines import make_tree
from tests.test_templates import detail, fork, templates  # noqa: F401

INPUT = ("title", "description", "difficulty", "est_time")


def as_input(issue):
    """Lo que envía el formulario a partir de lo que mostró la pantalla."""
    solutions = [
        {k: s[k] for k in ("id", *INPUT)}
        | {"steps": [{"id": p["id"], "text": p["text"]} for p in s["steps"]]}
        for s in issue["solutions"]
    ]
    return {k: issue[k] for k in ("title", "description", "keywords")} | {"solutions": solutions}


async def test_create_with_solutions(ana):
    machine, *_ = await make_tree(ana)
    body = {"title": "a", "solutions": [{"title": "s", "steps": [{"text": "1"}, {"text": "2"}]}]}
    r = await ana.post(f"/api/machines/{machine}/issues", json=body)
    assert r.status_code == 201
    assert [p["text"] for p in r.json()["solutions"][0]["steps"]] == ["1", "2"]


async def test_save_edits_reorders_adds_and_deletes(ana, bucket):
    _, issue, _, steps = await make_tree(ana)
    await add_file(ana, step_id=steps[1])
    url = f"/api/issues/{issue}"
    body = as_input((await ana.get(url)).json())
    first = body["solutions"][0]
    first["title"] = "Limpiar bien"
    first["steps"] = [first["steps"][1], {"text": "Nuevo"}]
    body["solutions"].append({"title": "Otra", "steps": [{"text": "x"}]})
    r = await ana.put(url, json=body)
    assert r.status_code == 200
    kept, added = r.json()["solutions"]
    assert kept["title"] == "Limpiar bien"
    assert [(p["position"], p["text"]) for p in kept["steps"]] == [(1, "Limpiar"), (2, "Nuevo")]
    assert kept["steps"][0]["id"] == steps[1] and len(kept["steps"][0]["files"]) == 1
    assert added["title"] == "Otra"

    r = await ana.put(url, json={"title": "Solo título"})
    assert r.json()["solutions"] == []


async def test_unknown_ids_are_rejected_and_nothing_changes(ana):
    _, issue, solution, steps = await make_tree(ana)
    _, _, other_solution, other_steps = await make_tree(ana)
    url = f"/api/issues/{issue}"
    before = (await ana.get(url)).json()
    for solutions in (
        [{"id": other_solution, "title": "x"}],
        [{"id": solution, "title": "x", "steps": [{"id": other_steps[0], "text": "x"}]}],
        [{"id": solution, "title": "x"}, {"id": solution, "title": "x"}],
    ):
        r = await ana.put(url, json={"title": "x", "solutions": solutions})
        assert r.status_code == 409
    assert (await ana.get(url)).json() == before


async def test_saving_an_inherited_issue(ana, templates, session):  # noqa: F811
    machine = await fork(ana, templates["haas"])
    original = (await detail(ana, machine))["issues"][0]
    body = as_input(original)
    body["title"] = "Mío"
    body["solutions"][0]["steps"].pop()
    r = await ana.put(f"/api/issues/{original['id']}", json=body)
    assert r.status_code == 200 and r.json()["id"] != original["id"]
    mine = (await detail(ana, machine))["issues"][0]
    assert (mine["title"], len(mine["solutions"]), mine["inherited"]) == ("Mío", 2, False)
    assert len(mine["solutions"][0]["steps"]) == 1
    template = (await detail(ana, templates["haas"]))["issues"][0]
    assert as_input(template) == as_input(original)

    # Otra pestaña que aún muestra el original no puede pisar la copia.
    assert (await ana.put(f"/api/issues/{original['id']}", json=body)).status_code == 409
    # Guardar la copia por su propio id sí funciona.
    r = await ana.put(f"/api/issues/{mine['id']}", json=as_input(mine) | {"title": "Mío 2"})
    assert r.json()["title"] == "Mío 2"
    count = text("SELECT count(*) FROM issues WHERE machine_id = :id")
    assert await session.scalar(count, {"id": machine}) == 1
