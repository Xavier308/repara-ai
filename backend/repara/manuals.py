"""Copia al bucket los manuales de los templates.

Pesan demasiado para ir en el repositorio: el seed encola un job que los descarga de su
origen la primera vez. Si falla, el siguiente deploy lo vuelve a encolar.

Uno sin `url` sale de un archivo ya subido a la app, reconocido por su `sha256`: al
subirlo (`offer`) o en el siguiente deploy.
"""

import asyncio
import hashlib
import json
import logging
import tempfile
import urllib.request
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from repara import storage
from repara.db import SessionLocal
from repara.documents import enqueue_reading
from repara.jobs import enqueue, handler
from repara.models import Document, File, Job, Machine

log = logging.getLogger("uvicorn.error")

DATA = Path(__file__).parent / "seed" / "templates.json"
MAX_BYTES = 80 * 1024 * 1024
TIMEOUT = 60


def manual_key(manual: dict[str, Any]) -> str:
    if manual["url"] is None:
        return f"manuals/{manual['sha256'][:32]}.pdf"
    return f"manuals/{hashlib.sha256(manual['url'].encode()).hexdigest()[:32]}.pdf"


async def enqueue_manual(session: AsyncSession, machine: Machine, manual: dict[str, Any]) -> None:
    """Encola la copia salvo que ya esté hecha o en camino."""
    if not storage.is_configured():
        return
    payload = {"machine_id": machine.id, **manual}
    done = select(File.id).where(File.storage_key == manual_key(manual))
    queued = select(Job.id).where(
        Job.kind == "import_manual",
        Job.status.in_(["pending", "running"]),
        Job.payload == payload,
    )
    if await session.scalar(done) is None and await session.scalar(queued) is None:
        enqueue(session, "import_manual", payload)


@lru_cache
def _awaited() -> dict[str, tuple[str, dict[str, Any]]]:
    """Manuales de ejemplo que esperan a que alguien los suba, por su huella."""
    return {
        manual["sha256"]: (template["key"], manual)
        for template in json.loads(DATA.read_text(encoding="utf-8"))
        for manual in template["manuals"]
        if manual["url"] is None
    }


async def offer(session: AsyncSession, sha256: str) -> None:
    """Alguien subió este PDF: si un ejemplo lo esperaba, no hace falta otro deploy."""
    if sha256 not in _awaited():
        return
    key, manual = _awaited()[sha256]
    machine = await session.scalar(select(Machine).where(Machine.seed_key == key))
    if machine is not None:
        await enqueue_manual(session, machine, manual)


def _download(url: str, target: Path, sha256: str | None) -> int:
    request = urllib.request.Request(url, headers={"User-Agent": "repara-ai"})
    digest, size, head = hashlib.sha256(), 0, b""
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response, target.open("wb") as out:
        while chunk := response.read(1024 * 1024):
            head = head or chunk[:5]
            size += len(chunk)
            if size > MAX_BYTES:
                raise ValueError("El manual pesa demasiado")
            digest.update(chunk)
            out.write(chunk)
    if head != b"%PDF-":
        raise ValueError("La descarga no es un PDF")
    if sha256 and digest.hexdigest() != sha256:
        raise ValueError("El manual descargado no es el esperado")
    return size


async def _from_origin(payload: dict[str, Any], key: str) -> int:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "manual.pdf"
        size = await asyncio.to_thread(_download, payload["url"], path, payload["sha256"])
        await storage.upload(path, key, "application/pdf")
    return size


async def _from_uploads(sha256: str, key: str) -> int | None:
    """Copia dentro del bucket el archivo que subió un usuario. Devuelve su tamaño."""
    async with SessionLocal() as session:
        found = (
            await session.execute(
                select(File.storage_key, File.size)
                .join(Document, Document.file_id == File.id)
                .where(Document.sha256 == sha256, File.status == "ready")
                .order_by(File.id)
                .limit(1)
            )
        ).first()
    if found is None:
        return None
    await storage.copy(found.storage_key, key)
    return found.size


@handler("import_manual")
async def import_manual(payload: dict[str, Any]) -> None:
    key = manual_key(payload)
    if payload["url"] is None:
        size = await _from_uploads(payload["sha256"], key)
        if size is None:
            log.warning("nadie ha subido el manual %s", payload["filename"])
            return
    else:
        size = await _from_origin(payload, key)
    async with SessionLocal() as session:
        machine = await session.get(Machine, payload["machine_id"])
        if machine is None:
            await storage.delete(key)
            return
        file_id = await session.scalar(
            insert(File)
            .values(
                machine_id=machine.id,
                storage_key=key,
                filename=payload["filename"],
                mime="application/pdf",
                size=size,
                status="ready",
            )
            .on_conflict_do_nothing(index_elements=["storage_key"])
            .returning(File.id)
        )
        if file_id is not None:
            await enqueue_reading(session, file_id)
        await session.commit()
    log.info("manual listo: %s", payload["filename"])
