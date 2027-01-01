"""CRUD de máquinas, issues, soluciones y pasos."""

from collections.abc import Sequence
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import delete, func, or_, select, text, true
from sqlalchemy.dialects.postgresql import aggregate_order_by, insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, selectinload

from repara import storage
from repara.access import (
    WRITERS,
    deletable,
    forbidden,
    get_writable,
    machine_issues,
    not_found,
    readable,
    readable_issue,
    readable_solution,
    require_role,
    visible_issue,
    writable,
)
from repara.activity import record, record_issue, record_view
from repara.db import SessionDep
from repara.files import files_by_parent
from repara.models import (
    File,
    Issue,
    Machine,
    Membership,
    Organization,
    Solution,
    Step,
    User,
)
from repara.schemas import (
    BIGINT_MAX,
    Id,
    IssueOut,
    IssuePatch,
    IssueSave,
    MachineCreate,
    MachineInfo,
    MachineItem,
    MachineMove,
    MachineOut,
    MachinePage,
    MachinePatch,
    SolutionCreate,
    SolutionOut,
    SolutionPatch,
    SolutionSave,
    StepIn,
    StepOrder,
    StepOut,
    text_type,
)
from repara.security import CurrentUser

router = APIRouter(prefix="/api", tags=["máquinas"])

QueryId = Annotated[int | None, Query(ge=1, le=BIGINT_MAX)]
# Máquina desde la que se edita un issue heredado. Ver access.get_writable.
On = Annotated[int | None, Query(alias="machine_id", ge=1, le=BIGINT_MAX)]


async def issues_out(
    session: AsyncSession, issues: Sequence[Issue], machine: Machine | None = None
) -> tuple[list[IssueOut], list]:
    """Issues con sus archivos y, si se pide, los de la máquina: todo en una query."""
    out = [IssueOut.model_validate(i) for i in issues]
    steps = [step for i in out for solution in i.solutions for step in solution.steps]
    files = await files_by_parent(
        session,
        machines=[m for m in (machine.id, machine.forked_from_id) if m] if machine else [],
        issues=[i.id for i in out],
        steps=[s.id for s in steps],
    )
    for issue in out:
        issue.inherited = machine is not None and issue.machine_id != machine.id
        issue.files = files.get(("issue", issue.id), [])
    for step in steps:
        step.files = files.get(("step", step.id), [])
    if machine is None:
        return out, []
    inherited = files.get(("machine", machine.forked_from_id), [])
    return out, files.get(("machine", machine.id), []) + inherited


def apply(row: object, changes: dict) -> None:
    for field, value in changes.items():
        setattr(row, field, value)


def used_in(user: User) -> Any:
    """De un ejemplo, dónde lo personalizó el usuario o uno de sus equipos."""
    fork, org = aliased(Machine), aliased(Organization)
    teams = select(Membership.org_id).where(Membership.user_id == user.id)
    entry = func.json_build_object("machine_id", fork.id, "org_id", org.id, "org_name", org.name)
    return (
        select(func.coalesce(func.json_agg(aggregate_order_by(entry, fork.id)), text("'[]'::json")))
        .select_from(fork)
        .outerjoin(org, fork.org_id == org.id)
        .where(
            Machine.is_template,
            fork.forked_from_id == Machine.id,
            or_(fork.owner_id == user.id, fork.org_id.in_(teams)),
        )
        .correlate(Machine)
        .scalar_subquery()
    )


# --- Máquinas ---


