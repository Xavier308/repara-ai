"""Proceso worker: `python -m repara.worker`."""

import asyncio
import logging
import signal
from contextlib import suppress

import repara.files  # noqa: F401  registra los handlers de archivos
from repara.config import get_settings
from repara.db import SessionLocal, engine
from repara.jobs import HANDLERS, claim, finish

log = logging.getLogger("repara.worker")


async def run_once() -> bool:
    """Procesa un job. Devuelve False si la cola está vacía."""
    async with SessionLocal() as session:
        job = await claim(session)
    if job is None:
        return False

    error = None
    run = HANDLERS.get(job.kind)
    if run is None:
        error = f"No hay handler para '{job.kind}'"
    else:
        try:
            await run(job.payload)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"

    async with SessionLocal() as session:
        await finish(session, job, job.attempts, error)
    if error:
        log.error("job %s (%s) falló, intento %s: %s", job.id, job.kind, job.attempts, error)
    else:
        log.info("job %s (%s) terminado", job.id, job.kind)
    return True


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)

    log.info("worker listo")
    while not stop.is_set():
        try:
            busy = await run_once()
        except Exception as exc:
            # Postgres reiniciando o migraciones aún sin aplicar: se reintenta.
            log.warning("cola no disponible: %s", type(exc).__name__)
            busy = False
        if not busy:
            with suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), get_settings().worker_poll_seconds)

    await engine.dispose()
    log.info("worker detenido")


if __name__ == "__main__":
    asyncio.run(main())
