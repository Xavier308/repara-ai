# ruff: noqa: E501
"""Equipo de ejemplo: máquinas, reparaciones y entrenamientos inventados, para ver el panel lleno.

Es un equipo normal, privado de quien lo crea, y se borra como cualquier otro. Todo está marcado:
el equipo lleva `is_demo`, y las firmas dicen "(ejemplo)" y no son de ninguna cuenta.
"""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from repara.db import SessionDep
from repara.models import (
    Issue,
    Machine,
    Membership,
    Organization,
    Repair,
    RepairNote,
    Signoff,
    TrainingItem,
    User,
)
from repara.schemas import OrgOut
from repara.security import CurrentUser

router = APIRouter(prefix="/api/orgs", tags=["equipos"])

NAME = {"es": "Laboratorio de ejemplo", "en": "Sample lab"}
PEOPLE = {
    "es": ("Marta (ejemplo)", "Luis (ejemplo)"),
    "en": ("Marta (sample)", "Luis (sample)"),
}
COPIED = ("name", "model", "series", "manufacturer", "category", "department", "machine_type")

# Máquina, días atrás, falla (posición en el ejemplo, o None), minutos, resuelta y textos.
LOG = [
    (
        "vitros-250",
        80,
        None,
        25,
        True,
        "Limpieza mensual del incubador",
        "Monthly incubator cleaning",
    ),
    (
        "vitros-250",
        66,
        5,
        40,
        True,
        "Se recalibró la pantalla y respondió",
        "Recalibrated the screen and it responded",
    ),
    (
        "vitros-250",
        47,
        0,
        15,
        True,
        "Se limpió el lector de códigos",
        "Cleaned the bar code reader",
    ),
    (
        "vitros-250",
        33,
        0,
        20,
        True,
        "Se cambió el cartucho dañado",
        "Replaced the damaged cartridge",
    ),
    (
        "vitros-250",
        19,
        None,
        30,
        True,
        "Cambio del fluido de referencia",
        "Replaced the reference fluid",
    ),
    (
        "vitros-250",
        12,
        0,
        35,
        True,
        "Volvió a fallar; se ajustó el lector",
        "Failed again; adjusted the reader",
    ),
    (
        "vitros-250",
        3,
        5,
        45,
        False,
        "La pantalla no responde en una esquina",
        "One corner of the screen doesn't respond",
    ),
    ("cobas", 73, 3, 50, True, "Se purgó el aire de la jeringa", "Purged the air from the syringe"),
    ("cobas", 54, None, 60, True, "Mantenimiento trimestral", "Quarterly maintenance"),
    ("cobas", 40, 3, 55, True, "Aire otra vez; se cambió el sello", "Air again; replaced the seal"),
    (
        "cobas",
        26,
        1,
        30,
        True,
        "Se reconectó el cable de la pantalla",
        "Reconnected the display cable",
    ),
    ("cobas", 9, 3, 70, True, "Se cambió la jeringa completa", "Replaced the whole syringe"),
    ("cobas", 5, None, 20, True, "Limpieza de las sondas", "Cleaned the probes"),
    ("haas", 60, 1, 90, True, "Se cambió la manguera con fuga", "Replaced the leaking hose"),
    (
        "haas",
        37,
        None,
        45,
        True,
        "Relleno de aceite y limpieza de filtros",
        "Topped up oil and cleaned filters",
    ),
    ("haas", 23, 2, 20, True, "Se rellenó el refrigerante", "Refilled the coolant"),
    (
        "haas",
        8,
        1,
        120,
        False,
        "Pierde presión al cambiar de herramienta; se pidió el regulador",
        "Loses pressure on tool changes; ordered the regulator",
    ),
]
TASKS = {
    "es": [
        ("Seguridad", "Apagar el equipo en una emergencia"),
        ("Diario", "Encender el equipo y revisar los avisos"),
        ("Diario", "Cambiar el fluido de referencia"),
        ("Mensual", "Limpiar el incubador"),
        ("Fallas", "Resolver un error de lectura del cartucho"),
    ],
    "en": [
        ("Safety", "Shut the analyzer down in an emergency"),
        ("Daily", "Start the analyzer and check its messages"),
        ("Daily", "Replace the reference fluid"),
        ("Monthly", "Clean the incubator"),
        ("Faults", "Clear a cartridge reading error"),
    ],
}
SIGNED = (
    400,
    350,
    345,
    100,
)  # días atrás: una vencida, dos por vencer, una al día y una sin firmar


