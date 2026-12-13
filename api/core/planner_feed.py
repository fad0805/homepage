"""Publish the planner as an iCal feed.

Everything here is a pure string transformation so the format can be tested
without a database. The caller supplies already-normalized entries.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

PRODID = "-//Missing Island//Planner//KO"
CALENDAR_NAME = "부록"
REFRESH_INTERVAL = "PT15M"
LINE_LIMIT = 75
KST = ZoneInfo("Asia/Seoul")


def escape_text(value: str) -> str:
    """Escape a TEXT property value per RFC 5545 section 3.3.11."""
    return (
        value.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace("\r", "\\n")
    )


def fold_line(line: str) -> str:
    """Fold one content line at 75 octets, never splitting a character."""
    encoded = line.encode("utf-8")
    if len(encoded) <= LINE_LIMIT:
        return line
    parts: list[bytes] = []
    buffer = b""
    for character in line:
        chunk = character.encode("utf-8")
        if len(buffer) + len(chunk) > LINE_LIMIT:
            parts.append(buffer)
            buffer = b" " + chunk
        else:
            buffer += chunk
    parts.append(buffer)
    return "\r\n".join(part.decode("utf-8") for part in parts)


def _date_value(value: date) -> str:
    return value.strftime("%Y%m%d")


def _stamp(value: datetime) -> str:
    moment = value
    if moment.tzinfo is not None:
        moment = moment.astimezone(timezone.utc)
    return moment.strftime("%Y%m%dT%H%M%SZ")


def build_calendar(entries: list[dict], now: datetime | None = None) -> str:
    """Render normalized entries into one VCALENDAR document.

    Each entry is ``{uid, title, description, start, end, rrule, stamp}`` where
    ``start``/``end`` are inclusive dates.
    """
    stamp = _stamp(now or datetime.now(timezone.utc))
    lines: list[str] = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{escape_text(CALENDAR_NAME)}",
        f"REFRESH-INTERVAL;VALUE=DURATION:{REFRESH_INTERVAL}",
        f"X-PUBLISHED-TTL:{REFRESH_INTERVAL}",
    ]
    for entry in entries:
        start: date = entry["start"]
        end: date = entry["end"]
        if end < start:
            end = start
        # An all-day DTEND is exclusive, so copy the inclusive end forward.
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{entry['uid']}",
                f"DTSTAMP:{_stamp(entry.get('stamp') or now or datetime.now(timezone.utc))}",
                f"DTSTART;VALUE=DATE:{_date_value(start)}",
                f"DTEND;VALUE=DATE:{_date_value(end + timedelta(days=1))}",
                f"SUMMARY:{escape_text(entry['title'])}",
                "STATUS:CONFIRMED",
            ]
        )
        description = (entry.get("description") or "").strip()
        if description:
            lines.append(f"DESCRIPTION:{escape_text(description)}")
        rrule = (entry.get("rrule") or "").strip()
        if rrule:
            lines.append(f"RRULE:{rrule}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold_line(line) for line in lines) + "\r\n"


def task_entry(
    task,
    host: str,
    today: date | None = None,
) -> dict | None:
    """Convert a PlannerTask row into an entry, or skip it."""
    if task.status != "active" or task.schedule_type not in ("single", "range"):
        return None
    if task.start_date is None:
        return None
    current = today or datetime.now(KST).date()
    # A task whose deadline has passed must not show up, even if the lazy
    # lifecycle pass has not moved it to inactive yet.
    if task.end_date is not None and task.end_date < current:
        return None
    if task.schedule_type == "single":
        # A single task has a display start and a deadline window. Export it
        # as a one-day event on the start date so subscribing calendars show
        # it once, on the day the task was planned for. A task whose start
        # date has already passed moves to today so it stays visible until
        # its deadline.
        day = task.start_date or task.end_date
        if day < current:
            day = current
        start = day
        end = day
    else:
        start = task.start_date
        end = task.end_date or start
        if end < start:
            end = start
    return {
        "uid": f"planner-task-{task.id}@{host}",
        "title": task.title,
        "description": task.notes or "",
        "start": start,
        "end": end,
        "rrule": None,
        "stamp": task.updated_at or task.created_at,
    }


def special_date_entry(routine, host: str) -> dict | None:
    """Convert a calendar-only bookmark routine into an entry."""
    if not routine.calendar_only:
        return None
    if routine.frequency == "yearly":
        if not routine.month or not routine.day_of_month:
            return None
        # Anchor yearly anniversaries on a leap year so 2/29 is valid.
        try:
            start = date(2000, routine.month, routine.day_of_month)
        except ValueError:
            return None
        return {
            "uid": f"planner-special-{routine.id}@{host}",
            "title": routine.title,
            "description": "",
            "start": start,
            "end": start,
            "rrule": "FREQ=YEARLY",
            "stamp": routine.updated_at or routine.created_at,
        }
    if routine.frequency == "once":
        if routine.start_date is None:
            return None
        return {
            "uid": f"planner-special-{routine.id}@{host}",
            "title": routine.title,
            "description": "",
            "start": routine.start_date,
            "end": routine.start_date,
            "rrule": None,
            "stamp": routine.updated_at or routine.created_at,
        }
    return None
