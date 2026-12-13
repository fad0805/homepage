"""add planner feed tokens

Revision ID: f5b6cc0ecf26
Revises: 8f978e6d10e4
Create Date: 2026-12-13
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f5b6cc0ecf26"
down_revision: Union[str, Sequence[str], None] = "8f978e6d10e4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "planner_feed_tokens",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("token", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.Column("last_ip", sa.String(length=45), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id"),
        sa.UniqueConstraint("token"),
    )
    op.create_index(
        "ix_planner_feed_tokens_user_id",
        "planner_feed_tokens",
        ["user_id"],
    )
    op.create_index(
        "ix_planner_feed_tokens_token",
        "planner_feed_tokens",
        ["token"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_planner_feed_tokens_token",
        table_name="planner_feed_tokens",
    )
    op.drop_index(
        "ix_planner_feed_tokens_user_id",
        table_name="planner_feed_tokens",
    )
    op.drop_table("planner_feed_tokens")
