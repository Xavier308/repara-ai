"""Contraseñas, tokens, usuario actual y límites por IP."""

import asyncio
import ipaddress
import time
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from repara.config import get_settings
from repara.db import SessionDep
from repara.models import User

TOKEN_TTL = timedelta(days=7)
_hasher = PasswordHasher()
# Se verifica contra este hash cuando el email no existe, para que la respuesta
# tarde lo mismo y no revele qué emails están registrados.
_DUMMY_HASH = _hasher.hash("no-es-una-cuenta")


async def hash_password(password: str) -> str:
    return await asyncio.to_thread(_hasher.hash, password)


async def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        await asyncio.to_thread(_hasher.verify, password_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return password_hash is not None


def jwt_secret() -> str:
    secret = get_settings().jwt_secret
    if secret is None:
        raise RuntimeError("Falta JWT_SECRET (mínimo 32 caracteres)")
    return secret.get_secret_value()


def create_token(user_id: int, version: int = 0) -> str:
    claims = {"sub": str(user_id), "v": version, "exp": datetime.now(UTC) + TOKEN_TTL}
    return jwt.encode(claims, jwt_secret(), algorithm="HS256")


_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    user = None
    if credentials:
        try:
            claims = jwt.decode(
                credentials.credentials,
                jwt_secret(),
                algorithms=["HS256"],
                options={"require": ["sub", "exp"]},
            )
            user = await session.get(User, int(claims["sub"]))
            if user and claims.get("v", 0) != user.session_version:
                user = None
        except (jwt.InvalidTokenError, ValueError):
            pass
    if user is None:
        raise HTTPException(401, "Inicia sesión", headers={"WWW-Authenticate": "Bearer"})
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_optional_user(
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User | None:
    """Sin token es anónimo; con un token inválido responde 401, no lo ignora."""
    return await get_current_user(session, credentials) if credentials else None


OptionalUser = Annotated[User | None, Depends(get_optional_user)]


def client_ip(request: Request) -> str:
    header = get_settings().client_ip_header
    raw = (header and request.headers.get(header)) or (request.client and request.client.host)
    try:
        ip = ipaddress.ip_address(raw or "")
    except ValueError:
        return "desconocida"
    if ip.version == 6:  # un mismo cliente controla todo su /64
        return str(ipaddress.ip_network((ip, 64), strict=False))
    return str(ip)


class RateLimit:
    """Límite por IP en ventanas fijas. Vive en memoria: asume un solo proceso web."""

    def __init__(self, times: int, seconds: int) -> None:
        self.times = times
        self.seconds = seconds
        self.window = 0
        self.hits: dict[str, int] = {}

    def __call__(self, request: Request) -> None:
        now = time.time()
        window = int(now // self.seconds)
        if window != self.window:
            self.window, self.hits = window, {}
        ip = client_ip(request)
        self.hits[ip] = self.hits.get(ip, 0) + 1
        if self.hits[ip] > self.times:
            wait = int((window + 1) * self.seconds - now) + 1
            raise HTTPException(
                429, "Demasiados intentos. Prueba más tarde.", headers={"Retry-After": str(wait)}
            )
