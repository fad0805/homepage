"""add ticktick accounts

Revision ID: 89657a8b2d09
Revises: f5b6cc0ecf26
Create Date: 2026-12-13
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "89657a8b2d09"
down_revision: Union[str, Sequence[str], None] = "f5b6cc0ecf26"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ticktick_accounts",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("access_token", sa.Text(), nullable=True),
        sa.Column("refresh_token", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("scope", sa.String(length=64), nullable=True),
        sa.Column(
            "enabled",
            sa.Boolean(),
            nullable=False,
            server_default="true",
        ),
        sa.Column("cache_text", sa.Text(), nullable=True),
        sa.Column("fetched_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.String(length=255), nullable=True),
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
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id"),
    )
    op.create_index(
        "ix_ticktick_accounts_user_id",
        "ticktick_accounts",
        ["user_id"],
    )
    # TickTick is now read through the Open API. Remove any feed URL that was
    # stored while it was handled as an iCal source.
    op.execute(
        "DELETE FROM calendar_sources WHERE provider = 'ticktick'"
    )


def downgrade() -> None:
    op.drop_index(
        "ix_ticktick_accounts_user_id",
        table_name="ticktick_accounts",
    )
    op.drop_table("ticktick_accounts")
