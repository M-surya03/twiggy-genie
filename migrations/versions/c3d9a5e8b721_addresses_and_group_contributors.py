"""add saved addresses and authenticated group contributors

Revision ID: c3d9a5e8b721
Revises: 92f6c0a04b1d
Create Date: 2026-12-27 22:30:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c3d9a5e8b721"
down_revision: Union[str, None] = "92f6c0a04b1d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "user_addresses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", name="fk_user_addresses_user_id_users"),
            nullable=False,
        ),
        sa.Column("label", sa.String(length=80), nullable=False),
        sa.Column("address", sa.String(length=500), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_user_addresses_user_id", "user_addresses", ["user_id"])
    op.create_index(
        "uq_user_addresses_default",
        "user_addresses",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("is_default = true"),
        sqlite_where=sa.text("is_default = 1"),
    )
    op.execute(
        sa.text(
            """
            INSERT INTO user_addresses (user_id, label, address, is_default)
            SELECT id, 'Default', address, true
            FROM users
            WHERE address IS NOT NULL AND trim(address) <> ''
            """
        )
    )

    with op.batch_alter_table("order_group_items") as batch_op:
        batch_op.add_column(
            sa.Column(
                "added_by_user_id",
                sa.Integer(),
                nullable=True,
            )
        )
        batch_op.create_foreign_key(
            "fk_order_group_items_added_by_user_id_users",
            "users",
            ["added_by_user_id"],
            ["id"],
        )
    op.create_index(
        "ix_order_group_items_added_by_user_id",
        "order_group_items",
        ["added_by_user_id"],
    )


def downgrade() -> None:
    connection = op.get_bind()
    extra_addresses = connection.execute(
        sa.text("SELECT count(*) FROM user_addresses WHERE is_default = false")
    ).scalar_one()
    identified_contributors = connection.execute(
        sa.text("SELECT count(*) FROM order_group_items WHERE added_by_user_id IS NOT NULL")
    ).scalar_one()
    if extra_addresses or identified_contributors:
        raise RuntimeError(
            "Cannot downgrade while saved non-default addresses or identified group "
            "contributions would be discarded."
        )

    op.drop_index("ix_order_group_items_added_by_user_id", table_name="order_group_items")
    with op.batch_alter_table("order_group_items") as batch_op:
        batch_op.drop_column("added_by_user_id")
    op.drop_index("uq_user_addresses_default", table_name="user_addresses")
    op.drop_index("ix_user_addresses_user_id", table_name="user_addresses")
    op.drop_table("user_addresses")
