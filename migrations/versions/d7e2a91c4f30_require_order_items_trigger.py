"""require at least one order_item per order (deferred constraint trigger)

Revision ID: d7e2a91c4f30
Revises: a9c4e12f8b01
Create Date: 2026-12-26 15:35:00.000000
"""

from typing import Sequence, Union

from alembic import op

revision: str = "d7e2a91c4f30"
down_revision: Union[str, None] = "a9c4e12f8b01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION enforce_order_has_items()
        RETURNS TRIGGER AS $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1
                FROM order_items
                WHERE order_id = NEW.id
            ) THEN
                RAISE EXCEPTION 'Order % must have at least one row in order_items', NEW.id
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER trg_orders_require_items
        AFTER INSERT ON orders
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION enforce_order_has_items();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_orders_require_items ON orders;")
    op.execute("DROP FUNCTION IF EXISTS enforce_order_has_items();")
