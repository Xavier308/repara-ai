import pytest
from sqlalchemy import text

from repara import email, orgs
from repara.jobs import HANDLERS
from tests.test_machines import HAAS, make_tree

ISSUE = {"title": "Fuga de aire", "solutions": [{"title": "Cambiar", "steps": [{"text": "Uno"}]}]}


async def named(new_user, session, address):
    """Cliente con cuenta de email, como si ya la hubiera confirmado."""
    c = await new_user()
    c.id = (await c.get("/api/auth/me")).json()["id"]
    await session.execute(
        text("UPDATE users SET email = :e, password_hash = 'x', is_guest = false WHERE id = :i"),
        {"e": address, "i": c.id},
    )
    await session.commit()
    return c


@pytest.fixture
async def team(new_user, session):
    """Un equipo con un miembro de cada rol, y alguien de fuera."""

    class Team:
        pass

    t = Team()
    t.admin = await named(new_user, session, "Ana@taller.com")
    t.id = (await t.admin.post("/api/orgs", json={"name": "Taller"})).json()["id"]
    for role in ("technician", "learner"):
        c = await named(new_user, session, f"{role}@taller.com")
        await t.admin.post(
            f"/api/orgs/{t.id}/invitations", json={"email": f"{role}@Taller.com", "role": role}
        )
        [invitation] = (await c.get("/api/orgs")).json()["invitations"]
        assert invitation["role"] == role and invitation["invited_by"] == "Ana@taller.com"
        assert (await c.post(f"/api/invitations/{invitation['id']}/accept")).status_code == 204
        setattr(t, role, c)
    t.outsider = await named(new_user, session, "otro@fuera.com")
    r = await t.technician.post(f"/api/machines?org_id={t.id}", json=HAAS)
    t.machine = r.json()["id"]
    r = await t.technician.post(f"/api/machines/{t.machine}/issues", json=ISSUE)
    t.issue = r.json()
    return t


async def test_each_role_sees_its_permissions(team):
    seen = {}
    for name in ("admin", "technician", "learner"):
        c = getattr(team, name)
        m = (await c.get(f"/api/machines/{team.machine}")).json()
        assert m["org_name"] == "Taller" and m["issues"][0]["title"] == "Fuga de aire"
        listed = (await c.get(f"/api/machines?tab=team&org_id={team.id}")).json()
        assert [i["id"] for i in listed["items"]] == [team.machine]
        assert (await c.get("/api/machines?tab=mine")).json()["total"] == 0  # las de equipos, no
        hits = (await c.get("/api/search?q=fuga")).json()["items"]
        assert [h["machine_id"] for h in hits] == [team.machine]
        seen[name] = (m["can_edit"], m["can_delete"])
    assert seen == {
        "admin": (True, True),
        "technician": (True, False),
        "learner": (False, False),
    }


def writes(team):
    """Todo lo que modifica una máquina, y con qué cuerpo."""
    issue, machine = team.issue["id"], team.machine
    solution = team.issue["solutions"][0]
    step = solution["steps"][0]["id"]
    photo = {"filename": "a.png", "mime": "image/png", "size": 10}
    return [
        ("PATCH", f"/machines/{machine}", {"name": "X"}),
        ("POST", f"/machines/{machine}/issues", ISSUE),
        ("PUT", f"/issues/{issue}", {"title": "X"}),
        ("PATCH", f"/issues/{issue}", {"title": "X"}),
        ("DELETE", f"/issues/{issue}", None),
        ("POST", f"/issues/{issue}/solutions", {"title": "X"}),
        ("PATCH", f"/solutions/{solution['id']}", {"title": "X"}),
        ("DELETE", f"/solutions/{solution['id']}", None),
        ("POST", f"/solutions/{solution['id']}/steps", {"text": "X"}),
        ("PUT", f"/solutions/{solution['id']}/steps/order", {"step_ids": [step]}),
        ("PATCH", f"/steps/{step}", {"text": "X"}),
        ("DELETE", f"/steps/{step}", None),
        ("POST", "/files/presign", photo | {"machine_id": machine}),
        ("POST", "/files/presign", photo | {"issue_id": issue}),
        ("POST", "/files/presign", photo | {"step_id": step}),
        ("POST", f"/machines/{machine}/photos/find", None),
        ("POST", f"/machines/{machine}/photos", {"token": "x"}),
        ("POST", f"/machines/{machine}/repairs", {"summary": "X"}),
        ("PUT", f"/machines/{machine}/training", {"items": []}),
        ("POST", f"/machines/{machine}/training/signoffs", {"user_id": 1, "item_ids": [1]}),
        ("DELETE", f"/machines/{machine}", None),
        ("POST", f"/machines/{machine}/move", {"org_id": team.id}),
        ("POST", f"/machines?org_id={team.id}", HAAS),
    ]


