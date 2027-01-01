import logging
import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from repara import (
    activity,
    assistant,
    auth,
    dashboard,
    demo,
    documents,
    evaluation,
    files,
    machines,
    orgs,
    photos,
    quiz,
    repairs,
    research,
    search,
    sections,
    training,
    voice,
)
from repara.config import get_settings
from repara.db import SessionDep, engine
from repara.security import jwt_secret
from repara.storage import MEDIA_DIR, StorageNotConfigured
from repara.worker import Worker, wait_for_database


def info_to_stdout() -> None:
    """Uvicorn manda todo a stderr, y Railway marca como error lo que llega por ahí."""
    logger = logging.getLogger("uvicorn")
    for original in list(logger.handlers):
        if getattr(original, "stream", None) is not sys.stderr:
            continue
        normal = logging.StreamHandler(sys.stdout)
        normal.setFormatter(original.formatter)
        normal.addFilter(lambda record: record.levelno < logging.WARNING)
        original.setLevel(logging.WARNING)
        logger.addHandler(normal)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    info_to_stdout()
    jwt_secret()  # falla al arrancar, no en el primer login
    await wait_for_database()
    app.state.worker = Worker()
    app.state.worker.start()
    yield
    await app.state.worker.stop()
    app.state.worker = None
    await engine.dispose()


app = FastAPI(
    title="Repara AI",
    version="0.2.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)


@app.middleware("http")
async def notify_worker(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    worker = getattr(app.state, "worker", None)
    if worker and request.url.path.startswith("/api/"):
        worker.touch(may_have_jobs=request.method not in ("GET", "HEAD", "OPTIONS"))
    return response


for module in (
    auth,
    demo,
    dashboard,
    orgs,
    activity,
    machines,
    photos,
    repairs,
    research,
    training,
    quiz,
    files,
    documents,
    sections,
    search,
    assistant,
    voice,
    evaluation,
):
    app.include_router(module.router)


@app.exception_handler(StorageNotConfigured)
async def storage_not_configured(request: Request, exc: StorageNotConfigured) -> JSONResponse:
    return JSONResponse({"detail": "El almacenamiento de archivos no está configurado"}, 503)


class Health(BaseModel):
    status: str
    version: str
    extensions: list[str]


@app.get("/api/health")
async def health(session: SessionDep) -> Health:
    try:
        rows = await session.scalars(
            text(
                "SELECT extname FROM pg_extension"
                " WHERE extname IN ('vector', 'pg_trgm') ORDER BY extname"
            )
        )
        extensions = list(rows)
    except (SQLAlchemyError, OSError) as exc:
        raise HTTPException(503, "Base de datos no disponible") from exc
    return Health(status="ok", version=app.version, extensions=extensions)


@app.get("/media/{name}", include_in_schema=False)
async def template_photo(name: str) -> FileResponse:
    path = MEDIA_DIR / name
    if path.parent != MEDIA_DIR or not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, headers={"Cache-Control": "public, max-age=86400"})


@app.get("/{path:path}", include_in_schema=False)
async def frontend(path: str) -> FileResponse:
    """Sirve el build de React; las rutas del router caen en index.html."""
    root: Path = get_settings().static_dir.resolve()
    if (
        path == "api"
        or path.startswith(("api/", "assets/", "media/"))
        and not (root / path).is_file()
    ):
        raise HTTPException(404)
    target = (root / path).resolve()
    if path and target.is_relative_to(root) and target.is_file():
        immutable = path.startswith("assets/")  # Vite pone un hash en el nombre
        cache = "public, max-age=31536000, immutable" if immutable else "no-cache"
        return FileResponse(target, headers={"Cache-Control": cache})
    index = root / "index.html"
    if not index.is_file():
        raise HTTPException(404, "Frontend sin compilar")
    return FileResponse(index, headers={"Cache-Control": "no-cache"})
