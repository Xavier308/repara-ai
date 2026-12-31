"""Resumen hablado de cada respuesta y cuántos se leen por día"""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "chat_messages", sa.Column("spoken", sa.String(), server_default="", nullable=False)
    )
    op.add_column(
        "chat_usage", sa.Column("speeches", sa.Integer(), server_default="0", nullable=False)
    )


def downgrade() -> None:
    op.drop_column("chat_usage", "speeches")
    op.drop_column("chat_messages", "spoken")
