"""Permisos por persona y registro de actividad de un equipo"""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name in ("can_delete", "can_invite"):
        op.add_column(
            "memberships",
            sa.Column(name, sa.Boolean(), server_default=sa.text("false"), nullable=False),
        )
    op.create_table(
        "activity",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("org_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=True),
        sa.Column("actor", sa.String(), nullable=False),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("machine_id", sa.BigInteger(), nullable=True),
        sa.Column("machine_name", sa.String(), nullable=True),
        sa.Column("subject", sa.String(), nullable=True),
        sa.Column("value", sa.String(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_activity_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_activity_user_id_users"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["machine_id"],
            ["machines.id"],
            name=op.f("fk_activity_machine_id_machines"),
            ondelete="SET NULL",
        ),
    )
    op.create_index("ix_activity_org_id_id", "activity", ["org_id", "id"])
    op.create_index(op.f("ix_activity_user_id"), "activity", ["user_id"])
    op.create_index(op.f("ix_activity_machine_id"), "activity", ["machine_id"])


def downgrade() -> None:
    op.drop_table("activity")
    op.drop_column("memberships", "can_invite")
    op.drop_column("memberships", "can_delete")
