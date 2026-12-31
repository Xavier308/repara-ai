"""Convierte texto en vectores con un modelo local, sin servicios externos.

`python -m repara.embeddings` lo descarga; la imagen de Docker ya lo trae. Se carga en memoria
la primera vez que hace falta y se suelta cuando la app queda sin uso.
"""

import asyncio
import ctypes
import gc
import hashlib
import logging
import urllib.request
from collections.abc import Sequence
from contextlib import suppress
from pathlib import Path
from typing import Any, Literal

import numpy as np

from repara.config import get_settings

log = logging.getLogger("uvicorn.error")

# Revisión fija: con otro modelo habría que recalcular todos los vectores guardados.
REVISION = "761b726dd34fb83930e26aab4e9ac3899aa1fa78"
SOURCE = f"https://huggingface.co/Xenova/multilingual-e5-small/resolve/{REVISION}"
FILES = {  # nombre local: (ruta en el origen, sha256)
    "model.onnx": (
        "onnx/model_quantized.onnx",
        "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193",
    ),
    "tokenizer.json": (
        "tokenizer.json",
        "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    ),
}
MAX_TOKENS = 256

_lock = asyncio.Lock()
_loaded: tuple[Any, Any] | None = None


def is_available() -> bool:
    return all((get_settings().model_dir / name).is_file() for name in FILES)


def _load() -> tuple[Any, Any]:
    import onnxruntime
    from tokenizers import Tokenizer

    folder = get_settings().model_dir
    tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json")).compile()
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 2
    options.enable_cpu_mem_arena = False  # reserva menos memoria a cambio de algo de tiempo
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    session = onnxruntime.InferenceSession(
        str(folder / "model.onnx"), options, providers=["CPUExecutionProvider"]
    )
    return tokenizer, session


def _embed(texts: Sequence[str]) -> np.ndarray:
    global _loaded
    if _loaded is None:
        _loaded = _load()
    tokenizer, session = _loaded
    from tokenizers import Padding, Truncation

    encoded = tokenizer.encode_batch(
        list(texts),
        truncation=Truncation(MAX_TOKENS),
        padding=Padding(pad_id=1, pad_token="<pad>"),
    )
    ids = np.array([e.ids for e in encoded], dtype=np.int64)
    mask = np.array([e.attention_mask for e in encoded], dtype=np.int64)
    inputs = {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
    wanted = {i.name for i in session.get_inputs()}
    hidden = session.run(None, {k: v for k, v in inputs.items() if k in wanted})[0]
    weights = mask[..., None]
    vectors = (hidden * weights).sum(axis=1) / weights.sum(axis=1)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


async def embed(texts: Sequence[str], kind: Literal["query", "passage"]) -> np.ndarray:
    """El modelo se entrenó con el prefijo: sin él encuentra peor."""
    async with _lock:
        return await asyncio.to_thread(_embed, [f"{kind}: {text}" for text in texts])


def unload() -> None:
    global _loaded
    if _loaded is None or _lock.locked():
        return
    _loaded = None
    gc.collect()
    with suppress(OSError, AttributeError):  # glibc: devuelve la memoria al sistema
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    log.info("modelo de búsqueda descargado de la memoria")


def download(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, (path, sha256) in FILES.items():
        target = folder / name
        if target.is_file():
            continue
        partial = target.with_suffix(".part")
        urllib.request.urlretrieve(f"{SOURCE}/{path}", partial)
        with partial.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != sha256:
                raise ValueError(f"{name} no es el archivo esperado")
        partial.rename(target)


if __name__ == "__main__":
    download(get_settings().model_dir)