async def test_a_learner_cannot_change_anything_and_outsiders_see_nothing(team):
    before = (await team.admin.get(f"/api/machines/{team.machine}")).json()
    for method, path, body in writes(team):
        for c, status in ((team.learner, 403), (team.outsider, 404)):
            r = await c.request(method, f"/api{path}", json=body)
            assert r.status_code == status, (method, path, r.status_code)
    for path in (
        f"/machines/{team.machine}",
        f"/machines?tab=team&org_id={team.id}",
        f"/orgs/{team.id}",
        f"/issues/{team.issue['id']}",
        f"/machines/{team.machine}/chat",
        f"/search?q=fuga&machine_id={team.machine}",
    ):
        assert (await team.outsider.get(f"/api{path}")).status_code == 404, path
    assert (await team.outsider.get("/api/search?q=fuga")).json()["items"] == []
    assert (await team.admin.get(f"/api/machines/{team.machine}")).json() == before


async def test_a_technician_edits_but_only_the_admin_deletes_the_machine(team):
    r = await team.technician.put(f"/api/issues/{team.issue['id']}", json={"title": "Otra"})
    assert r.status_code == 200
    url = f"/api/machines/{team.machine}"
    assert (await team.technician.delete(url)).status_code == 403
    assert (await team.admin.delete(url)).status_code == 204


async def test_files_of_the_team(team, session):
    file = await session.scalar(
        text(
            "INSERT INTO files (owner_id, issue_id, storage_key, filename, mime, size, status)"
            " VALUES (:u, :i, 'k', 'a.png', 'image/png', 1, 'ready') RETURNING id"
        ),
        {"u": team.technician.id, "i": team.issue["id"]},
    )
    await session.commit()
    for c, shared in ((team.learner, True), (team.admin, False)):
        m = (await c.get(f"/api/machines/{team.machine}")).json()
        assert m["issues"][0]["files"][0]["shared"] is shared
    url = f"/api/files/{file}"
    assert (await team.learner.delete(url)).status_code == 404
    assert (await team.outsider.delete(url)).status_code == 404
    # Quien la subió pierde el acceso al salir del equipo.
    gone = f"/api/orgs/{team.id}/members/{team.technician.id}"
    assert (await team.admin.delete(gone)).status_code == 204
    assert (await team.technician.delete(url)).status_code == 404
    assert (await team.technician.get(f"/api/machines/{team.machine}")).status_code == 404
    assert (await team.admin.delete(url)).status_code == 204


