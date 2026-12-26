"""add shared group orders

Revision ID: f4a19d2b7c10
Revises: c22bd01a04c2
Create Date: 2026-12-26 13:25:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f4a19d2b7c10"
down_revision: Union[str, None] = "c22bd01a04c2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("order_groups", sa.Column("share_code", sa.String(length=32), nullable=True))
    op.add_column("order_groups", sa.Column("city", sa.String(length=80), nullable=True))
    op.add_column(
        "order_groups",
        sa.Column("status", sa.String(length=24), nullable=False, server_default="OPEN"),
    )
    op.add_column(
        "order_groups",
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.execute("UPDATE order_groups SET share_code = 'grp_' || id::text WHERE share_code IS NULL")
    op.alter_column("order_groups", "share_code", nullable=False)
    op.create_index("ix_order_groups_share_code", "order_groups", ["share_code"], unique=True)

    op.create_table(
        "order_group_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("group_id", sa.Integer(), sa.ForeignKey("order_groups.id"), nullable=False),
        sa.Column("dish_id", sa.String(length=8), sa.ForeignKey("dishes.id"), nullable=False),
        sa.Column("added_by", sa.String(length=80), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("unit_price", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_order_group_items_group_id", "order_group_items", ["group_id"])
    op.create_index("ix_order_group_items_dish_id", "order_group_items", ["dish_id"])


def downgrade() -> None:
    op.drop_index("ix_order_group_items_dish_id", table_name="order_group_items")
    op.drop_index("ix_order_group_items_group_id", table_name="order_group_items")
    op.drop_table("order_group_items")
    op.drop_index("ix_order_groups_share_code", table_name="order_groups")
    op.drop_column("order_groups", "created_at")
    op.drop_column("order_groups", "status")
    op.drop_column("order_groups", "city")
    op.drop_column("order_groups", "share_code")
