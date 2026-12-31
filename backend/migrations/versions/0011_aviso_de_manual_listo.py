"""Aviso por email cuando un manual largo está listo"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

FAILED = """
    CREATE OR REPLACE FUNCTION {name}() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        UPDATE documents SET {change}
        WHERE file_id = (NEW.payload->>'file_id')::bigint AND {column} = 'processing';
        {notice}
        RETURN NULL;
    END $$
"""
NOTICE = """INSERT INTO jobs (kind, payload) SELECT 'manual_notice', NEW.payload
        FROM documents WHERE file_id = (NEW.payload->>'file_id')::bigint AND notify;"""


def functions(notice: str) -> None:
    reading = {"name": "fail_document", "column": "status"}
    op.execute(
        FAILED.format(**reading, change="status = 'failed', error = 'internal'", notice=notice)
    )
    index = {"name": "fail_document_index", "column": "index_status"}
    op.execute(FAILED.format(**index, change="index_status = 'failed'", notice=notice))


def upgrade() -> None:
    op.add_column("documents", sa.Column("language", sa.String()))
    op.add_column(
        "documents",
        sa.Column("notify", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    functions(NOTICE)


def downgrade() -> None:
    functions("")
    op.drop_column("documents", "notify")
    op.drop_column("documents", "language")
    op.execute("DELETE FROM jobs WHERE kind = 'manual_notice'")
