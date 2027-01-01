"""Montar una máquina con la IA: fuentes de lo que salió de internet y cuántas por día"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "chat_usage", sa.Column("researches", sa.Integer(), server_default="0", nullable=False)
    )
    for table in ("machines", "issues"):
        op.add_column(
            table,
            sa.Column(
                "sources", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False
            ),
        )


def downgrade() -> None:
    for table in ("issues", "machines"):
        op.drop_column(table, "sources")
    op.drop_column("chat_usage", "researches")
