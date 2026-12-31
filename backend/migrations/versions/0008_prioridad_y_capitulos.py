"""Prioridad de los jobs y páginas de los capítulos numerados"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("priority", sa.Integer(), server_default="0", nullable=False))
    op.execute("""
        UPDATE jobs SET priority = coalesce(d.page_count - d.indexed_pages, 0)
        FROM documents d
        WHERE jobs.kind = 'index_document' AND jobs.status IN ('pending', 'running')
            AND d.file_id = (jobs.payload->>'file_id')::bigint
    """)
    # "1.00" terminaba donde empezaba el siguiente capítulo de su nivel, aunque antes viniera
    # "2.10". Igual que `ends` en repara/sections.py, sin volver a pagar por el índice.
    op.execute("""
        UPDATE document_sections s SET page_end = least(s.page_end, (
            SELECT min(n.page_start) FROM document_sections n
            WHERE n.file_id = s.file_id AND (n.page_start, n.id) > (s.page_start, s.id)
                AND n.title ~ '^[0-9]+[.][0-9]'
                AND split_part(n.title, '.', 1) <> split_part(s.title, '.', 1)
        ))
        WHERE s.title ~ '^[0-9]+[.][0-9]'
            AND s.file_id IN (SELECT file_id FROM documents WHERE index_status = 'ready')
    """)


def downgrade() -> None:
    op.drop_column("jobs", "priority")
