import json

import pytest
from pydantic import SecretStr
from sqlalchemy import text

from repara import assistant, llm
from repara.config import get_settings
from repara.manual_search import cut, find_codes
from tests.test_documents import build, typed, upload
from tests.test_files import run_all_jobs
from tests.test_machines import make_tree

WORDS = "Texto suficiente para no parecer una hoja escaneada de verdad"


@pytest.fixture
def model(monkeypatch):
    """Modelo de mentira: contesta `replies` en orden y guarda lo que recibió."""
    calls, replies = [], []

    async def chat(messages, tools, *, use_tools):
        calls.append(([dict(m) for m in messages], use_tools))
        reply = replies.pop(0) if len(replies) > 1 else replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply

    async def no_sections(*args):  # el índice de los manuales que suben los tests
        return {"sections": []}

    monkeypatch.setattr(llm, "chat", chat)
    monkeypatch.setattr(llm, "ask_json", no_sections)
    return calls, replies


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setattr(get_settings(), "openrouter_api_key", SecretStr("clave"))


def use(name, id="c1", **arguments):
    return {
        "id": id,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }


def tools(*calls):
    return {"content": None, "tool_calls": list(calls)}


def say(content):
    return {"content": content}


async def ask(c, machine, question="¿Qué hago?"):
    r = await c.post(f"/api/machines/{machine}/chat", json={"question": question})
    assert r.status_code == 200, r.text
    return [json.loads(line) for line in r.text.splitlines()]


async def manual(c, session, *lines):
    machine, issue, *_ = await make_tree(c)
    pages = [typed([WORDS, *page]) for page in lines]
    file = await upload(c, build(pages), machine)
    await run_all_jobs(session)
    return machine, issue, file


async def test_looks_up_reads_and_cites(ana, session, bucket, key, model):
    machine, issue, file = await manual(ana, session, ["Portada"], ["ALARM E-10 low oil"], ["Fin"])
    calls, replies = model
    replies += [
        tools(use("search_manual", query="E10 oil")),
        tools(use("read_pages", manual=1, first=2, last=2)),
        say("Falta aceite [M1 p2]. Rellena el tanque [M1 p.2, p3]. Más en [M7 p1] y [F999]."),
    ]
    *steps, answer = await ask(ana, machine)
    assert [s["step"] for s in steps] == ["search", "read"]
    assert steps[1]["first"] == steps[1]["last"] == 2

    question, reply = answer["messages"]
    assert question["content"] == "¿Qué hago?"
    # Solo queda lo que se le mostró: ni la página 3, ni otro manual, ni una falla inventada.
    assert reply["content"] == "Falta aceite [[1]]. Rellena el tanque [[1]]. Más en y."
    assert [(c["file_id"], c["page"]) for c in reply["citations"]] == [(file, 2)]

    found = calls[1][0][-1]
    assert found["role"] == "tool" and found["tool_call_id"] == "c1"
    assert "M1 p2" in found["content"] and "ALARM E-10" in found["content"]
    assert (await ana.get(f"/api/machines/{machine}/chat")).json()["messages"] == [question, reply]


async def test_cites_known_issues_with_their_steps(ana, session, key, model):
    machine, issue, *_ = await make_tree(ana)
    title = (await ana.get(f"/api/issues/{issue}")).json()["title"]
    calls, replies = model
    replies += [tools(use("search_issues", query=title)), say(f"Ya pasó antes [F{issue}].")]
    *steps, answer = await ask(ana, machine)
    assert steps == [{"type": "step", "step": "issues"}]
    assert answer["messages"][1]["citations"][0]["issue_id"] == issue
    assert "no readable manual" in calls[0][0][0]["content"]
    assert "Solution:" in calls[1][0][-1]["content"]


async def test_bad_tool_calls_are_told_to_the_model(ana, session, bucket, key, model):
    machine, *_ = await manual(ana, session, ["a"])
    calls, replies = model
    broken = {"id": "x", "type": "function", "function": {"name": "read_pages", "arguments": "{"}}
    replies += [
        tools(
            broken,
            use("read_pages", manual=3, first=1, last=1),
            use("read_pages", manual=1, first=50, last=60),
            use("borrar_todo"),
            use("search_manual", query="a"),
        ),
        say("Listo"),
    ]
    events = await ask(ana, machine)
    assert [e["type"] for e in events] == ["answer"]
    assert all(m["content"].startswith("Error") for m in calls[1][0][-5:])


async def test_stops_asking_for_tools(ana, session, key, model):
    machine, *_ = await make_tree(ana)
    calls, replies = model
    replies.append({**tools(use("search_issues", query="x")), "content": "Hasta aquí llegué"})
    events = await ask(ana, machine)
    assert events[-1]["messages"][1]["content"] == "Hasta aquí llegué"
    assert [use_tools for _, use_tools in calls] == [True] * assistant.MAX_ROUNDS + [False]


