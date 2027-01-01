"""Lectura de los manuales: texto de cada página, con OCR para las escaneadas.

Cada job trabaja como mucho SLICE_SECONDS y encola el siguiente, para que un manual largo no
retrase a los demás. Cada página se guarda al leerla, así que si la app se reinicia a mitad
sigue donde iba. Si un job falla del todo, un trigger marca el documento (migración 0006).
"""

import asyncio
import hashlib
import logging
import tempfile
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from sqlalchemy import delete, literal, select, update
from sqlalchemy import insert as plain_insert
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from repara import pdf, storage
from repara.access import forbidden, not_found, readable, writable
from repara.activity import record
from repara.db import SessionDep, SessionLocal
from repara.jobs import enqueue, handler
from repara.manual_check import check_manual
from repara.models import Document, DocumentPage, DocumentSection, File, Machine
from repara.notices import can_notify, enqueue_notice, takes_long
from repara.schemas import Id, Reading
from repara.sections import start_index
from repara.security import CurrentUser

log = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api/files", tags=["archivos"])

SLICE_SECONDS = 60.0
MIN_CHARS = 50  # con menos texto, la página se considera escaneada
# Con menos marcadores que esto, o muy separados, no sirven de índice.
MIN_OUTLINE = 5
MAX_OUTLINE_GAP = 40  # páginas por marcador, de promedio
MAX_OCR_PAGES = 150  # por manual: cada una cuesta uno o dos segundos de CPU


async def enqueue_reading(session: AsyncSession, file_id: int, language: str | None = None) -> None:
    """Encola la lectura si el manual no la tiene."""
    created = await session.scalar(
        insert(Document)
        .values(file_id=file_id, language=language)
        .on_conflict_do_nothing()
        .returning(Document.file_id)
    )
    if created is not None:
        enqueue(session, "read_document", {"file_id": file_id})


async def retry_failed(session: AsyncSession) -> None:
    """En cada deploy, otra oportunidad para los que fallaron por un problema nuestro."""
    ids = await session.scalars(
        update(Document)
        .where(Document.status == "failed", Document.error == "internal")
        .values(status="processing", error=None)
        .returning(Document.file_id)
    )
    for file_id in ids:
        enqueue(session, "read_document", {"file_id": file_id})


@router.get("/{id}/reading")
async def reading(id: Id, session: SessionDep, user: CurrentUser) -> Reading:
    """Cuánto se ha leído de un manual."""
    document = await session.scalar(
        select(Document)
        .join(File, Document.file_id == File.id)
        .join(Machine, File.machine_id == Machine.id)
        .where(File.id == id, readable(user))
    )
    if document is None:
        raise not_found()
    return Reading.model_validate(document)


@router.post("/{id}/reading/confirm")
async def confirm(id: Id, session: SessionDep, user: CurrentUser) -> Reading:
    """El manual parecía de otra máquina, pero alguien que puede editarla dice que sirve."""
    row = (
        await session.execute(
            select(Document, File.filename, Machine, writable(user))
            .join(File, Document.file_id == File.id)
            .join(Machine, File.machine_id == Machine.id)
            .where(File.id == id, readable(user))
            .with_for_update(of=Document)
        )
    ).first()
    if row is None:
        raise not_found()
    document, filename, machine, can_edit = row
    if not can_edit:
        raise forbidden()
    if document.mismatch:
        document.mismatch = False
        record(session, user, "confirm_manual", machine=machine, subject=filename)
        await session.flush()
        await start_index(session, id)  # no se había hecho, para no pagarlo en balde
        await session.commit()
        await session.refresh(document)
    return Reading.model_validate(document)


@handler("read_document")
async def read_document(payload: dict[str, Any]) -> None:
    file_id = payload["file_id"]
    async with SessionLocal() as session:
        row = (
            await session.execute(
                select(File.storage_key, File.filename, Document.page_count)
                .join(Document, Document.file_id == File.id)
                .where(File.id == file_id, Document.status == "processing")
            )
        ).first()
    if row is None:  # se borró, o este job llegó repetido
        return
    deadline = time.monotonic() + SLICE_SECONDS
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "manual.pdf"
        await storage.download(row.storage_key, path)
        if row.page_count is None:
            digest = await asyncio.to_thread(fingerprint, path)
            if await copy_reading(file_id, digest):
                log.info("manual ya leído antes, se copia: %s", row.filename)
            else:
                try:
                    await save_text(file_id, await pdf.read_text(path))
                except pdf.Unreadable as exc:
                    await close(file_id, status="failed", error=exc.code)  # rápido: sin aviso
                    return
        finished = await read_scans(file_id, path, deadline)
    if finished:
        await check_manual(file_id)  # antes de "ready": nadie lo usa sin comprobar
        async with SessionLocal() as session:
            await session.execute(
                update(Document).where(Document.file_id == file_id).values(status="ready")
            )
            if not await start_index(session, file_id):
                await enqueue_notice(session, file_id)
            await session.commit()
        log.info("manual leído: %s", row.filename)


