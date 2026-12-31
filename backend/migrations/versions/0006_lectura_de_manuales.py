"""Texto de los manuales, página por página"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "documents",
        sa.Column("file_id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("status", sa.String(), server_default="processing", nullable=False),
        sa.Column("page_count", sa.Integer()),
        sa.Column("pages_read", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error", sa.String()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["file_id"], ["files.id"], ondelete="CASCADE"),
        sa.CheckConstraint("status IN ('processing', 'ready', 'failed')", name="status"),
    )
    op.create_table(
        "document_pages",
        sa.Column("file_id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("page_no", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("text", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["file_id"], ["documents.file_id"], ondelete="CASCADE"),
        sa.CheckConstraint("source IN ('text', 'scan', 'ocr', 'skipped')", name="source"),
    )
    # Cubre los dos finales de un job: agotar los intentos y quedar abandonado.
    op.execute("""
        CREATE FUNCTION fail_document() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            UPDATE documents SET status = 'failed', error = 'internal'
            WHERE file_id = (NEW.payload->>'file_id')::bigint AND status = 'processing';
            RETURN NULL;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER jobs_fail_document AFTER UPDATE OF status ON jobs FOR EACH ROW
        WHEN (NEW.kind = 'read_document' AND NEW.status = 'failed')
        EXECUTE FUNCTION fail_document()
    """)
    # Los manuales que ya estaban. Con margen: la versión anterior de la app sigue corriendo
    # durante el deploy y no conoce este job.
    op.execute("""
        WITH added AS (
            INSERT INTO documents (file_id)
            SELECT id FROM files WHERE mime = 'application/pdf' AND status = 'ready'
            RETURNING file_id
        )
        INSERT INTO jobs (kind, payload, run_after)
        SELECT 'read_document', jsonb_build_object('file_id', file_id), now() + interval '3 min'
        FROM added
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER jobs_fail_document ON jobs")
    op.execute("DROP FUNCTION fail_document")
    op.drop_table("document_pages")
    op.drop_table("documents")
    op.execute("DELETE FROM jobs WHERE kind = 'read_document'")
