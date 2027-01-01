"""Aviso de que un manual parece de otra máquina"""

import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("about", sa.String(), nullable=True))
    op.add_column(
        "documents",
        sa.Column("mismatch", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("documents", "mismatch")
    op.drop_column("documents", "about")
