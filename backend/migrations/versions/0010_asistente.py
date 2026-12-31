"""Conversaciones con el asistente y búsqueda en las páginas de los manuales"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION page_tsvector(content text)
        RETURNS tsvector LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
            SELECT to_tsvector('pg_catalog.english', content)
                || to_tsvector('pg_catalog.spanish', content)
        $$
    """)
    op.add_column(
        "document_pages",
        sa.Column(
            "search",
            postgresql.TSVECTOR(),
            sa.Computed("page_tsvector(text)", persisted=True),
            nullable=False,
        ),
    )
    op.create_table(
        "chat_messages",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("machine_id", sa.BigInteger(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("content", sa.String(), nullable=False),
        sa.Column(
            "citations",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["machine_id"], ["machines.id"], ondelete="CASCADE"),
        sa.CheckConstraint("role IN ('user', 'assistant')", name="role"),
    )
    op.create_index("ix_chat_messages_user_id", "chat_messages", ["user_id", "machine_id", "id"])
    op.create_index("ix_chat_messages_machine_id", "chat_messages", ["machine_id"])
    op.create_table(
        "chat_usage",
        sa.Column("user_id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("questions", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_chat_usage_day", "chat_usage", ["day"])


def downgrade() -> None:
    op.drop_table("chat_usage")
    op.drop_table("chat_messages")
    op.drop_column("document_pages", "search")
    op.execute("DROP FUNCTION page_tsvector")
