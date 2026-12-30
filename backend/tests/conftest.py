import os
import subprocess
import sys
from pathlib import Path

import pytest

# Los tests borran datos: solo corren contra una base cuyo nombre termina en _test.
TEST_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://repara:repara@localhost:5432/repara_test"
)
if not TEST_URL.split("?")[0].endswith("_test"):
    raise RuntimeError("TEST_DATABASE_URL debe apuntar a una base que termine en _test")
os.environ["DATABASE_URL"] = TEST_URL


@pytest.fixture(scope="session", autouse=True)
def migrated() -> None:
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=Path(__file__).parents[1],
        check=True,
    )


@pytest.fixture
async def session(migrated):
    from sqlalchemy import text

    from repara.db import SessionLocal

    async with SessionLocal() as s:
        await s.execute(text("TRUNCATE jobs"))
        await s.commit()
        yield s
