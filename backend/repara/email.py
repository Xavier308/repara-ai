"""Envío de emails con la API HTTPS de Emailit (Railway bloquea SMTP en el plan Hobby)."""

import asyncio
import json
import logging
import urllib.error
import urllib.request
from typing import Any

from repara import email_templates
from repara.config import get_settings
from repara.db import SessionLocal
from repara.email_templates import Content, Language
from repara.jobs import handler
from repara.models import User

log = logging.getLogger("uvicorn.error")

API_URL = "https://api.emailit.com/v2/emails"
TIMEOUT = 10


class EmailError(Exception):
    pass


def is_configured() -> bool:
    return bool(get_settings().emailit_api_key)


def _post(message: dict[str, str], idempotency_key: str | None = None) -> None:
    headers = {
        "Authorization": f"Bearer {get_settings().emailit_api_key.get_secret_value()}",
        "Content-Type": "application/json",
        "User-Agent": "repara-ai",
    }
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    request = urllib.request.Request(API_URL, data=json.dumps(message).encode(), headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT):
            pass
    except urllib.error.HTTPError as exc:
        detail = exc.read(300).decode(errors="replace")
        raise EmailError(f"Emailit respondió {exc.code}: {detail}") from exc
    except OSError as exc:
        raise EmailError(f"No se pudo contactar a Emailit: {exc}") from exc


async def _send(to: str, content: Content, idempotency_key: str | None = None) -> None:
    message = {"from": get_settings().email_from, "to": to, **content._asdict()}
    await asyncio.to_thread(_post, message, idempotency_key)


async def send_code(to: str, code: str, minutes: int, language: Language) -> None:
    try:
        await _send(to, email_templates.code(code, minutes, language))
    except EmailError as exc:
        log.error("no se envió el código: %s", exc)
        raise


@handler("welcome_email")
async def welcome_email(payload: dict[str, Any]) -> None:
    """Si el job se repite, Emailit reconoce la clave y no envía otra copia."""
    if not is_configured():
        return
    async with SessionLocal() as session:
        user = await session.get(User, payload["user_id"])
    if user is None or user.email is None:
        return
    content = email_templates.welcome(user.email, get_settings().public_url, payload["language"])
    await _send(user.email, content, f"welcome-{user.id}-{int(user.created_at.timestamp())}")
