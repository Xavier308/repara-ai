"""Acceso a datos del usuario actual. Lo ajeno y lo inexistente responden igual: 404."""

from fastapi import HTTPException
from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from repara.models import Base, Issue, Machine, Solution, Step, User


def owned(model: type[Base], user: User) -> Select:
    """SELECT de `model` limitado a lo que cuelga de máquinas del usuario."""
    query = select(model)
    if model is Step:
        query = query.join(Solution, Step.solution_id == Solution.id)
    if model in (Step, Solution):
        query = query.join(Issue, Solution.issue_id == Issue.id)
    if model in (Step, Solution, Issue):
        query = query.join(Machine, Issue.machine_id == Machine.id)
    elif model is not Machine:
        raise TypeError(f"{model.__name__} no cuelga de una máquina")
    return query.where(Machine.owner_id == user.id)


async def get_owned[M: Base](
    session: AsyncSession, model: type[M], id: int, user: User, *, lock: bool = False
) -> M:
    query = owned(model, user).where(model.id == id)
    if lock:
        query = query.with_for_update(of=model)
    row = await session.scalar(query)
    if row is None:
        raise HTTPException(404, "No encontrado")
    return row
