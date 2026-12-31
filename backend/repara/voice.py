"""Preguntas habladas: convierte una grabación en texto. No guarda el audio."""

import io
import logging
import wave
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.dialects.postgresql import insert

from repara import llm
from repara.assistant import daily_limit, remaining, visible_machine
from repara.db import SessionDep
from repara.models import ChatUsage
from repara.schemas import Id
from repara.security import CurrentUser

log = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api/machines", tags=["asistente"])

MAX_SECONDS = 65  # el navegador corta a los 60
MAX_BYTES = MAX_SECONDS * 16_000 * 2 + 1024  # WAV de 16 kHz, mono, 16 bits
PER_QUESTION = 3  # grabaciones por cada pregunta del día: a veces hay que repetir
MAX_TEXT = 1000


class Transcript(BaseModel):
    text: str  # vacío si no se entendió nada


async def read_audio(request: Request) -> bytes:
    """Lee el cuerpo sin aceptar más de lo debido y comprueba que sea un WAV corto."""
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "La grabación es demasiado larga")
    try:
        with wave.open(io.BytesIO(bytes(data))) as audio:
            seconds = audio.getnframes() / audio.getframerate()
    except (wave.Error, EOFError, ZeroDivisionError) as exc:
        raise HTTPException(422, "Envía el audio en WAV") from exc
    if not 0 < seconds <= MAX_SECONDS:
        raise HTTPException(422, "La grabación está vacía o es demasiado larga")
    return bytes(data)


@router.post("/{id}/transcribe")
async def transcribe(
    id: Id, request: Request, session: SessionDep, user: CurrentUser
) -> Transcript:
    machine = await visible_machine(session, id, user)
    if not llm.is_configured():
        raise HTTPException(503, "El asistente no está configurado")
    audio = await read_audio(request)
    limit = daily_limit(user) * PER_QUESTION
    counted = None
    if await remaining(session, user) > 0:
        counted = await session.scalar(
            insert(ChatUsage)
            .values(user_id=user.id, day=datetime.now(UTC).date(), questions=0, recordings=1)
            .on_conflict_do_update(
                index_elements=["user_id", "day"],
                set_={"recordings": ChatUsage.recordings + 1},
                where=ChatUsage.recordings < limit,
            )
            .returning(ChatUsage.recordings)
        )
    # Ayuda a escribir bien los nombres propios.
    names = ", ".join(filter(None, [machine.name, machine.model, machine.manufacturer]))
    await session.commit()  # sin conexión ocupada mientras se transcribe
    if counted is None:
        raise HTTPException(429, "Llegaste al límite de hoy")
    try:
        text = await llm.transcribe(audio, names)
    except llm.LLMError as exc:
        log.error("no se pudo transcribir: %s", exc)
        raise HTTPException(504, "No se pudo transcribir") from exc
    return Transcript(text=" ".join(text.replace("\x00", "").split())[:MAX_TEXT])
