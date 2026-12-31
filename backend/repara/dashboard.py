"""Panel: lo que necesita atención y cómo van las máquinas.

Una reparación sigue abierta hasta que se registra otra, resuelta, de la misma falla. Si no decía
qué falla era, la cierra cualquier otra resuelta de esa máquina.
"""

from collections import Counter
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Query
from sqlalchemy import ColumnElement, and_, case, func, literal, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import aliased

from repara.access import WRITERS, not_found, own
from repara.assistant import zone
from repara.db import SessionDep
from repara.models import Machine, Membership, Repair, Signoff, TrainingItem, User
from repara.schemas import (
    BIGINT_MAX,
    Dashboard,
    OpenRepair,
    Recent,
    Recurring,
    Slowest,
    TrainingDue,
    Week,
    text_type,
)
from repara.security import CurrentUser

router = APIRouter(prefix="/api", tags=["panel"])

WEEKS = 12
MONTH = timedelta(days=30)
TOP = 5
SHOWN = 6  # de cada lista de pendientes
MAX_ROWS = 5_000  # registros de 12 semanas que se leen


def title(row: Any) -> str:
    return row.issue_title or row.summary


@router.get("/dashboard")
async def dashboard(
    session: SessionDep,
    user: CurrentUser,
    org_id: Annotated[int | None, Query(ge=1, le=BIGINT_MAX)] = None,
    mine: bool = False,
    timezone: Annotated[text_type(64), Query()] = "UTC",
) -> Dashboard:
    """De todo lo suyo, solo de sus máquinas (`mine`) o de un equipo."""
    scope: list[ColumnElement[bool]] = [own(user.id)]
    if org_id is not None:
        scope.append(Machine.org_id == org_id)
    elif mine:
        scope.append(Machine.owner_id == user.id)

    member = select(Membership.role).where(
        Membership.org_id == org_id, Membership.user_id == user.id
    )
    machines, role = (
        await session.execute(
            select(
                select(func.count()).select_from(Machine).where(*scope).scalar_subquery(),
                member.scalar_subquery() if org_id is not None else literal("admin"),
            )
        )
    ).one()
    if role is None:
        raise not_found()

    tz = zone(timezone)
    now = datetime.now(UTC)
    today = now.astimezone(tz).date()
    monday = today - timedelta(days=today.weekday())
    first = monday - timedelta(weeks=WEEKS - 1)
    since = datetime(first.year, first.month, first.day, tzinfo=tz)
    columns = (
        Repair.id,
        Repair.machine_id,
        Machine.name,
        Repair.issue_title,
        func.left(Repair.summary, 120).label("summary"),
        Repair.done_at,
    )
    rows = (
        await session.execute(
            select(*columns, Repair.kind, Repair.resolved, Repair.minutes, Repair.signed_name)
            .join(Machine, Repair.machine_id == Machine.id)
            .where(*scope, Repair.done_at >= since)
            .order_by(Repair.done_at.desc(), Repair.id.desc())
            .limit(MAX_ROWS)
        )
    ).all()

    later = aliased(Repair)
    closed = (
        select(later.id)
        .where(
            later.machine_id == Repair.machine_id,
            later.resolved,
            or_(
                later.done_at > Repair.done_at,
                and_(later.done_at == Repair.done_at, later.id > Repair.id),
            ),
            or_(
                Repair.issue_title.is_(None),
                later.issue_id == Repair.issue_id,
                later.issue_title == Repair.issue_title,
            ),
        )
        .correlate(Repair)
        .exists()
    )
    # De una falla que sigue abierta solo cuenta el último registro.
    pending = (
        select(*columns, func.count().over().label("total"))
        .join(Machine, Repair.machine_id == Machine.id)
        .where(
            *scope,
            ~Repair.resolved,
            ~closed,
            ~select(later.id)
            .where(
                later.machine_id == Repair.machine_id,
                ~later.resolved,
                later.issue_title == Repair.issue_title,
                or_(
                    later.done_at > Repair.done_at,
                    and_(later.done_at == Repair.done_at, later.id > Repair.id),
                ),
            )
            .correlate(Repair)
            .exists(),
        )
        .order_by(Repair.done_at, Repair.id)
        .limit(SHOWN)
    )
    still_open = (await session.execute(pending)).all()

    weeks = Counter()
    issues: dict[tuple[int, str], list[Any]] = {}
    time: dict[int, list[Any]] = {}
    entries = before = minutes = 0
    for row in rows:
        day = row.done_at.astimezone(tz).date()
        weeks[day - timedelta(days=day.weekday()), row.kind] += 1
        if row.done_at > now - MONTH:
            entries += 1
            minutes += row.minutes or 0
        elif row.done_at > now - 2 * MONTH:
            before += 1
        if row.issue_title and row.kind == "repair":
            issues.setdefault((row.machine_id, row.issue_title), []).append(row)
        if row.minutes:
            time.setdefault(row.machine_id, []).append(row)
    repeated = sorted((g for g in issues.values() if len(g) > 1), key=len, reverse=True)
    slowest = sorted(time.values(), key=lambda g: sum(r.minutes for r in g), reverse=True)

    def week(start: date) -> Week:
        return Week(
            start=start,
            repairs=weeks[start, "repair"],
            maintenance=weeks[start, "maintenance"],
        )

    return Dashboard(
        machines=machines,
        entries=entries,
        entries_before=before,
        minutes=minutes,
        open_total=still_open[0].total if still_open else 0,
        open=[
            OpenRepair(
                id=r.id,
                machine_id=r.machine_id,
                machine_name=r.name,
                title=title(r),
                done_at=r.done_at,
            )
            for r in still_open
        ],
        training=await training_due(session, user, scope),
        weeks=[week(first + timedelta(weeks=n)) for n in range(WEEKS)],
        recurring=[
            Recurring(
                machine_id=g[0].machine_id,
                machine_name=g[0].name,
                title=g[0].issue_title,
                times=len(g),
                last_at=g[0].done_at,
            )
            for g in repeated[:TOP]
        ],
        slowest=[
            Slowest(
                machine_id=g[0].machine_id,
                machine_name=g[0].name,
                minutes=sum(r.minutes for r in g),
                entries=len(g),
            )
            for g in slowest[:TOP]
        ],
        recent=[
            Recent(
                id=r.id,
                machine_id=r.machine_id,
                machine_name=r.name,
                title=title(r),
                kind=r.kind,
                resolved=r.resolved,
                signed_name=r.signed_name,
                done_at=r.done_at,
            )
            for r in rows[:TOP]
        ],
    )


