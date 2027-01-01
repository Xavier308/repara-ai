import pytest
from sqlalchemy import text

from repara import llm
from repara.manual_check import names_it
from tests.test_documents import build, reading, typed, upload
from tests.test_files import run_all_jobs
from tests.test_notices import outbox, owner  # noqa: F401
from tests.test_orgs import team  # noqa: F401
from tests.test_sections import add_template

VITROS = ["VITROS 250 Chemistry System, guia del operador", "Como encender el analizador"]
OTHER = {"about": "Ortho Vitros 250", "verdict": "other"}


@pytest.fixture
def judge(key, monkeypatch):
    """Modelo de mentira. `judge.verdict` es lo que dice de cada manual."""

    class Judge:
        verdict, asked, indexed = OTHER, [], 0

    judge = Judge()
    judge.asked = []

    async def ask_json(system, user, name, schema):
        if name != "manual_check":
            judge.indexed += 1
            return {"sections": []}
        judge.asked.append(user)
        if isinstance(judge.verdict, Exception):
            raise judge.verdict
        return judge.verdict

    monkeypatch.setattr(llm, "ask_json", ask_json)
    return judge


async def snapmaker(c, org=None):
    body = {"name": "Snapmaker U1", "model": "U1", "manufacturer": "Snapmaker"}
    r = await c.post(f"/api/machines{f'?org_id={org}' if org else ''}", json=body)
    return r.json()["id"]


async def test_a_manual_of_another_machine_waits_for_confirmation(
    team,  # noqa: F811
    session,
    bucket,
    judge,
    model,
    monkeypatch,
):
    # `model` también cambia ask_json: aquí manda el juez.
    calls, replies = model

    async def ask_json(system, user, name, schema):
        if name != "manual_check":
            judge.indexed += 1
            return {"sections": []}
        judge.asked.append(user)
        return judge.verdict

    monkeypatch.setattr(llm, "ask_json", ask_json)
    replies.append({"content": "No tengo un manual.\nSPOKEN: No."})
    machine = await snapmaker(team.technician, team.id)
    id = await upload(team.technician, build([typed(VITROS)]), machine)
    await run_all_jobs(session)

    result = await reading(team.learner, id)
    assert (result["status"], result["mismatch"]) == ("ready", True)
    assert result["about"] == "Ortho Vitros 250"
    assert (result["index_status"], judge.indexed) == ("none", 0)  # no se paga en balde
    assert "Model: U1" in judge.asked[0] and "VITROS 250" in judge.asked[0]

    # El asistente no lo usa, pero sabe por qué.
    url = f"/api/machines/{machine}/chat"
    await team.learner.post(url, json={"question": "¿Cómo se prende?"})
    system = calls[0][0][0]["content"]
    assert "Manual M1" not in system and "another machine (Ortho Vitros 250)" in system
    assert (await team.learner.get(f"/api/machines/{machine}/quiz")).status_code in (200, 409)

    confirm = f"/api/files/{id}/reading/confirm"
    assert (await team.learner.post(confirm)).status_code == 403
    assert (await team.outsider.post(confirm)).status_code == 404
    r = await team.admin.post(confirm)
    assert (r.json()["mismatch"], r.json()["index_status"]) == (False, "processing")
    await run_all_jobs(session)
    assert (await reading(team.admin, id))["index_status"] == "ready" and judge.indexed == 1
    [last, *_] = (await team.admin.get(f"/api/orgs/{team.id}/activity")).json()["items"]
    assert last["action"] == "confirm_manual"
    await team.learner.post(url, json={"question": "¿Y ahora?"})
    assert "Manual M1" in calls[-1][0][0]["content"]


async def test_checks_a_copy_of_an_example_too(ana, session, bucket, judge):
    """Así pasó de verdad: el PDF era idéntico al de un ejemplo y se copió sin mirar."""
    content = build([typed(VITROS)])
    template = await add_template(session, content, bucket)
    await run_all_jobs(session)
    assert judge.asked == []  # los de ejemplo no se comprueban
    id = await upload(ana, content, await snapmaker(ana))
    await run_all_jobs(session)
    result = await reading(ana, id)
    assert (result["status"], result["mismatch"]) == ("ready", True)
    assert (await reading(ana, template))["mismatch"] is False


@pytest.mark.parametrize(
    "verdict",
    [
        {"about": "Snapmaker", "verdict": "same"},
        {"about": "Boquillas", "verdict": "unsure"},
        {"about": "", "verdict": "other"},
        {"about": "SNAPMAKER-U1", "verdict": "other"},  # se contradice
        {"verdict": "quizas"},
        llm.LLMError("caído"),
    ],
)
async def test_when_in_doubt_says_nothing(ana, session, bucket, judge, verdict):
    judge.verdict = verdict
    id = await upload(ana, build([typed(VITROS)]), await snapmaker(ana))
    await run_all_jobs(session)
    result = await reading(ana, id)
    assert (result["status"], result["index_status"]) == ("ready", "ready")
    assert result["mismatch"] is False


async def test_the_text_beats_the_model(ana, session, bucket, judge):
    page = ["Manual de las impresoras J1, A350 y U-1", "Como encender la impresora"]
    id = await upload(ana, build([typed(page)]), await snapmaker(ana))
    await run_all_jobs(session)
    assert (await reading(ana, id))["mismatch"] is False


async def test_a_deploy_does_not_index_it(ana, session, bucket, judge):
    from repara.sections import index_missing

    id = await upload(ana, build([typed(VITROS)]), await snapmaker(ana))
    await run_all_jobs(session)
    await index_missing(session)
    await session.commit()
    await run_all_jobs(session)
    assert (await reading(ana, id))["index_status"] == "none"


async def test_the_promised_email_says_it(owner, session, bucket, outbox, judge):  # noqa: F811
    await upload(owner, build([typed(VITROS)]), await snapmaker(owner))
    await run_all_jobs(session)
    [(message, _)] = outbox
    assert "Vitros 250" in message["text"] and "Snapmaker U1" in message["subject"]
    assert await session.scalar(text("SELECT notify FROM documents")) is False


@pytest.mark.parametrize(
    ("model", "content", "found"),
    [
        ("VF-2", "Serie VF2 y VF3", True),
        ("VF2", "modelo vf-2.", True),
        ("U1", "VITROS 250, menu1", False),
        ("U1", "U10", False),
        ("250", "VITROS 250", False),  # solo números: no basta
        ("Cobas", "Cobas", False),
    ],
)
def test_names_the_model(model, content, found):
    assert names_it(model, content) is found
