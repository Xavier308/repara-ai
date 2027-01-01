"""Qué escenario de ejemplo es cada equipo de ejemplo"""

import sqlalchemy as sa
from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("organizations", sa.Column("scenario", sa.String(), nullable=True))
    op.execute("UPDATE organizations SET scenario = 'lab' WHERE is_demo")


def downgrade() -> None:
    op.drop_column("organizations", "scenario")
