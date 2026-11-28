"""track per-device delivery state

Revision ID: e7f8a9b0c1d3
Revises: d5e6f7a8b9c0
Create Date: 2026-11-30 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e7f8a9b0c1d3"
down_revision: Union[str, None] = "d5e6f7a8b9c0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "reminder_deliveries",
        sa.Column("delivered_subscription_ids", sa.JSON(), nullable=True),
    )
    op.add_column(
        "reminder_deliveries",
        sa.Column("failed_subscription_ids", sa.JSON(), nullable=True),
    )
    op.add_column(
        "calendar_notification_deliveries",
        sa.Column("delivered_subscription_ids", sa.JSON(), nullable=True),
    )
    op.add_column(
        "calendar_notification_deliveries",
        sa.Column("failed_subscription_ids", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column(
        "calendar_notification_deliveries",
        "failed_subscription_ids",
    )
    op.drop_column(
        "calendar_notification_deliveries",
        "delivered_subscription_ids",
    )
    op.drop_column("reminder_deliveries", "failed_subscription_ids")
    op.drop_column("reminder_deliveries", "delivered_subscription_ids")
