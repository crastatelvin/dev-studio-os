"""0005_pgvector_symbols

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-31 12:45:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision: str = "e5f6a7b8c9d0"
down_revision: str | Sequence[str] | None = "d4e5f6a7b8c9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema and, on PostgreSQL, provision least-privilege roles."""
    bind = op.get_bind()
    is_postgres = bind.dialect.name == "postgresql"
    if is_postgres:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    embedding_type: sa.types.TypeEngine[object] = Vector(64) if is_postgres else sa.JSON()

    op.create_table(
        "symbol_embeddings",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("repo_id", sa.String(length=36), nullable=False),
        sa.Column("symbol_key", sa.String(length=600), nullable=False),
        sa.Column("name", sa.String(length=300), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("file", sa.Text(), nullable=False),
        sa.Column("line", sa.Integer(), nullable=False),
        sa.Column("signature", sa.Text(), nullable=False),
        sa.Column("embedding", embedding_type, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["repo_id"],
            ["repositories.id"],
            name=op.f("fk_symbol_embeddings_repo_id_repositories"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_symbol_embeddings")),
        sa.UniqueConstraint(
            "repo_id", "symbol_key", name="uq_symbol_embedding_identity"
        ),
    )
    op.create_index(
        "ix_symbol_embeddings_repo", "symbol_embeddings", ["repo_id"], unique=False
    )

    if is_postgres:
        op.execute(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'studio_app') THEN
                    CREATE ROLE studio_app NOLOGIN;
                END IF;
                IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'studio_guard') THEN
                    CREATE ROLE studio_guard NOLOGIN;
                END IF;
            END
            $$;
            """
        )
        for statement in (
            "GRANT USAGE ON SCHEMA public TO studio_app, studio_guard",
            "GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO studio_app",
            "REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM studio_app",
            "GRANT SELECT, INSERT ON audit_log TO studio_app",
            "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO studio_app",
            "GRANT SELECT ON ALL TABLES IN SCHEMA public TO studio_guard",
            "GRANT UPDATE (status, blocked_reason) ON tickets TO studio_guard",
        ):
            op.execute(statement)


def downgrade() -> None:
    """Downgrade schema. Roles are cluster-wide and are left in place."""
    op.drop_index("ix_symbol_embeddings_repo", table_name="symbol_embeddings")
    op.drop_table("symbol_embeddings")
