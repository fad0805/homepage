"""allow several calendars per provider

Revision ID: 8f978e6d10e4
Revises: ad2eb9bc8e3f
Create Date: 2026-12-13
"""

from typing import Sequence, Union

from alembic import op

revision: str = "8f978e6d10e4"
down_revision: Union[str, Sequence[str], None] = "ad2eb9bc8e3f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Google Calendar and TickTick expose one feed per calendar/list, so a
    # single row per provider is too restrictive.
    op.drop_constraint(
        "uq_calendar_sources_user_provider",
        "calendar_sources",
        type_="unique",
    )
    op.create_index(
        "ix_calendar_sources_user_provider",
        "calendar_sources",
        ["user_id", "provider"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_calendar_sources_user_provider",
        table_name="calendar_sources",
    )
    op.create_unique_constraint(
        "uq_calendar_sources_user_provider",
        "calendar_sources",
        ["user_id", "provider"],
    )
