import json

import pytest
from sqlalchemy import text

from repara import evaluation, llm
from repara.config import get_settings
from repara.evaluation import EvaluationQuestion, manual_names, questions, start_evaluation
from repara.manuals import DATA
from tests.test_assistant import say, tools, use
from tests.test_files import run_all_jobs

INSIDE = EvaluationQuestion(
    key="aire", machine="haas", question="¿Aire?", reference="100 psi", manual=1, pages=[2]
)
OUTSIDE = EvaluationQuestion(
    key="torque", machine="haas", question="¿Torque?", reference="NOT", manual=None, pages=[]
)


@pytest.fixture
async def haas(session, monkeypatch, key):
    """El ejemplo de la Haas con dos páginas leídas."""
    name = manual_names()["haas"][0]
    machine = await session.scalar(
        text(
            "INSERT INTO machines (seed_key, is_template, name, model, series,"
            " manufacturer, machine_type) VALUES ('haas', true, 'Haas', '', '', '', '')"
            " RETURNING id"
        )
    )
    file = await session.scalar(
        text(
            "INSERT INTO files (machine_id, storage_key, filename, mime, size, status)"
            " VALUES (:m, 'k', :n, 'application/pdf', 1, 'ready') RETURNING id"
        ),
        {"m": machine, "n": name},
    )
    for query in (
        "INSERT INTO documents (file_id, status, index_status, page_count)"
        " VALUES (:f, 'ready', 'ready', 2)",
        "INSERT INTO document_pages (file_id, page_no, text, source)"
        " VALUES (:f, 1, 'Cover', 'text'), (:f, 2, 'Minimum 100 psi', 'text')",
    ):
        await session.execute(text(query), {"f": file})
    await session.commit()
    monkeypatch.setattr(get_settings(), "evaluation", "primera")
    return file


def test_questions_are_well_formed():
    asked = questions()
    names = manual_names()
    assert len(asked) == 40 and len({q.key for q in asked}) == 40
    assert sum(not q.pages for q in asked) == 6
    for q in asked:
        assert bool(q.pages) == bool(q.manual) == (not q.reference.startswith("NOT IN"))
        assert q.manual is None or q.manual <= len(names[q.machine]), q.key
    assert {q.machine for q in asked} <= {t["key"] for t in json.loads(DATA.read_text())}


async def test_runs_once_per_name_and_only_when_asked(haas, session, monkeypatch):
    monkeypatch.setattr(get_settings(), "evaluation", "")
    assert not await start_evaluation(session)
    monkeypatch.setattr(get_settings(), "evaluation", "primera")
    assert await start_evaluation(session)
    assert not await start_evaluation(session)  # otro deploy no la repite
    monkeypatch.setattr(get_settings(), "evaluation", "segunda")
    assert await start_evaluation(session)


async def test_grades_answers_pages_and_abstentions(haas, session, client, monkeypatch, model):
    assert (await client.get("/api/evaluation")).status_code == 404
    monkeypatch.setattr(evaluation, "questions", lambda: [INSIDE, OUTSIDE])
    monkeypatch.setattr(evaluation, "AT_ONCE", 1)  # el modelo de mentira contesta en orden
    _, replies = model
    replies += [
        tools(use("read_pages", manual=1, first=2, last=2)),
        say("100 psi [M1 p2]."),
        llm.LLMError("se cayó"),
    ]
    graded = []

    async def judge(system, user, name, schema, models=None):
        graded.append((json.loads(user), models))
        return {"reason": "igual", "verdict": "correct"}

    monkeypatch.setattr(llm, "ask_json", judge)
    await start_evaluation(session)
    await session.commit()
    await run_all_jobs(session)

    body = (await client.get("/api/evaluation")).json()
    assert (body["name"], body["questions"], body["answered"]) == ("primera", 2, 2)
    assert body["correct"] == body["right_page"] == {"right": 1, "of": 1}
    assert body["admitted"] == {"right": 0, "of": 1}  # un error no cuenta como acierto
    assert [a["verdict"] for a in body["answers"]] == ["correct", "error"]
    assert body["answers"][0]["cited_pages"] == [2]
    # Lo califica otro modelo, y a la que falló no hace falta.
    assert [(g["reference"], m) for g, m in graded] == [
        ("100 psi", [get_settings().llm_fallback_model])
    ]
    assert await session.scalar(text("SELECT count(*) FROM chat_usage")) == 0
    assert (await client.get("/api/evaluation?name=otra")).status_code == 404


async def test_a_retry_does_not_ask_again(haas, session, monkeypatch, model):
    monkeypatch.setattr(evaluation, "questions", lambda: [INSIDE, OUTSIDE])
    calls, replies = model
    replies.append(say("No aparece en el manual."))
    seen = []

    async def judge(system, user, *args, **kwargs):
        seen.append(json.loads(user)["question"])
        if len(seen) == 2:
            raise llm.LLMError("se cayó el juez")
        return {"reason": "", "verdict": "declined"}

    monkeypatch.setattr(llm, "ask_json", judge)
    await start_evaluation(session)
    await session.commit()
    job = await session.scalar(text("SELECT payload FROM jobs WHERE kind = 'evaluate'"))
    with pytest.raises(llm.LLMError):
        await evaluation.evaluate(job)
    await evaluation.evaluate(job)
    assert len(calls) == 3 and seen[2] == seen[1]
    assert await session.scalar(text("SELECT count(*) FROM evaluation_answers")) == 2


async def test_stops_at_the_cost_limit(haas, session, monkeypatch, model):
    calls, replies = model
    replies.append(say("x"))
    await start_evaluation(session)
    id = await session.scalar(text("SELECT id FROM evaluations"))
    await session.execute(
        text(
            "INSERT INTO evaluation_answers (evaluation_id, key, answer, cited, verdict, reason,"
            " seconds, cost, judge_cost) VALUES (:i, 'haas-aire', '', '{}', 'wrong', '', 1, 1, 0)"
        ),
        {"i": id},
    )
    await session.commit()
    await evaluation.evaluate({"id": id})
    assert calls == []


async def test_cost_is_tracked_per_question(key, monkeypatch):
    sent = []

    def post(body, seconds, url=None):
        sent.append(body)
        return {
            "choices": [{"finish_reason": "stop", "message": {"content": "{}"}}],
            "usage": {"cost": 0.002},
        }

    monkeypatch.setattr(llm, "_post", post)
    costs = llm.track_costs()
    await llm.ask_json("s", "u", "n", {}, models=["otro"])
    await llm.ask_json("s", "u", "n", {})
    assert sum(costs) == pytest.approx(0.004)
    assert sent[0]["models"] == ["otro"] and len(sent[1]["models"]) == 2


async def test_waits_for_the_manuals(haas, session, monkeypatch, model):
    monkeypatch.setattr(evaluation, "questions", lambda: [INSIDE])
    await session.execute(text("UPDATE documents SET status = 'processing'"))
    await start_evaluation(session)
    await session.commit()
    id = await session.scalar(text("SELECT id FROM evaluations"))
    with pytest.raises(RuntimeError, match="haas"):
        await evaluation.evaluate({"id": id})
