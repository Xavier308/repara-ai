"""Usuarios, máquinas, issues y archivos"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("email", sa.String(), nullable=True),
        sa.Column("password_hash", sa.String(), nullable=True),
        sa.Column("is_guest", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "CASE WHEN is_guest THEN email IS NULL AND password_hash IS NULL"
            " ELSE email IS NOT NULL AND password_hash IS NOT NULL END",
            name=op.f("ck_users_credentials"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
    )
    op.create_index(
        "uq_users_email_lower", "users", [sa.literal_column("lower(email)")], unique=True
    )
    op.create_table(
        "machines",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("owner_id", sa.BigInteger(), nullable=True),
        sa.Column("forked_from_id", sa.BigInteger(), nullable=True),
        sa.Column("is_template", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("model", sa.String(), nullable=False),
        sa.Column("series", sa.String(), nullable=True),
        sa.Column("manufacturer", sa.String(), nullable=True),
        sa.Column("category", sa.String(), nullable=True),
        sa.Column("department", sa.String(), nullable=True),
        sa.Column("machine_type", sa.String(), nullable=True),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "is_template = (owner_id IS NULL)", name=op.f("ck_machines_template_owner")
        ),
        sa.ForeignKeyConstraint(
            ["forked_from_id"],
            ["machines.id"],
            name=op.f("fk_machines_forked_from_id_machines"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_machines_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_machines")),
        sa.UniqueConstraint(
            "owner_id", "forked_from_id", name=op.f("uq_machines_owner_id_forked_from_id")
        ),
    )
    op.create_index(
        op.f("ix_machines_forked_from_id"), "machines", ["forked_from_id"], unique=False
    )
    op.create_index("ix_machines_owner_id_id", "machines", ["owner_id", "id"], unique=False)
    op.create_table(
        "issues",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("machine_id", sa.BigInteger(), nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column("overrides_issue_id", sa.BigInteger(), nullable=True),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("description", sa.String(), server_default="", nullable=False),
        sa.Column(
            "keywords", postgresql.ARRAY(sa.TEXT()), server_default=sa.text("'{}'"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_issues_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["machine_id"],
            ["machines.id"],
            name=op.f("fk_issues_machine_id_machines"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["overrides_issue_id"],
            ["issues.id"],
            name=op.f("fk_issues_overrides_issue_id_issues"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_issues")),
        sa.UniqueConstraint(
            "machine_id", "overrides_issue_id", name=op.f("uq_issues_machine_id_overrides_issue_id")
        ),
    )
    op.create_index(op.f("ix_issues_created_by"), "issues", ["created_by"], unique=False)
    op.create_index(
        op.f("ix_issues_overrides_issue_id"), "issues", ["overrides_issue_id"], unique=False
    )
    op.create_table(
        "solutions",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("issue_id", sa.BigInteger(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("description", sa.String(), server_default="", nullable=False),
        sa.Column("difficulty", sa.String(), nullable=True),
        sa.Column("est_time", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(
            ["issue_id"],
            ["issues.id"],
            name=op.f("fk_solutions_issue_id_issues"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_solutions")),
    )
    op.create_index(op.f("ix_solutions_issue_id"), "solutions", ["issue_id"], unique=False)
    op.create_table(
        "steps",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("solution_id", sa.BigInteger(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("text", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(
            ["solution_id"],
            ["solutions.id"],
            name=op.f("fk_steps_solution_id_solutions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_steps")),
        sa.UniqueConstraint(
            "solution_id",
            "position",
            deferrable=True,
            initially="DEFERRED",
            name=op.f("uq_steps_solution_id_position"),
        ),
    )
    op.create_table(
        "files",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("owner_id", sa.BigInteger(), nullable=True),
        sa.Column("machine_id", sa.BigInteger(), nullable=True),
        sa.Column("issue_id", sa.BigInteger(), nullable=True),
        sa.Column("step_id", sa.BigInteger(), nullable=True),
        sa.Column("storage_key", sa.String(), nullable=False),
        sa.Column("filename", sa.String(), nullable=False),
        sa.Column("mime", sa.String(), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(), server_default="pending", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("status IN ('pending', 'ready')", name=op.f("ck_files_status")),
        sa.CheckConstraint(
            "num_nonnulls(machine_id, issue_id, step_id) = 1", name=op.f("ck_files_one_parent")
        ),
        sa.ForeignKeyConstraint(
            ["issue_id"], ["issues.id"], name=op.f("fk_files_issue_id_issues"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["machine_id"],
            ["machines.id"],
            name=op.f("fk_files_machine_id_machines"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_files_owner_id_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["step_id"], ["steps.id"], name=op.f("fk_files_step_id_steps"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_files")),
        sa.UniqueConstraint("storage_key", name=op.f("uq_files_storage_key")),
    )
    op.create_index(op.f("ix_files_issue_id"), "files", ["issue_id"], unique=False)
    op.create_index(op.f("ix_files_machine_id"), "files", ["machine_id"], unique=False)
    op.create_index(op.f("ix_files_owner_id"), "files", ["owner_id"], unique=False)
    op.create_index(op.f("ix_files_step_id"), "files", ["step_id"], unique=False)

    # Todo borrado de `files`, también en cascada, encola el borrado del objeto.
    # Espera a que venza la firma de subida (15 min) para no dejar un objeto huérfano.
    op.execute("""
        CREATE FUNCTION enqueue_object_deletion() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO jobs (kind, payload, run_after)
            VALUES (
                'delete_object',
                jsonb_build_object('key', OLD.storage_key),
                greatest(now(), OLD.created_at + interval '20 minutes')
            );
            RETURN NULL;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER files_delete_object AFTER DELETE ON files
        FOR EACH ROW EXECUTE FUNCTION enqueue_object_deletion()
    """)


def downgrade() -> None:
    op.drop_index(op.f("ix_files_step_id"), table_name="files")
    op.drop_index(op.f("ix_files_owner_id"), table_name="files")
    op.drop_index(op.f("ix_files_machine_id"), table_name="files")
    op.drop_index(op.f("ix_files_issue_id"), table_name="files")
    op.drop_table("files")
    op.execute("DROP FUNCTION enqueue_object_deletion()")
    op.drop_table("steps")
    op.drop_index(op.f("ix_solutions_issue_id"), table_name="solutions")
    op.drop_table("solutions")
    op.drop_index(op.f("ix_issues_overrides_issue_id"), table_name="issues")
    op.drop_index(op.f("ix_issues_created_by"), table_name="issues")
    op.drop_table("issues")
    op.drop_index("ix_machines_owner_id_id", table_name="machines")
    op.drop_index(op.f("ix_machines_forked_from_id"), table_name="machines")
    op.drop_table("machines")
    op.drop_index("uq_users_email_lower", table_name="users")
    op.drop_table("users")
