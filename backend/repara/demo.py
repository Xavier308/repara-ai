"""Equipos de ejemplo: máquinas, reparaciones y entrenamientos inventados, para ver el panel lleno.

Hay uno por escenario (`seed/scenarios.json`). Es un equipo normal, privado de quien lo crea, y se
borra como cualquier otro. Todo está marcado:
el equipo lleva `is_demo` y `scenario`, y las firmas dicen "(ejemplo)" y no son de ninguna cuenta.
"""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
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

PEOPLE = {
    "es": ("Marta (ejemplo)", "Luis (ejemplo)"),
    "en": ("Marta (sample)", "Luis (sample)"),
}
COPIED = ("name", "model", "series", "manufacturer", "category", "department", "machine_type")

# Cada escenario trae sus máquinas (`key` de templates.json), su historial y su entrenamiento.
SCENARIOS = {
    scenario["key"]: scenario
    for scenario in json.loads(
        (Path(__file__).parent / "seed" / "scenarios.json").read_text(encoding="utf-8")
    )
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
    scenario: Annotated[Literal["lab", "print-farm", "biopharma"], Query()] = "lab",
) -> OrgOut:
    """Idempotente: cada persona tiene uno de cada escenario como mucho."""
    data = SCENARIOS[scenario]
    await session.execute(select(User.id).where(User.id == user.id).with_for_update())
    existing = await session.scalar(
        select(Organization)
        .join(Membership, Membership.org_id == Organization.id)
        .where(Membership.user_id == user.id, Organization.scenario == scenario)
        .limit(1)
    )
    if existing is not None:
        return OrgOut(
            id=existing.id,
            name=existing.name,
            is_demo=True,
            scenario=scenario,
            role="admin",
            members=1,
        )

    keys = list(dict.fromkeys(entry["machine"] for entry in data["log"]))
    templates = {
        m.seed_key: m
        for m in await session.scalars(select(Machine).where(Machine.seed_key.in_(keys)))
    }
    if len(templates) != len(keys):
        raise HTTPException(503, "Faltan los ejemplos")
    issues = {
        issue.seed_key: issue
        for issue in await session.scalars(
            select(Issue).where(Issue.machine_id.in_([m.id for m in templates.values()]))
        )
    }

    org = Organization(name=data["name"][language], is_demo=True, scenario=scenario)
    session.add(org)
    await session.flush()
    session.add(Membership(org_id=org.id, user_id=user.id, role="admin"))
    machines = {}
    for key, template in templates.items():
        machines[key] = Machine(
            org_id=org.id,
            forked_from_id=template.id,
            training_months=12 if key == data["training"]["machine"] else None,
            **{field: getattr(template, field) for field in (*COPIED, "description")},
        )
    session.add_all(machines.values())
    await session.flush()

    now = datetime.now(UTC)
    people = PEOPLE[language]
    for number, entry in enumerate(data["log"]):
        issue = issues[entry["issue"]] if entry["issue"] else None
        when = now - timedelta(days=entry["days"], hours=number % 7, minutes=number * 11 % 60)
        repair = Repair(
            machine_id=machines[entry["machine"]].id,
            issue_id=issue.id if issue else None,
            issue_title=issue.title if issue else None,
            signed_name=people[number % 2],
            kind="repair" if issue else "maintenance",
            summary=entry[language],
            resolved=entry["resolved"],
            minutes=entry["minutes"],
            done_at=when,
            created_at=when,
        )
        session.add(repair)
        if not repair.resolved:
            open_repair = repair
    await session.flush()
    session.add(
        RepairNote(
            repair_id=open_repair.id,
            signed_name=people[0],
            text=data["note"][language],
            created_at=open_repair.done_at + timedelta(days=2),
        )
    )

    training = data["training"]
    trained = machines[training["machine"]]
    items = [
        TrainingItem(machine_id=trained.id, position=n, section=section, text=text)
        for n, (section, text) in enumerate(training["items"][language], 1)
    ]
    session.add_all(items)
    await session.flush()
    for item, days in zip(items, SIGNED, strict=False):
        session.add(
            Signoff(
                machine_id=trained.id,
                item_id=item.id,
                item_text=item.text,
                trainee_id=user.id,
                trainee_name=user.name or user.email or "",
                signed_name=people[0],
                created_at=now - timedelta(days=days),
            )
        )
    await session.commit()
    return OrgOut(
        id=org.id, name=org.name, is_demo=True, scenario=scenario, role="admin", members=1
    )
