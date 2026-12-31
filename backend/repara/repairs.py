"""Registro de reparaciones y mantenimientos de una máquina.

Firma quien puede editar la máquina; un aprendiz solo las ve. Quien firmó puede corregir o borrar lo
suyo durante 24 horas. Después queda fijo y solo se le añaden notas, que tampoco se cambian: así el
historial sirve de evidencia.
"""

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from repara.access import forbidden, get_writable, not_found, own, readable, visible_issue, writable
from repara.activity import record
from repara.db import SessionDep
from repara.files import files_by_parent
from repara.models import Issue, Machine, Repair, RepairNote, User
from repara.schemas import Id, NoteIn, RepairIn, RepairOut, RepairPage
from repara.security import CurrentUser

router = APIRouter(prefix="/api", tags=["reparaciones"])

EDITABLE = timedelta(hours=24)
CLOCK_ERROR = timedelta(minutes=10)  # el reloj del teléfono puede ir adelantado


def is_open(repair: Repair, user: User) -> bool:
    """Todavía la puede corregir. Aparte hay que comprobar que siga pudiendo editar la máquina."""
    return repair.user_id == user.id and datetime.now(UTC) - repair.created_at < EDITABLE


def signature(user: User) -> dict[str, str | None]:
    if not user.name:
        raise HTTPException(409, "Escribe tu nombre para firmar")
    return {"signed_name": user.name, "signed_email": user.email}


def subject(repair: Repair) -> str:
    return repair.issue_title or repair.summary[:80]


async def editable_repair(session: AsyncSession, id: int, user: User) -> tuple[Repair, Machine]:
    """Reparación que este usuario aún puede corregir, bloqueada hasta el commit."""
    repair, machine = await signable_repair(session, id, user)
    if not is_open(repair, user):
        raise HTTPException(403, "Ya no se puede cambiar: añade una nota")
    return repair, machine


async def signable_repair(session: AsyncSession, id: int, user: User) -> tuple[Repair, Machine]:
    query = select(Repair, Machine).join(Machine, Repair.machine_id == Machine.id)
    query = query.where(Repair.id == id)
    row = (await session.execute(query.where(writable(user)).with_for_update(of=Repair))).first()
    if row is None:
        if (await session.execute(query.where(own(user.id)))).first() is not None:
            raise forbidden()
        raise not_found()
    return row[0], row[1]


async def repairs_out(
    session: AsyncSession, repairs: list[Repair], user: User, can_write: bool
) -> list[RepairOut]:
    out = [RepairOut.model_validate(r) for r in repairs]
    files = await files_by_parent(session, repairs=[r.id for r in repairs]) if repairs else {}
    for item, repair in zip(out, repairs, strict=True):
        item.can_edit = can_write and is_open(repair, user)
        item.files = files.get(("repair", repair.id), [])
        for file in item.files:
            file.shared = not item.can_edit
    return out


async def one(session: AsyncSession, id: int, user: User) -> RepairOut:
    row = (
        await session.execute(
            select(Repair, writable(user))
            .join(Machine, Repair.machine_id == Machine.id)
            .where(Repair.id == id, own(user.id))
            .options(selectinload(Repair.notes))
            .execution_options(populate_existing=True)
        )
    ).first()
    if row is None:
        raise not_found()
    return (await repairs_out(session, [row[0]], user, bool(row[1])))[0]


@router.get("/machines/{id}/repairs")
async def list_repairs(
    id: Id,
    session: SessionDep,
    user: CurrentUser,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 10,
) -> RepairPage:
    """La más reciente primero."""
    count = select(func.count()).where(Repair.machine_id == id).scalar_subquery()
    access = select(writable(user), count).where(Machine.id == id, readable(user))
    row = (await session.execute(access)).first()
    if row is None:
        raise not_found()
    can_write, total = row
    repairs = await session.scalars(
        select(Repair)
        .where(Repair.machine_id == id)
        .order_by(Repair.done_at.desc(), Repair.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
        .options(selectinload(Repair.notes))
    )
    items = await repairs_out(session, list(repairs), user, bool(can_write))
    return RepairPage(items=items, total=total, page=page, page_size=page_size)


@router.get("/repairs/{id}")
async def get_repair(id: Id, session: SessionDep, user: CurrentUser) -> RepairOut:
    return await one(session, id, user)


async def fill(session: AsyncSession, repair: Repair, data: RepairIn, machine: Machine) -> None:
    now = datetime.now(UTC)
    if data.done_at and data.done_at > now + CLOCK_ERROR:
        raise HTTPException(422, "La fecha no puede ser futura")
    if data.issue_id is None:
        repair.issue_id = repair.issue_title = None
    elif data.issue_id != repair.issue_id:
        title = await session.scalar(
            select(Issue.title).where(
                Issue.id == data.issue_id, visible_issue(machine.id, machine.forked_from_id)
            )
        )
        if title is None:
            raise HTTPException(422, "Esa falla no es de esta máquina")
        repair.issue_id, repair.issue_title = data.issue_id, title
    repair.kind = data.kind
    repair.summary = data.summary
    repair.resolved = data.resolved
    repair.minutes = data.minutes
    repair.done_at = min(data.done_at or repair.done_at or now, now)


@router.post("/machines/{id}/repairs", status_code=201)
async def add_repair(id: Id, data: RepairIn, session: SessionDep, user: CurrentUser) -> RepairOut:
    machine = await get_writable(session, Machine, id, user)
    repair = Repair(machine_id=machine.id, user_id=user.id, **signature(user))
    await fill(session, repair, data, machine)
    session.add(repair)
    await session.flush()
    record(session, user, f"add_{repair.kind}", machine=machine, subject=subject(repair))
    await session.commit()
    return await one(session, repair.id, user)


@router.put("/repairs/{id}")
async def edit_repair(id: Id, data: RepairIn, session: SessionDep, user: CurrentUser) -> RepairOut:
    repair, machine = await editable_repair(session, id, user)
    await fill(session, repair, data, machine)
    repair.edited_at = datetime.now(UTC)
    record(session, user, "edit_repair", machine=machine, subject=subject(repair))
    await session.commit()
    return await one(session, id, user)


@router.delete("/repairs/{id}", status_code=204)
async def delete_repair(id: Id, session: SessionDep, user: CurrentUser) -> None:
    repair, machine = await editable_repair(session, id, user)
    record(session, user, "delete_repair", machine=machine, subject=subject(repair))
    await session.execute(Repair.__table__.delete().where(Repair.id == id))
    await session.commit()


@router.post("/repairs/{id}/notes", status_code=201)
async def add_note(id: Id, data: NoteIn, session: SessionDep, user: CurrentUser) -> RepairOut:
    repair, machine = await signable_repair(session, id, user)
    session.add(RepairNote(repair_id=id, user_id=user.id, text=data.text, **signature(user)))
    record(session, user, "add_note", machine=machine, subject=subject(repair))
    await session.commit()
    return await one(session, id, user)
