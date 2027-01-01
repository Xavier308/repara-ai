"""Voz: convierte una pregunta grabada en texto y lee el resumen de una respuesta.

No guarda ningún audio.
"""

import io
import logging
import wave
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from repara import llm
from repara.access import not_found
from repara.assistant import brief, daily_limit, remaining, visible_machine
from repara.db import SessionDep
from repara.models import ChatMessage, ChatUsage, User
from repara.schemas import Id
from repara.security import CurrentUser

log = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api", tags=["asistente"])

MAX_SECONDS = 65  # el navegador corta a los 60
MAX_BYTES = MAX_SECONDS * 16_000 * 2 + 1024  # WAV de 16 kHz, mono, 16 bits
PER_QUESTION = 3  # grabaciones, y también lecturas, por cada pregunta del día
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


@router.post("/machines/{id}/transcribe")
async def transcribe(
    id: Id, request: Request, session: SessionDep, user: CurrentUser
) -> Transcript:
    machine = await visible_machine(session, id, user)
    # Ayuda a escribir bien los nombres propios.
    names = [n for n in (machine.name, machine.model, machine.manufacturer) if n]
    return await listen(request, session, user, names)


@router.post("/transcribe")
async def transcribe_new(request: Request, session: SessionDep, user: CurrentUser) -> Transcript:
    """Para dictar qué máquina montar, cuando todavía no existe."""
    return await listen(request, session, user, [])


async def listen(
    request: Request, session: AsyncSession, user: User, names: list[str]
) -> Transcript:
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
    await session.commit()  # sin conexión ocupada mientras se transcribe
    if counted is None:
        raise HTTPException(429, "Llegaste al límite de hoy")
    try:
        text = await llm.transcribe(audio, names)
    except llm.LLMError as exc:
        log.error("no se pudo transcribir: %s", exc)
        raise HTTPException(504, "No se pudo transcribir") from exc
    return Transcript(text=" ".join(text.replace("\x00", "").split())[:MAX_TEXT])


@router.post("/machines/{id}/chat/{message_id}/speech")
async def speech(id: Id, message_id: Id, session: SessionDep, user: CurrentUser) -> Response:
    """Lee solo respuestas ya guardadas: así nadie usa la app para leer cualquier texto."""
    await visible_machine(session, id, user)
    message = await session.scalar(
        select(ChatMessage).where(
            ChatMessage.id == message_id,
            ChatMessage.machine_id == id,
            ChatMessage.user_id == user.id,
            ChatMessage.role == "assistant",
        )
    )
    if message is None:
        raise not_found()
    if not llm.is_configured():
        raise HTTPException(503, "El asistente no está configurado")
    text = message.spoken or brief(message.content)  # las de antes no tienen resumen
    counted = await session.scalar(
        insert(ChatUsage)
        .values(user_id=user.id, day=datetime.now(UTC).date(), questions=0, speeches=1)
        .on_conflict_do_update(
            index_elements=["user_id", "day"],
            set_={"speeches": ChatUsage.speeches + 1},
            where=ChatUsage.speeches < daily_limit(user) * PER_QUESTION,
        )
        .returning(ChatUsage.speeches)
    )
    await session.commit()
    if counted is None:
        raise HTTPException(429, "Llegaste al límite de hoy")
    try:
        audio, kind = await llm.speak(text)
    except llm.LLMError as exc:
        log.error("no se pudo leer la respuesta: %s", exc)
        raise HTTPException(504, "No se pudo leer la respuesta") from exc
    return Response(audio, media_type=kind, headers={"Cache-Control": "no-store"})
