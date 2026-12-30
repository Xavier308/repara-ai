import asyncio

import pytest
from sqlalchemy import text

from repara import worker as module
from repara.db import SessionLocal, engine
from repara.jobs import HANDLERS, enqueue, seconds_to_next
from repara.worker import Worker


async def until(check, seconds=5.0):
    async with asyncio.timeout(seconds):
        while not await check():  # noqa: ASYNC110
            await asyncio.sleep(0.02)


@pytest.fixture
async def worker(session):
    w = Worker()
    yield w
    await w.stop()


async def add(session, kind="ping", **kwargs):
    job = enqueue(session, kind, **kwargs)
    await session.commit()

    async def done():
        await session.refresh(job)
        await session.commit()
        return job.status == "done"

    return done


async def test_runs_pending_jobs_on_start_and_when_notified(session, worker):
    first = await add(session)
    worker.start()
    await until(first)
    second = await add(session)
    worker.touch(may_have_jobs=True)
    await until(second)


async def test_runs_scheduled_jobs_when_due(session, worker, monkeypatch):
    from datetime import timedelta

    done = await add(session, delay=timedelta(seconds=1.5))
    async with SessionLocal() as s:
        assert 1.0 <= await seconds_to_next(s) <= 1.5
    worker.start()
    await asyncio.sleep(0.5)
    assert not await done()
    await until(done)


async def test_goes_quiet_when_idle(session, worker, monkeypatch, count_queries):
    """Sin uso no hay consultas ni conexiones: es lo que permite que Railway lo duerma."""
    monkeypatch.setattr(module, "IDLE_SECONDS", 0.3)
    await session.close()
    worker.start()

    async def closed():
        idle = worker._close_at is None and worker._check_at is None
        return idle and engine.pool.checkedin() == 0

    await until(closed)
    with count_queries() as seen:
        await asyncio.sleep(1)
    assert seen == []

    async with SessionLocal() as s:  # al volver a usarse, funciona y se vuelve a cerrar
        await s.execute(text("SELECT 1"))
    assert engine.pool.checkedin() == 1
    worker.touch(may_have_jobs=False)
    await until(closed)


async def test_recovers_when_database_was_down(session, worker, monkeypatch):
    done = await add(session)
    real, calls = module.run_once, 0

    async def flaky():
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ConnectionRefusedError
        return await real()

    monkeypatch.setattr(module, "run_once", flaky)
    worker.start()
    await until(lambda: asyncio.sleep(0, calls == 1))
    worker.touch(may_have_jobs=True)
    await until(done)


async def test_stop_lets_the_current_job_finish(session, worker, monkeypatch):
    started = asyncio.Event()

    async def slow(payload):
        started.set()
        await asyncio.sleep(0.3)

    monkeypatch.setitem(HANDLERS, "slow", slow)
    done = await add(session, "slow")
    worker.start()
    await started.wait()
    await worker.stop()
    assert await done()


async def test_api_wakes_the_worker(client, session):
    from repara.main import app, lifespan

    async with lifespan(app):
        token = (await client.post("/api/auth/guest")).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        await asyncio.sleep(0.3)
        done = await add(session)  # nadie avisa: sigue pendiente
        await asyncio.sleep(0.3)
        assert not await done()
        await client.post("/api/machines", json={"name": "a", "model": "b"}, headers=headers)
        await until(done)
