"""Códigos de 6 dígitos que demuestran que un email es de quien lo escribe.

Sirven igual para crear una cuenta, guardar la de un invitado o cambiar la contraseña:
la contraseña llega junto con el código, así que nada queda a medias sin confirmar.
"""

import hashlib
import hmac
import secrets
from datetime import timedelta

from sqlalchemy import and_, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from repara.models import EmailCode
from repara.security import jwt_secret

TTL = timedelta(minutes=15)
RESEND_AFTER = timedelta(seconds=60)
MAX_ATTEMPTS = 5
# Topes por día: por email, contra adivinar el código y molestar a terceros; y en total,
# para no agotar la cuota del proveedor (cada cuenta nueva gasta además la bienvenida).
MAX_PER_EMAIL = 6
MAX_TOTAL = 50


def _digest(email: str, code: str) -> str:
    return hmac.new(jwt_secret().encode(), f"{email}:{code}".encode(), hashlib.sha256).hexdigest()


async def create(session: AsyncSession, email: str) -> str | None:
    """Devuelve un código nuevo, que anula el anterior, o None si se llegó a un tope."""
    await session.execute(
        delete(EmailCode).where(EmailCode.created_at < func.now() - timedelta(days=1))
    )
    total = await session.scalar(select(func.coalesce(func.sum(EmailCode.sends), 0)))
    code = f"{secrets.randbelow(10**6):06}"
    fresh = {
        "code_hash": _digest(email, code),
        "sent_at": func.now(),
        "expires_at": func.now() + TTL,
    }
    saved = None
    if total < MAX_TOTAL:
        saved = await session.scalar(
            insert(EmailCode)
            .values(email=email, **fresh)
            .on_conflict_do_update(
                index_elements=[EmailCode.email],
                set_={**fresh, "attempts": 0, "sends": EmailCode.sends + 1},
                where=and_(
                    EmailCode.sends < MAX_PER_EMAIL,
                    EmailCode.sent_at <= func.now() - RESEND_AFTER,
                ),
            )
            .returning(EmailCode.email)
        )
    await session.commit()
    return code if saved else None


async def allow_resend(session: AsyncSession, email: str) -> None:
    """El envío falló: se puede pedir otro sin esperar."""
    await session.execute(
        update(EmailCode)
        .where(EmailCode.email == email)
        .values(sent_at=func.now() - RESEND_AFTER, code_hash=None)
    )
    await session.commit()


async def check(session: AsyncSession, email: str, code: str) -> bool:
    """Gasta un intento. Se guarda antes de comparar, para que nadie pruebe de más."""
    code_hash = await session.scalar(
        update(EmailCode)
        .where(
            EmailCode.email == email,
            EmailCode.code_hash.is_not(None),
            EmailCode.expires_at > func.now(),
            EmailCode.attempts < MAX_ATTEMPTS,
        )
        .values(attempts=EmailCode.attempts + 1)
        .returning(EmailCode.code_hash)
    )
    await session.commit()
    return code_hash is not None and hmac.compare_digest(code_hash, _digest(email, code))


async def consume(session: AsyncSession, email: str, code: str) -> bool:
    """Anula el código en la transacción actual. Solo una petición lo consigue."""
    used = await session.scalar(
        update(EmailCode)
        .where(EmailCode.email == email, EmailCode.code_hash == _digest(email, code))
        .values(code_hash=None)
        .returning(EmailCode.email)
    )
    return used is not None
