"""Secret iCal feed for one account's planner."""

import os
import secrets
from datetime import datetime, timezone
from urllib.parse import urlsplit

from .common import *  # noqa: F401,F403
from .tasks import maintain_tasks

from core.planner_feed import (
    build_calendar,
    special_date_entry,
    task_entry,
)
from models.bookmark import BookmarkRoutine
from models.planner import PlannerTask
from models.planner_feed import PlannerFeedToken

TOKEN_BYTES = 32


def _uid_host() -> str:
    """A stable UID domain so re-imported events keep their identity."""
    site = (os.getenv("SITE_URL") or "").strip()
    if site:
        host = urlsplit(site).hostname
        if host:
            return host
    return "missing-island.local"


def _state(row: PlannerFeedToken | None) -> dict:
    return {
        "enabled": row is not None,
        "token": row.token if row is not None else None,
        "created_at": row.created_at if row is not None else None,
        "last_used_at": row.last_used_at if row is not None else None,
    }


def _load(db: Session, user_id: int) -> PlannerFeedToken | None:
    return (
        db.query(PlannerFeedToken)
        .filter(PlannerFeedToken.user_id == user_id)
        .first()
    )


def get_feed_state(db: Session, user_id: int) -> dict:
    return _state(_load(db, user_id))


def enable_feed(db: Session, user_id: int, rotate: bool = False) -> dict:
    row = _load(db, user_id)
    if row is None:
        row = PlannerFeedToken(
            user_id=user_id,
            token=secrets.token_urlsafe(TOKEN_BYTES),
        )
        db.add(row)
    elif rotate:
        row.token = secrets.token_urlsafe(TOKEN_BYTES)
        row.last_used_at = None
        row.last_ip = None
    db.commit()
    db.refresh(row)
    return _state(row)


def disable_feed(db: Session, user_id: int) -> dict:
    row = _load(db, user_id)
    if row is not None:
        db.delete(row)
        db.commit()
    return _state(None)


def resolve_feed_token(
    db: Session,
    token: str,
    ip_address: str | None = None,
) -> int | None:
    """Return the owner of a live feed token and record the access."""
    if not token or len(token) > 64:
        return None
    row = (
        db.query(PlannerFeedToken)
        .filter(PlannerFeedToken.token == token)
        .first()
    )
    if row is None:
        return None
    row.last_used_at = datetime.now(timezone.utc).replace(tzinfo=None)
    row.last_ip = (ip_address or "")[:45] or None
    db.commit()
    return row.user_id


def build_feed(db: Session, user_id: int) -> str:
    """Render the account's planner tasks and anniversaries as iCal text."""
    # The feed is read by external calendars, so it may be the only reader
    # an account has. Run the same lazy lifecycle pass as the planner UI so
    # expired tasks are deactivated and drop out of the feed on their own.
    maintain_tasks(db, user_id)
    host = _uid_host()
    entries: list[dict] = []
    tasks = (
        db.query(PlannerTask)
        .filter(
            PlannerTask.user_id == user_id,
            PlannerTask.status == "active",
            PlannerTask.start_date.isnot(None),
        )
        .order_by(PlannerTask.start_date.asc(), PlannerTask.id.asc())
        .all()
    )
    for task in tasks:
        entry = task_entry(task, host)
        if entry is not None:
            entries.append(entry)
    routines = (
        db.query(BookmarkRoutine)
        .filter(
            BookmarkRoutine.user_id == user_id,
            BookmarkRoutine.calendar_only.is_(True),
        )
        .order_by(BookmarkRoutine.id.asc())
        .all()
    )
    for routine in routines:
        entry = special_date_entry(routine, host)
        if entry is not None:
            entries.append(entry)
    entries.sort(key=lambda item: (item["start"], item["title"]))
    return build_calendar(entries)
