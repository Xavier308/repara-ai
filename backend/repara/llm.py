"""Llamadas a modelos de lenguaje por OpenRouter."""

import asyncio
import base64
import json
import logging
import urllib.error
import urllib.request
from typing import Any

from repara.config import get_settings

log = logging.getLogger("uvicorn.error")

API_URL = "https://openrouter.ai/api/v1/chat/completions"
SPEECH_URL = "https://openrouter.ai/api/v1/audio/transcriptions"
SPEECH_TIMEOUT = 25  # por modelo
TIMEOUT = 180
MAX_TOKENS = 16_000
CHAT_TIMEOUT = 60  # hay alguien esperando
CHAT_MAX_TOKENS = 5_000


class LLMError(Exception):
    pass


class TooLong(LLMError):
    """No terminó a tiempo o se cortó: con menos texto puede salir bien."""


def is_configured() -> bool:
    return bool(get_settings().openrouter_api_key)


def _post(body: dict[str, Any], seconds: float, url: str | None = None) -> dict[str, Any]:
    settings = get_settings()
    request = urllib.request.Request(
        url or API_URL,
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
            return json.load(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read(300).decode(errors="replace")
        raise LLMError(f"OpenRouter respondió {exc.code}: {detail}") from exc
    except TimeoutError as exc:
        raise TooLong(f"OpenRouter no terminó en {seconds} s") from exc
    except (OSError, ValueError) as exc:
        raise LLMError(f"Falló la llamada a OpenRouter: {exc}") from exc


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
    choice = answer["choices"][0]
    if choice.get("finish_reason") == "length":
        raise TooLong("Respuesta cortada: length")
    if choice.get("finish_reason") not in ("stop", "tool_calls", None):
        raise LLMError(f"Respuesta incompleta: {choice.get('finish_reason')}")
    if not isinstance(choice.get("message"), dict):
        raise LLMError("Respuesta sin mensaje")
    return choice["message"]


async def ask_json(system: str, user: str, name: str, schema: dict[str, Any]) -> Any:
    """Respuesta en JSON. El esquema es una petición, no una garantía: hay que validarla."""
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


async def transcribe(wav: bytes, names: str) -> str:
    """Texto de una grabación. El idioma se detecta solo: puede no ser el de la pantalla."""
    settings = get_settings()
    body = {
        "input_audio": {"data": base64.b64encode(wav).decode(), "format": "wav"},
        "temperature": 0,
        # Solo lo usa ese proveedor; los demás lo ignoran.
        "provider": {"options": {"groq": {"prompt": f"Vocabulary: {names}."}}},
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
