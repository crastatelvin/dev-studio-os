"""0007_repo_budget

Revision ID: a7b8c9d0e1f2
Revises: f6a7b8c9d0e1
Create Date: 2026-12-31 13:06:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a7b8c9d0e1f2"
down_revision: str | Sequence[str] | None = "f6a7b8c9d0e1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "repositories",
        sa.Column("budget_ceiling_usd", sa.Numeric(precision=10, scale=4), nullable=True),
    )
    op.add_column("repositories", sa.Column("reviewer_assignee", sa.String(length=200), nullable=True))


def downgrade() -> None:
    op.drop_column("repositories", "reviewer_assignee")
    op.drop_column("repositories", "budget_ceiling_usd")
