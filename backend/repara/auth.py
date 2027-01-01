from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from repara import codes, email
from repara.config import get_settings
from repara.db import SessionDep
from repara.email_templates import Language
from repara.jobs import enqueue
from repara.models import User
from repara.schemas import (
    AuthOptions,
    CodeRequest,
    Confirm,
    Login,
    Register,
    Session,
    UserOut,
    UserPatch,
)
from repara.security import (
    CurrentUser,
    OptionalUser,
    RateLimit,
    create_token,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["cuentas"])

register_limit = RateLimit(times=10, seconds=3600)
guest_limit = RateLimit(times=20, seconds=3600)
login_limit = RateLimit(times=20, seconds=300)
code_limit = RateLimit(times=10, seconds=3600)
confirm_limit = RateLimit(times=20, seconds=300)

EMAIL_TAKEN = "Ya existe una cuenta con ese email"


def open_session(user: User) -> Session:
    token = create_token(user.id, user.session_version)
    return Session(token=token, user=UserOut.model_validate(user))


async def find_user(session: AsyncSession, address: str) -> User | None:
    return await session.scalar(select(User).where(func.lower(User.email) == address))


async def save_account(
    session: AsyncSession,
    address: str,
    password_hash: str,
    current: User | None,
    language: Language = "en",
) -> User:
    """Crea la cuenta, o convierte en cuenta al invitado actual y conserva sus máquinas."""
    if current and current.is_guest:
        user = current
        user.email, user.password_hash, user.is_guest = address, password_hash, False
    else:
        user = User(email=address, password_hash=password_hash, is_guest=False)
        session.add(user)
    try:
        await session.flush()
        if email.is_configured():
            enqueue(session, "welcome_email", {"user_id": user.id, "language": language})
        await session.commit()
    except IntegrityError as exc:
        raise HTTPException(409, EMAIL_TAKEN) from exc
    return user


@router.get("/options")
async def options() -> AuthOptions:
    return AuthOptions(email_codes=email.is_configured(), report_email=get_settings().report_email)


@router.post("/register", status_code=201, dependencies=[Depends(register_limit)])
async def register(data: Register, session: SessionDep, current: OptionalUser) -> Session:
    """Crea la cuenta sin verificar el email. Solo mientras no haya proveedor de emails."""
    if email.is_configured():
        raise HTTPException(403, "Hay que confirmar el email con un código")
    password_hash = await hash_password(data.password)
    return open_session(await save_account(session, data.email.lower(), password_hash, current))


@router.post("/code", status_code=204, dependencies=[Depends(code_limit)])
async def send_code(data: CodeRequest, session: SessionDep) -> None:
    """Responde igual exista o no la cuenta, para no revelar qué emails están registrados."""
    if not email.is_configured():
        raise HTTPException(503, "El envío de emails no está configurado")
    address = data.email.lower()
    code = await codes.create(session, address)
    if code is None:
        raise HTTPException(429, "Demasiados códigos. Prueba más tarde.")
    try:
        await email.send_code(address, code, int(codes.TTL.total_seconds() // 60), data.language)
    except email.EmailError as exc:
        await codes.allow_resend(session, address)
        raise HTTPException(503, "No se pudo enviar el email") from exc


@router.post("/confirm", dependencies=[Depends(confirm_limit)])
async def confirm(data: Confirm, session: SessionDep, current: OptionalUser) -> Session:
    """Con el código correcto crea la cuenta o, si ya existe, le cambia la contraseña."""
    address = data.email.lower()
    wrong = HTTPException(400, "El código no es correcto o ya venció")
    if not await codes.check(session, address, data.code):
        raise wrong
    user = await find_user(session, address)
    if user and current and current.is_guest:
        # Cambiar de cuenta dejaría al invitado sin sus máquinas.
        raise HTTPException(409, EMAIL_TAKEN)
    password_hash = await hash_password(data.password)
    if not await codes.consume(session, address, data.code):
        raise wrong
    if user is None:
        user = await save_account(session, address, password_hash, current, data.language)
        return open_session(user)
    user.password_hash = password_hash
    user.session_version = User.session_version + 1  # cierra las demás sesiones
    await session.commit()
    await session.refresh(user)
    return open_session(user)


@router.post("/login", dependencies=[Depends(login_limit)])
async def login(data: Login, session: SessionDep) -> Session:
    user = await find_user(session, data.email.strip().lower())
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


@router.patch("/me")
async def update_me(data: UserPatch, session: SessionDep, user: CurrentUser) -> UserOut:
    """Las firmas ya puestas conservan el nombre que tenían."""
    user.name = data.name
    await session.commit()
    return UserOut.model_validate(user)
