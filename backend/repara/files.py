"""Subida, consulta y borrado de archivos."""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from sqlalchemy import Select, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from repara import storage
from repara.access import get_writable, not_found, writable
from repara.activity import record
from repara.config import get_settings
from repara.db import SessionDep, SessionLocal
from repara.documents import enqueue_reading
from repara.jobs import enqueue, handler
from repara.models import Document, File, Issue, Machine, Repair, Solution, Step, User
from repara.schemas import FileCreate, FileOut, Id, Reading, Upload
from repara.security import CurrentUser

router = APIRouter(prefix="/api/files", tags=["archivos"])

# Margen sobre la validez de la firma para que no se borre una subida en curso.
UPLOAD_GRACE = timedelta(hours=1)


def matches_type(head: bytes, mime: str) -> bool:
    """El tipo lo declara el cliente; se comprueba con la firma del contenido."""
    if mime == "image/jpeg":
        return head.startswith(b"\xff\xd8\xff")
    if mime == "image/png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if mime == "image/webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    return head.startswith(b"%PDF-")


def file_out(file: File, document: Document | None = None) -> FileOut:
    return FileOut(
        id=file.id,
        filename=file.filename,
        mime=file.mime,
        size=file.size,
        url=storage.download_url(file.storage_key),
        shared=file.owner_id is None,
        reading=Reading.model_validate(document) if document else None,
        source=file.source,
    )


async def files_by_parent(
    session: AsyncSession,
    *,
    machines: Iterable[int] = (),
    issues: Iterable[int] = (),
    steps: Iterable[int] = (),
    repairs: Iterable[int] = (),
) -> dict[tuple[str, int], list[FileOut]]:
    """Archivos listos de varios padres en una sola query."""
    rows = await session.execute(
        select(File, Document)
        .outerjoin(Document, Document.file_id == File.id)
        .where(
            File.status == "ready",
            File.machine_id.in_(list(machines))
            | File.issue_id.in_(list(issues))
            | File.step_id.in_(list(steps))
            | File.repair_id.in_(list(repairs)),
        )
        .order_by(File.id)
    )
    found: dict[tuple[str, int], list[FileOut]] = defaultdict(list)
    for f, document in rows:
        if f.machine_id:
            parent = ("machine", f.machine_id)
        elif f.issue_id:
            parent = ("issue", f.issue_id)
        elif f.step_id:
            parent = ("step", f.step_id)
        else:
            parent = ("repair", f.repair_id)
        found[parent].append(file_out(f, document))
    return found


def with_machine(query: Select) -> Select:
    """Une cada archivo con la máquina a la que pertenece, también si es de un issue o paso."""
    return (
        query.select_from(File)
        .outerjoin(Step, File.step_id == Step.id)
        .outerjoin(Solution, Step.solution_id == Solution.id)
        .outerjoin(Issue, Issue.id == func.coalesce(File.issue_id, Solution.issue_id))
        .outerjoin(Repair, File.repair_id == Repair.id)
        .join(
            Machine,
            Machine.id == func.coalesce(File.machine_id, Issue.machine_id, Repair.machine_id),
        )
    )


async def own_file(session: AsyncSession, id: int, user: User) -> File:
    file = await session.scalar(
        select(File).where(File.id == id, File.owner_id == user.id).with_for_update()
    )
    if file is None:
        raise HTTPException(404, "No encontrado")
    return file


