"""Qué puede leer y escribir cada usuario.

- Lee sus máquinas, las de sus equipos y los templates. Lo ajeno y lo inexistente responden
  igual: 404.
- Escribe en sus máquinas, y en las de un equipo si su rol lo permite: el admin y el técnico
  editan, el aprendiz solo ve y pregunta (403). Borrar una máquina del equipo es del admin, o de
  un técnico al que le dio ese permiso.
- Una máquina personalizada (fork) hereda por query los issues
  de su template; al modificar uno heredado se copia primero (copy-on-write).
"""

from fastapi import HTTPException
from sqlalchemy import ColumnElement, Select, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, joinedload, selectinload

from repara.models import Issue, Machine, Membership, Solution, Step, User

Row = Machine | Issue | Solution | Step

WRITERS = ("admin", "technician")

WITH_STEPS = selectinload(Issue.solutions).joinedload(Solution.steps)


def not_found() -> HTTPException:
    return HTTPException(404, "No encontrado")


def forbidden() -> HTTPException:
    return HTTPException(403, "Tu rol en el equipo no lo permite")


def own(user_id: int, *roles: str) -> ColumnElement[bool]:
    """Máquinas propias y de sus equipos; con `roles`, solo donde tiene uno de ellos."""
    teams = select(Membership.org_id).where(Membership.user_id == user_id)
    if roles:
        teams = teams.where(Membership.role.in_(roles))
    return or_(Machine.owner_id == user_id, Machine.org_id.in_(teams))


def readable(user: User) -> ColumnElement[bool]:
    return or_(own(user.id), Machine.is_template)


def writable(user: User) -> ColumnElement[bool]:
    return own(user.id, *WRITERS)


def deletable(user: User) -> ColumnElement[bool]:
    """Máquinas que puede borrar: del equipo, si es admin o un técnico con ese permiso."""
    teams = select(Membership.org_id).where(
        Membership.user_id == user.id,
        or_(
            Membership.role == "admin",
            and_(Membership.role == "technician", Membership.can_delete),
        ),
    )
    return or_(Machine.owner_id == user.id, Machine.org_id.in_(teams))


async def require_role(session: AsyncSession, org_id: int, user: User, *roles: str) -> str:
    """Rol del usuario en el equipo. 404 si no es miembro y 403 si su rol no está en `roles`."""
    role = await session.scalar(
        select(Membership.role).where(Membership.org_id == org_id, Membership.user_id == user.id)
    )
    if role is None:
        raise not_found()
    if roles and role not in roles:
        raise forbidden()
    return role


def visible_issue(machine_id: object, template_id: object) -> ColumnElement[bool]:
    """Issues propios de la máquina más los del template que no ha reemplazado ni ocultado."""
    override = aliased(Issue)
    replaced = (
        select(override.id)
        .where(override.machine_id == machine_id, override.overrides_issue_id == Issue.id)
        .correlate(Issue, Machine)
        .exists()
    )
    return or_(
        and_(Issue.machine_id == machine_id, Issue.hidden.is_(False)),
        and_(Issue.machine_id == template_id, ~replaced),
    )


async def machine_issues(session: AsyncSession, machine: Machine) -> list[Issue]:
    rows = await session.scalars(
        select(Issue)
        .where(visible_issue(machine.id, machine.forked_from_id))
        # Una copia ocupa el lugar del original.
        .order_by(func.coalesce(Issue.overrides_issue_id, Issue.id))
        .options(WITH_STEPS)
    )
    return list(rows)


def join_machine(model: type[Row]) -> Select:
    query = select(model)
    if model is Step:
        query = query.join(Solution, Step.solution_id == Solution.id)
    if model in (Step, Solution):
        query = query.join(Issue, Solution.issue_id == Issue.id)
    if model is not Machine:
        query = query.join(Machine, Issue.machine_id == Machine.id).where(Issue.hidden.is_(False))
    return query


