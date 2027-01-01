"""Fotos de internet para una máquina, siempre con su crédito.

Salen de la vista previa que publica cada página (`og:image`, la que se ve al compartir un enlace)
y de Wikimedia Commons, que son libres. La persona elige una, y solo entonces se copia al bucket.
Lo que se puede copiar va firmado: el navegador no puede pedir que se descargue otra cosa.
"""

import asyncio
import html
import json
import logging
import re
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urljoin, urlsplit

import jwt
from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select

from repara import storage, web
from repara.access import get_writable
from repara.activity import record
from repara.config import get_settings
from repara.db import SessionDep
from repara.files import file_out, matches_type
from repara.models import File, Machine, User
from repara.schemas import FileOut, Id, PhotoChoice, PhotoOption, PhotoSource, Source
from repara.security import CurrentUser, RateLimit, jwt_secret

log = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api/machines", tags=["archivos"])

COMMONS = "https://commons.wikimedia.org/w/api.php"
MAX_PAGES = 8
MAX_COMMONS = 4
MAX_OPTIONS = 8
MAX_HTML = 600_000  # la vista previa va al principio de la página
TOTAL_SECONDS = 15
VALID = timedelta(days=7)  # lo que puede esperar un borrador sin guardar
TYPES = ("image/jpeg", "image/png", "image/webp")
# Casi nunca son la máquina.
USELESS = re.compile(r"logo|favicon|placeholder|default|avatar|\.(svg|gif)(\?|$)", re.I)
photo_limit = RateLimit(30, 3600)


class _Preview(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.found: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "meta":
            return
        values = dict(attrs)
        name = (values.get("property") or values.get("name") or "").lower()
        if name in ("og:image", "og:image:secure_url", "twitter:image") and values.get("content"):
            self.found.setdefault(name, values["content"] or "")


def preview(page: web.Page) -> str | None:
    """Dirección de la foto que la página enseña al compartirla."""
    parser = _Preview()
    parser.feed(page.body.decode(errors="replace"))
    for name in ("og:image:secure_url", "og:image", "twitter:image"):
        if value := parser.found.get(name, "").strip():
            return urljoin(page.url, value)
    return None


def option(url: str, **source: Any) -> PhotoOption | None:
    """Foto que se puede elegir, con su permiso firmado."""
    if not url.startswith("https://") or USELESS.search(url):
        return None
    try:
        checked = PhotoSource(**source)
        claims = {"aud": "photo", "url": url, "source": checked.model_dump()}
        claims["exp"] = datetime.now(UTC) + VALID
        token = jwt.encode(claims, jwt_secret(), algorithm="HS256")
        return PhotoOption(token=token, url=url, source=checked)
    except ValidationError:
        return None


async def from_page(source: Source) -> PhotoOption | None:
    if source.url.lower().split("?")[0].endswith(".pdf"):
        return None
    page = await asyncio.to_thread(web.fetch, source.url, "text/html", MAX_HTML, cut=True)
    url = preview(page)
    site = (urlsplit(source.url).hostname or "").removeprefix("www.")
    return option(url, page=source.url, credit=site) if url else None


async def from_commons(query: str) -> list[PhotoOption]:
    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrnamespace": 6,
        "gsrlimit": MAX_COMMONS,
        "gsrsearch": f"{query} filetype:bitmap",
        "prop": "imageinfo",
        "iiprop": "url|extmetadata",
        "iiurlwidth": 1200,
    }
    url = f"{COMMONS}?{urlencode(params)}"
    page = await asyncio.to_thread(web.fetch, url, "application/json", 1_000_000)
    found = (json.loads(page.body).get("query") or {}).get("pages") or {}
    options = []
    for item in sorted(found.values(), key=lambda p: p.get("index", 0)):
        info = (item.get("imageinfo") or [{}])[0]
        extra = info.get("extmetadata") or {}

        def text(name: str, extra: dict[str, Any] = extra) -> str:
            value = str((extra.get(name) or {}).get("value") or "")
            return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", value)).split())

        author = text("Artist")[:150]
        terms = text("LicenseUrl")
        options.append(
            option(
                info.get("thumburl") or info.get("url") or "",
                page=info.get("descriptionurl") or "",
                credit=f"{author}, Wikimedia Commons" if author else "Wikimedia Commons",
                license=text("LicenseShortName")[:100] or None,
                license_url=terms if terms.startswith("http") else None,
            )
        )
    return [o for o in options if o]


