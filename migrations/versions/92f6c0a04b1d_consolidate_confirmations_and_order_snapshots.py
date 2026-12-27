"""consolidate confirmations and add order snapshots

Revision ID: 92f6c0a04b1d
Revises: e1b8c4f2a901
Create Date: 2026-12-27 15:35:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "92f6c0a04b1d"
down_revision: Union[str, None] = "e1b8c4f2a901"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column("delivery_address_snapshot", sa.String(length=500), nullable=True),
    )
    op.add_column(
        "orders",
        sa.Column("restaurant_name_snapshot", sa.String(length=160), nullable=True),
    )
    op.add_column(
        "checkout_confirmations",
        sa.Column("legacy_confirmation_id", sa.Integer(), nullable=True),
    )
    op.create_index(
        "uq_checkout_confirmations_legacy_id",
        "checkout_confirmations",
        ["legacy_confirmation_id"],
        unique=True,
        postgresql_where=sa.text("legacy_confirmation_id IS NOT NULL"),
        sqlite_where=sa.text("legacy_confirmation_id IS NOT NULL"),
    )

    for column, column_type in (
        ("cart_id", sa.Integer()),
        ("token_hash", sa.String(length=64)),
        ("snapshot_hash", sa.String(length=64)),
        ("total", sa.Integer()),
        ("eta_minutes", sa.Integer()),
        ("eta_lat", sa.Float()),
        ("eta_lng", sa.Float()),
        ("expires_at", sa.DateTime(timezone=True)),
    ):
        op.alter_column(
            "checkout_confirmations",
            column,
            existing_type=column_type,
            nullable=True,
        )

    op.execute(
        sa.text(
            """
            INSERT INTO checkout_confirmations (
                user_id,
                cart_id,
                order_id,
                token_hash,
                snapshot_hash,
                total,
                budget_limit,
                eta_minutes,
                eta_lat,
                eta_lng,
                expires_at,
                used_at,
                created_at,
                legacy_confirmation_id
            )
            SELECT
                user_id,
                NULL,
                order_id,
                NULL,
                NULL,
                NULL,
                NULL,
                NULL,
                NULL,
                NULL,
                NULL,
                CASE WHEN confirmed THEN CURRENT_TIMESTAMP ELSE NULL END,
                CURRENT_TIMESTAMP,
                id
            FROM confirmations
            """
        )
    )
    op.drop_index("ix_confirmations_user_id", table_name="confirmations")
    op.drop_index("ix_confirmations_order_id", table_name="confirmations")
    op.drop_table("confirmations")


def downgrade() -> None:
    op.create_table(
        "confirmations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.Integer(), nullable=False),
        sa.Column("confirmed", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_confirmations_order_id", "confirmations", ["order_id"])
    op.create_index("ix_confirmations_user_id", "confirmations", ["user_id"])
    op.execute(
        sa.text(
            """
            INSERT INTO confirmations (id, user_id, order_id, confirmed)
            SELECT
                legacy_confirmation_id,
                user_id,
                order_id,
                used_at IS NOT NULL
            FROM checkout_confirmations
            WHERE legacy_confirmation_id IS NOT NULL
            """
        )
    )
    op.execute(
        sa.text(
            """
            SELECT setval(
                pg_get_serial_sequence('confirmations', 'id'),
                COALESCE((SELECT MAX(id) FROM confirmations), 1),
                EXISTS(SELECT 1 FROM confirmations)
            )
            """
        )
    )
    op.execute(
        sa.text(
            """
            DELETE FROM checkout_confirmations
            WHERE legacy_confirmation_id IS NOT NULL
            """
        )
    )
    op.drop_index(
        "uq_checkout_confirmations_legacy_id",
        table_name="checkout_confirmations",
    )
    op.drop_column("checkout_confirmations", "legacy_confirmation_id")

    for column, column_type in (
        ("cart_id", sa.Integer()),
        ("token_hash", sa.String(length=64)),
        ("snapshot_hash", sa.String(length=64)),
        ("total", sa.Integer()),
        ("eta_minutes", sa.Integer()),
        ("eta_lat", sa.Float()),
        ("eta_lng", sa.Float()),
        ("expires_at", sa.DateTime(timezone=True)),
    ):
        op.alter_column(
            "checkout_confirmations",
            column,
            existing_type=column_type,
            nullable=False,
        )

    op.drop_column("orders", "restaurant_name_snapshot")
    op.drop_column("orders", "delivery_address_snapshot")
