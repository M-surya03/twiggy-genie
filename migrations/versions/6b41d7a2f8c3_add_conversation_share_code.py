"""add conversation share codes

Revision ID: 6b41d7a2f8c3
Revises: c3d9a5e8b721
Create Date: 2026-12-29 09:20:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "6b41d7a2f8c3"
down_revision: Union[str, None] = "c3d9a5e8b721"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "conversation_messages",
        sa.Column("share_code", sa.String(length=32), nullable=True),
    )
    op.create_index(
        "ix_conversation_messages_share_code",
        "conversation_messages",
        ["share_code"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_conversation_messages_share_code",
        table_name="conversation_messages",
    )
    op.drop_column("conversation_messages", "share_code")
