"""Registro de reparaciones, con firma, notas y fotos"""

import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def moment(name: str, **options: object) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), **options)


def link(table: str, column: str, target: str, ondelete: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column], [f"{target}.id"], name=op.f(f"fk_{table}_{column}_{target}"), ondelete=ondelete
    )


def upgrade() -> None:
    op.add_column("users", sa.Column("name", sa.String(), nullable=True))
    op.create_table(
        "repairs",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("machine_id", sa.BigInteger(), nullable=False),
        sa.Column("issue_id", sa.BigInteger(), nullable=True),
        sa.Column("issue_title", sa.String(), nullable=True),
        sa.Column("user_id", sa.BigInteger(), nullable=True),
        sa.Column("signed_name", sa.String(), nullable=False),
        sa.Column("signed_email", sa.String(), nullable=True),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("summary", sa.String(), nullable=False),
        sa.Column("resolved", sa.Boolean(), nullable=False),
        sa.Column("minutes", sa.Integer(), nullable=True),
        moment("done_at", nullable=False),
        moment("edited_at", nullable=True),
        moment("created_at", server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("kind IN ('repair', 'maintenance')", name=op.f("ck_repairs_kind")),
        link("repairs", "machine_id", "machines", "CASCADE"),
        link("repairs", "issue_id", "issues", "SET NULL"),
        link("repairs", "user_id", "users", "SET NULL"),
    )
    op.create_index("ix_repairs_machine_id_done_at", "repairs", ["machine_id", "done_at", "id"])
    op.create_index(op.f("ix_repairs_issue_id"), "repairs", ["issue_id"])
    op.create_index(op.f("ix_repairs_user_id"), "repairs", ["user_id"])
    op.create_table(
        "repair_notes",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("repair_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=True),
        sa.Column("signed_name", sa.String(), nullable=False),
        sa.Column("signed_email", sa.String(), nullable=True),
        sa.Column("text", sa.String(), nullable=False),
        moment("created_at", server_default=sa.func.now(), nullable=False),
        link("repair_notes", "repair_id", "repairs", "CASCADE"),
        link("repair_notes", "user_id", "users", "SET NULL"),
    )
    op.create_index(op.f("ix_repair_notes_repair_id"), "repair_notes", ["repair_id"])
    op.create_index(op.f("ix_repair_notes_user_id"), "repair_notes", ["user_id"])
    op.add_column("files", sa.Column("repair_id", sa.BigInteger(), nullable=True))
    op.create_foreign_key(
        op.f("fk_files_repair_id_repairs"),
        "files",
        "repairs",
        ["repair_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index(op.f("ix_files_repair_id"), "files", ["repair_id"])
    op.drop_constraint(op.f("ck_files_one_parent"), "files", type_="check")
    op.create_check_constraint(
        op.f("ck_files_one_parent"),
        "files",
        "num_nonnulls(machine_id, issue_id, step_id, repair_id) = 1",
    )


def downgrade() -> None:
    op.execute("DELETE FROM files WHERE repair_id IS NOT NULL")
    op.drop_constraint(op.f("ck_files_one_parent"), "files", type_="check")
    op.create_check_constraint(
        op.f("ck_files_one_parent"), "files", "num_nonnulls(machine_id, issue_id, step_id) = 1"
    )
    op.drop_column("files", "repair_id")
    op.drop_table("repair_notes")
    op.drop_table("repairs")
    op.drop_column("users", "name")
