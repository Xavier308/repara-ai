"""Equipos con roles, invitaciones y máquinas de un equipo"""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

ROLE = "role IN ('admin', 'technician', 'learner')"


def created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
        created_at(),
    )
    op.create_table(
        "memberships",
        sa.Column("org_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        created_at(),
        sa.CheckConstraint(ROLE, name=op.f("ck_memberships_role")),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_memberships_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_memberships_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("org_id", "user_id", name=op.f("pk_memberships")),
    )
    op.create_index(op.f("ix_memberships_user_id"), "memberships", ["user_id"])
    op.create_table(
        "invitations",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("org_id", sa.BigInteger(), nullable=False),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("invited_by", sa.BigInteger(), nullable=True),
        created_at(),
        sa.CheckConstraint(ROLE, name=op.f("ck_invitations_role")),
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_invitations_email")),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_invitations_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["invited_by"],
            ["users.id"],
            name=op.f("fk_invitations_invited_by_users"),
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint("org_id", "email", name=op.f("uq_invitations_org_id_email")),
    )
    op.create_index("ix_invitations_email", "invitations", ["email"])
    op.create_index(op.f("ix_invitations_invited_by"), "invitations", ["invited_by"])
    op.add_column("machines", sa.Column("org_id", sa.BigInteger(), nullable=True))
    op.create_foreign_key(
        op.f("fk_machines_org_id_organizations"),
        "machines",
        "organizations",
        ["org_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_machines_org_id_id", "machines", ["org_id", "id"])
    op.create_unique_constraint(
        op.f("uq_machines_org_id_forked_from_id"), "machines", ["org_id", "forked_from_id"]
    )
    op.drop_constraint(op.f("ck_machines_template_owner"), "machines", type_="check")
    op.create_check_constraint(
        op.f("ck_machines_template_owner"),
        "machines",
        "num_nonnulls(owner_id, org_id) = CASE WHEN is_template THEN 0 ELSE 1 END",
    )


def downgrade() -> None:
    op.execute("DELETE FROM machines WHERE org_id IS NOT NULL")
    op.drop_constraint(op.f("ck_machines_template_owner"), "machines", type_="check")
    op.create_check_constraint(
        op.f("ck_machines_template_owner"), "machines", "is_template = (owner_id IS NULL)"
    )
    op.drop_column("machines", "org_id")
    op.drop_table("invitations")
    op.drop_table("memberships")
    op.drop_table("organizations")
