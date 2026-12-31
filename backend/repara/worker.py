"""Trabajos en segundo plano, dentro del proceso web.

Railway duerme el servicio cuando deja de enviar tráfico, y una conexión abierta a Postgres
ya cuenta como tráfico. Por eso aquí no hay consultas periódicas: la cola se revisa al
arrancar, después de cada petición que pudo encolar algo y cuando vence un job programado.
Tras un rato sin uso se cierran las conexiones. Si el servicio se duerme con jobs
programados, se ejecutan al despertar.
"""

import asyncio
import logging
import time
from contextlib import suppress

from sqlalchemy import text

import repara.documents  # noqa: F401  registra el que lee manuales
import repara.evaluation  # noqa: F401  registra la que mide al asistente
import repara.files  # noqa: F401  registra los handlers de archivos
import repara.manuals  # noqa: F401  registra el que importa manuales
import repara.notices  # noqa: F401  registra el aviso de manual listo
import repara.search  # noqa: F401  registra el que calcula los vectores
import repara.sections  # noqa: F401  registra el que hace su índice
from repara import embeddings
from repara.db import SessionLocal, engine
from repara.jobs import HANDLERS, claim, finish, release, seconds_to_next

log = logging.getLogger("uvicorn.error")

IDLE_SECONDS = 60.0
MAX_RETRY_SECONDS = 300.0


async def run_once() -> bool:
    """Procesa un job. Devuelve False si no hay ninguno listo."""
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
        except asyncio.CancelledError:  # la app se apaga: que lo siga la próxima
            async with SessionLocal() as session:
                await release(session, job, job.attempts)
            raise
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"

    async with SessionLocal() as session:
        await finish(session, job, job.attempts, error)
    if error:
        log.error("job %s (%s) falló, intento %s: %s", job.id, job.kind, job.attempts, error)
    else:
        log.info("job %s (%s) terminado", job.id, job.kind)
    return True


class Worker:
    def __init__(self) -> None:
        self._wake = asyncio.Event()
        self._stopping = False
        self._check_at: float | None = 0.0  # cuándo revisar la cola; None = no hace falta
        self._close_at: float | None = None  # cuándo cerrar las conexiones; None = cerradas
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop())

    async def stop(self, max_seconds: float = 8.0) -> None:
        """Deja terminar el job en curso; si tarda demasiado, se recupera más tarde."""
        self._stopping = True
        self._wake.set()
        if self._task:
            with suppress(TimeoutError, asyncio.CancelledError):
                await asyncio.wait_for(self._task, max_seconds)

    def touch(self, *, may_have_jobs: bool) -> None:
        """Avisa de que se usó la base de datos."""
        was_closed = self._close_at is None
        self._close_at = time.monotonic() + IDLE_SECONDS
        if may_have_jobs:
            self._check_at = 0.0
        if may_have_jobs or was_closed:
            self._wake.set()

    async def _loop(self) -> None:
        failures = 0
        while not self._stopping:
            self._wake.clear()
            now = time.monotonic()
            if self._check_at is not None and self._check_at <= now:
                self._check_at = None
                try:
                    while not self._stopping and await run_once():
                        pass
                    async with SessionLocal() as session:
                        due = await seconds_to_next(session)
                    failures = 0
                except Exception as exc:
                    due = min(5.0 * 2**failures, MAX_RETRY_SECONDS)
                    failures += 1
                    log.warning("cola no disponible (%s), reintento en %ss", exc, due)
                now = time.monotonic()
                # Una petición pudo pedir otra revisión mientras tanto: esa va primero.
                if due is not None and self._check_at is None:
                    self._check_at = now + due
                self._close_at = now + IDLE_SECONDS
            elif self._close_at is not None and self._close_at <= now:
                self._close_at = None
                await engine.dispose()
                embeddings.unload()  # si el servicio no se duerme, que al menos libere memoria

            pending = [t for t in (self._check_at, self._close_at) if t is not None]
            timeout = max(0.0, min(pending) - time.monotonic()) if pending else None
            with suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), timeout)


async def wait_for_database(seconds: float = 30.0) -> None:
    """Postgres también puede estar dormido: la primera conexión lo despierta."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            async with asyncio.timeout(10), engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
            return
        except Exception as exc:
            if time.monotonic() >= deadline:
                log.warning("Postgres no responde (%s); la API arranca igual", type(exc).__name__)
                return
            await asyncio.sleep(1)
