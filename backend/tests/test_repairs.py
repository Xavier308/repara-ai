from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from repara.assistant import zone
from tests.test_assistant import ask, say, tools, use
from tests.test_orgs import team  # noqa: F401

DONE = {"summary": "Cambié la manguera", "minutes": 25}


@pytest.fixture
async def shop(team):  # noqa: F811
    for name, c in (("Ana", team.admin), ("Luis", team.technician), ("Eva", team.learner)):
        assert (await c.patch("/api/auth/me", json={"name": f" {name} "})).json()["name"] == name
    return team


async def add(c, machine, **data):
    r = await c.post(f"/api/machines/{machine}/repairs", json=DONE | data)
    assert r.status_code == 201, r.text
    return r.json()


async def log(c, machine):
    return (await c.get(f"/api/machines/{machine}/repairs")).json()


async def age(session, id, hours):
    await session.execute(
        text("UPDATE repairs SET created_at = created_at - make_interval(hours => :h) WHERE id=:i"),
        {"h": hours, "i": id},
    )
    await session.commit()


async def test_signs_with_name_date_and_issue(shop):
    entry = await add(shop.technician, shop.machine, issue_id=shop.issue["id"])
    assert (entry["signed_name"], entry["signed_email"]) == ("Luis", "technician@taller.com")
    assert (entry["issue_title"], entry["minutes"]) == ("Fuga de aire", 25)
    assert entry["resolved"] and entry["can_edit"] and entry["edited_at"] is None
    assert datetime.now(UTC) - datetime.fromisoformat(entry["done_at"]) < timedelta(minutes=1)

    # La firma y la falla quedan como estaban ese día.
    await shop.technician.patch("/api/auth/me", json={"name": "Otro"})
    await shop.technician.delete(f"/api/issues/{shop.issue['id']}")
    await shop.admin.delete(f"/api/orgs/{shop.id}/members/{shop.technician.id}")
    [kept] = (await log(shop.learner, shop.machine))["items"]
    assert (kept["signed_name"], kept["issue_title"]) == ("Luis", "Fuga de aire")
    assert not kept["can_edit"]


async def test_needs_a_name_to_sign(team):  # noqa: F811
    r = await team.technician.post(f"/api/machines/{team.machine}/repairs", json=DONE)
    assert r.status_code == 409
    assert (await team.technician.patch("/api/auth/me", json={"name": "  "})).status_code == 422


async def test_newest_first_by_when_it_was_done(shop):
    old = (datetime.now(UTC) - timedelta(days=3)).isoformat()
    await add(shop.admin, shop.machine, summary="B")
    await add(shop.admin, shop.machine, summary="A", done_at=old, kind="maintenance")
    page = await log(shop.learner, shop.machine)
    assert [i["summary"] for i in page["items"]] == ["B", "A"] and page["total"] == 2


@pytest.mark.parametrize(
    "bad",
    [
        {"summary": " "},
        {"minutes": 0},
        {"kind": "otra"},
        {"done_at": "2026-01-01T10:00:00"},  # sin zona horaria
        {"done_at": (datetime.now(UTC) + timedelta(days=1)).isoformat()},
        {"issue_id": 999_999},
        {"signed_name": "Otro"},
    ],
)
async def test_rejects_bad_entries(shop, bad):
    r = await shop.admin.post(f"/api/machines/{shop.machine}/repairs", json=DONE | bad)
    assert r.status_code == 422


async def test_only_who_signed_can_correct_it_and_only_for_a_day(shop, session):
    id = (await add(shop.technician, shop.machine))["id"]
    url, body = f"/api/repairs/{id}", {"summary": "Corregida", "resolved": False}
    for c, status in ((shop.admin, 403), (shop.learner, 403), (shop.outsider, 404)):
        assert (await c.put(url, json=body)).status_code == status
        assert (await c.delete(url)).status_code == status
    before = (await shop.technician.get(url)).json()["done_at"]
    r = (await shop.technician.put(url, json=body)).json()
    assert (r["summary"], r["resolved"], r["done_at"]) == ("Corregida", False, before)
    assert r["edited_at"]

    await age(session, id, 25)
    assert not (await shop.technician.get(url)).json()["can_edit"]
    assert (await shop.technician.put(url, json=body)).status_code == 403
    assert (await shop.technician.delete(url)).status_code == 403
    photo = {"filename": "a.png", "mime": "image/png", "size": 10, "repair_id": id}
    assert (await shop.technician.post("/api/files/presign", json=photo)).status_code == 403

    # Después solo se añaden notas, también de otra persona con permiso.
    r = await shop.admin.post(f"{url}/notes", json={"text": "Volvió a fallar"})
    assert r.status_code == 201
    [note] = r.json()["notes"]
    assert (note["text"], note["signed_name"]) == ("Volvió a fallar", "Ana")


