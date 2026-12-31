"""Huella de cada PDF, para no leer dos veces el mismo"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("sha256", sa.String()))
    op.add_column(
        "documents",
        sa.Column("copied", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.create_index("ix_documents_sha256", "documents", ["sha256"])
    # Los que ya se leyeron. Con margen: la versión anterior de la app no conoce este job.
    op.execute("""
        INSERT INTO jobs (kind, payload, run_after)
        SELECT 'hash_document', jsonb_build_object('file_id', file_id), now() + interval '3 min'
        FROM documents WHERE status = 'ready'
    """)


def downgrade() -> None:
    op.drop_index("ix_documents_sha256", "documents")
    op.drop_column("documents", "copied")
    op.drop_column("documents", "sha256")
    op.execute("DELETE FROM jobs WHERE kind = 'hash_document'")
