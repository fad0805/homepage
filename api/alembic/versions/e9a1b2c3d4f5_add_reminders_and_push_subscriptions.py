"""add reminders and web push subscriptions

Revision ID: e9a1b2c3d4f5
Revises: c1d2e3f4a5b7
Create Date: 2026-11-29 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e9a1b2c3d4f5"
down_revision: Union[str, None] = "c1d2e3f4a5b7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "reminders",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("source_type", sa.String(length=16), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("time_of_day", sa.String(length=5), nullable=False),
        sa.Column(
            "enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_reminders_user_id",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "user_id",
            "source_type",
            "source_id",
            "time_of_day",
            name="uq_reminders_source_time",
        ),
    )
    op.create_index("ix_reminders_user_id", "reminders", ["user_id"])
    op.create_index(
        "ix_reminders_user_source",
        "reminders",
        ["user_id", "source_type", "source_id"],
    )
    op.create_index("ix_reminders_enabled", "reminders", ["enabled"])

    op.create_table(
        "reminder_deliveries",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("reminder_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("source_type", sa.String(length=16), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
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
            ["reminder_id"],
            ["reminders.id"],
            name="fk_reminder_deliveries_reminder_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_reminder_deliveries_user_id",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "reminder_id",
            "fire_date",
            "scheduled_at",
            name="uq_reminder_deliveries_target",
        ),
    )
    op.create_index(
        "ix_reminder_deliveries_reminder_id",
        "reminder_deliveries",
        ["reminder_id"],
    )
    op.create_index(
        "ix_reminder_deliveries_user_id",
        "reminder_deliveries",
        ["user_id"],
    )
    op.create_index(
        "ix_reminder_deliveries_user_source",
        "reminder_deliveries",
        ["user_id", "source_type", "source_id"],
    )
    op.create_index(
        "ix_reminder_deliveries_scheduled_at",
        "reminder_deliveries",
        ["scheduled_at"],
    )

    op.create_table(
        "push_subscriptions",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("p256dh", sa.String(length=255), nullable=False),
        sa.Column("auth", sa.String(length=255), nullable=False),
        sa.Column("user_agent", sa.String(length=512), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("last_success_at", sa.DateTime(), nullable=True),
        sa.Column("disabled_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_push_subscriptions_user_id",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "endpoint",
            name="uq_push_subscriptions_endpoint",
        ),
    )
    op.create_index(
        "ix_push_subscriptions_user_id",
        "push_subscriptions",
        ["user_id"],
    )
    op.create_index(
        "ix_push_subscriptions_user_active",
        "push_subscriptions",
        ["user_id", "disabled_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_push_subscriptions_user_active",
        table_name="push_subscriptions",
    )
    op.drop_index(
        "ix_push_subscriptions_user_id",
        table_name="push_subscriptions",
    )
    op.drop_table("push_subscriptions")

    op.drop_index(
        "ix_reminder_deliveries_scheduled_at",
        table_name="reminder_deliveries",
    )
    op.drop_index(
        "ix_reminder_deliveries_user_source",
        table_name="reminder_deliveries",
    )
    op.drop_index(
        "ix_reminder_deliveries_user_id",
        table_name="reminder_deliveries",
    )
    op.drop_index(
        "ix_reminder_deliveries_reminder_id",
        table_name="reminder_deliveries",
    )
    op.drop_table("reminder_deliveries")

    op.drop_index("ix_reminders_enabled", table_name="reminders")
    op.drop_index("ix_reminders_user_source", table_name="reminders")
    op.drop_index("ix_reminders_user_id", table_name="reminders")
    op.drop_table("reminders")
