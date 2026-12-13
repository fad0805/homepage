"""normalize site visit traffic sources

Revision ID: b7e2c4d9f1a3
Revises: 89657a8b2d09
Create Date: 2026-12-13
"""

import os
from typing import Sequence, Union
from urllib.parse import urlparse

import sqlalchemy as sa
from alembic import op

revision: str = "b7e2c4d9f1a3"
down_revision: Union[str, Sequence[str], None] = "89657a8b2d09"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _configured_site_host() -> str | None:
    value = (os.getenv("SITE_URL") or "").strip()
    if not value:
        return None

    host = urlparse(value).hostname
    if not host:
        return None

    host = host.lower()
    return host.removeprefix("www.") or None


def _derived_site_host(connection) -> str | None:
    """Find the site host from the rows the old fallback turned into referrals."""
    row = connection.execute(
        sa.text(
            """
            SELECT source
            FROM site_visits
            WHERE source NOT IN ('direct', 'internal')
              AND (
                referrer LIKE 'https://' || source || path || '%'
                OR referrer LIKE 'http://' || source || path || '%'
                OR referrer LIKE 'https://www.' || source || path || '%'
                OR referrer LIKE 'http://www.' || source || path || '%'
              )
            GROUP BY source
            ORDER BY count(*) DESC
            LIMIT 1
            """
        )
    ).first()

    if not row or not row[0]:
        return None

    host = str(row[0]).lower()
    return host.removeprefix("www.") or None


def upgrade() -> None:
    connection = op.get_bind()
    host = _configured_site_host() or _derived_site_host(connection)
    if not host:
        return

    # The tracker sends an empty referrer for direct visits. The API used to
    # fall back to the POST's Referer header, which is the current page URL;
    # those rows are direct visits, not internal referrals.
    connection.execute(
        sa.text(
            """
            UPDATE site_visits
            SET source = 'direct', referrer = NULL
            WHERE source = :host
              AND (
                referrer LIKE 'https://' || :host || path || '%'
                OR referrer LIKE 'http://' || :host || path || '%'
                OR referrer LIKE 'https://www.' || :host || path || '%'
                OR referrer LIKE 'http://www.' || :host || path || '%'
              )
            """
        ),
        {"host": host},
    )

    # Anything left that points at the site itself is a genuine internal move.
    connection.execute(
        sa.text(
            """
            UPDATE site_visits
            SET source = 'internal'
            WHERE source = :host
              AND referrer IS NOT NULL
            """
        ),
        {"host": host},
    )

    # Rows without a referrer are direct, even if an older cleanup left the
    # site host in the source column.
    connection.execute(
        sa.text(
            """
            UPDATE site_visits
            SET source = 'direct', referrer = NULL
            WHERE source = :host
            """
        ),
        {"host": host},
    )


def downgrade() -> None:
    # The original self-referrer URLs are not recoverable. Keeping the
    # normalized values is safer than guessing them back.
    pass
