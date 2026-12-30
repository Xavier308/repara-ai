from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from repara import auth, files, machines
from repara.config import get_settings
from repara.db import SessionDep, engine
from repara.security import jwt_secret
from repara.storage import StorageNotConfigured


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    jwt_secret()  # falla al arrancar, no en el primer login
    yield
    await engine.dispose()


app = FastAPI(
    title="Repara AI",
    version="0.2.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)


for module in (auth, machines, files):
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


@app.get("/{path:path}", include_in_schema=False)
async def frontend(path: str) -> FileResponse:
    """Sirve el build de React; las rutas del router caen en index.html."""
    root: Path = get_settings().static_dir.resolve()
    if path == "api" or path.startswith(("api/", "assets/")) and not (root / path).is_file():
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