@router.get("/machines")
async def list_machines(
    session: SessionDep,
    user: CurrentUser,
    tab: Literal["mine", "templates", "team", "teams", "all"] = "mine",
    org_id: QueryId = None,
    q: Annotated[text_type(100), Query()] = "",
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> MachinePage:
    if tab == "mine":
        # Las propias y las de los lugares de ejemplo que abrió la persona.
        samples = (
            select(Membership.org_id)
            .join(Organization, Organization.id == Membership.org_id)
            .where(Membership.user_id == user.id, Organization.is_demo)
        )
        where = [or_(Machine.owner_id == user.id, Machine.org_id.in_(samples))]
    elif tab == "team":
        if org_id is None:
            raise HTTPException(422, "Falta org_id")
        await require_role(session, org_id, user)
        where = [Machine.org_id == org_id]
    elif tab == "templates":
        where = [Machine.is_template]
    else:
        teams = select(Membership.org_id).where(Membership.user_id == user.id)
        where = [Machine.org_id.in_(teams)]
        if tab == "all":
            where = [or_(Machine.is_template, Machine.owner_id == user.id, *where)]
    if q:
        columns = (Machine.name, Machine.model, Machine.manufacturer)
        where.append(or_(*(c.icontains(q, autoescape=True) for c in columns)))

    issue_count = (
        select(func.count())
        .select_from(Issue)
        .where(visible_issue(Machine.id, Machine.forked_from_id))
        .correlate(Machine)
        .scalar_subquery()
    )
    thumbnail = (
        select(File.storage_key)
        .where(
            File.machine_id.in_([Machine.id, Machine.forked_from_id]),
            File.status == "ready",
            File.mime.startswith("image/"),
        )
        .order_by((File.machine_id == Machine.id).desc(), File.id)  # la propia va primero
        .limit(1)
        .correlate(Machine)
        .scalar_subquery()
    )
    total = await session.scalar(select(func.count()).select_from(Machine).where(*where))
    rows = await session.execute(
        select(Machine, issue_count, thumbnail, used_in(user), deletable(user))
        .where(*where)
        .order_by(Machine.is_template, Machine.id.desc())  # los ejemplos, al final
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    items = [
        MachineItem(
            **MachineInfo.model_validate(machine).model_dump(),
            issue_count=count,
            thumbnail_url=storage.download_url(key) if key else None,
            used_in=used,
            can_delete=bool(can_delete),
        )
        for machine, count, key, used, can_delete in rows
    ]
    return MachinePage(items=items, total=total, page=page, page_size=page_size)


async def owner(session: AsyncSession, user: CurrentUser, org_id: int | None) -> dict[str, int]:
    if org_id is None:
        return {"owner_id": user.id}
    await require_role(session, org_id, user, *WRITERS)
    return {"org_id": org_id}


@router.post("/machines", status_code=201)
async def create_machine(
    data: MachineCreate, session: SessionDep, user: CurrentUser, org_id: QueryId = None
) -> MachineInfo:
    """Con `org_id` la máquina es del equipo. Puede traer sus fallas: se guarda todo o nada."""
    machine = Machine(**await owner(session, user, org_id), **data.model_dump(exclude={"issues"}))
    session.add(machine)
    await session.flush()
    for item in data.issues:  # de una en una: su orden es el de sus ids
        solutions = [
            Solution(
                **s.model_dump(exclude={"id", "steps"}),
                steps=[Step(position=n, text=p.text) for n, p in enumerate(s.steps, 1)],
            )
            for s in item.solutions
        ]
        fields = item.model_dump(exclude={"solutions"})
        issue = Issue(machine_id=machine.id, created_by=user.id, solutions=solutions, **fields)
        session.add(issue)
        await session.flush()
    record(session, user, "add_machine", machine=machine)
    await session.commit()
    return MachineInfo.model_validate(machine)


@router.post("/machines/{id}/fork")
async def fork_machine(
    id: Id, session: SessionDep, user: CurrentUser, org_id: QueryId = None
) -> MachineInfo:
    """Personaliza un template: crea una sola fila y hereda sus issues. Es idempotente."""
    template = await session.scalar(select(Machine).where(Machine.id == id, Machine.is_template))
    if template is None:
        raise not_found()
    owned = await owner(session, user, org_id)
    copied = ("name", "model", "series", "manufacturer", "category", "department")
    copied += ("machine_type", "description")
    fork = await session.scalar(
        insert(Machine)
        .values(
            **owned,
            forked_from_id=template.id,
            **{field: getattr(template, field) for field in copied},
        )
        .on_conflict_do_nothing(index_elements=[*owned, "forked_from_id"])
        .returning(Machine)
    )
    if fork is not None:
        record(session, user, "add_machine", machine=fork)
    await session.commit()
    if fork is None:  # ya estaba
        fork = await session.scalar(select(Machine).filter_by(**owned, forked_from_id=template.id))
    if fork is None:  # borrada por otra petición
        raise not_found()
    return MachineInfo.model_validate(fork)


@router.get("/machines/{id}")
async def get_machine(id: Id, session: SessionDep, user: CurrentUser) -> MachineOut:
    row = (
        await session.execute(
            select(Machine, Organization.name, writable(user), deletable(user), used_in(user))
            .outerjoin(Organization, Machine.org_id == Organization.id)
            .where(Machine.id == id, readable(user))
        )
    ).first()
    if row is None:
        raise not_found()
    machine, org_name, can_edit, can_delete, used = row
    issues, files = await issues_out(session, await machine_issues(session, machine), machine)
    if not can_edit:  # tampoco puede borrar los archivos
        parents = issues + [p for i in issues for s in i.solutions for p in s.steps]
        for file in [*files, *(f for parent in parents for f in parent.files)]:
            file.shared = True
    await record_view(session, user, machine)
    return MachineOut(
        **MachineInfo.model_validate(machine).model_dump(),
        org_name=org_name,
        used_in=used,
        can_edit=bool(can_edit),
        can_delete=bool(can_delete),
        description=machine.description,
        sources=machine.sources,
        issues=issues,
        files=files,
    )


@router.patch("/machines/{id}")
async def update_machine(
    id: Id, data: MachinePatch, session: SessionDep, user: CurrentUser
) -> MachineInfo:
    machine = await get_writable(session, Machine, id, user)
    apply(machine, data.model_dump(exclude_unset=True))
    record(session, user, "edit_machine", machine=machine)
    await session.commit()
    return MachineInfo.model_validate(machine)


@router.delete("/machines/{id}", status_code=204)
async def delete_machine(id: Id, session: SessionDep, user: CurrentUser) -> None:
    machine = await get_writable(session, Machine, id, user)
    if await session.scalar(select(Machine.id).where(Machine.id == id, deletable(user))) is None:
        raise forbidden()
    record(session, user, "delete_machine", machine=machine)
    await session.flush()
    await remove(session, machine)


@router.post("/machines/{id}/move")
async def move_machine(
    id: Id, data: MachineMove, session: SessionDep, user: CurrentUser
) -> MachineInfo:
    """Pasa una máquina personal a un equipo, con sus fallas y archivos."""
    machine = await get_writable(session, Machine, id, user)
    if machine.owner_id is None:
        raise forbidden()
    await require_role(session, data.org_id, user, *WRITERS)
    machine.owner_id, machine.org_id = None, data.org_id
    record(session, user, "share_machine", machine=machine)
    try:
        await session.commit()
    except IntegrityError as exc:
        raise HTTPException(409, "El equipo ya tiene una copia de ese ejemplo") from exc
    return MachineInfo.model_validate(machine)


async def remove(session: AsyncSession, row: Machine | Issue | Solution | Step) -> None:
    """DELETE directo: la cascada la hace Postgres, sin cargar los hijos."""
    table = type(row)
    await session.execute(table.__table__.delete().where(table.id == row.id))
    await session.commit()


# --- Issues ---


async def issue_detail(session: AsyncSession, id: int, user: CurrentUser) -> IssueOut:
    out, _ = await issues_out(session, [await readable_issue(session, id, user)])
    return out[0]


@router.post("/machines/{id}/issues", status_code=201)
async def create_issue(id: Id, data: IssueSave, session: SessionDep, user: CurrentUser) -> IssueOut:
    machine = await get_writable(session, Machine, id, user)
    issue = Issue(
        machine_id=machine.id, created_by=user.id, **data.model_dump(exclude={"solutions"})
    )
    session.add(issue)
    await session.flush()
    record(session, user, "add_issue", machine=machine, subject=issue.title)
    await save_solutions(session, issue.id, data.solutions)
    await session.commit()
    return await issue_detail(session, issue.id, user)


@router.get("/issues/{id}")
async def get_issue(id: Id, session: SessionDep, user: CurrentUser) -> IssueOut:
    return await issue_detail(session, id, user)


def stale() -> HTTPException:
    return HTTPException(409, "Este issue cambió. Recarga la página")


async def save_solutions(
    session: AsyncSession, issue_id: int, wanted: Sequence[SolutionSave]
) -> None:
    """Deja las soluciones y pasos tal como vienen, conservando las filas que traen id."""
    rows = await session.scalars(
        select(Solution).where(Solution.issue_id == issue_id).options(selectinload(Solution.steps))
    )
    solutions = {s.id: s for s in rows}
    for item in wanted:
        fields = item.model_dump(exclude={"id", "steps"})
        if item.id is None:
            solution = Solution(issue_id=issue_id, **fields)
            session.add(solution)
            await session.flush()  # el orden de las soluciones es el de sus ids
            steps: dict[int, Step] = {}
        else:
            found = solutions.pop(item.id, None)
            if found is None:
                raise stale()
            solution = found
            apply(solution, fields)
            steps = {s.id: s for s in solution.steps}
        for position, entry in enumerate(item.steps, 1):
            if entry.id is None:
                session.add(Step(solution_id=solution.id, position=position, text=entry.text))
                continue
            step = steps.pop(entry.id, None)
            if step is None:
                raise stale()
            apply(step, {"position": position, "text": entry.text})
        if steps:
            await session.execute(delete(Step).where(Step.id.in_(steps)))
    if solutions:
        await session.execute(delete(Solution).where(Solution.id.in_(solutions)))


@router.put("/issues/{id}")
async def save_issue(
    id: Id, data: IssueSave, session: SessionDep, user: CurrentUser, on: On = None
) -> IssueOut:
    """Guarda el issue entero en una transacción. Si es heredado, crea la copia."""
    copied_before = await session.scalar(
        select(Issue.id)
        .join(Machine, Issue.machine_id == Machine.id)
        .where(
            writable(user),
            Issue.overrides_issue_id == id,
            ~Issue.hidden,
            Machine.id == on if on is not None else true(),
        )
        .limit(1)
    )
    if copied_before is not None:  # partió del original, pero su copia pudo cambiar después
        raise stale()
    issue = await get_writable(session, Issue, id, user, on)
    await record_issue(session, user, issue)
    solutions = data.solutions
    if issue.id != id:
        # Los ids recibidos son del original: la copia se llena con filas nuevas.
        await session.execute(delete(Solution).where(Solution.issue_id == issue.id))
        solutions = [
            s.model_copy(
                update={"id": None, "steps": [p.model_copy(update={"id": None}) for p in s.steps]}
            )
            for s in data.solutions
        ]
    apply(issue, data.model_dump(exclude={"solutions"}))
    await save_solutions(session, issue.id, solutions)
    await session.commit()
    return await issue_detail(session, issue.id, user)


@router.patch("/issues/{id}")
async def update_issue(
    id: Id, data: IssuePatch, session: SessionDep, user: CurrentUser, on: On = None
) -> IssueOut:
    """Si el issue es heredado, edita una copia: la respuesta trae su nuevo id."""
    issue = await get_writable(session, Issue, id, user, on)
    await record_issue(session, user, issue)
    apply(issue, data.model_dump(exclude_unset=True))
    await session.commit()
    return await issue_detail(session, issue.id, user)


@router.delete("/issues/{id}", status_code=204)
async def delete_issue(id: Id, session: SessionDep, user: CurrentUser, on: On = None) -> None:
    issue = await get_writable(session, Issue, id, user, on)
    await record_issue(session, user, issue, "delete_issue")
    if issue.overrides_issue_id is None:
        await remove(session, issue)
        return
    # Sin esta fila reaparecería el original del template.
    issue.hidden = True
    await session.execute(delete(Solution).where(Solution.issue_id == issue.id))
    await session.execute(delete(File).where(File.issue_id == issue.id))
    await session.commit()


# --- Soluciones ---


async def solution_detail(session: AsyncSession, id: int) -> SolutionOut:
    out = SolutionOut.model_validate(await readable_solution(session, id))
    files = await files_by_parent(session, steps=[s.id for s in out.steps])
    for step in out.steps:
        step.files = files.get(("step", step.id), [])
    return out


@router.post("/issues/{id}/solutions", status_code=201)
async def create_solution(
    id: Id, data: SolutionCreate, session: SessionDep, user: CurrentUser, on: On = None
) -> SolutionOut:
    issue = await get_writable(session, Issue, id, user, on)
    await record_issue(session, user, issue)
    solution = Solution(issue_id=issue.id, **data.model_dump(exclude={"steps"}))
    solution.steps = [Step(position=n, text=t) for n, t in enumerate(data.steps, 1)]
    session.add(solution)
    await session.commit()
    return await solution_detail(session, solution.id)


@router.patch("/solutions/{id}")
async def update_solution(
    id: Id, data: SolutionPatch, session: SessionDep, user: CurrentUser, on: On = None
) -> SolutionOut:
    solution = await get_writable(session, Solution, id, user, on)
    await record_issue(session, user, solution)
    apply(solution, data.model_dump(exclude_unset=True))
    await session.commit()
    return await solution_detail(session, solution.id)


@router.delete("/solutions/{id}", status_code=204)
async def delete_solution(id: Id, session: SessionDep, user: CurrentUser, on: On = None) -> None:
    solution = await get_writable(session, Solution, id, user, on)
    await record_issue(session, user, solution)
    await remove(session, solution)


# --- Pasos ---


@router.post("/solutions/{id}/steps", status_code=201)
async def add_step(
    id: Id, data: StepIn, session: SessionDep, user: CurrentUser, on: On = None
) -> StepOut:
    """Añade el paso al final."""
    # Bloquea la solución para que dos pasos simultáneos no tomen la misma posición.
    solution = await get_writable(session, Solution, id, user, on)
    await record_issue(session, user, solution)
    last = await session.scalar(
        select(func.coalesce(func.max(Step.position), 0)).where(Step.solution_id == solution.id)
    )
    step = Step(solution_id=solution.id, position=last + 1, text=data.text)
    session.add(step)
    await session.commit()
    return StepOut(id=step.id, position=step.position, text=step.text)


@router.put("/solutions/{id}/steps/order")
async def reorder_steps(
    id: Id, data: StepOrder, session: SessionDep, user: CurrentUser, on: On = None
) -> SolutionOut:
    solution = await get_writable(session, Solution, id, user, on)
    await record_issue(session, user, solution)
    steps = {
        s.id: s for s in await session.scalars(select(Step).where(Step.solution_id == solution.id))
    }
    if solution.id != id:
        # Era heredada y se acaba de copiar: el cliente conoce los ids originales.
        copies = {s.position: s for s in steps.values()}
        originals = await session.scalars(select(Step).where(Step.solution_id == id))
        steps = {s.id: copies[s.position] for s in originals}
    if len(data.step_ids) != len(steps) or set(data.step_ids) != set(steps):
        raise HTTPException(422, "Envía todos los pasos de la solución, sin repetir")
    for position, step_id in enumerate(data.step_ids, 1):
        steps[step_id].position = position
    await session.commit()
    return await solution_detail(session, solution.id)


@router.patch("/steps/{id}")
async def update_step(
    id: Id, data: StepIn, session: SessionDep, user: CurrentUser, on: On = None
) -> StepOut:
    step = await get_writable(session, Step, id, user, on)
    await record_issue(session, user, step)
    step.text = data.text
    await session.commit()
    files = await files_by_parent(session, steps=[step.id])
    return StepOut(
        id=step.id, position=step.position, text=step.text, files=files.get(("step", step.id), [])
    )


@router.delete("/steps/{id}", status_code=204)
async def delete_step(id: Id, session: SessionDep, user: CurrentUser, on: On = None) -> None:
    step = await get_writable(session, Step, id, user, on)
    await record_issue(session, user, step)
    await remove(session, step)
