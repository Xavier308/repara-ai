"""Lee un PDF: `python -m repara.pdf text|ocr|photo <archivo> [página]`.

Corre siempre en otro proceso (ver `run`): los PDF los suben los usuarios y las librerías que
los abren están en C. Si uno las rompe o pide demasiada memoria, la app sigue en pie, y al
terminar toda la memoria vuelve al sistema. Por eso aquí no se importa la configuración.
"""

import asyncio
import json
import os
import re
import resource
import shutil
import signal
import subprocess
import sys
from contextlib import suppress
from pathlib import Path
from typing import Any, NamedTuple

MAX_PAGES = 2000
MAX_CHARS = 50_000  # por página
MAX_OUTLINE = 1500
OUTLINE_LEVELS = 3
MAX_MEMORY = 1024**3
OCR_DPI = 300
OCR_MAX_SIDE = 4000  # píxeles: una página puede declarar cualquier tamaño

LINE_HYPHEN = re.compile(r"[\x02\ufffe]\s*")  # así marca pdfium una palabra partida
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\ufffe\uffff\ud800-\udfff]")


class Contents(NamedTuple):
    pages: list[str]
    outline: list[tuple[int, str, int]]  # marcadores del PDF: nivel (desde 1), título y página


class Unreadable(Exception):
    """El PDF no se puede leer y reintentar no sirve. `code` llega a la pantalla."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def clean(text: str) -> str:
    text = LINE_HYPHEN.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
    lines = (" ".join(line.split()) for line in CONTROL.sub("", text).split("\n"))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()[:MAX_CHARS]


# Un PDF puede declarar mal su codificación: se ve bien, pero su texto dice "lÌquido". Son letras
# guardadas en Windows-1252 y leídas como Mac Roman; se deshace al revés.
MANGLED = re.compile(r"[A-Za-z][ÛÌÈÒ˙][a-z]|[a-z][ÛÌÈÒ˙]|[a-km-z]·|·[a-km-z]")
FINE = re.compile(r"[a-z][áéíóúüñ]|[áéíóúüñ][a-z]")


def fix_accents(text: str) -> str:
    """Arregla solo las palabras dañadas: una página puede mezclar letras buenas y malas."""
    words = re.split(r"(\s+)", text)
    whole_page = sum(bool(MANGLED.search(word)) for word in words) >= 3
    for i, word in enumerate(words):
        if word.isascii():
            continue
        # En una página dañada también lo están las viñetas, comillas y guiones.
        if not MANGLED.search(word) and (not whole_page or FINE.search(word)):
            continue
        try:
            words[i] = word.encode("mac_roman").decode("cp1252")
        except UnicodeError:
            pass
    return "".join(words)


async def run(command: str, path: Path, *args: str, seconds: float) -> bytes:
    """Ejecuta este módulo aparte, sin las claves de la app en su entorno."""
    env = {k: os.environ[k] for k in ("PATH", "LANG", "TESSDATA_PREFIX") if k in os.environ}
    process = await asyncio.create_subprocess_exec(
        *(sys.executable, "-m", "repara.pdf", command, str(path), *args),
        cwd=Path(__file__).parents[1],
        env=env | {"OMP_THREAD_LIMIT": "1", "OPENBLAS_NUM_THREADS": "1"},
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        async with asyncio.timeout(seconds):
            out, _ = await process.communicate()
    finally:
        with suppress(ProcessLookupError):  # también tesseract, si quedó corriendo
            os.killpg(process.pid, signal.SIGKILL)
        await process.wait()
    if process.returncode:
        raise subprocess.CalledProcessError(process.returncode, command)
    return out


async def read_text(path: Path) -> Contents:
    """Texto de cada página y marcadores. Las páginas escaneadas salen vacías."""
    try:
        result = json.loads(await run("text", path, seconds=180))
    except (subprocess.CalledProcessError, TimeoutError) as exc:
        raise Unreadable("damaged") from exc
    if "error" in result:
        raise Unreadable(result["error"])
    return Contents(result["pages"], [(a, b, c) for a, b, c in result["outline"]])


def ocr_available() -> bool:
    return shutil.which("tesseract") is not None


async def read_scan(path: Path, page: int) -> str:
    """Texto de una página escaneada; vacío si no se puede, para seguir con las demás."""
    try:
        return (await run("ocr", path, str(page), seconds=60)).decode()
    except (subprocess.CalledProcessError, TimeoutError):
        return ""


async def read_photo(path: Path) -> str:
    """Texto de una foto de un documento; vacío si no se puede."""
    try:
        return (await run("photo", path, seconds=60)).decode()
    except (subprocess.CalledProcessError, TimeoutError):
        return ""


# --- Lo que sigue corre en el proceso aparte ---


def _text(path: str) -> dict[str, Any]:
    import pypdfium2 as pdfium

    try:
        document = pdfium.PdfDocument(path)
    except pdfium.PdfiumError as exc:
        locked = getattr(exc, "err_code", None) == pdfium.raw.FPDF_ERR_PASSWORD
        return {"error": "password" if locked else "damaged"}
    if len(document) > MAX_PAGES:
        return {"error": "too_long"}
    pages = []
    for number in range(len(document)):
        try:
            page = document[number]
            text = page.get_textpage()
            pages.append(fix_accents(clean(text.get_text_bounded())))
            text.close()
            page.close()
        except pdfium.PdfiumError:  # una página dañada no impide leer las demás
            pages.append("")
    if not pages:
        return {"error": "damaged"}
    return {"pages": pages, "outline": _outline(document, len(pages))}


def _outline(document: Any, total: int) -> list[tuple[int, str, int]]:
    found = []
    try:
        for mark in document.get_toc(max_depth=OUTLINE_LEVELS):
            target = mark.get_dest()
            page = target.get_index() if target else None
            title = " ".join(fix_accents(clean(mark.get_title())).split())[:200]
            if title and page is not None and 0 <= page < total:
                found.append((mark.level + 1, title, page + 1))
            if len(found) == MAX_OUTLINE:
                break
    except Exception:  # marcadores dañados: el índice lo hará el modelo
        return []
    return _straighten(found)


def _straighten(marks: list[tuple[int, str, int]]) -> list[tuple[int, str, int]]:
    """Algunos PDF tienen capítulos que apuntan a otra parte: se usa su primer apartado."""
    fixed = list(marks)
    latest = 0
    for i, (level, title, page) in enumerate(marks):
        child = marks[i + 1] if i + 1 < len(marks) and marks[i + 1][0] > level else None
        if child and not latest <= page <= child[2] and child[2] >= latest:
            fixed[i] = (level, title, child[2])
        latest = max(latest, fixed[i][2])
    return fixed


def _ocr(path: str, number: int) -> str:
    import pypdfium2 as pdfium

    page = pdfium.PdfDocument(path)[number - 1]
    scale = min(OCR_DPI / 72, OCR_MAX_SIDE / max(page.get_size()))
    pixels = page.render(scale=scale, grayscale=True).to_numpy()
    height, width = pixels.shape[:2]
    result = subprocess.run(
        ["tesseract", "-", "-", "-l", "eng+spa", "--dpi", str(OCR_DPI)],
        input=b"P5 %d %d 255\n" % (width, height) + pixels.tobytes(),
        stdout=subprocess.PIPE,
        check=True,
    )
    return clean(result.stdout.decode(errors="replace"))


def _photo(path: str) -> str:
    result = subprocess.run(
        ["tesseract", path, "-", "-l", "eng+spa"], stdout=subprocess.PIPE, check=True
    )
    return clean(result.stdout.decode(errors="replace"))


if __name__ == "__main__":
    os.nice(10)  # atender la web va primero
    with suppress(ValueError, OSError):  # macOS no admite este límite
        resource.setrlimit(resource.RLIMIT_AS, (MAX_MEMORY, MAX_MEMORY))
    if sys.argv[1] == "text":
        json.dump(_text(sys.argv[2]), sys.stdout)
    elif sys.argv[1] == "photo":
        sys.stdout.buffer.write(_photo(sys.argv[2]).encode())
    else:
        sys.stdout.buffer.write(_ocr(sys.argv[2], int(sys.argv[3])).encode())
