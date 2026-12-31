"""Secciones de los manuales"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column("has_outline", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "documents", sa.Column("index_status", sa.String(), server_default="none", nullable=False)
    )
    op.add_column(
        "documents", sa.Column("indexed_pages", sa.Integer(), server_default="0", nullable=False)
    )
    op.create_check_constraint(
        "index_status",
        "documents",
        "index_status IN ('none', 'processing', 'ready', 'failed')",
    )
    op.create_table(
        "document_sections",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("file_id", sa.BigInteger(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("page_start", sa.Integer(), nullable=False),
        sa.Column("page_end", sa.Integer(), nullable=False),
        sa.Column("summary", sa.String(), server_default="", nullable=False),
        sa.ForeignKeyConstraint(["file_id"], ["documents.file_id"], ondelete="CASCADE"),
    )
    op.create_index("ix_document_sections_file_id", "document_sections", ["file_id"])
    op.execute("""
        CREATE FUNCTION fail_document_index() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            UPDATE documents SET index_status = 'failed'
            WHERE file_id = (NEW.payload->>'file_id')::bigint AND index_status = 'processing';
            RETURN NULL;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER jobs_fail_document_index AFTER UPDATE OF status ON jobs FOR EACH ROW
        WHEN (NEW.kind = 'index_document' AND NEW.status = 'failed')
        EXECUTE FUNCTION fail_document_index()
    """)
    # Los que ya se leyeron, otra vez: antes no se guardaban sus marcadores. Con margen, para
    # que no los tome la versión anterior de la app durante el deploy.
    op.execute("""
        WITH old AS (DELETE FROM documents WHERE status = 'ready' RETURNING file_id)
        INSERT INTO jobs (kind, payload, run_after)
        SELECT 'read_document', jsonb_build_object('file_id', file_id), now() + interval '3 min'
        FROM old
    """)
    op.execute("""
        INSERT INTO documents (file_id)
        SELECT id FROM files WHERE mime = 'application/pdf' AND status = 'ready'
        ON CONFLICT DO NOTHING
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER jobs_fail_document_index ON jobs")
    op.execute("DROP FUNCTION fail_document_index")
    op.drop_table("document_sections")
    op.drop_constraint(op.f("ck_documents_index_status"), "documents")
    op.drop_column("documents", "indexed_pages")
    op.drop_column("documents", "index_status")
    op.drop_column("documents", "has_outline")
    op.execute("DELETE FROM jobs WHERE kind = 'index_document'")
