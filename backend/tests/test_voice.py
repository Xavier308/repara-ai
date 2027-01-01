import base64
import io
import wave

import pytest
from pydantic import SecretStr
from sqlalchemy import text

from repara import assistant, llm, voice
from repara.config import get_settings
from tests.test_machines import make_tree


def wav(seconds=1.0):
    out = io.BytesIO()
    with wave.open(out, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16_000)
        audio.writeframes(b"\0\0" * int(16_000 * seconds))
    return out.getvalue()


@pytest.fixture
def speech(monkeypatch):
    """OpenRouter de mentira: contesta `answers` en orden."""
    calls, answers = [], []
    monkeypatch.setattr(get_settings(), "openrouter_api_key", SecretStr("clave"))

    def post(body, seconds, url=None):
        calls.append((url, body))
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(llm, "_post", post)
    return calls, answers


async def send(c, machine, audio=None):
    return await c.post(f"/api/machines/{machine}/transcribe", content=audio or wav())


async def test_transcribes_without_spending_a_question(ana, session, speech):
    machine, *_ = await make_tree(ana)
    calls, answers = speech
    answers.append({"text": " ¿Cómo cambio\n el filtro? ", "usage": {"cost": 0.0001}})
    r = await send(ana, machine)
    assert (r.status_code, r.json()) == (200, {"text": "¿Cómo cambio el filtro?"})
    [(url, body)] = calls
    assert url == llm.SPEECH_URL and base64.b64decode(body["input_audio"]["data"]) == wav()
    chat = (await ana.get(f"/api/machines/{machine}/chat")).json()
    assert chat["remaining"] == assistant.DAILY_GUEST and chat["messages"] == []


async def test_uses_the_other_model_if_the_first_fails(ana, session, speech):
    machine, *_ = await make_tree(ana)
    calls, answers = speech
    answers += [llm.LLMError("caído"), {"text": "hola"}]
    assert (await send(ana, machine)).json() == {"text": "hola"}
    assert calls[0][1]["model"] != calls[1][1]["model"]
    answers[:] = [llm.LLMError("caído")]
    assert (await send(ana, machine)).status_code == 504


async def test_rejects_what_is_not_a_short_wav(ana, session, speech):
    machine, *_ = await make_tree(ana)
    speech[1].append({"text": "x"})
    assert (await send(ana, machine, b"<script>")).status_code == 422
    assert (await send(ana, machine, wav(0))).status_code == 422
    assert (await send(ana, machine, wav(voice.MAX_SECONDS + 5))).status_code == 413
    assert speech[0] == []


async def test_limits(ana, session, speech, monkeypatch):
    machine, *_ = await make_tree(ana)
    speech[1].append({"text": "x"})
    monkeypatch.setattr(voice, "PER_QUESTION", 1)
    monkeypatch.setattr(assistant, "DAILY_GUEST", 1)
    assert (await send(ana, machine)).status_code == 200
    assert (await send(ana, machine)).status_code == 429
    # Sin preguntas disponibles tampoco tiene sentido grabar.
    await session.execute(text("UPDATE chat_usage SET recordings = 0, questions = 1"))
    await session.commit()
    assert (await send(ana, machine)).status_code == 429


async def test_other_peoples_machines_are_404(ana, new_user, session, speech):
    machine, *_ = await make_tree(ana)
    assert (await send(await new_user(), machine)).status_code == 404


async def test_without_key(ana, session):
    machine, *_ = await make_tree(ana)
    assert (await send(ana, machine)).status_code == 503


async def answered(c, session, machine, content="1. Corta la luz [[1]].", spoken="Corta la luz."):
    """Deja una respuesta del asistente en la conversación de `c`."""
    me = (await c.get("/api/auth/me")).json()["id"]
    return await session.scalar(
        text(
            "INSERT INTO chat_messages (user_id, machine_id, role, content, spoken)"
            " VALUES (:u, :m, 'assistant', :c, :s) RETURNING id"
        ),
        {"u": me, "m": machine, "c": content, "s": spoken},
    )


