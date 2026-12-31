"""0003_ticket_stack

Revision ID: c3d4e5f6a7b8
Revises: b7c1d2e3f4a5
Create Date: 2026-12-31 11:40:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c3d4e5f6a7b8"
down_revision: str | Sequence[str] | None = "b7c1d2e3f4a5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("tickets") as batch_op:
        batch_op.add_column(sa.Column("parent_ticket_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("depends_on_ticket_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("stack_index", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("stack_total", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            op.f("fk_tickets_parent_ticket_id_tickets"),
            "tickets",
            ["parent_ticket_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch_op.create_foreign_key(
            op.f("fk_tickets_depends_on_ticket_id_tickets"),
            "tickets",
            ["depends_on_ticket_id"],
            ["id"],
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("tickets") as batch_op:
        batch_op.drop_constraint(op.f("fk_tickets_depends_on_ticket_id_tickets"), type_="foreignkey")
        batch_op.drop_constraint(op.f("fk_tickets_parent_ticket_id_tickets"), type_="foreignkey")
        batch_op.drop_column("stack_total")
        batch_op.drop_column("stack_index")
        batch_op.drop_column("depends_on_ticket_id")
        batch_op.drop_column("parent_ticket_id")
