"""Llamadas a modelos de lenguaje por OpenRouter."""

import asyncio
import base64
import io
import json
import logging
import re
import urllib.error
import urllib.request
import wave
from contextvars import ContextVar
from typing import Any

from repara.config import get_settings

log = logging.getLogger("uvicorn.error")

API_URL = "https://openrouter.ai/api/v1/chat/completions"
SPEECH_URL = "https://openrouter.ai/api/v1/audio/transcriptions"
SPEECH_TIMEOUT = 25  # por modelo
VOICE_URL = "https://openrouter.ai/api/v1/audio/speech"
# Modelo, voz y formato, por orden de preferencia. Los dos detectan el idioma del texto.
VOICES = [
    ("google/gemini-3.8-flash-lite-tts", "Charon", "pcm"),  # solo da PCM de 24 kHz
    ("x-ai/grok-voice-tts-1.0", "rex", "mp3"),
]
TIMEOUT = 180
MAX_TOKENS = 16_000
CHAT_TIMEOUT = 60  # hay alguien esperando
CHAT_MAX_TOKENS = 5_000
SEARCH_TIMEOUT = 90


_costs: ContextVar[list[float] | None] = ContextVar("costs", default=None)


def track_costs() -> list[float]:
    """Lista donde se anota lo que cuesta cada llamada, desde aquí, de la tarea actual."""
    costs: list[float] = []
    _costs.set(costs)
    return costs


class LLMError(Exception):
    pass


class TooLong(LLMError):
    """No terminó a tiempo o se cortó: con menos texto puede salir bien."""


def is_configured() -> bool:
    return bool(get_settings().openrouter_api_key)


def _send(body: dict[str, Any], seconds: float, url: str) -> bytes:
    settings = get_settings()
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={
            "Authorization": f"Bearer {settings.openrouter_api_key.get_secret_value()}",
            "Content-Type": "application/json",
            "HTTP-Referer": settings.public_url,
            "X-Title": "Repara AI",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=seconds) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read(300).decode(errors="replace")
        raise LLMError(f"OpenRouter respondió {exc.code}: {detail}") from exc
    except TimeoutError as exc:
        raise TooLong(f"OpenRouter no terminó en {seconds} s") from exc
    except (OSError, ValueError) as exc:
        raise LLMError(f"Falló la llamada a OpenRouter: {exc}") from exc


def _post(body: dict[str, Any], seconds: float, url: str | None = None) -> dict[str, Any]:
    try:
        return json.loads(_send(body, seconds, url or API_URL))
    except ValueError as exc:
        raise LLMError("OpenRouter no respondió JSON") from exc


async def _call(name: str, body: dict[str, Any], seconds: float) -> dict[str, Any]:
    """Hace la llamada, anota lo que costó y devuelve la primera opción."""
    settings = get_settings()
    answer = await asyncio.to_thread(
        _post,
        {
            # Si el primero no responde, OpenRouter prueba con el siguiente.
            "models": [settings.llm_model, settings.llm_fallback_model],
            "provider": {"require_parameters": True},
            # Pensar cuesta tokens de salida y es lo más lento. "none" lo rechazan algunos.
            "reasoning": {"effort": "low"},
            **body,
        },
        seconds,
    )
    if "choices" not in answer or not answer["choices"]:
        raise LLMError(f"OpenRouter no dio respuesta: {str(answer.get('error'))[:300]}")
    usage = answer.get("usage") or {}
    log.info(
        "%s: %s, %s tokens de entrada, %s de salida (%s pensando), $%s",
        name,
        answer.get("model"),
        usage.get("prompt_tokens"),
        usage.get("completion_tokens"),
        (usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
        usage.get("cost"),
    )
    costs = _costs.get()
    if costs is not None:
        costs.append(float(usage.get("cost") or 0))
    choice = answer["choices"][0]
    if choice.get("finish_reason") == "length":
        raise TooLong("Respuesta cortada: length")
    if choice.get("finish_reason") not in ("stop", "tool_calls", None):
        raise LLMError(f"Respuesta incompleta: {choice.get('finish_reason')}")
    if not isinstance(choice.get("message"), dict):
        raise LLMError("Respuesta sin mensaje")
    return choice["message"]


async def ask_json(
    system: str,
    user: str | list[dict[str, Any]],
    name: str,
    schema: dict[str, Any],
    models: list[str] | None = None,
) -> Any:
    """Respuesta en JSON. `user` puede ser una lista de textos e imágenes.

    El esquema es una petición, no una garantía: hay que validarla.
    """
    message = await _call(
        name,
        {
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": name, "strict": True, "schema": schema},
            },
            "max_tokens": MAX_TOKENS,
            **({"models": models} if models else {}),
        },
        TIMEOUT,
    )
    try:
        return json.loads(message["content"])
    except (KeyError, TypeError, ValueError) as exc:
        raise LLMError("La respuesta no es JSON") from exc


