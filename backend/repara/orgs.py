"""Equipos: miembros, roles e invitaciones.

Una invitación no lleva enlace secreto: la ve y la acepta quien entre con ese email, que ya se
comprobó con un código al crear la cuenta. El email de aviso es solo eso, un aviso.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from repara import email, email_templates
from repara.access import forbidden, not_found, require_role
from repara.activity import record
from repara.config import get_settings
from repara.db import SessionDep, SessionLocal
from repara.jobs import enqueue, handler
from repara.models import Invitation, Membership, Organization, User
from repara.schemas import (
    Id,
    InvitationIn,
    InvitationOut,
    InvitationReceived,
    MemberOut,
    MemberPatch,
    OrgDetail,
    OrgIn,
    OrgOut,
    Orgs,
)
from repara.security import CurrentUser, RateLimit

router = APIRouter(prefix="/api", tags=["equipos"])

MAX_ADMIN_OF = 5  # equipos que administra una persona
MAX_PEOPLE = 50  # miembros e invitados de un equipo
invite_limit = RateLimit(times=20, seconds=24 * 3600)


async def lock(session: AsyncSession, id: int) -> Organization:
    """Los cambios de miembros van de uno en uno: así no puede quedarse sin admin."""
    org = await session.scalar(select(Organization).where(Organization.id == id).with_for_update())
    if org is None:
        raise not_found()
    return org


async def keep_an_admin(session: AsyncSession, id: int) -> None:
    await session.flush()
    admins = select(func.count()).where(Membership.org_id == id, Membership.role == "admin")
    if not await session.scalar(admins):
        raise HTTPException(409, "El equipo necesita al menos un admin")


async def require_inviter(session: AsyncSession, id: int, user: User) -> bool:
    """El admin, o un técnico con permiso. Devuelve si es admin."""
    role = await require_role(session, id, user, "admin", "technician")
    if role == "admin":
        return True
    member = await session.get(Membership, (id, user.id))
    if member is None or not member.can_invite:
        raise forbidden()
    return False


@router.get("/orgs")
async def list_orgs(session: SessionDep, user: CurrentUser) -> Orgs:
    count = (
        select(func.count())
        .where(Membership.org_id == Organization.id)
        .correlate(Organization)
        .scalar_subquery()
    )
    rows = await session.execute(
        select(Organization, Membership.role, count)
        .join(Membership, Membership.org_id == Organization.id)
        .where(Membership.user_id == user.id)
        .order_by(Organization.name, Organization.id)
    )
    orgs = [
        OrgOut(id=o.id, name=o.name, is_demo=o.is_demo, scenario=o.scenario, role=role, members=n)
        for o, role, n in rows
    ]
    if not user.email:
        return Orgs(orgs=orgs, invitations=[])
    received = await session.execute(
        select(Invitation.id, Organization.name, Invitation.role, User.email)
        .join(Organization, Invitation.org_id == Organization.id)
        .outerjoin(User, Invitation.invited_by == User.id)
        .where(Invitation.email == user.email.lower())
        .order_by(Invitation.id)
    )
    invitations = [
        InvitationReceived(id=id, org_name=name, role=role, invited_by=by)
        for id, name, role, by in received
    ]
    return Orgs(orgs=orgs, invitations=invitations)


@router.post("/orgs", status_code=201)
async def create_org(data: OrgIn, session: SessionDep, user: CurrentUser) -> OrgOut:
    await session.execute(select(User.id).where(User.id == user.id).with_for_update())
    managed = select(func.count()).where(Membership.user_id == user.id, Membership.role == "admin")
    if await session.scalar(managed) >= MAX_ADMIN_OF:
        raise HTTPException(409, "Ya administras demasiados equipos")
    org = Organization(name=data.name)
    session.add(org)
    await session.flush()
    session.add(Membership(org_id=org.id, user_id=user.id, role="admin"))
    await session.commit()
    return OrgOut(id=org.id, name=org.name, role="admin", members=1)


@router.get("/orgs/{id}")
async def get_org(id: Id, session: SessionDep, user: CurrentUser) -> OrgDetail:
    await require_role(session, id, user)
    org = await session.get(Organization, id)
    if org is None:  # borrado por otra petición
        raise not_found()
    rows = await session.execute(
        select(User.email, User.name, Membership)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.org_id == id)
        .order_by(Membership.created_at, User.id)
    )
    members = [
        MemberOut(
            user_id=m.user_id,
            name=name,
            email=address,
            role=m.role,
            can_delete=m.role == "admin" or m.can_delete,
            can_invite=m.role == "admin" or m.can_invite,
            is_me=m.user_id == user.id,
        )
        for address, name, m in rows
    ]
    me = next((m for m in members if m.is_me), None)
    if me is None:  # lo quitaron en ese instante
        raise not_found()
    pending = []
    if me.can_invite:
        pending = await session.scalars(
            select(Invitation).where(Invitation.org_id == id).order_by(Invitation.id)
        )
    return OrgDetail(
        id=org.id,
        name=org.name,
        role=me.role,
        members=members,
        can_invite=me.can_invite,
        invitations=[InvitationOut.model_validate(i) for i in pending],
    )


@router.patch("/orgs/{id}", status_code=204)
async def rename_org(id: Id, data: OrgIn, session: SessionDep, user: CurrentUser) -> None:
    await require_role(session, id, user, "admin")
    (await lock(session, id)).name = data.name
    record(session, user, "rename_team", org_id=id, value=data.name)
    await session.commit()


@router.delete("/orgs/{id}", status_code=204)
async def delete_org(id: Id, session: SessionDep, user: CurrentUser) -> None:
    """Borra también sus máquinas, con fallas y archivos."""
    await require_role(session, id, user, "admin")
    await session.execute(delete(Organization).where(Organization.id == id))
    await session.commit()


# --- Miembros ---


@router.patch("/orgs/{id}/members/{user_id}", status_code=204)
async def change_member(
    id: Id, user_id: Id, data: MemberPatch, session: SessionDep, user: CurrentUser
) -> None:
    await require_role(session, id, user)
    await lock(session, id)
    await require_role(session, id, user, "admin")  # pudo cambiar mientras esperaba
    member = await session.get(Membership, (id, user_id), populate_existing=True)
    if member is None:
        raise not_found()
    target = await session.scalar(select(User.email).where(User.id == user_id))
    if data.role and data.role != member.role:
        member.role = data.role
        record(session, user, "change_role", org_id=id, subject=target, value=data.role)
    for name in ("can_delete", "can_invite"):
        # Quien deja de ser técnico pierde los permisos extra; no vuelven si lo es otra vez.
        wanted = getattr(data, name) if member.role == "technician" else False
        if wanted is not None and wanted != getattr(member, name):
            setattr(member, name, wanted)
            if member.role == "technician":
                action = f"{'allow' if wanted else 'deny'}_{name.removeprefix('can_')}"
                record(session, user, action, org_id=id, subject=target)
    await keep_an_admin(session, id)
    await session.commit()


@router.delete("/orgs/{id}/members/{user_id}", status_code=204)
async def remove_member(id: Id, user_id: Id, session: SessionDep, user: CurrentUser) -> None:
    """El admin saca a cualquiera; los demás solo pueden salirse."""
    await require_role(session, id, user)
    await lock(session, id)
    if await require_role(session, id, user) != "admin" and user_id != user.id:
        raise forbidden()
    member = await session.get(Membership, (id, user_id), populate_existing=True)
    if member is None:
        raise not_found()
    if user_id == user.id:
        record(session, user, "leave_team", org_id=id)
    else:
        target = await session.scalar(select(User.email).where(User.id == user_id))
        record(session, user, "remove_member", org_id=id, subject=target)
    await session.delete(member)
    await keep_an_admin(session, id)
    await session.commit()


# --- Invitaciones ---


@router.post("/orgs/{id}/invitations", status_code=201, dependencies=[Depends(invite_limit)])
async def invite(
    id: Id, data: InvitationIn, session: SessionDep, user: CurrentUser
) -> InvitationOut:
    if not await require_inviter(session, id, user) and data.role == "admin":
        raise forbidden()  # nadie da más permisos de los que tiene
    if user.is_guest:  # quien invita tiene que haber confirmado su email
        raise HTTPException(403, "Guarda tu cuenta para invitar")
    await lock(session, id)
    address = data.email.lower()
    member = (
        select(Membership.user_id)
        .join(User, Membership.user_id == User.id)
        .where(Membership.org_id == id, func.lower(User.email) == address)
    )
    if await session.scalar(member) is not None:
        raise HTTPException(409, "Ya está en el equipo")
    members = select(func.count()).where(Membership.org_id == id).scalar_subquery()
    pending = select(func.count()).where(Invitation.org_id == id).scalar_subquery()
    if await session.scalar(select(members + pending)) >= MAX_PEOPLE:
        raise HTTPException(409, "El equipo está completo")
    invitation = await session.scalar(
        insert(Invitation)
        .values(org_id=id, email=address, role=data.role, invited_by=user.id)
        .on_conflict_do_nothing()
        .returning(Invitation)
    )
    if invitation is None:
        raise HTTPException(409, "Ya tiene una invitación pendiente")
    out = InvitationOut.model_validate(invitation)
    record(session, user, "invite", org_id=id, subject=address, value=data.role)
    if email.is_configured():
        enqueue(session, "invitation_email", {"invitation_id": out.id, "language": data.language})
    await session.commit()
    return out


@router.delete("/orgs/{id}/invitations/{invitation_id}", status_code=204)
async def cancel_invitation(
    id: Id, invitation_id: Id, session: SessionDep, user: CurrentUser
) -> None:
    mine = [Invitation.id == invitation_id, Invitation.org_id == id]
    if not await require_inviter(session, id, user):
        mine.append(Invitation.role != "admin")
    address = await session.scalar(delete(Invitation).where(*mine).returning(Invitation.email))
    if address is not None:
        record(session, user, "cancel_invitation", org_id=id, subject=address)
    await session.commit()


async def take(session: AsyncSession, id: int, user: User) -> Invitation:
    """Saca la invitación, si es para este usuario."""
    invitation = None
    if user.email:
        invitation = await session.scalar(
            delete(Invitation)
            .where(Invitation.id == id, Invitation.email == user.email.lower())
            .returning(Invitation)
        )
    if invitation is None:
        raise not_found()
    return invitation


@router.post("/invitations/{id}/accept", status_code=204)
async def accept(id: Id, session: SessionDep, user: CurrentUser) -> None:
    invitation = await take(session, id, user)
    await session.execute(
        insert(Membership)
        .values(org_id=invitation.org_id, user_id=user.id, role=invitation.role)
        .on_conflict_do_nothing()
    )
    record(session, user, "join_team", org_id=invitation.org_id, value=invitation.role)
    await session.commit()


@router.delete("/invitations/{id}", status_code=204)
async def decline(id: Id, session: SessionDep, user: CurrentUser) -> None:
    await take(session, id, user)
    await session.commit()


@handler("invitation_email")
async def invitation_email(payload: dict[str, Any]) -> None:
    if not email.is_configured():
        return
    async with SessionLocal() as session:
        row = (
            await session.execute(
                select(Invitation, Organization.name, User.email)
                .join(Organization, Invitation.org_id == Organization.id)
                .join(User, Invitation.invited_by == User.id)
                .where(Invitation.id == payload["invitation_id"])
            )
        ).first()
    if row is None:  # la cancelaron o ya la aceptó
        return
    invitation, org, inviter = row
    content = email_templates.invitation(
        org=org,
        inviter=inviter,
        address=invitation.email,
        role=invitation.role,
        link=f"{get_settings().public_url}/equipos",
        language=payload["language"],
    )
    await email.send(invitation.email, content, f"invitation-{invitation.id}")
