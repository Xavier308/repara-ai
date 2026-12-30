"""Templates: claves del seed e issues heredados ocultos"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "issues", sa.Column("hidden", sa.Boolean(), server_default=sa.text("false"), nullable=False)
    )
    op.add_column("issues", sa.Column("seed_key", sa.String(), nullable=True))
    op.create_unique_constraint(op.f("uq_issues_seed_key"), "issues", ["seed_key"])
    op.add_column("machines", sa.Column("seed_key", sa.String(), nullable=True))
    op.create_unique_constraint(op.f("uq_machines_seed_key"), "machines", ["seed_key"])


def downgrade() -> None:
    # Sin estas columnas, los ocultos reaparecerían y el seed duplicaría los templates.
    op.execute("DELETE FROM issues WHERE hidden")
    op.execute("DELETE FROM machines WHERE seed_key IS NOT NULL")
    op.drop_constraint(op.f("uq_machines_seed_key"), "machines", type_="unique")
    op.drop_column("machines", "seed_key")
    op.drop_constraint(op.f("uq_issues_seed_key"), "issues", type_="unique")
    op.drop_column("issues", "seed_key")
    op.drop_column("issues", "hidden")
