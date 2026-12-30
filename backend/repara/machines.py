"""CRUD de máquinas, issues, soluciones y pasos."""

from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from repara import storage
from repara.access import get_owned, owned
from repara.db import SessionDep
from repara.files import files_by_parent
from repara.models import File, Issue, Machine, Solution, Step
from repara.schemas import (
    Id,
    IssueCreate,
    IssueOut,
    IssuePatch,
    MachineCreate,
    MachineInfo,
    MachineItem,
    MachineOut,
    MachinePage,
    MachinePatch,
    SolutionCreate,
    SolutionOut,
    SolutionPatch,
    StepIn,
    StepOrder,
    StepOut,
    text_type,
)
from repara.security import CurrentUser

router = APIRouter(prefix="/api", tags=["máquinas"])

WITH_STEPS = selectinload(Issue.solutions).joinedload(Solution.steps)


async def issues_out(
    session: AsyncSession, issues: Sequence[Issue], machine_id: int | None = None
) -> tuple[list[IssueOut], list]:
    """Issues con sus archivos y, si se pide, los de la máquina: todo en una query."""
    out = [IssueOut.model_validate(i) for i in issues]
    steps = [step for i in out for solution in i.solutions for step in solution.steps]
    files = await files_by_parent(
        session,
        machines=[machine_id] if machine_id else [],
        issues=[i.id for i in out],
        steps=[s.id for s in steps],
    )
    for issue in out:
        issue.files = files.get(("issue", issue.id), [])
    for step in steps:
        step.files = files.get(("step", step.id), [])
    return out, files.get(("machine", machine_id), [])


def apply(row: object, changes: dict) -> None:
    for field, value in changes.items():
        setattr(row, field, value)


# --- Máquinas ---


