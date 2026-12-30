"""Crea o actualiza los templates de ejemplo: `python -m repara.seed`.

Es idempotente y corre en cada deploy. Conserva los ids de máquinas e issues, porque las
máquinas personalizadas apuntan a ellos.
"""

import asyncio
import json
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from repara.access import WITH_STEPS
from repara.db import SessionLocal, engine
from repara.models import Issue, Machine, Solution, Step

DATA = Path(__file__).with_name("templates.json")
LOCK = 7_246_001  # evita que dos deploys simultáneos corran el seed a la vez


async def seed(session: AsyncSession, templates: list[dict[str, Any]]) -> None:
    await session.execute(select(func.pg_advisory_xact_lock(LOCK)))
    for data in templates:
        fields = {k: v for k, v in data.items() if k not in ("key", "issues")}
        machine = await session.scalar(select(Machine).where(Machine.seed_key == data["key"]))
        if machine is None:
            machine = Machine(seed_key=data["key"], is_template=True)
            session.add(machine)
        for name, value in fields.items():
            setattr(machine, name, value)
        await session.flush()

        rows = await session.scalars(
            select(Issue).where(Issue.machine_id == machine.id).options(WITH_STEPS)
        )
        existing = {issue.seed_key: issue for issue in rows}
        for item in data["issues"]:
            await seed_issue(session, machine, existing.pop(item["key"], None), item)
        if existing:
            await session.execute(
                delete(Issue).where(Issue.id.in_([issue.id for issue in existing.values()]))
            )
    await session.commit()


async def seed_issue(
    session: AsyncSession, machine: Machine, issue: Issue | None, item: dict[str, Any]
) -> None:
    if issue is None:
        issue = Issue(machine_id=machine.id, seed_key=item["key"], solutions=[])
        session.add(issue)
    issue.title = item["title"]
    issue.description = item["description"]
    issue.keywords = item["keywords"]
    await session.flush()

    current = [{"title": s.title, "steps": [p.text for p in s.steps]} for s in issue.solutions]
    if current == item["solutions"]:
        return
    await session.execute(delete(Solution).where(Solution.issue_id == issue.id))
    for data in item["solutions"]:
        steps = [Step(position=n, text=text) for n, text in enumerate(data["steps"], 1)]
        session.add(Solution(issue_id=issue.id, title=data["title"], steps=steps))
        await session.flush()  # conserva el orden de las soluciones


async def main() -> None:
    templates = json.loads(DATA.read_text(encoding="utf-8"))
    async with SessionLocal() as session:
        await seed(session, templates)
    await engine.dispose()
    print(f"{len(templates)} templates listos")


if __name__ == "__main__":
    asyncio.run(main())