@router.post("/demo", status_code=201)
async def create_demo(
    session: SessionDep,
    user: CurrentUser,
    language: Annotated[Literal["es", "en"], Query()] = "en",
) -> OrgOut:
    """Idempotente: cada persona tiene uno como mucho."""
    await session.execute(select(User.id).where(User.id == user.id).with_for_update())
    existing = await session.scalar(
        select(Organization)
        .join(Membership, Membership.org_id == Organization.id)
        .where(Membership.user_id == user.id, Organization.is_demo)
        .limit(1)
    )
    if existing is not None:
        return OrgOut(id=existing.id, name=existing.name, is_demo=True, role="admin", members=1)

    keys = list(dict.fromkeys(entry[0] for entry in LOG))
    templates = {
        m.seed_key: m
        for m in await session.scalars(select(Machine).where(Machine.seed_key.in_(keys)))
    }
    if len(templates) != len(keys):
        raise HTTPException(503, "Faltan los ejemplos")
    issues: dict[int, list[Issue]] = {}
    for issue in await session.scalars(
        select(Issue)
        .where(Issue.machine_id.in_([m.id for m in templates.values()]))
        .order_by(Issue.id)
    ):
        issues.setdefault(issue.machine_id, []).append(issue)

    org = Organization(name=NAME[language], is_demo=True)
    session.add(org)
    await session.flush()
    session.add(Membership(org_id=org.id, user_id=user.id, role="admin"))
    machines = {}
    for key, template in templates.items():
        machines[key] = Machine(
            org_id=org.id,
            forked_from_id=template.id,
            training_months=12 if key == "vitros-250" else None,
            **{field: getattr(template, field) for field in (*COPIED, "description")},
        )
    session.add_all(machines.values())
    await session.flush()

    now = datetime.now(UTC)
    people = PEOPLE[language]
    for number, (key, days, position, minutes, resolved, es, en) in enumerate(LOG):
        known = issues.get(templates[key].id, [])
        issue = known[position] if position is not None and position < len(known) else None
        when = now - timedelta(days=days, hours=number % 7, minutes=number * 11 % 60)
        repair = Repair(
            machine_id=machines[key].id,
            issue_id=issue.id if issue else None,
            issue_title=issue.title if issue else None,
            signed_name=people[number % 2],
            kind="maintenance" if position is None else "repair",
            summary=es if language == "es" else en,
            resolved=resolved,
            minutes=minutes,
            done_at=when,
            created_at=when,
        )
        session.add(repair)
        if key == "haas" and not resolved:
            await session.flush()
            session.add(
                RepairNote(
                    repair_id=repair.id,
                    signed_name=people[0],
                    text="El regulador llega el lunes"
                    if language == "es"
                    else "The regulator arrives Monday",
                    created_at=when + timedelta(days=2),
                )
            )

    vitros = machines["vitros-250"]
    items = [
        TrainingItem(machine_id=vitros.id, position=n, section=section, text=text)
        for n, (section, text) in enumerate(TASKS[language], 1)
    ]
    session.add_all(items)
    await session.flush()
    for item, days in zip(items, SIGNED, strict=False):
        session.add(
            Signoff(
                machine_id=vitros.id,
                item_id=item.id,
                item_text=item.text,
                trainee_id=user.id,
                trainee_name=user.name or user.email or "",
                signed_name=people[0],
                created_at=now - timedelta(days=days),
            )
        )
    await session.commit()
    return OrgOut(id=org.id, name=org.name, is_demo=True, role="admin", members=1)
