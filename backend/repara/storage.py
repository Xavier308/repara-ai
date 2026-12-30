"""Bucket S3 de Railway. Los archivos van directo del navegador al bucket."""

import asyncio
from functools import lru_cache
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from repara.config import get_settings

UPLOAD_SECONDS = 15 * 60
DOWNLOAD_SECONDS = 60 * 60


class StorageNotConfigured(Exception):
    pass


@lru_cache
def _client() -> Any:
    s = get_settings()
    if not (
        s.bucket_name
        and s.bucket_endpoint
        and s.bucket_access_key_id
        and s.bucket_secret_access_key
    ):
        raise StorageNotConfigured
    return boto3.client(
        "s3",
        endpoint_url=s.bucket_endpoint,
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
    return _client().generate_presigned_post(
        get_settings().bucket_name,
        key,
        Fields={"Content-Type": mime},
        Conditions=[{"Content-Type": mime}, ["content-length-range", size, size]],
        ExpiresIn=UPLOAD_SECONDS,
    )


def download_url(key: str) -> str | None:
    try:
        return _client().generate_presigned_url(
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


async def delete(key: str) -> None:
    await asyncio.to_thread(
        lambda: _client().delete_object(Bucket=get_settings().bucket_name, Key=key)
    )
