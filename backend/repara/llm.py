"""Llamadas a modelos de lenguaje por OpenRouter."""

import asyncio
import json
import logging
import urllib.error
import urllib.request
from typing import Any

from repara.config import get_settings

log = logging.getLogger("uvicorn.error")

API_URL = "https://openrouter.ai/api/v1/chat/completions"
TIMEOUT = 180
MAX_TOKENS = 16_000


class LLMError(Exception):
    pass


class TooLong(LLMError):
    """No terminó a tiempo o se cortó: con menos texto puede salir bien."""


def is_configured() -> bool:
    return bool(get_settings().openrouter_api_key)


def _post(body: dict[str, Any]) -> dict[str, Any]:
    settings = get_settings()
    request = urllib.request.Request(
        API_URL,
        data=json.dumps(body).encode(),
        headers={
            "Authorization": f"Bearer {settings.openrouter_api_key.get_secret_value()}",
            "Content-Type": "application/json",
            "HTTP-Referer": settings.public_url,
            "X-Title": "Repara AI",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read(300).decode(errors="replace")
        raise LLMError(f"OpenRouter respondió {exc.code}: {detail}") from exc
    except TimeoutError as exc:
        raise TooLong(f"OpenRouter no terminó en {TIMEOUT} s") from exc
    except (OSError, ValueError) as exc:
        raise LLMError(f"Falló la llamada a OpenRouter: {exc}") from exc


async def ask_json(system: str, user: str, name: str, schema: dict[str, Any]) -> Any:
    """Respuesta en JSON. El esquema es una petición, no una garantía: hay que validarla."""
    settings = get_settings()
    answer = await asyncio.to_thread(
        _post,
        {
            # Si el primero no responde, OpenRouter prueba con el siguiente.
            "models": [settings.llm_model, settings.llm_fallback_model],
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": name, "strict": True, "schema": schema},
            },
            "provider": {"require_parameters": True},
            "max_tokens": MAX_TOKENS,
            # Pensar cuesta tokens de salida y es lo más lento. "none" lo rechazan algunos.
            "reasoning": {"effort": "low"},
        },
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
    if choice.get("finish_reason") not in ("stop", None):
        raise LLMError(f"Respuesta incompleta: {choice.get('finish_reason')}")
    try:
        return json.loads(choice["message"]["content"])
    except (KeyError, TypeError, ValueError) as exc:
        raise LLMError("La respuesta no es JSON") from exc