async def test_same_example_for_me_and_for_the_team(team, session):
    template = await session.scalar(
        text("INSERT INTO machines (name, model, is_template) VALUES ('T', 'M', true) RETURNING id")
    )
    issue = await session.scalar(
        text("INSERT INTO issues (machine_id, title) VALUES (:m, 'Original') RETURNING id"),
        {"m": template},
    )
    await session.commit()
    c = team.technician
    fork = f"/api/machines/{template}/fork"
    mine = (await c.post(fork)).json()["id"]
    shared = (await c.post(f"{fork}?org_id={team.id}")).json()["id"]
    assert mine != shared
    assert (await team.admin.post(f"{fork}?org_id={team.id}")).json()["id"] == shared
    assert (await team.learner.post(f"{fork}?org_id={team.id}")).status_code == 403

    # El mismo id heredado se ve en las dos: hay que decir en cuál se edita.
    body = {"title": "Cambiado"}
    assert (await c.put(f"/api/issues/{issue}", json=body)).status_code == 409
    r = await c.put(f"/api/issues/{issue}?machine_id={shared}", json=body)
    assert (r.status_code, r.json()["machine_id"]) == (200, shared)
    r = await team.learner.put(f"/api/issues/{issue}?machine_id={shared}", json=body)
    assert r.status_code == 403
    titles = [
        (await c.get(f"/api/machines/{id}")).json()["issues"][0]["title"] for id in (mine, shared)
    ]
    assert titles == ["Original", "Cambiado"]
    assert (await c.delete(f"/api/issues/{issue}?machine_id={mine}")).status_code == 204
    assert (await c.get(f"/api/machines/{mine}")).json()["issues"] == []
    # El equipo ya tiene la suya.
    r = await c.post(f"/api/machines/{mine}/move", json={"org_id": team.id})
    assert r.status_code == 409


async def test_moves_a_personal_machine_to_the_team(team):
    machine, *_ = await make_tree(team.technician)
    url = f"/api/machines/{machine}"
    assert (await team.admin.get(url)).status_code == 404
    r = await team.outsider.post(f"{url}/move", json={"org_id": team.id})
    assert r.status_code == 404
    other = (await team.outsider.post("/api/orgs", json={"name": "Ajeno"})).json()["id"]
    r = await team.technician.post(f"{url}/move", json={"org_id": other})
    assert r.status_code == 404
    r = await team.technician.post(f"{url}/move", json={"org_id": team.id})
    assert r.json()["org_id"] == team.id
    assert len((await team.learner.get(url)).json()["issues"]) == 1


async def test_members(team):
    url = f"/api/orgs/{team.id}"
    detail = (await team.admin.get(url)).json()
    assert [m["role"] for m in detail["members"]] == ["admin", "technician", "learner"]
    assert [m["is_me"] for m in detail["members"]] == [True, False, False]
    learner = f"{url}/members/{team.learner.id}"
    me = f"{url}/members/{team.admin.id}"
    admin = {"role": "admin"}
    # Nadie se sube el rol, ni cambia nada del equipo sin ser admin.
    for c, status in ((team.learner, 403), (team.technician, 403), (team.outsider, 404)):
        for method, path, body in (
            ("PATCH", learner, admin),
            ("DELETE", me, None),
            ("PATCH", url, {"name": "X"}),
            ("DELETE", url, None),
            ("POST", f"{url}/invitations", {"email": "x@x.com", "role": "admin"}),
        ):
            assert (await c.request(method, path, json=body)).status_code == status, (method, path)
    # Siempre queda un admin.
    assert (await team.admin.patch(me, json={"role": "learner"})).status_code == 409
    assert (await team.admin.delete(me)).status_code == 409
    assert (await team.admin.patch(learner, json=admin)).status_code == 204
    assert (await team.admin.delete(me)).status_code == 204
    assert (await team.admin.get(url)).status_code == 404
    assert (await team.technician.delete(f"{url}/members/{team.technician.id}")).status_code == 204
    assert (await team.learner.delete(url)).status_code == 204
    assert (await team.learner.get(f"/api/machines/{team.machine}")).status_code == 404


async def test_invitations_are_for_their_email_only(team, new_user, session, monkeypatch):
    url = f"/api/orgs/{team.id}/invitations"
    body = {"email": "nuevo@taller.com", "role": "admin"}
    id = (await team.admin.post(url, json=body)).json()["id"]
    assert (await team.admin.post(url, json=body)).status_code == 409
    assert (await team.admin.post(url, json=body | {"email": "ana@taller.com"})).status_code == 409
    assert (await team.technician.get(f"/api/orgs/{team.id}")).json()["invitations"] == []
    guest = await new_user()
    for c in (team.outsider, team.learner, guest):
        assert (await c.get("/api/orgs")).json()["invitations"] == []
        assert (await c.post(f"/api/invitations/{id}/accept")).status_code == 404
        assert (await c.delete(f"/api/invitations/{id}")).status_code == 404
    right = await named(new_user, session, "Nuevo@Taller.com")
    assert (await right.delete(f"/api/invitations/{id}")).status_code == 204
    assert (await right.post(f"/api/invitations/{id}/accept")).status_code == 404
    id = (await team.admin.post(url, json=body)).json()["id"]
    assert (await team.outsider.delete(f"{url}/{id}")).status_code == 404
    assert (await team.admin.delete(f"{url}/{id}")).status_code == 204
    assert (await right.get("/api/orgs")).json() == {"orgs": [], "invitations": []}
    monkeypatch.setattr(orgs, "MAX_PEOPLE", 3)
    assert (await team.admin.post(url, json=body)).status_code == 409


