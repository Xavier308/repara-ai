import asyncio

from sqlalchemy import text

from repara.db import SessionLocal
from repara.jobs import HANDLERS, claim, enqueue, finish
from repara.models import Job
from repara.worker import run_once


async def add(session, kind="ping", **payload) -> Job:
    job = enqueue(session, kind, payload)
    await session.commit()
    return job


async def test_worker_runs_job(session):
    job = await add(session)
    assert await run_once() is True
    await session.refresh(job)
    assert (job.status, job.attempts) == ("done", 1)
    assert await run_once() is False


async def test_two_workers_never_take_the_same_job(session):
    for _ in range(20):
        enqueue(session, "ping")
    await session.commit()

    async def take():
        async with SessionLocal() as s:
            return await claim(s)

    taken = []
    for _ in range(10):
        taken += [j.id for j in await asyncio.gather(take(), take(), take(), take()) if j]
    assert len(taken) == len(set(taken)) == 20


async def test_failure_retries_then_gives_up(session, monkeypatch):
    async def boom(payload):
        raise ValueError("pdf dañado")

    monkeypatch.setitem(HANDLERS, "boom", boom)
    job = await add(session, "boom")
    for attempt in (1, 2, 3):
        assert await run_once() is True
        assert await run_once() is False  # espera antes de reintentar
        await session.refresh(job)
        assert job.attempts == attempt
        assert job.status == ("failed" if attempt == 3 else "pending")
        await session.execute(text("UPDATE jobs SET run_after = now()"))
        await session.commit()
    assert job.error == "ValueError: pdf dañado"


async def test_unknown_kind_is_recorded(session):
    job = await add(session, "nada")
    await run_once()
    await session.refresh(job)
    assert "No hay handler" in job.error


async def test_abandoned_job_is_recovered_and_late_result_ignored(session):
    job = await add(session)
    async with SessionLocal() as s:
        first = await claim(s)
    await session.execute(text("UPDATE jobs SET locked_at = now() - interval '1 hour'"))
    await session.commit()
    async with SessionLocal() as s:
        second = await claim(s)
        assert (second.id, second.attempts) == (first.id, 2)
        await finish(s, first, 1, "tarde")
    await session.refresh(job)
    assert (job.status, job.error) == ("running", None)


async def test_abandoned_job_without_attempts_left_fails(session):
    job = await add(session)
    await session.execute(
        text("UPDATE jobs SET status='running', attempts=3, locked_at=now()-interval '1 hour'")
    )
    await session.commit()
    assert await run_once() is False
    await session.refresh(job)
    assert job.status == "failed"