async def chat(
    messages: list[dict[str, Any]], tools: list[dict[str, Any]], *, use_tools: bool
) -> dict[str, Any]:
    """Siguiente mensaje de una conversación, que puede pedir herramientas."""
    return await _call(
        "assistant",
        {
            "messages": messages,
            "tools": tools,  # van siempre: ya aparecen en los mensajes anteriores
            "tool_choice": "auto" if use_tools else "none",
            "max_tokens": CHAT_MAX_TOKENS,
        },
        CHAT_TIMEOUT,
    )


async def search(system: str, query: str) -> dict[str, Any]:
    """Busca en internet. Las páginas encontradas vienen en `annotations` del mensaje."""
    return await _call(
        "web_search",
        {
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": query},
            ],
            # La ejecuta OpenRouter: cada búsqueda cuesta $0.007 con hasta 10 resultados.
            "tools": [
                {
                    "type": "openrouter:web_search",
                    "parameters": {"engine": "exa", "max_results": 8, "max_characters": 4_000},
                }
            ],
            "max_tool_calls": 2,
            "max_tokens": CHAT_MAX_TOKENS,
        },
        SEARCH_TIMEOUT,
    )


def _keyterms(names: list[str]) -> list[str]:
    """Nombres propios que ayudan a transcribir. Scribe acepta hasta 5 palabras y 50 letras."""
    clean = (" ".join(re.sub(r"[<>{}\[\]\\]", " ", name).split()[:5])[:50] for name in names)
    return [term for term in dict.fromkeys(clean) if term]


async def transcribe(wav: bytes, names: list[str]) -> str:
    """Texto de una grabación, que puede mezclar idiomas en la misma frase."""
    settings = get_settings()
    body = {
        "input_audio": {"data": base64.b64encode(wav).decode(), "format": "wav"},
        "provider": {
            "options": {
                "elevenlabs": {
                    "keyterms": _keyterms(names),
                    "tag_audio_events": False,  # sin "(ruido)" ni "(risas)"
                    "no_verbatim": True,  # sin muletillas
                }
            }
        },
    }
    # Este servicio no prueba otro modelo por su cuenta, como sí hace el de chat.
    for model in (settings.speech_model, settings.speech_fallback_model):
        try:
            answer = await asyncio.to_thread(
                _post, {"model": model, **body}, SPEECH_TIMEOUT, SPEECH_URL
            )
        except LLMError as exc:
            log.warning("transcripción con %s: %s", model, exc)
            continue
        if isinstance(answer.get("text"), str):
            usage = answer.get("usage") or {}
            log.info("voz: %s, %s s, $%s", model, usage.get("seconds"), usage.get("cost"))
            return answer["text"]
        log.warning("transcripción con %s: respuesta sin texto", model)
    raise LLMError("Ningún modelo pudo transcribir")


async def speak(text: str) -> tuple[bytes, str]:
    """Audio de un texto y su tipo."""
    for model, voice, kind in VOICES:
        body = {"model": model, "voice": voice, "input": text, "response_format": kind}
        try:
            audio = await asyncio.to_thread(_send, body, SPEECH_TIMEOUT, VOICE_URL)
        except LLMError as exc:
            log.warning("lectura con %s: %s", model, exc)
            continue
        if len(audio) < 1000 or audio[:1] == b"{":
            log.warning("lectura con %s: respuesta sin audio", model)
            continue
        log.info("lectura: %s, %s letras", model, len(text))
        if kind == "mp3":
            return audio, "audio/mpeg"
        return audio if audio[:4] == b"RIFF" else _wav(audio), "audio/wav"
    raise LLMError("Ningún modelo pudo leer el texto")


def _wav(pcm: bytes) -> bytes:
    """El navegador no reproduce PCM suelto: le pone la cabecera de un WAV de 24 kHz."""
    out = io.BytesIO()
    with wave.open(out, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(24_000)
        audio.writeframes(pcm[: len(pcm) // 2 * 2])
    return out.getvalue()