async def test_guests_can_try_teams_but_not_invite(ana):
    id = (await ana.post("/api/orgs", json={"name": " Mi lab "})).json()["id"]
    assert (await ana.get(f"/api/orgs/{id}")).json()["name"] == "Mi lab"
    r = await ana.post(
        f"/api/orgs/{id}/invitations", json={"email": "a@taller.com", "role": "learner"}
    )
    assert r.status_code == 403
    for name in ("", "x" * 61, "Gana en https://malo.com"):
        assert (await ana.post("/api/orgs", json={"name": name})).status_code == 422
    codes = [
        (await ana.post("/api/orgs", json={"name": "Otro"})).status_code
        for _ in range(orgs.MAX_ADMIN_OF)
    ]
    assert codes == [201] * (orgs.MAX_ADMIN_OF - 1) + [409]


@pytest.mark.parametrize("language", ["es", "en"])
async def test_the_email_is_only_a_notice(team, monkeypatch, language):
    sent = []

    async def send(to, content, key):
        sent.append((to, content, key))

    monkeypatch.setattr(email, "is_configured", lambda: True)
    monkeypatch.setattr(email, "send", send)
    await team.admin.patch(f"/api/orgs/{team.id}", json={"name": "Taller <b>"})
    body = {"email": "nuevo@taller.com", "role": "technician", "language": language}
    id = (await team.admin.post(f"/api/orgs/{team.id}/invitations", json=body)).json()["id"]
    payload = {"invitation_id": id, "language": language}
    await HANDLERS["invitation_email"](payload)
    [(to, content, key)] = sent
    assert (to, key) == ("nuevo@taller.com", f"invitation-{id}")
    assert "Ana@taller.com" in content.subject and "Taller <b>" in content.text
    assert "<b>" not in content.html and "/equipos" in content.html
    await team.admin.delete(f"/api/orgs/{team.id}/invitations/{id}")
    await HANDLERS["invitation_email"](payload)
    assert len(sent) == 1


async def test_few_queries(team, count_queries):
    await team.admin.get(f"/api/machines/{team.machine}")  # la primera vez anota la visita
    for _ in range(4):
        await team.technician.post(f"/api/machines?org_id={team.id}", json=HAAS)
    for path in (
        "/api/orgs",
        f"/api/orgs/{team.id}",
        f"/api/orgs/{team.id}/activity",
        "/api/machines?tab=templates",
        f"/api/machines?tab=team&org_id={team.id}",
        f"/api/machines/{team.machine}",
    ):
        with count_queries() as seen:
            assert (await team.admin.get(path)).status_code == 200
        assert len(seen) <= 5, (path, len(seen))


