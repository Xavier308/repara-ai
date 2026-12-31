"""Checklist de entrenamiento de cada máquina y sus firmas"""

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def link(table: str, column: str, target: str, ondelete: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column], [f"{target}.id"], name=op.f(f"fk_{table}_{column}_{target}"), ondelete=ondelete
    )


def upgrade() -> None:
    op.add_column("machines", sa.Column("training_months", sa.Integer(), nullable=True))
    op.create_table(
        "training_items",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("machine_id", sa.BigInteger(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("section", sa.String(), server_default="", nullable=False),
        sa.Column("text", sa.String(), nullable=False),
        link("training_items", "machine_id", "machines", "CASCADE"),
    )
    op.create_index("ix_training_items_machine_id", "training_items", ["machine_id", "position"])
    op.create_table(
        "signoffs",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("machine_id", sa.BigInteger(), nullable=False),
        sa.Column("item_id", sa.BigInteger(), nullable=True),
        sa.Column("item_text", sa.String(), nullable=False),
        sa.Column("trainee_id", sa.BigInteger(), nullable=True),
        sa.Column("trainee_name", sa.String(), nullable=False),
        sa.Column("trainer_id", sa.BigInteger(), nullable=True),
        sa.Column("signed_name", sa.String(), nullable=False),
        sa.Column("signed_email", sa.String(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("trainee_id <> trainer_id", name=op.f("ck_signoffs_not_self")),
        link("signoffs", "machine_id", "machines", "CASCADE"),
        link("signoffs", "item_id", "training_items", "SET NULL"),
        link("signoffs", "trainee_id", "users", "SET NULL"),
        link("signoffs", "trainer_id", "users", "SET NULL"),
    )
    op.create_index("ix_signoffs_machine_id", "signoffs", ["machine_id", "trainee_id", "id"])
    for column in ("item_id", "trainee_id", "trainer_id"):
        op.create_index(op.f(f"ix_signoffs_{column}"), "signoffs", [column])


def downgrade() -> None:
    op.drop_table("signoffs")
    op.drop_table("training_items")
    op.drop_column("machines", "training_months")
