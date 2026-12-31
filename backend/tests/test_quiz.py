from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr
from sqlalchemy import text

from repara import assistant, llm
from repara.config import get_settings
from repara.quiz import DAYS, Written, check
from tests.test_orgs import team  # noqa: F401

PAGE = (
    "Before opening the cover, turn OFF the main power\nswitch and wait 5 min-\nutes. Then lift it."
)
GOOD = {
    "question": "¿Qué haces antes de abrir la tapa?",
    "correct": "Apagar y esperar 5 minutos",
    "wrong": ["Nada", "Quitar los filtros", "Llamar al fabricante"],
    "explanation": "Hay que cortar la corriente.",
    "quote": "turn OFF the main power switch and wait 5 minutes",
    "page": 1,
}


@pytest.fixture
async def shelf(team, session, monkeypatch):  # noqa: F811
    """Máquina del equipo con un manual leído, y un modelo de mentira."""
    file = await session.scalar(
        text(
            "INSERT INTO files (owner_id, machine_id, storage_key, filename, mime, size, status)"
            " VALUES (:u, :m, 'k', 'a.pdf', 'application/pdf', 1, 'ready') RETURNING id"
        ),
        {"u": team.admin.id, "m": team.machine},
    )
    for query in (
        "INSERT INTO documents (file_id, status, index_status) VALUES (:f, 'ready', 'ready')",
        "INSERT INTO document_pages (file_id, page_no, text, source) VALUES (:f, 1, :t, 'text')",
        "INSERT INTO document_sections (file_id, title, level, page_start, page_end)"
        " VALUES (:f, 'Cover', 1, 1, 9)",
    ):
        await session.execute(text(query), {"f": file, "t": PAGE} if ":t" in query else {"f": file})
    await session.commit()
    team.calls, team.answers = [], [{"questions": [GOOD, GOOD | {"quote": "no está en la página"}]}]
    monkeypatch.setattr(get_settings(), "openrouter_api_key", SecretStr("clave"))

    async def ask_json(system, user, name, schema):
        team.calls.append(user)
        if isinstance(team.answers[0], Exception):
            raise team.answers[0]
        return team.answers[0]

    monkeypatch.setattr(llm, "ask_json", ask_json)
    team.file, team.url = file, f"/api/machines/{team.machine}/quiz"
    return team


async def write(c, shelf):
    r = await c.post(f"{shelf.url}?language=es")
    assert r.status_code == 200, r.text
    return r.json()["items"]


async def right_choice(c, shelf, item):
    return item["options"].index(GOOD["correct"])


async def later(session, days):
    await session.execute(
        text("UPDATE quiz_memory SET due_at = due_at - make_interval(days => :d)"), {"d": days}
    )
    await session.commit()


async def test_only_keeps_what_the_manual_proves(shelf):
    empty = (await shelf.learner.get(f"{shelf.url}?language=es")).json()
    assert empty == {"has_manual": True, "items": [], "next_at": None}
    [item] = await write(shelf.learner, shelf)
    assert set(item) == {"id", "question", "options"} and len(item["options"]) == 4
    assert "[page 1]" in shelf.calls[0] and "Spanish" in shelf.calls[0]
    chat = (await shelf.learner.get(f"/api/machines/{shelf.machine}/chat")).json()
    assert chat["remaining"] == assistant.DAILY_USER - 1
    # Son del manual: a otra persona del equipo le salen sin volver a crearlas.
    assert (await shelf.admin.get(f"{shelf.url}?language=es")).json()["items"] == [item]
    assert (await shelf.admin.get(f"{shelf.url}?language=en")).json()["items"] == []


async def test_comes_back_later_and_later(shelf, session):
    [item] = await write(shelf.learner, shelf)
    url, good = f"{shelf.url}/{item['id']}/answer", await right_choice(shelf.learner, shelf, item)

    async def reply(choice):
        r = await shelf.learner.post(url, json={"choice": choice})
        due = datetime.fromisoformat(r.json()["due_at"]) - datetime.now(UTC)
        return r.json(), round(due / timedelta(days=1))

    for days in (*DAYS, DAYS[-1]):
        result, wait = await reply(good)
        assert result["right"] and wait == days
        assert (result["file_id"], result["page"]) == (shelf.file, 1)
        quiz = (await shelf.learner.get(f"{shelf.url}?language=es")).json()
        assert quiz["items"] == [] and quiz["next_at"]
        await later(session, days)
    # Una equivocación la trae de vuelta enseguida y empieza de nuevo.
    result, wait = await reply((good + 1) % 4)
    assert not result["right"] and result["correct"] == good and wait == 0
    assert (await shelf.learner.get(f"{shelf.url}?language=es")).json()["items"] == [item]
    assert (await reply(good))[1] == DAYS[0]
    # Acertar otra vez el mismo día no la aleja más.
    assert (await reply(good))[1] == DAYS[0]


async def test_hides_a_bad_question_only_for_me(shelf):
    [item] = await write(shelf.learner, shelf)
    assert (await shelf.learner.delete(f"{shelf.url}/{item['id']}")).status_code == 204
    quiz = (await shelf.learner.get(f"{shelf.url}?language=es")).json()
    assert quiz["items"] == [] and quiz["next_at"] is None
    assert (await shelf.admin.get(f"{shelf.url}?language=es")).json()["items"] == [item]


async def test_is_private(shelf):
    [item] = await write(shelf.learner, shelf)
    other = (await shelf.outsider.post("/api/machines", json={"name": "X", "model": "Y"})).json()
    for method, path in (
        ("GET", shelf.url),
        ("POST", shelf.url),
        ("POST", f"{shelf.url}/{item['id']}/answer"),
        ("DELETE", f"{shelf.url}/{item['id']}"),
        ("POST", f"/api/machines/{other['id']}/quiz/{item['id']}/answer"),
    ):
        body = {"choice": 0} if path.endswith("answer") else None
        r = await shelf.outsider.request(method, path, json=body)
        assert r.status_code == 404, (method, path)
    assert (await shelf.outsider.post(f"/api/machines/{other['id']}/quiz")).status_code == 409


@pytest.mark.parametrize("bad", [llm.LLMError("caído"), {"questions": []}])
async def test_returns_the_question_if_it_fails(shelf, bad):
    shelf.answers[0] = bad
    assert (await shelf.learner.post(shelf.url)).status_code == 504
    chat = (await shelf.learner.get(f"/api/machines/{shelf.machine}/chat")).json()
    assert chat["remaining"] == assistant.DAILY_USER


@pytest.mark.parametrize(
    "change",
    [
        {"page": 2},
        {"quote": "main power"},
        {"wrong": ["Nada", "Nada", "Otra"]},
        {"wrong": ["Nada", "Otra"]},
        {"question": " "},
    ],
)
def test_discards(change):
    assert check(Written(**GOOD | change), {1: PAGE, 2: "Otra cosa"}) is None


def test_ignores_line_breaks_and_shuffles():
    places = {check(Written(**GOOD), {1: PAGE})["correct"] for _ in range(60)}
    assert places == {0, 1, 2, 3}


async def test_few_queries(shelf, count_queries):
    await write(shelf.learner, shelf)
    with count_queries() as seen:
        await shelf.learner.get(f"{shelf.url}?language=en")
    assert len(seen) <= 5
