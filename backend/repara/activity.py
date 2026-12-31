"""Registro de lo que hace cada quien en las máquinas de un equipo. Solo lo ve el admin.

Se guarda en la misma transacción que el cambio: o quedan los dos o ninguno. De las preguntas al
asistente se anota que hubo una, nunca el texto. Las máquinas personales no se registran.
"""

import time
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from repara.access import Row, join_machine, require_role
from repara.db import SessionDep
from repara.models import Activity, Issue, Machine, User
from repara.schemas import BIGINT_MAX, ActivityOut, ActivityPage, Id
from repara.security import CurrentUser

router = APIRouter(prefix="/api/orgs", tags=["equipos"])

PAGE = 50
PASSIVE = ("view_machine", "ask")  # no cambian nada
VIEW_AGAIN = 3600  # abrir varias veces la misma máquina en una hora cuenta como una
_views: dict[tuple[int, int], float] = {}


def label(user: User) -> str:
    """Con el email siempre a la vista: el nombre lo escribe cada quien."""
    if user.name and user.email:
        return f"{user.name} ({user.email})"
    return user.name or user.email or ""


def record(
    session: AsyncSession,
    user: User,
    action: str,
    *,
    machine: Machine | None = None,
    org_id: int | None = None,
    subject: str | None = None,
    value: str | None = None,
) -> None:
    if machine is not None:
        org_id = machine.org_id
    if org_id is None:
        return
    entry = Activity(
        org_id=org_id,
        user_id=user.id,
        actor=label(user),
        action=action,
        subject=subject,
        value=value,
    )
    # Al borrar una máquina, su fila ya no existirá: queda solo el nombre.
    if machine is not None:
        entry.machine_name = machine.name
        entry.machine_id = None if action == "delete_machine" else machine.id
    session.add(entry)


async def record_issue(
    session: AsyncSession, user: User, row: Row, action: str = "edit_issue"
) -> None:
    """`row` puede ser el issue o una de sus soluciones o pasos."""
    model = type(row)
    found = (
        await session.execute(
            join_machine(model)
            .with_only_columns(Machine, Issue.title)
            .where(model.id == row.id, Machine.org_id.is_not(None))
        )
    ).first()
    if found:
        record(session, user, action, machine=found[0], subject=found[1])


async def record_view(session: AsyncSession, user: User, machine: Machine) -> None:
    """Lo repetido se descarta en memoria, para no escribir en cada lectura."""
    now = time.monotonic()
    last = _views.get((user.id, machine.id))
    if machine.org_id is None or (last is not None and now - last < VIEW_AGAIN):
        return
    if len(_views) > 10_000:
        _views.clear()
    _views[user.id, machine.id] = now
    record(session, user, "view_machine", machine=machine)
    await session.commit()


@router.get("/{id}/activity")
async def list_activity(
    id: Id,
    session: SessionDep,
    user: CurrentUser,
    user_id: Annotated[int | None, Query(ge=1, le=BIGINT_MAX)] = None,
    changes: bool = False,
    before: Annotated[int | None, Query(ge=1, le=BIGINT_MAX)] = None,
) -> ActivityPage:
    """Lo más reciente primero. `before` es el último id recibido; `changes` deja fuera lo leído."""
    await require_role(session, id, user, "admin")
    query = select(Activity).where(Activity.org_id == id)
    if user_id is not None:
        query = query.where(Activity.user_id == user_id)
    if changes:
        query = query.where(Activity.action.not_in(PASSIVE))
    if before is not None:
        query = query.where(Activity.id < before)
    rows = (await session.scalars(query.order_by(Activity.id.desc()).limit(PAGE + 1))).all()
    return ActivityPage(
        items=[ActivityOut.model_validate(row) for row in rows[:PAGE]], more=len(rows) > PAGE
    )