@router.get("/machines")
async def list_machines(
    session: SessionDep,
    user: CurrentUser,
    q: Annotated[text_type(100), Query()] = "",
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> MachinePage:
    where = [Machine.owner_id == user.id]
    if q:
        columns = (Machine.name, Machine.model, Machine.manufacturer)
        where.append(or_(*(c.icontains(q, autoescape=True) for c in columns)))

    issue_count = (
        select(func.count())
        .where(Issue.machine_id == Machine.id)
        .correlate(Machine)
        .scalar_subquery()
    )
    thumbnail = (
        select(File.storage_key)
        .where(
            File.machine_id == Machine.id, File.status == "ready", File.mime.startswith("image/")
        )
        .order_by(File.id)
        .limit(1)
        .correlate(Machine)
        .scalar_subquery()
    )
    total = await session.scalar(select(func.count()).select_from(Machine).where(*where))
    rows = await session.execute(
        select(Machine, issue_count, thumbnail)
        .where(*where)
        .order_by(Machine.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    items = [
        MachineItem(
            **MachineInfo.model_validate(machine).model_dump(),
            issue_count=count,
            thumbnail_url=storage.download_url(key) if key else None,
        )
        for machine, count, key in rows
    ]
    return MachinePage(items=items, total=total, page=page, page_size=page_size)


@router.post("/machines", status_code=201)
async def create_machine(
    data: MachineCreate, session: SessionDep, user: CurrentUser
) -> MachineInfo:
    machine = Machine(owner_id=user.id, **data.model_dump())
    session.add(machine)
    await session.commit()
    return MachineInfo.model_validate(machine)


@router.get("/machines/{id}")
async def get_machine(id: Id, session: SessionDep, user: CurrentUser) -> MachineOut:
    machine = await session.scalar(
        owned(Machine, user)
        .where(Machine.id == id)
        .options(
            selectinload(Machine.issues).selectinload(Issue.solutions).joinedload(Solution.steps)
        )
    )
    if machine is None:
        raise HTTPException(404, "No encontrado")
    issues, files = await issues_out(session, machine.issues, machine.id)
    return MachineOut(
        **MachineInfo.model_validate(machine).model_dump(),
        description=machine.description,
        issues=issues,
        files=files,
    )


@router.patch("/machines/{id}")
async def update_machine(
    id: Id, data: MachinePatch, session: SessionDep, user: CurrentUser
) -> MachineInfo:
    machine = await get_owned(session, Machine, id, user)
    apply(machine, data.model_dump(exclude_unset=True))
    await session.commit()
    return MachineInfo.model_validate(machine)


@router.delete("/machines/{id}", status_code=204)
async def delete_machine(id: Id, session: SessionDep, user: CurrentUser) -> None:
    await remove(session, await get_owned(session, Machine, id, user))


async def remove(session: AsyncSession, row: Machine | Issue | Solution | Step) -> None:
    """DELETE directo: la cascada la hace Postgres, sin cargar los hijos."""
    table = type(row)
    await session.execute(table.__table__.delete().where(table.id == row.id))
    await session.commit()


# --- Issues ---


async def issue_detail(session: AsyncSession, id: int, user: CurrentUser) -> IssueOut:
    issue = await session.scalar(
        owned(Issue, user)
        .where(Issue.id == id)
        .options(WITH_STEPS)
        .execution_options(populate_existing=True)
    )
    if issue is None:
        raise HTTPException(404, "No encontrado")
    out, _ = await issues_out(session, [issue])
    return out[0]


@router.post("/machines/{id}/issues", status_code=201)
async def create_issue(
    id: Id, data: IssueCreate, session: SessionDep, user: CurrentUser
) -> IssueOut:
    machine = await get_owned(session, Machine, id, user)
    issue = Issue(machine_id=machine.id, created_by=user.id, **data.model_dump())
    session.add(issue)
    await session.commit()
    return await issue_detail(session, issue.id, user)


@router.get("/issues/{id}")
async def get_issue(id: Id, session: SessionDep, user: CurrentUser) -> IssueOut:
    return await issue_detail(session, id, user)


@router.patch("/issues/{id}")
async def update_issue(
    id: Id, data: IssuePatch, session: SessionDep, user: CurrentUser
) -> IssueOut:
    issue = await get_owned(session, Issue, id, user)
    apply(issue, data.model_dump(exclude_unset=True))
    await session.commit()
    return await issue_detail(session, id, user)


@router.delete("/issues/{id}", status_code=204)
async def delete_issue(id: Id, session: SessionDep, user: CurrentUser) -> None:
    await remove(session, await get_owned(session, Issue, id, user))


# --- Soluciones ---


async def solution_detail(session: AsyncSession, id: int) -> SolutionOut:
    solution = await session.scalar(
        select(Solution)
        .where(Solution.id == id)
        .options(joinedload(Solution.steps))
        .execution_options(populate_existing=True)
    )
    if solution is None:  # borrada por otra petición
        raise HTTPException(404, "No encontrado")
    out = SolutionOut.model_validate(solution)
    files = await files_by_parent(session, steps=[s.id for s in out.steps])
    for step in out.steps:
        step.files = files.get(("step", step.id), [])
    return out


@router.post("/issues/{id}/solutions", status_code=201)
async def create_solution(
    id: Id, data: SolutionCreate, session: SessionDep, user: CurrentUser
) -> SolutionOut:
    issue = await get_owned(session, Issue, id, user)
    solution = Solution(issue_id=issue.id, **data.model_dump(exclude={"steps"}))
    solution.steps = [Step(position=n, text=t) for n, t in enumerate(data.steps, 1)]
    session.add(solution)
    await session.commit()
    return await solution_detail(session, solution.id)


@router.patch("/solutions/{id}")
async def update_solution(
    id: Id, data: SolutionPatch, session: SessionDep, user: CurrentUser
) -> SolutionOut:
    solution = await get_owned(session, Solution, id, user)
    apply(solution, data.model_dump(exclude_unset=True))
    await session.commit()
    return await solution_detail(session, id)


@router.delete("/solutions/{id}", status_code=204)
async def delete_solution(id: Id, session: SessionDep, user: CurrentUser) -> None:
    await remove(session, await get_owned(session, Solution, id, user))


# --- Pasos ---


@router.post("/solutions/{id}/steps", status_code=201)
async def add_step(id: Id, data: StepIn, session: SessionDep, user: CurrentUser) -> StepOut:
    """Añade el paso al final."""
    # Bloquea la solución para que dos pasos simultáneos no tomen la misma posición.
    solution = await get_owned(session, Solution, id, user, lock=True)
    last = await session.scalar(
        select(func.coalesce(func.max(Step.position), 0)).where(Step.solution_id == solution.id)
    )
    step = Step(solution_id=solution.id, position=last + 1, text=data.text)
    session.add(step)
    await session.commit()
    return StepOut(id=step.id, position=step.position, text=step.text)


@router.put("/solutions/{id}/steps/order")
async def reorder_steps(
    id: Id, data: StepOrder, session: SessionDep, user: CurrentUser
) -> SolutionOut:
    solution = await get_owned(session, Solution, id, user, lock=True)
    steps = {
        s.id: s for s in await session.scalars(select(Step).where(Step.solution_id == solution.id))
    }
    if len(data.step_ids) != len(steps) or set(data.step_ids) != set(steps):
        raise HTTPException(422, "Envía todos los pasos de la solución, sin repetir")
    for position, step_id in enumerate(data.step_ids, 1):
        steps[step_id].position = position
    await session.commit()
    return await solution_detail(session, id)


@router.patch("/steps/{id}")
async def update_step(id: Id, data: StepIn, session: SessionDep, user: CurrentUser) -> StepOut:
    step = await get_owned(session, Step, id, user)
    step.text = data.text
    await session.commit()
    files = await files_by_parent(session, steps=[step.id])
    return StepOut(
        id=step.id, position=step.position, text=step.text, files=files.get(("step", step.id), [])
    )


@router.delete("/steps/{id}", status_code=204)
async def delete_step(id: Id, session: SessionDep, user: CurrentUser) -> None:
    await remove(session, await get_owned(session, Step, id, user))