@router.post("/presign", status_code=201)
async def presign(data: FileCreate, session: SessionDep, user: CurrentUser) -> Upload:
    from repara.repairs import editable_repair  # repairs usa este módulo

    settings = get_settings()
    is_pdf = data.mime == "application/pdf"
    limit = settings.max_pdf_bytes if is_pdf else settings.max_image_bytes
    if data.size > limit:
        raise HTTPException(413, f"El archivo supera el límite de {limit // 1024**2} MB")
    if is_pdf and data.machine_id is None:
        raise HTTPException(422, "Los manuales PDF se adjuntan a una máquina")

    on = data.on_machine_id
    # Si el issue o el paso es heredado, el archivo se adjunta a la copia del usuario.
    parent: dict[str, int | None] = {"machine_id": None, "issue_id": None, "step_id": None}
    parent["repair_id"] = None
    if data.machine_id:
        parent["machine_id"] = (await get_writable(session, Machine, data.machine_id, user)).id
    elif data.issue_id:
        parent["issue_id"] = (await get_writable(session, Issue, data.issue_id, user, on)).id
    elif data.repair_id:
        parent["repair_id"] = (await editable_repair(session, data.repair_id, user))[0].id
    else:
        parent["step_id"] = (await get_writable(session, Step, data.step_id, user, on)).id

    # Bloquea al usuario para que dos subidas simultáneas no se salten la cuota.
    await session.execute(select(User.id).where(User.id == user.id).with_for_update())
    used = await session.scalar(
        select(func.coalesce(func.sum(File.size), 0)).where(File.owner_id == user.id)
    )
    if used + data.size > settings.max_user_bytes:
        raise HTTPException(413, "Llegaste al límite de espacio de tu cuenta")

    key = f"users/{user.id}/{uuid.uuid4().hex}"
    post = storage.presign_upload(key, data.mime, data.size)
    file = File(
        owner_id=user.id, storage_key=key, **data.model_dump(exclude={"on_machine_id"}) | parent
    )
    session.add(file)
    await session.flush()
    enqueue(session, "expire_upload", {"file_id": file.id}, delay=UPLOAD_GRACE)
    await session.commit()
    return Upload(file_id=file.id, url=post["url"], fields=post["fields"])


@router.post("/{id}/complete")
async def complete(
    id: Id, session: SessionDep, user: CurrentUser, language: Literal["es", "en"] = "en"
) -> FileOut:
    """Confirma la subida: el archivo debe existir en el bucket y ser del tipo declarado."""
    file = await own_file(session, id, user)
    if file.status == "pending":
        head = await storage.read_head(file.storage_key)
        if head is None:
            raise HTTPException(409, "El archivo todavía no se ha subido")
        if not matches_type(head, file.mime):
            await session.delete(file)
            await session.commit()
            raise HTTPException(422, "El contenido no corresponde al tipo de archivo")
        file.status = "ready"
        machine = await session.scalar(with_machine(select(Machine)).where(File.id == file.id))
        record(session, user, "add_file", machine=machine, subject=file.filename)
        if file.mime == "application/pdf":
            await enqueue_reading(session, file.id, language)
        await session.commit()
    return file_out(file, await session.get(Document, file.id))


@router.delete("/{id}", status_code=204)
async def remove(id: Id, session: SessionDep, user: CurrentUser) -> None:
    """Lo borra quien puede editar su máquina, aunque lo haya subido otro del equipo."""
    from repara.repairs import editable_repair

    row = (
        await session.execute(
            with_machine(select(File, Machine))
            .where(File.id == id, writable(user))
            .with_for_update(of=File)
        )
    ).first()
    if row is None:
        raise not_found()
    file, machine = row
    if file.repair_id is not None:  # la evidencia también queda fija a las 24 horas
        await editable_repair(session, file.repair_id, user)
    record(session, user, "delete_file", machine=machine, subject=file.filename)
    await session.delete(file)
    await session.commit()


@handler("expire_upload")
async def expire_upload(payload: dict[str, Any]) -> None:
    """Borra la fila si la subida nunca se confirmó; el trigger encola el resto."""
    async with SessionLocal() as session:
        await session.execute(
            delete(File).where(File.id == payload["file_id"], File.status == "pending")
        )
        await session.commit()


@handler("delete_object")
async def delete_object(payload: dict[str, Any]) -> None:
    await storage.delete(payload["key"])
