"""add cart status, partial unique index, and orders.confirmation_id guard

Revision ID: e1b8c4f2a901
Revises: d7e2a91c4f30
Create Date: 2026-12-26 15:45:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e1b8c4f2a901"
down_revision: Union[str, None] = "d7e2a91c4f30"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "carts",
        sa.Column("status", sa.String(length=24), nullable=False, server_default="open"),
    )
    op.create_index("ix_carts_status", "carts", ["status"])

    # Replace old unique index on carts(user_id) with partial unique index for open carts only.
    op.execute("DROP INDEX IF EXISTS ix_carts_user_id;")
    op.create_index("ix_carts_user_id", "carts", ["user_id"], unique=False)
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_carts_one_open_per_user
        ON carts (user_id)
        WHERE status = 'open';
        """
    )

    op.add_column(
        "orders",
        sa.Column("confirmation_id", sa.Integer(), nullable=True),
    )
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_orders_confirmation_id
        ON orders (confirmation_id)
        WHERE confirmation_id IS NOT NULL;
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_orders_confirmation_id;")
    op.drop_column("orders", "confirmation_id")

    op.execute("DROP INDEX IF EXISTS uq_carts_one_open_per_user;")
    op.drop_index("ix_carts_status", table_name="carts")
    op.drop_column("carts", "status")
