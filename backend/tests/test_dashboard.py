from datetime import UTC, datetime, timedelta

import pytest

from tests.test_machines import make_tree
from tests.test_orgs import team  # noqa: F401
from tests.test_repairs import shop  # noqa: F401
from tests.test_templates import templates  # noqa: F401
from tests.test_training import TASKS, age, sign


async def panel(c, **params):
    r = await c.get("/api/dashboard", params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def add(c, machine, days=0, **data):
    done_at = (datetime.now(UTC) - timedelta(days=days)).isoformat()
    body = {"summary": "X", "done_at": done_at} | data
    r = await c.post(f"/api/machines/{machine}/repairs", json=body)
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def test_empty(ana):
    data = await panel(ana)
    assert data["machines"] == data["entries"] == data["open_total"] == 0
    assert len(data["weeks"]) == 12 and data["recent"] == []


async def test_an_open_repair_closes_with_a_later_fix_of_the_same_issue(shop):  # noqa: F811
    m, issue = shop.machine, shop.issue["id"]
    c = shop.technician
    await add(c, m, 9, issue_id=issue, resolved=False)
    last = await add(c, m, 8, issue_id=issue, resolved=False)
    loose = await add(c, m, 7, resolved=False, summary="Ruido raro")
    data = await panel(shop.learner)
    assert [r["id"] for r in data["open"]] == [last, loose] and data["open_total"] == 2
    assert [r["title"] for r in data["open"]] == ["Fuga de aire", "Ruido raro"]
    # Un arreglo sin falla cierra lo que tampoco la tenía, no la otra.
    await add(c, m, 6)
    assert [r["id"] for r in (await panel(c))["open"]] == [last]
    await add(c, m, 5, issue_id=issue)
    assert (await panel(c))["open"] == []


async def test_counts(shop):  # noqa: F811
    m, issue = shop.machine, shop.issue["id"]
    for days, minutes in ((1, 10), (2, 20), (40, 30), (400, 500)):
        await add(shop.technician, m, days, issue_id=issue, minutes=minutes)
    await add(shop.technician, m, 3, kind="maintenance", minutes=5)
    data = await panel(shop.admin)
    assert (data["entries"], data["entries_before"], data["minutes"]) == (3, 1, 35)
    assert [(r["title"], r["times"]) for r in data["recurring"]] == [("Fuga de aire", 3)]
    assert [(s["minutes"], s["entries"]) for s in data["slowest"]] == [(65, 4)]
    assert sum(w["repairs"] for w in data["weeks"]) == 3
    assert sum(w["maintenance"] for w in data["weeks"]) == 1
    starts = [datetime.fromisoformat(w["start"]) for w in data["weeks"]]
    assert all(s.weekday() == 0 for s in starts) and starts == sorted(starts)
    assert len(data["recent"]) == 4


async def test_scope(shop):  # noqa: F811
    await add(shop.technician, shop.machine)
    personal, *_ = await make_tree(shop.technician)
    await add(shop.technician, personal)
    assert (await panel(shop.technician))["entries"] == 2
    assert (await panel(shop.technician, mine=True))["machines"] == 1
    assert (await panel(shop.technician, org_id=shop.id))["entries"] == 1
    assert (await panel(shop.admin))["entries"] == 1  # lo personal de otro no se ve
    assert (await panel(shop.outsider))["entries"] == 0
    assert (await shop.outsider.get(f"/api/dashboard?org_id={shop.id}")).status_code == 404


async def test_training_to_renew(shop, session):  # noqa: F811
    shop.url = f"/api/machines/{shop.machine}/training"
    r = await shop.technician.put(shop.url, json={"renew_months": 12, "items": TASKS})
    items = [i["id"] for i in r.json()["items"]]
    signed = (await sign(shop.technician, shop, shop.learner, *items)).json()["signoffs"]
    for signoff, days in zip(signed, (400, 350, 10), strict=True):
        await age(session, signoff["id"], days=days)
    await sign(shop.admin, shop, shop.technician, items[0])
    for c, me in ((shop.admin, False), (shop.learner, True)):
        [due] = (await panel(c))["training"]
        assert (due["person"], due["expired"], due["soon"], due["is_me"]) == ("Eva", 1, 1, me)
    # Al renovar deja de salir, y también al irse del equipo.
    old = [s["item_id"] for s in signed][:1]
    await sign(shop.technician, shop, shop.learner, *old)
    [due] = (await panel(shop.admin))["training"]
    assert (due["expired"], due["soon"]) == (0, 1)
    await shop.admin.delete(f"/api/orgs/{shop.id}/members/{shop.learner.id}")
    assert (await panel(shop.admin))["training"] == []


@pytest.mark.parametrize("language", ["es", "en"])
@pytest.mark.parametrize("scenario", ["lab", "print-farm", "biopharma"])
async def test_demo_team(ana, new_user, templates, scenario, language):  # noqa: F811
    url = f"/api/orgs/demo?language={language}&scenario={scenario}"
    org = (await ana.post(url)).json()
    assert (
        org["is_demo"]
        and org["scenario"] == scenario
        and (await ana.post(url)).json()["id"] == org["id"]
    )
    [listed] = (await ana.get("/api/orgs")).json()["orgs"]
    assert listed == org
    data = await panel(ana)
    assert data["machines"] == 3 and data["open_total"] == 2
    assert data["recurring"] and data["slowest"] and data["entries"] and data["entries_before"]
    [due] = data["training"]
    assert (due["expired"], due["soon"], due["is_me"]) == (1, 2, True)
    # Las firmas dicen que son inventadas, y nadie las puede cambiar.
    assert all("(" in r["signed_name"] for r in data["recent"])
    log = (await ana.get(f"/api/machines/{data['recent'][0]['machine_id']}/repairs")).json()
    assert not any(r["can_edit"] or r["signed_email"] for r in log["items"])
    assert (await panel(await new_user()))["machines"] == 0
    assert (await ana.delete(f"/api/orgs/{org['id']}")).status_code == 204
    assert (await panel(ana))["machines"] == 0


async def test_all_demos_together(ana, new_user, templates):  # noqa: F811
    for scenario in ("lab", "print-farm", "biopharma"):
        assert (await ana.post(f"/api/orgs/demo?scenario={scenario}")).status_code == 201
    orgs = (await ana.get("/api/orgs")).json()["orgs"]
    assert {o["scenario"] for o in orgs} == {"lab", "print-farm", "biopharma"}
    assert (await panel(ana))["machines"] == 9
    await ana.post("/api/machines", json={"name": "Mía", "model": "X"})
    totals = {}
    for tab in ("templates", "mine", "teams", "all"):
        found = (await ana.get(f"/api/machines?tab={tab}&page_size=100")).json()
        totals[tab] = found["total"]
    assert (totals["mine"], totals["teams"]) == (10, 9)
    assert totals["all"] == 10 + totals["templates"]
    other = (await (await new_user()).get("/api/machines?tab=all&page_size=100")).json()
    assert other["total"] == totals["templates"]  # lo de otra persona no sale
    assert (await ana.post("/api/orgs/demo?scenario=otro")).status_code == 422


async def test_demo_needs_the_examples(ana):
    assert (await ana.post("/api/orgs/demo")).status_code == 503


async def test_few_queries(shop, count_queries):  # noqa: F811
    await add(shop.technician, shop.machine)
    with count_queries() as seen:
        await panel(shop.admin, org_id=shop.id)
    assert len(seen) <= 5
    # Sin zona horaria válida se usa UTC.
    assert (await shop.admin.get("/api/dashboard?timezone=../x")).status_code == 200
