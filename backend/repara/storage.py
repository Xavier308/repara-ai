"""Bucket S3: el de Railway, o uno local en Docker.

Los archivos van directo del navegador al bucket. La excepción son las fotos de los
templates, que vienen con el código: su clave empieza por `static/`.
"""

import asyncio
from functools import lru_cache
from pathlib import Path
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from repara.config import get_settings

UPLOAD_SECONDS = 15 * 60
DOWNLOAD_SECONDS = 60 * 60
STATIC = "static/"
MEDIA_DIR = Path(__file__).parent / "seed" / "media"


class StorageNotConfigured(Exception):
    pass


def is_configured() -> bool:
    s = get_settings()
    return bool(
        s.bucket_name
        and s.bucket_endpoint
        and s.bucket_access_key_id
        and s.bucket_secret_access_key
    )


@lru_cache
def _client(public: bool = False) -> Any:
    """`public` firma con la dirección que usará el navegador: la firma incluye el host."""
    s = get_settings()
    if not is_configured() or s.bucket_secret_access_key is None:
        raise StorageNotConfigured
    return boto3.client(
        "s3",
        endpoint_url=(public and s.bucket_public_endpoint) or s.bucket_endpoint,
        region_name=s.bucket_region,
        aws_access_key_id=s.bucket_access_key_id,
        aws_secret_access_key=s.bucket_secret_access_key.get_secret_value(),
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": s.bucket_url_style},
            connect_timeout=5,
            read_timeout=20,
        ),
    )


def presign_upload(key: str, mime: str, size: int) -> dict[str, Any]:
    """El bucket rechaza un archivo con otro nombre, tipo o tamaño que los declarados."""
    return _client(public=True).generate_presigned_post(
        get_settings().bucket_name,
        key,
        Fields={"Content-Type": mime},
        Conditions=[{"Content-Type": mime}, ["content-length-range", size, size]],
        ExpiresIn=UPLOAD_SECONDS,
    )


def download_url(key: str) -> str | None:
    if key.startswith(STATIC):
        return "/media/" + key.removeprefix(STATIC)
    try:
        return _client(public=True).generate_presigned_url(
            "get_object",
            Params={"Bucket": get_settings().bucket_name, "Key": key},
            ExpiresIn=DOWNLOAD_SECONDS,
        )
    except StorageNotConfigured:
        return None


def _read_head(key: str) -> bytes | None:
    try:
        obj = _client().get_object(Bucket=get_settings().bucket_name, Key=key, Range="bytes=0-15")
    except ClientError as exc:
        if exc.response["Error"]["Code"] in ("NoSuchKey", "404"):
            return None
        raise
    return obj["Body"].read()


async def read_head(key: str) -> bytes | None:
    """Primeros bytes del objeto, o None si no existe."""
    return await asyncio.to_thread(_read_head, key)


def _create_bucket() -> None:
    name = get_settings().bucket_name
    try:
        _client().create_bucket(Bucket=name)
    except ClientError as exc:
        if exc.response["Error"]["Code"] not in (
            "BucketAlreadyOwnedByYou",
            "BucketAlreadyExists",
        ):
            raise
    rule = {"AllowedOrigins": ["*"], "AllowedMethods": ["POST"], "AllowedHeaders": ["*"]}
    _client().put_bucket_cors(Bucket=name, CORSConfiguration={"CORSRules": [rule]})


async def create_bucket() -> None:
    await asyncio.to_thread(_create_bucket)


async def upload(path: Path, key: str, mime: str) -> None:
    await asyncio.to_thread(
        _client().upload_file,
        str(path),
        get_settings().bucket_name,
        key,
        ExtraArgs={"ContentType": mime},
    )


async def copy(source: str, key: str) -> None:
    bucket = get_settings().bucket_name
    await asyncio.to_thread(
        lambda: _client().copy_object(
            Bucket=bucket, Key=key, CopySource={"Bucket": bucket, "Key": source}
        )
    )


async def download(key: str, path: Path) -> None:
    await asyncio.to_thread(
        lambda: _client().download_file(get_settings().bucket_name, key, str(path))
    )


async def delete(key: str) -> None:
    if key.startswith(STATIC):
        return
    await asyncio.to_thread(
        lambda: _client().delete_object(Bucket=get_settings().bucket_name, Key=key)
    )