@pytest.fixture
def voices(monkeypatch):
    """Voces de mentira: contestan `answers` en orden."""
    calls, answers = [], []
    monkeypatch.setattr(get_settings(), "openrouter_api_key", SecretStr("clave"))

    def send(body, seconds, url):
        calls.append(body)
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(llm, "_send", send)
    return calls, answers


async def test_reads_only_the_summary(ana, session, voices):
    machine, *_ = await make_tree(ana)
    id = await answered(ana, session, machine)
    await session.commit()
    calls, answers = voices
    answers.append(b"\1\0" * 24_000)
    r = await ana.post(f"/api/machines/{machine}/chat/{id}/speech")
    assert (r.status_code, r.headers["content-type"]) == (200, "audio/wav")
    with wave.open(io.BytesIO(r.content)) as audio:
        assert (audio.getframerate(), audio.getnframes()) == (24_000, 24_000)
    assert [c["input"] for c in calls] == ["Corta la luz."]
    # Leer no gasta preguntas.
    chat = (await ana.get(f"/api/machines/{machine}/chat")).json()
    assert chat["remaining"] == assistant.DAILY_GUEST


async def test_old_answers_and_the_other_voice(ana, session, voices):
    machine, *_ = await make_tree(ana)
    id = await answered(ana, session, machine, "**Causa** [[1]]. " + "Otra frase. " * 60, "")
    await session.commit()
    calls, answers = voices
    answers += [llm.LLMError("caído"), b"ID3" + b"x" * 2000]
    r = await ana.post(f"/api/machines/{machine}/chat/{id}/speech")
    assert (r.status_code, r.headers["content-type"]) == (200, "audio/mpeg")
    said = calls[1]["input"]
    assert said.startswith("Causa . Otra") or said.startswith("Causa. Otra")
    assert len(said) <= assistant.MAX_SPOKEN and said.endswith("frase.")
    answers[:] = [b'{"error": 1}']
    assert (await ana.post(f"/api/machines/{machine}/chat/{id}/speech")).status_code == 504


async def test_speech_has_a_limit_and_is_private(ana, new_user, session, voices, monkeypatch):
    machine, *_ = await make_tree(ana)
    id = await answered(ana, session, machine)
    await session.commit()
    voices[1].append(b"\1\0" * 24_000)
    monkeypatch.setattr(assistant, "DAILY_GUEST", 1)
    url = f"/api/machines/{machine}/chat/{id}/speech"
    beto = await new_user()
    assert (await beto.post(url)).status_code == 404
    other, *_ = await make_tree(beto)
    assert (await beto.post(f"/api/machines/{other}/chat/{id}/speech")).status_code == 404
    codes = [(await ana.post(url)).status_code for _ in range(voice.PER_QUESTION + 1)]
    assert codes == [200] * voice.PER_QUESTION + [429]


def test_vocabulary_fits_what_the_model_accepts():
    terms = llm._keyterms(["VITROS 250", "VITROS 250", "uno dos tres cuatro cinco seis", "<x>"])
    assert terms == ["VITROS 250", "uno dos tres cuatro cinco", "x"]


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("Hola [M1 p2].\n\nSPOKEN: Corto.", ("Hola [M1 p2].", "Corto.")),
        ("Hola.\n**SPOKEN:** Corto.", ("Hola.", "Corto.")),
        ("Hola.", ("Hola.", "")),
        ("SPOKEN: Solo esto.", ("Solo esto.", "Solo esto.")),
    ],
)
def test_splits_the_summary(content, expected):
    assert assistant.split_spoken(content) == expected


async def test_dictates_without_a_machine(ana, client):
    r = await ana.post("/api/transcribe", content=b"x")
    assert r.status_code == 503  # sin clave
    assert (await client.post("/api/transcribe", content=b"x")).status_code == 401