async def test_remembers_the_conversation(ana, session, key, model):
    machine, *_ = await make_tree(ana)
    calls, replies = model
    replies.append(say("Primera respuesta\n\nSPOKEN: Resumen"))
    *_, answer = await ask(ana, machine, "Primera pregunta")
    assert answer["messages"][1]["content"] == "Primera respuesta"
    assert answer["messages"][1]["spoken"] == "Resumen"
    await ask(ana, machine, "Segunda pregunta")
    assert [m["content"] for m in calls[1][0][1:]] == [
        "Primera pregunta",
        "Primera respuesta\n\nSPOKEN: Resumen",  # para que lo siga escribiendo
        "Segunda pregunta",
    ]
    assert (await ana.delete(f"/api/machines/{machine}/chat")).status_code == 204
    chat = (await ana.get(f"/api/machines/{machine}/chat")).json()
    assert chat["messages"] == [] and chat["remaining"] == assistant.DAILY_GUEST - 2


async def test_failure_gives_the_question_back(ana, session, key, model):
    machine, *_ = await make_tree(ana)
    _, replies = model
    replies.append(llm.LLMError("caído"))
    assert await ask(ana, machine) == [{"type": "error"}]
    chat = (await ana.get(f"/api/machines/{machine}/chat")).json()
    assert (chat["remaining"], chat["messages"]) == (assistant.DAILY_GUEST, [])


async def test_daily_limits(ana, new_user, session, key, model, monkeypatch):
    machine, *_ = await make_tree(ana)
    model[1].append(say("ok"))
    monkeypatch.setattr(assistant, "DAILY_GUEST", 1)
    await ask(ana, machine)
    url = f"/api/machines/{machine}/chat"
    assert (await ana.post(url, json={"question": "otra"})).status_code == 429

    other = await new_user()
    theirs, *_ = await make_tree(other)
    monkeypatch.setattr(assistant, "DAILY_TOTAL", 1)
    url = f"/api/machines/{theirs}/chat"
    assert (await other.post(url, json={"question": "x"})).status_code == 429
    assert (await other.get(url)).json()["remaining"] == 0


async def test_chats_are_private(ana, new_user, session, key, model):
    machine, *_ = await make_tree(ana)
    other = await new_user()
    for r in (
        await other.get(f"/api/machines/{machine}/chat"),
        await other.post(f"/api/machines/{machine}/chat", json={"question": "x"}),
        await other.delete(f"/api/machines/{machine}/chat"),
    ):
        assert r.status_code == 404

    # Un ejemplo es de todos, pero cada quien ve solo su conversación.
    template = await session.scalar(
        text("INSERT INTO machines (is_template, name, model) VALUES (true, 'T', 'T') RETURNING id")
    )
    await session.commit()
    model[1].append(say("ok"))
    await ask(ana, template)
    assert (await other.get(f"/api/machines/{template}/chat")).json()["messages"] == []


async def test_without_key(ana, session):
    machine, *_ = await make_tree(ana)
    url = f"/api/machines/{machine}/chat"
    assert (await ana.get(url)).json()["available"] is False
    assert (await ana.post(url, json={"question": "x"})).status_code == 503


def test_codes_and_snippets():
    assert find_codes("alarma E-10 en 0300-0200, 102 y sv102") == ["e10", "03000200", "sv102"]
    page = "relleno " * 200 + "The coolant pump is noisy. " + "relleno " * 200
    assert "coolant pump" in cut(page, ["coolant", "pump"])


DRAFT = {
    "title": "Nivel de aceite bajo",
    "description": "Sale la alarma E-10 [M1 p2].",
    "keywords": ["E-10", "aceite"],
    "solution": "Rellenar",
    "steps": ["Apaga la máquina [M1 p1].", "Rellena el tanque [M1 p2] [M1 p9]"],
}


async def test_proposes_an_issue_without_saving_it(ana, session, bucket, key, model):
    machine, *_ = await manual(ana, session, ["Portada"], ["ALARM E-10 low oil"])
    before = len((await ana.get(f"/api/machines/{machine}")).json()["issues"])
    _, replies = model
    replies += [
        tools(use("read_pages", manual=1, first=1, last=2)),
        tools(use("propose_issue", **DRAFT)),
        say("Rellena el tanque [M1 p2]."),
    ]
    *steps, answer = await ask(ana, machine)
    assert steps[-1] == {"type": "step", "step": "draft"}
    question, reply = answer["messages"]
    assert question["draft"] is None
    assert reply["draft"] == {
        **DRAFT,
        "description": "Sale la alarma E-10 (manual, p. 2).",
        # La página 9 no existe: su cita desaparece también aquí.
        "steps": ["Apaga la máquina (manual, p. 1).", "Rellena el tanque (manual, p. 2)"],
    }
    after = (await ana.get(f"/api/machines/{machine}")).json()["issues"]
    assert len(after) == before
    assert (await ana.get(f"/api/machines/{machine}/chat")).json()["messages"][1] == reply


async def test_incomplete_proposal_is_dropped(ana, session, key, model):
    machine, *_ = await make_tree(ana)
    calls, replies = model
    replies += [tools(use("propose_issue", **{**DRAFT, "steps": []})), say("Listo")]
    events = await ask(ana, machine)
    assert events[-1]["messages"][1]["draft"] is None
    assert calls[1][0][-1]["content"].startswith("Error")
