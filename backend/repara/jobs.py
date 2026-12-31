"""Cola de trabajos sobre Postgres (sin Redis).

Varios workers pueden correr a la vez: `FOR UPDATE SKIP LOCKED` garantiza que dos
no tomen el mismo job. La entrega es "al menos una vez": si un worker muere, el job
se recupera tras LOCK_TIMEOUT, así que los handlers deben ser idempotentes.
"""

from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

from sqlalchemy import and_, case, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from repara.models import Job

Handler = Callable[[dict[str, Any]], Awaitable[None]]
HANDLERS: dict[str, Handler] = {}

LOCK_TIMEOUT = timedelta(minutes=30)
RETRY_BASE = timedelta(seconds=30)
RECHECK = timedelta(minutes=1)


def handler(kind: str) -> Callable[[Handler], Handler]:
    def register(fn: Handler) -> Handler:
        HANDLERS[kind] = fn
        return fn

    return register


def enqueue(
    session: AsyncSession,
    kind: str,
    payload: dict[str, Any] | None = None,
    delay: timedelta | None = None,
    priority: int = 0,
) -> Job:
    """Añade el job a la transacción actual; se encola cuando el llamador hace commit."""
    job = Job(kind=kind, payload=payload or {}, priority=priority)
    if delay:
        job.run_after = func.now() + delay
    session.add(job)
    return job


async def claim(session: AsyncSession) -> Job | None:
    abandoned = and_(Job.status == "running", Job.locked_at < func.now() - LOCK_TIMEOUT)
    await session.execute(
        update(Job)
        .where(abandoned, Job.attempts >= Job.max_attempts)
        .values(status="failed", error="El worker se detuvo antes de terminar", locked_at=None)
    )
    job = await session.scalar(
        select(Job)
        .where(or_(and_(Job.status == "pending", Job.run_after <= func.now()), abandoned))
        .order_by(Job.priority, Job.run_after, Job.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job:
        job.status = "running"
        job.attempts += 1
        job.locked_at = func.now()
    await session.commit()
    if job:
        await session.refresh(job)
    return job


async def seconds_to_next(session: AsyncSession) -> float | None:
    """Segundos hasta que haya que revisar la cola, o None si no queda nada pendiente."""
    # Lo que está corriendo es de otro proceso (dos versiones durante un deploy) y puede
    # soltarlo al apagarse.
    recheck = func.least(Job.locked_at + LOCK_TIMEOUT, func.now() + RECHECK)
    due = case((Job.status == "running", recheck), else_=Job.run_after)
    seconds = await session.scalar(
        select(func.extract("epoch", func.min(due) - func.now())).where(
            Job.status.in_(["pending", "running"])
        )
    )
    return None if seconds is None else max(1.0, float(seconds))


async def finish(session: AsyncSession, job: Job, attempt: int, error: str | None) -> None:
    values: dict[str, Any] = {"locked_at": None, "error": error}
    if error is None:
        values["status"] = "done"
    elif attempt >= job.max_attempts:
        values["status"] = "failed"
    else:
        values["status"] = "pending"
        values["run_after"] = func.now() + RETRY_BASE * 2 ** (attempt - 1)
    # Si otro worker ya recuperó el job, `attempts` cambió y este resultado se descarta.
    await session.execute(
        update(Job)
        .where(Job.id == job.id, Job.status == "running", Job.attempts == attempt)
        .values(**values)
        .execution_options(synchronize_session=False)
    )
    await session.commit()


async def release(session: AsyncSession, job: Job, attempt: int) -> None:
    """Devuelve a la cola un job interrumpido, sin gastarle un intento."""
    await session.execute(
        update(Job)
        .where(Job.id == job.id, Job.status == "running", Job.attempts == attempt)
        .values(status="pending", attempts=attempt - 1, locked_at=None)
        .execution_options(synchronize_session=False)
    )
    await session.commit()


@handler("ping")
async def ping(payload: dict[str, Any]) -> None:
    """Job de prueba para verificar que el worker está vivo."""
