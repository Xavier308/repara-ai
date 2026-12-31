"""Búsqueda de issues: texto, vectores y el job que los calcula"""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # `array_to_string` y `to_tsvector` con dos idiomas no se pueden usar directo en una
    # columna generada: tienen que ir en una función declarada IMMUTABLE.
    op.execute("""
        CREATE FUNCTION issue_tsvector(title text, description text, keywords text[])
        RETURNS tsvector LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
            SELECT setweight(to_tsvector('pg_catalog.english', head), 'A')
                || setweight(to_tsvector('pg_catalog.spanish', head), 'A')
                || setweight(to_tsvector('pg_catalog.english', description), 'C')
                || setweight(to_tsvector('pg_catalog.spanish', description), 'C')
            FROM (SELECT title || ' ' || array_to_string(keywords, ' ') AS head) AS t
        $$
    """)
    op.add_column(
        "issues",
        sa.Column(
            "search",
            postgresql.TSVECTOR(),
            sa.Computed("issue_tsvector(title, description, keywords)", persisted=True),
            nullable=False,
        ),
    )
    op.add_column("issues", sa.Column("embedding", Vector(384), nullable=True))
    # Si cambia el texto, el vector deja de valer y un job lo vuelve a calcular.
    op.execute("""
        CREATE FUNCTION clear_embedding() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF (NEW.title, NEW.description, NEW.keywords)
                IS DISTINCT FROM (OLD.title, OLD.description, OLD.keywords) THEN
                NEW.embedding := NULL;
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER issues_clear_embedding BEFORE UPDATE OF title, description, keywords
        ON issues FOR EACH ROW EXECUTE FUNCTION clear_embedding()
    """)
    op.execute("""
        CREATE FUNCTION enqueue_embeddings() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            -- Uno por transacción. No vale el de otra: pudo empezar sin ver estos cambios.
            INSERT INTO jobs (kind) SELECT 'embed_issues' WHERE NOT EXISTS (
                SELECT 1 FROM jobs WHERE kind = 'embed_issues' AND status = 'pending'
                    AND xmin = pg_current_xact_id()::xid
            );
            RETURN NULL;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER issues_enqueue_embeddings
        AFTER INSERT OR UPDATE OF title, description, keywords
        ON issues FOR EACH STATEMENT EXECUTE FUNCTION enqueue_embeddings()
    """)
    op.execute("INSERT INTO jobs (kind) VALUES ('embed_issues')")


def downgrade() -> None:
    op.execute("DROP TRIGGER issues_enqueue_embeddings ON issues")
    op.execute("DROP TRIGGER issues_clear_embedding ON issues")
    op.execute("DROP FUNCTION enqueue_embeddings")
    op.execute("DROP FUNCTION clear_embedding")
    op.drop_column("issues", "embedding")
    op.drop_column("issues", "search")
    op.execute("DROP FUNCTION issue_tsvector")
    op.execute("DELETE FROM jobs WHERE kind = 'embed_issues'")