def fingerprint(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


async def copy_reading(file_id: int, digest: str) -> bool:
    """Si ya hay un PDF idéntico, byte por byte, con su índice listo, copia su lectura.

    Quien sube el archivo ya tiene ese contenido, así que no ve nada ajeno. Es una copia: si
    el otro se borra, esta sigue. Los de ejemplo no copian: se leen con más detalle.
    """
    async with SessionLocal() as session:
        await session.execute(
            update(Document).where(Document.file_id == file_id).values(sha256=digest)
        )
        owner = await session.scalar(select(File.owner_id).where(File.id == file_id))
        if owner is not None:
            from repara.manuals import offer  # aquí: ese módulo también importa este

            await offer(session, digest)
        await session.commit()
        if owner is None:
            return False
        twin = await session.scalar(
            select(Document)
            .join(File, Document.file_id == File.id)
            .where(
                Document.sha256 == digest,
                Document.file_id != file_id,
                Document.status == "ready",
                Document.index_status == "ready",
            )
            .order_by(File.owner_id.is_not(None), Document.file_id)  # mejor uno de ejemplo
            .limit(1)
            .with_for_update(of=Document, read=True)  # que no se borre a mitad
        )
        if twin is None:
            return False
        for model, fields, order in (
            (DocumentPage, ("page_no", "text", "source"), (DocumentPage.page_no,)),
            (
                DocumentSection,
                ("title", "level", "page_start", "page_end", "summary"),
                (DocumentSection.page_start, DocumentSection.id),
            ),
        ):
            rows = (
                select(literal(file_id), *(getattr(model, f) for f in fields))
                .where(model.file_id == twin.file_id)
                .order_by(*order)
            )
            await session.execute(delete(model).where(model.file_id == file_id))
            await session.execute(plain_insert(model).from_select(["file_id", *fields], rows))
        same = ("page_count", "pages_read", "has_outline", "indexed_pages")
        await session.execute(
            update(Document)
            .where(Document.file_id == file_id)
            .values(
                index_status="ready",  # `status` lo pone quien llama, al terminar
                copied=True,
                **{field: getattr(twin, field) for field in same},
            )
        )
        await session.commit()
    return True


@handler("hash_document")
async def hash_document(payload: dict[str, Any]) -> None:
    """Pone la huella a los manuales leídos antes de que se guardara."""
    file_id = payload["file_id"]
    async with SessionLocal() as session:
        key = await session.scalar(
            select(File.storage_key)
            .join(Document, Document.file_id == File.id)
            .where(File.id == file_id, Document.sha256.is_(None))
        )
    if key is None:
        return
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "manual.pdf"
        await storage.download(key, path)
        await close(file_id, sha256=await asyncio.to_thread(fingerprint, path))


async def save_text(file_id: int, contents: pdf.Contents) -> None:
    pages, outline = contents
    useful = len(outline) >= MIN_OUTLINE and len(pages) <= len(outline) * MAX_OUTLINE_GAP
    ocr_left = MAX_OCR_PAGES if pdf.ocr_available() else 0
    rows = []
    for number, text in enumerate(pages, 1):
        source = "text"
        if len("".join(text.split())) < MIN_CHARS:
            source = "scan" if ocr_left > 0 else "skipped"
            ocr_left -= 1
        rows.append({"file_id": file_id, "page_no": number, "text": text, "source": source})
    scans = sum(r["source"] == "scan" for r in rows)
    long = takes_long(len(rows), sum(map(len, pages)), scans)
    async with SessionLocal() as session:
        notify = long and await can_notify(session, file_id)
        await session.execute(insert(DocumentPage).on_conflict_do_nothing(), rows)
        await session.execute(
            update(Document)
            .where(Document.file_id == file_id)
            .values(
                page_count=len(rows),
                pages_read=sum(r["source"] == "text" for r in rows),
                has_outline=useful,
                notify=notify,
            )
        )
        if useful:
            await session.execute(delete(DocumentSection).where(DocumentSection.file_id == file_id))
            sections = [
                {"file_id": file_id, "level": a, "title": b, "page_start": c, "page_end": c}
                for a, b, c in outline
            ]
            await session.execute(insert(DocumentSection), sections)
        await session.commit()


async def read_scans(file_id: int, path: Path, deadline: float) -> bool:
    """Lee páginas escaneadas hasta `deadline`. Devuelve True si no queda ninguna."""
    pending = (
        select(DocumentPage.page_no, DocumentPage.text)
        .where(DocumentPage.file_id == file_id, DocumentPage.source == "scan")
        .order_by(DocumentPage.page_no)
    )
    async with SessionLocal() as session:
        pages = (await session.execute(pending)).all()
        await session.commit()
        for done, (number, layer) in enumerate(pages):
            if done and time.monotonic() >= deadline:  # cada job lee al menos una
                enqueue(session, "read_document", {"file_id": file_id})
                await session.commit()
                return False
            found = await pdf.read_scan(path, number)
            saved = await session.scalar(
                update(DocumentPage)
                .where(
                    DocumentPage.file_id == file_id,
                    DocumentPage.page_no == number,
                    DocumentPage.source == "scan",
                )
                .values(text=max(found, layer, key=len), source="ocr")
                .returning(DocumentPage.page_no)
            )
            if saved is not None:
                await session.execute(
                    update(Document)
                    .where(Document.file_id == file_id)
                    .values(pages_read=Document.pages_read + 1)
                )
            await session.commit()
    return True


async def close(file_id: int, **values: Any) -> None:
    async with SessionLocal() as session:
        await session.execute(update(Document).where(Document.file_id == file_id).values(**values))
        await session.commit()
