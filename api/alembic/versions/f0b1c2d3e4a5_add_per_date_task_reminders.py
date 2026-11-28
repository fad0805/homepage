"""add per-date task reminders

Revision ID: f0b1c2d3e4a5
Revises: e9a1b2c3d4f5
Create Date: 2026-11-29 15:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f0b1c2d3e4a5"
down_revision: Union[str, None] = "e9a1b2c3d4f5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "reminders",
        sa.Column("reminder_date", sa.Date(), nullable=True),
    )
    op.drop_constraint(
        "uq_reminders_source_time",
        "reminders",
        type_="unique",
    )
    op.create_index(
        "uq_reminders_source_time_nodate",
        "reminders",
        ["user_id", "source_type", "source_id", "time_of_day"],
        unique=True,
        postgresql_where=sa.text("reminder_date IS NULL"),
        sqlite_where=sa.text("reminder_date IS NULL"),
    )
    op.create_index(
        "uq_reminders_source_date_time",
        "reminders",
        [
            "user_id",
            "source_type",
            "source_id",
            "reminder_date",
            "time_of_day",
        ],
        unique=True,
        postgresql_where=sa.text("reminder_date IS NOT NULL"),
        sqlite_where=sa.text("reminder_date IS NOT NULL"),
    )


def downgrade() -> None:
    # The old schema cannot represent dated alarms, so remove them first.
    op.execute("DELETE FROM reminders WHERE reminder_date IS NOT NULL")
    op.execute(
        "DELETE FROM reminders WHERE id NOT IN ("
        "SELECT MIN(id) FROM reminders "
        "GROUP BY user_id, source_type, source_id, time_of_day)"
    )
    op.drop_index(
        "uq_reminders_source_date_time",
        table_name="reminders",
    )
    op.drop_index(
        "uq_reminders_source_time_nodate",
        table_name="reminders",
    )
    op.create_unique_constraint(
        "uq_reminders_source_time",
        "reminders",
        ["user_id", "source_type", "source_id", "time_of_day"],
    )
    op.drop_column("reminders", "reminder_date")
