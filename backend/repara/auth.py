from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from repara.db import SessionDep
from repara.models import User
from repara.schemas import Login, Register, Session, UserOut
from repara.security import (
    CurrentUser,
    RateLimit,
    create_token,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["cuentas"])

register_limit = RateLimit(times=10, seconds=3600)
guest_limit = RateLimit(times=20, seconds=3600)
login_limit = RateLimit(times=20, seconds=300)


def open_session(user: User) -> Session:
    return Session(token=create_token(user.id), user=UserOut.model_validate(user))


@router.post("/register", status_code=201, dependencies=[Depends(register_limit)])
async def register(data: Register, session: SessionDep) -> Session:
    user = User(
        email=data.email.lower(), password_hash=await hash_password(data.password), is_guest=False
    )
    session.add(user)
    try:
        await session.commit()
    except IntegrityError as exc:
        raise HTTPException(409, "Ya existe una cuenta con ese email") from exc
    return open_session(user)


@router.post("/login", dependencies=[Depends(login_limit)])
async def login(data: Login, session: SessionDep) -> Session:
    email = data.email.strip().lower()
    user = await session.scalar(select(User).where(func.lower(User.email) == email))
    if not await verify_password(data.password, user.password_hash if user else None):
        raise HTTPException(401, "Email o contraseña incorrectos")
    return open_session(user)


@router.post("/guest", status_code=201, dependencies=[Depends(guest_limit)])
async def guest(session: SessionDep) -> Session:
    user = User(is_guest=True)
    session.add(user)
    await session.commit()
    return open_session(user)


@router.get("/me")
async def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)
