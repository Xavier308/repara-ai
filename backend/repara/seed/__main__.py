"""Crea o actualiza los templates de ejemplo: `python -m repara.seed`.

Es idempotente y corre en cada deploy. Conserva los ids de máquinas e issues, porque las
máquinas personalizadas apuntan a ellos.
"""

import asyncio
import json
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from repara import storage
from repara.access import WITH_STEPS
from repara.config import get_settings
from repara.db import SessionLocal, engine
from repara.documents import retry_failed
from repara.evaluation import start_evaluation
from repara.manuals import DATA, enqueue_manual, manual_key
from repara.models import File, Issue, Machine, Solution, Step
from repara.sections import index_missing

NOT_COLUMNS = {"key", "issues", "image", "image_source", "manuals"}
LOCK = 7_246_001  # evita que dos deploys simultáneos corran el seed a la vez


async def seed(session: AsyncSession, templates: list[dict[str, Any]]) -> None:
    await session.execute(select(func.pg_advisory_xact_lock(LOCK)))
    for data in templates:
        fields = {k: v for k, v in data.items() if k not in NOT_COLUMNS}
        machine = await session.scalar(select(Machine).where(Machine.seed_key == data["key"]))
        if machine is None:
            machine = Machine(seed_key=data["key"], is_template=True)
            session.add(machine)
        for name, value in fields.items():
            setattr(machine, name, value)
        await session.flush()
        await seed_files(session, machine, data)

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


async def seed_files(session: AsyncSession, machine: Machine, data: dict[str, Any]) -> None:
    image = data["image"]
    keep = []
    if image:
        keep.append(storage.STATIC + image)
        await session.execute(
            insert(File)
            .values(
                machine_id=machine.id,
                storage_key=storage.STATIC + image,
                filename=image,
                mime="image/webp",
                size=(storage.MEDIA_DIR / image).stat().st_size,
                status="ready",
                source=data.get("image_source"),
            )
            .on_conflict_do_nothing(index_elements=["storage_key"])
        )
    for manual in data["manuals"]:
        keep.append(manual_key(manual))
        await enqueue_manual(session, machine, manual)
    # Los que ya no están en templates.json; el trigger limpia el bucket.
    await session.execute(
        delete(File).where(File.machine_id == machine.id, File.storage_key.not_in(keep))
    )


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

    current = [(s.title, s.description, [p.text for p in s.steps]) for s in issue.solutions]
    wanted = [(s["title"], s.get("description", ""), s["steps"]) for s in item["solutions"]]
    if current == wanted:
        return
    await session.execute(delete(Solution).where(Solution.issue_id == issue.id))
    for title, description, texts in wanted:
        steps = [Step(position=n, text=text) for n, text in enumerate(texts, 1)]
        session.add(Solution(issue_id=issue.id, title=title, description=description, steps=steps))
        await session.flush()  # conserva el orden de las soluciones


async def main() -> None:
    templates = json.loads(DATA.read_text(encoding="utf-8"))
    if get_settings().bucket_create:
        await storage.create_bucket()
    async with SessionLocal() as session:
        await seed(session, templates)
        await retry_failed(session)
        await index_missing(session)
        await start_evaluation(session)
        await session.commit()
    await engine.dispose()
    print(f"{len(templates)} templates listos")


if __name__ == "__main__":
    asyncio.run(main())
