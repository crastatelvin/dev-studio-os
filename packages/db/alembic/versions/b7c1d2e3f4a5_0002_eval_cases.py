"""0002_eval_cases

Revision ID: b7c1d2e3f4a5
Revises: a2b0b86f1707
Create Date: 2026-12-31 11:25:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b7c1d2e3f4a5"
down_revision: str | Sequence[str] | None = "a2b0b86f1707"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "eval_cases",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("repo_id", sa.String(length=36), nullable=False),
        sa.Column("source_ticket_id", sa.String(length=36), nullable=True),
        sa.Column("base_commit_sha", sa.String(length=64), nullable=False),
        sa.Column("prompt_spec", sa.JSON(), nullable=False),
        sa.Column("sealed_eval_patch", sa.Text(), nullable=False),
        sa.Column("difficulty", sa.String(length=16), nullable=False),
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
        sa.CheckConstraint(
            "difficulty IN ('EASY', 'MEDIUM', 'HARD')",
            name=op.f("ck_eval_cases_difficulty_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["repo_id"],
            ["repositories.id"],
            name=op.f("fk_eval_cases_repo_id_repositories"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_ticket_id"],
            ["tickets.id"],
            name=op.f("fk_eval_cases_source_ticket_id_tickets"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_eval_cases")),
    )
    op.create_index("ix_eval_cases_repo", "eval_cases", ["repo_id"], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_eval_cases_repo", table_name="eval_cases")
    op.drop_table("eval_cases")
