"""Email cuando termina un manual que tarda. Solo si se le prometió al usuario en pantalla."""

import math
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from repara import email, email_templates, llm
from repara.config import get_settings
from repara.db import SessionLocal
from repara.jobs import enqueue, handler
from repara.models import Document, File, Machine, User

LONG_SECONDS = 60
# Medido en Railway, a ojo: basta para saber si es un rato o un momento.
SCAN_SECONDS = 1.5
ROUND_SECONDS = 15
ROUND_PAGES = 160  # 4 llamadas de 40 páginas
ROUND_CHARS = 160_000


def takes_long(pages: int, chars: int, scans: int) -> bool:
    rounds = math.ceil(max(pages / ROUND_PAGES, chars / ROUND_CHARS)) if llm.is_configured() else 0
    return scans * SCAN_SECONDS + rounds * ROUND_SECONDS >= LONG_SECONDS


async def can_notify(session: AsyncSession, file_id: int) -> bool:
    """Los invitados no tienen email, y los de ejemplo no tienen dueño."""
    if not email.is_configured():
        return False
    address = select(User.email).join(File, File.owner_id == User.id).where(File.id == file_id)
    return await session.scalar(address) is not None


async def enqueue_notice(session: AsyncSession, file_id: int) -> None:
    """Va en la transacción que termina el manual. Los fallos lo encolan con un trigger."""
    pending = select(Document.file_id).where(Document.file_id == file_id, Document.notify)
    if await session.scalar(pending) is not None:
        enqueue(session, "manual_notice", {"file_id": file_id})


@handler("manual_notice")
async def manual_notice(payload: dict[str, Any]) -> None:
    file_id = payload["file_id"]
    async with SessionLocal() as session:
        row = (
            await session.execute(
                select(Document, File.filename, Machine.id, Machine.name, User.email)
                .join(File, Document.file_id == File.id)
                .join(Machine, File.machine_id == Machine.id)
                .join(User, File.owner_id == User.id)
                .where(Document.file_id == file_id, Document.notify)
            )
        ).first()
    if row is None or row.email is None or not email.is_configured():
        return
    document, filename, machine_id, machine, address = row
    state = "ready" if document.status == "ready" else "failed"
    if document.mismatch:
        state = "wrong"
    content = email_templates.manual(
        state=state,
        about=document.about or "",
        filename=filename,
        machine=machine,
        link=f"{get_settings().public_url}/maquinas/{machine_id}",
        language="es" if document.language == "es" else "en",
    )
    # Si el job se repite, Emailit reconoce la clave y no envía otra copia.
    await email.send(address, content, f"manual-{file_id}-{state}")
    async with SessionLocal() as session:
        await session.execute(
            update(Document).where(Document.file_id == file_id).values(notify=False)
        )
        await session.commit()