async def get_writable[M: Row](
    session: AsyncSession, model: type[M], id: int, user: User, on: int | None = None
) -> M:
    """Fila lista para modificar, bloqueada hasta el commit.

    Si es de un template que el usuario personalizó, devuelve la copia en su máquina, que
    puede tener otro id: hay que seguir con la fila devuelta y no con `id`. Como el mismo
    template puede estar personalizado para él y para un equipo, `on` dice en qué máquina.
    """
    query = join_machine(model).where(model.id == id)
    row = await session.scalar(query.where(writable(user)).with_for_update(of=model))
    if row is not None:
        return row
    if await session.scalar(query.where(own(user.id))) is not None:
        raise forbidden()

    inherited = query.where(Machine.is_template)
    if model is Machine:
        if await session.scalar(inherited) is not None:
            raise HTTPException(403, "Los templates son de solo lectura: personalízalo primero")
        raise not_found()
    found = (await session.execute(inherited.with_only_columns(Issue.id, Machine.id))).first()
    if found is None:
        raise not_found()
    issue_id, template_id = found

    # El bloqueo de la máquina evita que dos ediciones simultáneas creen dos copias.
    mine = select(Machine).where(writable(user), Machine.forked_from_id == template_id)
    if on is not None:
        mine = mine.where(Machine.id == on)
    forks = (await session.scalars(mine.with_for_update())).all()
    if not forks:
        raise HTTPException(403, "Los templates son de solo lectura: personalízalo primero")
    if len(forks) > 1:
        raise HTTPException(409, "Está en varias de tus máquinas: indica cuál con machine_id")
    fork = forks[0]
    override = await session.scalar(
        select(Issue).where(Issue.machine_id == fork.id, Issue.overrides_issue_id == issue_id)
    )
    if override is not None:
        if override.hidden:
            raise not_found()
        if model is Issue:
            return override
        # El id es del original y ya hay una copia, que pudo cambiar: no hay equivalencia segura.
        raise HTTPException(409, "Este issue cambió. Recarga la página")
    return (await _copy_issue(session, issue_id, fork, user))[model, id]


async def _copy_issue(
    session: AsyncSession, issue_id: int, fork: Machine, user: User
) -> dict[tuple[type[Row], int], Row]:
    """Copia el issue con sus soluciones y pasos. Devuelve cada copia según su original."""
    original = await session.scalar(select(Issue).where(Issue.id == issue_id).options(WITH_STEPS))
    if original is None:  # lo quitó una actualización de los templates
        raise not_found()
    copies: dict[tuple[type[Row], int], Row] = {}
    issue = Issue(
        machine_id=fork.id,
        created_by=user.id,
        overrides_issue_id=original.id,
        title=original.title,
        description=original.description,
        keywords=list(original.keywords),
        solutions=[],
    )
    copies[Issue, original.id] = issue
    for s in original.solutions:
        solution = Solution(
            title=s.title,
            description=s.description,
            difficulty=s.difficulty,
            est_time=s.est_time,
            steps=[],
        )
        copies[Solution, s.id] = solution
        issue.solutions.append(solution)
        for p in s.steps:
            step = Step(position=p.position, text=p.text)
            copies[Step, p.id] = step
            solution.steps.append(step)
    session.add(issue)
    await session.flush()
    return copies


async def readable_issue(session: AsyncSession, id: int, user: User) -> Issue:
    issue = await session.scalar(
        join_machine(Issue)
        .where(Issue.id == id, readable(user))
        .options(WITH_STEPS)
        .execution_options(populate_existing=True)
    )
    if issue is None:
        raise not_found()
    return issue


async def readable_solution(session: AsyncSession, id: int) -> Solution:
    solution = await session.scalar(
        select(Solution)
        .where(Solution.id == id)
        .options(joinedload(Solution.steps))
        .execution_options(populate_existing=True)
    )
    if solution is None:  # borrada por otra petición
        raise not_found()
    return solution
