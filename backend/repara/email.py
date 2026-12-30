"""Envío de emails con la API HTTPS de Emailit (Railway bloquea SMTP en el plan Hobby)."""

import asyncio
import json
import logging
import urllib.error
import urllib.request
from typing import Literal

from repara.config import get_settings

log = logging.getLogger("uvicorn.error")

API_URL = "https://api.emailit.com/v2/emails"
TIMEOUT = 10
Language = Literal["es", "en"]

CODE_TEXTS = {
    "es": (
        "{code} es tu código de Repara AI",
        "Escribe este código en Repara AI para confirmar tu email:",
        "Vence en {minutes} minutos. Si no lo pediste, ignora este mensaje.",
    ),
    "en": (
        "{code} is your Repara AI code",
        "Enter this code in Repara AI to confirm your email:",
        "It expires in {minutes} minutes. If you didn't ask for it, ignore this message.",
    ),
}


class EmailError(Exception):
    pass


def is_configured() -> bool:
    return bool(get_settings().emailit_api_key)


def _post(message: dict[str, str]) -> None:
    request = urllib.request.Request(
        API_URL,
        data=json.dumps(message).encode(),
        headers={
            "Authorization": f"Bearer {get_settings().emailit_api_key.get_secret_value()}",
            "Content-Type": "application/json",
            "User-Agent": "repara-ai",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT):
            pass
    except urllib.error.HTTPError as exc:
        detail = exc.read(300).decode(errors="replace")
        raise EmailError(f"Emailit respondió {exc.code}: {detail}") from exc
    except OSError as exc:
        raise EmailError(f"No se pudo contactar a Emailit: {exc}") from exc


async def send_code(to: str, code: str, minutes: int, language: Language) -> None:
    subject, intro, note = CODE_TEXTS[language]
    note = note.format(minutes=minutes)
    message = {
        "from": get_settings().email_from,
        "to": to,
        "subject": subject.format(code=code),
        "text": f"{intro}\n\n{code}\n\n{note}\n",
        "html": (
            f'<div lang="{language}" style="font:16px/1.5 sans-serif;color:#061025">'
            f'<p>{intro}</p><p style="font-size:32px;font-weight:700;letter-spacing:4px">{code}</p>'
            f'<p style="color:#5f6b77">{note}</p></div>'
        ),
    }
    try:
        await asyncio.to_thread(_post, message)
    except EmailError as exc:
        log.error("no se envió el código: %s", exc)
        raise