async def find(query: str, sources: list[Source]) -> list[PhotoOption]:
    """Fotos posibles. Las de páginas que nombran el modelo van primero. Nunca falla."""
    pages = sources[:MAX_PAGES]
    jobs = [asyncio.create_task(from_page(source)) for source in pages]
    commons = asyncio.create_task(from_commons(query))
    await asyncio.wait([*jobs, commons], timeout=TOTAL_SECONDS)

    def result(task: asyncio.Task[Any]) -> Any:
        if not task.done():
            task.cancel()
            return None
        if error := task.exception():
            log.info("sin foto: %s: %s", type(error).__name__, str(error)[:200])
            return None
        return task.result()

    models = [w.lower() for w in re.findall(r"[\w-]+", query) if re.search(r"\d", w)]
    ranked = []
    for source, task in zip(pages, jobs, strict=True):
        if photo := result(task):
            words = f"{source.title} {source.url} {photo.url}".lower()
            ranked.append((not any(m in words for m in models), photo))
    ranked.sort(key=lambda pair: pair[0])
    free = result(commons) or []
    # Se deja sitio a las libres, aunque muchas páginas tengan foto.
    options = [photo for _, photo in ranked][: MAX_OPTIONS - min(len(free), 3)] + free
    return list({o.url: o for o in options}.values())[:MAX_OPTIONS]


def chosen(token: str) -> tuple[str, PhotoSource]:
    try:
        claims = jwt.decode(
            token,
            jwt_secret(),
            algorithms=["HS256"],
            audience="photo",
            options={"require": ["exp", "aud"]},
        )
        return claims["url"], PhotoSource(**claims["source"])
    except (jwt.InvalidTokenError, KeyError, TypeError, ValidationError) as exc:
        raise HTTPException(422, "Esa foto ya no está disponible") from exc


@router.post("/{id}/photos/find", dependencies=[Depends(photo_limit)])
async def find_photos(id: Id, session: SessionDep, user: CurrentUser) -> list[PhotoOption]:
    machine = await get_writable(session, Machine, id, user)
    name = machine.name
    for word in (machine.model, machine.manufacturer):
        if word and word.lower() not in name.lower():
            name = f"{word} {name}"
    sources = [Source(**s) for s in machine.sources]
    await session.commit()  # sin conexión ocupada mientras se busca
    return await find(name, sources)


@router.post("/{id}/photos", status_code=201, dependencies=[Depends(photo_limit)])
async def add_photo(id: Id, data: PhotoChoice, session: SessionDep, user: CurrentUser) -> FileOut:
    """Copia al bucket la foto elegida."""
    await get_writable(session, Machine, id, user)
    await session.commit()
    url, source = chosen(data.token)
    settings = get_settings()
    if not storage.is_configured():
        raise storage.StorageNotConfigured
    try:
        accept = ",".join(TYPES)
        page = await asyncio.to_thread(web.fetch, url, accept, settings.max_image_bytes)
    except web.WebError as exc:
        log.info("no se pudo copiar una foto: %s", exc)
        raise HTTPException(424, "No se pudo copiar la foto") from exc
    mime = next((m for m in TYPES if matches_type(page.body[:16], m)), None)
    if mime is None:
        raise HTTPException(424, "No es una foto que se pueda guardar")

    machine = await get_writable(session, Machine, id, user)
    await session.execute(select(User.id).where(User.id == user.id).with_for_update())
    used = await session.scalar(
        select(func.coalesce(func.sum(File.size), 0)).where(File.owner_id == user.id)
    )
    if used + len(page.body) > settings.max_user_bytes:
        raise HTTPException(413, "Llegaste al límite de espacio de tu cuenta")
    key = f"users/{user.id}/{uuid.uuid4().hex}"
    file = File(
        owner_id=user.id,
        machine_id=machine.id,
        storage_key=key,
        filename=source.credit[:255] or "foto",
        mime=mime,
        size=len(page.body),
        status="ready",
        source=source.model_dump(),
    )
    session.add(file)
    record(session, user, "add_file", machine=machine, subject=file.filename)
    await session.flush()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "foto"
        path.write_bytes(page.body)
        await storage.upload(path, key, mime)
    await session.commit()
    return file_out(file)