async def training_due(
    session: SessionDep, user: User, scope: list[ColumnElement[bool]]
) -> list[TrainingDue]:
    """Entrenamientos vencidos o por vencer. Un aprendiz solo ve los suyos."""
    signs = select(Membership.org_id).where(
        Membership.user_id == user.id, Membership.role.in_(WRITERS)
    )
    last = (
        select(
            Signoff.machine_id,
            Signoff.trainee_id,
            (Signoff.created_at + func.make_interval(0, Machine.training_months)).label("expires"),
        )
        .ext(distinct_on(Signoff.trainee_id, Signoff.item_id))
        .join(Machine, Signoff.machine_id == Machine.id)
        .join(TrainingItem, Signoff.item_id == TrainingItem.id)
        .where(
            *scope,
            Machine.training_months.is_not(None),
            or_(Signoff.trainee_id == user.id, Machine.org_id.in_(signs)),
        )
        .order_by(Signoff.trainee_id, Signoff.item_id, Signoff.id.desc())
        .subquery()
    )
    expired = func.count(case((last.c.expires <= func.now(), 1)))
    soon = func.count(case((last.c.expires > func.now(), 1)))
    rows = await session.execute(
        select(Machine.id, Machine.name, User, expired, soon)
        .select_from(last)
        .join(Machine, last.c.machine_id == Machine.id)
        .join(User, last.c.trainee_id == User.id)
        # Quien ya no está en el equipo no tiene nada que renovar.
        .join(Membership, and_(Membership.org_id == Machine.org_id, Membership.user_id == User.id))
        .where(last.c.expires <= func.now() + MONTH)
        .group_by(Machine.id, User.id)
        .order_by(expired.desc(), soon.desc(), Machine.id, User.id)
        .limit(SHOWN)
    )
    return [
        TrainingDue(
            machine_id=id,
            machine_name=name,
            user_id=person.id,
            person=person.name or person.email or "",
            is_me=person.id == user.id,
            expired=n,
            soon=m,
        )
        for id, name, person, n, m in rows
    ]