async def test_a_learner_only_reads(shop):
    id = (await add(shop.technician, shop.machine))["id"]
    assert (await log(shop.learner, shop.machine))["total"] == 1
    for path, body in (
        (f"/machines/{shop.machine}/repairs", DONE),
        (f"/repairs/{id}/notes", {"text": "x"}),
    ):
        assert (await shop.learner.post(f"/api{path}", json=body)).status_code == 403
        assert (await shop.outsider.post(f"/api{path}", json=body)).status_code == 404
    for path in (f"/machines/{shop.machine}/repairs", f"/repairs/{id}"):
        assert (await shop.outsider.get(f"/api{path}")).status_code == 404
    # Quien baja de rol ya no corrige ni lo suyo.
    member = f"/api/orgs/{shop.id}/members/{shop.technician.id}"
    await shop.admin.patch(member, json={"role": "learner"})
    assert not (await shop.technician.get(f"/api/repairs/{id}")).json()["can_edit"]
    assert (await shop.technician.delete(f"/api/repairs/{id}")).status_code == 403


async def test_photos_are_fixed_with_the_entry(shop, session):
    id = (await add(shop.technician, shop.machine))["id"]
    file = await session.scalar(
        text(
            "INSERT INTO files (owner_id, repair_id, storage_key, filename, mime, size, status)"
            " VALUES (:u, :r, 'k', 'a.png', 'image/png', 1, 'ready') RETURNING id"
        ),
        {"u": shop.technician.id, "r": id},
    )
    await session.commit()
    for c, shared in ((shop.technician, False), (shop.admin, True)):
        assert (await log(c, shop.machine))["items"][0]["files"][0]["shared"] is shared
    url = f"/api/files/{file}"
    assert (await shop.admin.delete(url)).status_code == 403
    await age(session, id, 25)
    assert (await shop.technician.delete(url)).status_code == 403
    await age(session, id, -25)
    assert (await shop.technician.delete(url)).status_code == 204


async def test_goes_to_the_activity(shop):
    id = (await add(shop.technician, shop.machine, kind="maintenance"))["id"]
    await shop.admin.post(f"/api/repairs/{id}/notes", json={"text": "x"})
    await shop.technician.delete(f"/api/repairs/{id}")
    items = (await shop.admin.get(f"/api/orgs/{shop.id}/activity")).json()["items"][:3]
    assert [(i["actor"], i["action"], i["subject"]) for i in items] == [
        ("Luis (technician@taller.com)", "delete_repair", DONE["summary"]),
        ("Ana (Ana@taller.com)", "add_note", DONE["summary"]),
        ("Luis (technician@taller.com)", "add_maintenance", DONE["summary"]),
    ]


async def test_the_assistant_reads_and_cites_the_log(shop, key, model):
    late = "2026-03-02T02:30:00+00:00"  # en Puerto Rico todavía es 1 de marzo
    id = (await add(shop.technician, shop.machine, done_at=late))["id"]
    await shop.admin.post(f"/api/repairs/{id}/notes", json={"text": "Revisar en mayo"})
    calls, replies = model
    replies += [
        tools(use("repair_log", query="manguera")),
        say(f"Se cambió [R{id}]. Otra [R999]. SPOKEN no va aquí.\nSPOKEN: Se cambió en marzo."),
    ]
    *steps, answer = await ask(shop.learner, shop.machine)
    assert steps == [{"type": "step", "step": "log"}]
    [citation] = answer["messages"][1]["citations"]
    assert citation["repair_id"] == id and "Luis" in citation["title"]
    assert "Today: " in calls[0][0][0]["content"]
    result = calls[1][0][-1]["content"]
    assert "2026-03-02" in result and "Revisar en mayo" in result
    r = await shop.learner.post(
        f"/api/machines/{shop.machine}/chat",
        json={"question": "x", "timezone": "America/Puerto_Rico"},
    )
    assert r.status_code == 200


def test_time_zones():
    late = datetime(2026, 3, 2, 2, 30, tzinfo=UTC)
    assert late.astimezone(zone("America/Puerto_Rico")).day == 1
    for bad in ("", "Nada/Aqui", "../etc/passwd", "/etc/passwd"):
        assert zone(bad) is UTC


async def test_few_queries(shop, count_queries):
    for _ in range(5):
        id = (await add(shop.admin, shop.machine))["id"]
        await shop.admin.post(f"/api/repairs/{id}/notes", json={"text": "x"})
    with count_queries() as seen:
        assert len((await log(shop.admin, shop.machine))["items"]) == 5
    assert len(seen) <= 5
