"""Preguntas de repaso sacadas de los manuales"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "quiz_questions",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("file_id", sa.BigInteger(), nullable=False),
        sa.Column("language", sa.String(), nullable=False),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("question", sa.String(), nullable=False),
        sa.Column("options", postgresql.ARRAY(sa.TEXT()), nullable=False),
        sa.Column("correct", sa.Integer(), nullable=False),
        sa.Column("explanation", sa.String(), nullable=False),
        sa.Column("quote", sa.String(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("correct BETWEEN 0 AND 3", name=op.f("ck_quiz_questions_correct")),
        sa.ForeignKeyConstraint(
            ["file_id"],
            ["documents.file_id"],
            name=op.f("fk_quiz_questions_file_id_documents"),
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_quiz_questions_file_id", "quiz_questions", ["file_id", "language", "page"])
    op.create_table(
        "quiz_memory",
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("question_id", sa.BigInteger(), nullable=False),
        sa.Column("streak", sa.Integer(), server_default="0", nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("hidden", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_quiz_memory_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["question_id"],
            ["quiz_questions.id"],
            name=op.f("fk_quiz_memory_question_id_quiz_questions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "question_id", name=op.f("pk_quiz_memory")),
    )
    op.create_index(op.f("ix_quiz_memory_question_id"), "quiz_memory", ["question_id"])


def downgrade() -> None:
    op.drop_table("quiz_memory")
    op.drop_table("quiz_questions")
