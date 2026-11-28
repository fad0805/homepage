"""add calendar notification settings and deliveries

Revision ID: d5e6f7a8b9c0
Revises: f0b1c2d3e4a5
Create Date: 2026-11-29 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d5e6f7a8b9c0"
down_revision: Union[str, None] = "f0b1c2d3e4a5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "bookmark_date_markers",
        sa.Column(
            "base_notify",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "bookmark_date_markers",
        sa.Column("base_alarms", sa.JSON(), nullable=True),
    )
    op.add_column(
        "bookmark_routines",
        sa.Column(
            "notify_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "bookmark_routines",
        sa.Column("notify_alarms", sa.JSON(), nullable=True),
    )

    op.create_table(
        "calendar_notification_deliveries",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("source_type", sa.String(length=16), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("source_detail", sa.String(length=32), nullable=False),
        sa.Column("fire_date", sa.Date(), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(), nullable=False),
        sa.Column("sent_at", sa.DateTime(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=24),
            nullable=False,
            server_default="pending",
        ),
        sa.Column(
            "attempts",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_calendar_notification_deliveries_user_id",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "source_type",
            "source_id",
            "source_detail",
            "fire_date",
            "scheduled_at",
            name="uq_calendar_notification_deliveries_target",
        ),
    )
    op.create_index(
        "ix_calendar_notification_deliveries_user_source",
        "calendar_notification_deliveries",
        ["user_id", "source_type", "source_id"],
    )
    op.create_index(
        "ix_calendar_notification_deliveries_scheduled_at",
        "calendar_notification_deliveries",
        ["scheduled_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_calendar_notification_deliveries_scheduled_at",
        table_name="calendar_notification_deliveries",
    )
    op.drop_index(
        "ix_calendar_notification_deliveries_user_source",
        table_name="calendar_notification_deliveries",
    )
    op.drop_table("calendar_notification_deliveries")
    op.drop_column("bookmark_routines", "notify_alarms")
    op.drop_column("bookmark_routines", "notify_enabled")
    op.drop_column("bookmark_date_markers", "base_alarms")
    op.drop_column("bookmark_date_markers", "base_notify")