async def test_the_admin_gives_extra_permissions_to_a_technician(team):
    url = f"/api/orgs/{team.id}"
    technician = f"{url}/members/{team.technician.id}"
    learner = f"{url}/members/{team.learner.id}"
    guest = {"email": "x@taller.com", "role": "learner"}
    assert (await team.technician.post(f"{url}/invitations", json=guest)).status_code == 403
    assert (await team.technician.patch(technician, json={"can_invite": True})).status_code == 403

    both = {"can_delete": True, "can_invite": True}
    assert (await team.admin.patch(technician, json=both)).status_code == 204
    machine = (await team.technician.get(f"/api/machines/{team.machine}")).json()
    assert machine["can_delete"]
    # Puede invitar, pero no crear un admin ni tocar las invitaciones de uno.
    r = await team.technician.post(f"{url}/invitations", json=guest)
    assert r.status_code == 201
    assert len((await team.technician.get(url)).json()["invitations"]) == 1
    boss = {"email": "jefe@taller.com", "role": "admin"}
    assert (await team.technician.post(f"{url}/invitations", json=boss)).status_code == 403
    id = (await team.admin.post(f"{url}/invitations", json=boss)).json()["id"]
    await team.technician.delete(f"{url}/invitations/{id}")
    assert len((await team.admin.get(url)).json()["invitations"]) == 2
    assert (await team.technician.delete(learner)).status_code == 403

    # A un aprendiz no se le pueden dar, y se pierden al cambiar de rol.
    assert (await team.admin.patch(learner, json=both)).status_code == 204
    assert (await team.learner.delete(f"/api/machines/{team.machine}")).status_code == 403
    for role in ("learner", "technician"):
        await team.admin.patch(technician, json={"role": role})
    assert (await team.technician.delete(f"/api/machines/{team.machine}")).status_code == 403
    await team.admin.patch(technician, json={"can_delete": True})
    assert (await team.technician.delete(f"/api/machines/{team.machine}")).status_code == 204


async def test_activity_tells_who_did_what(team, key, model):
    model[1].append({"content": "Listo"})
    machine = f"/api/machines/{team.machine}"
    for _ in range(3):
        await team.learner.get(machine)  # en la misma hora cuenta como una
    secret = "pregunta privada"
    assert (await team.learner.post(f"{machine}/chat", json={"question": secret})).is_success
    solution = team.issue["solutions"][0]
    await team.technician.patch(f"/api/steps/{solution['steps'][0]['id']}", json={"text": "X"})
    await team.technician.patch(machine, json={"name": "Nueva"})
    await team.technician.delete(f"/api/issues/{team.issue['id']}")
    await team.admin.patch(
        f"/api/orgs/{team.id}/members/{team.learner.id}", json={"role": "technician"}
    )
    await team.admin.delete(machine)

    url = f"/api/orgs/{team.id}/activity"
    page = (await team.admin.get(url)).json()
    seen = [
        (i["actor"].split("@")[0], i["action"], i["machine_name"], i["subject"], i["value"])
        for i in page["items"]
    ][::-1]
    assert seen == [
        ("Ana", "invite", None, "technician@taller.com", "technician"),
        ("technician", "join_team", None, None, "technician"),
        ("Ana", "invite", None, "learner@taller.com", "learner"),
        ("learner", "join_team", None, None, "learner"),
        ("technician", "add_machine", "Fresadora", None, None),
        ("technician", "add_issue", "Fresadora", "Fuga de aire", None),
        ("learner", "view_machine", "Fresadora", None, None),
        ("learner", "ask", "Fresadora", None, None),
        ("technician", "edit_issue", "Fresadora", "Fuga de aire", None),
        ("technician", "edit_machine", "Nueva", None, None),
        ("technician", "delete_issue", "Nueva", "Fuga de aire", None),
        ("Ana", "change_role", None, "learner@taller.com", "technician"),
        ("Ana", "delete_machine", "Nueva", None, None),
    ]
    assert secret not in str(page) and not page["more"]
    assert all(i["machine_id"] is None for i in page["items"])

    only = (await team.admin.get(f"{url}?user_id={team.learner.id}&changes=true")).json()["items"]
    assert [i["action"] for i in only] == ["join_team"]
    older = (await team.admin.get(f"{url}?before={page['items'][-2]['id']}")).json()["items"]
    assert older == page["items"][-1:]
    assert (await team.technician.get(url)).status_code == 403
    assert (await team.outsider.get(url)).status_code == 404


async def test_a_refused_change_is_not_recorded(team, session):
    count = text("SELECT count(*) FROM activity")
    before = await session.scalar(count)
    for method, path, body in writes(team):
        await team.learner.request(method, f"/api{path}", json=body)
    await make_tree(team.outsider)  # personal: no es de ningún equipo
    assert await session.scalar(count) == before
