"""Push notifications for D-day intervals and anniversaries."""

import asyncio
import logging
import time as time_module
from collections.abc import Callable
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.config import REMINDER_DELIVERY_RETENTION_DAYS
from core.reminders import (
    _active_subscriptions,
    push_is_configured,
    send_web_push,
)
from crud.calendar_reminders import purge_old_deliveries
from crud.reminders import DISPATCH_GRACE_MINUTES, MAX_ATTEMPTS
from db.session import SessionLocal
from models.bookmark import BookmarkDateMarker, BookmarkRoutine
from models.calendar_reminders import CalendarNotificationDelivery
from schemas.bookmark import CALENDAR_ALARM_TIMES

logger = logging.getLogger("uvicorn.error")

KST = ZoneInfo("Asia/Seoul")
TICK_SECONDS = 15
ADVISORY_LOCK_KEY = 918273646
DELIVERY_PURGE_INTERVAL = timedelta(hours=6)
_last_purge: datetime | None = None
_sender_type = Callable[[object, dict], str]


def date_marker_detail_occurs_on(
    marker: BookmarkDateMarker,
    detail: str,
    occurrence: date,
) -> bool:
    if occurrence < marker.marker_date:
        return False
    if detail == "base":
        return occurrence == marker.marker_date
    try:
        unit, raw_value = detail.split(":", 1)
        value = int(raw_value)
    except (ValueError, AttributeError):
        return False
    if value < 1:
        return False
    if unit == "day":
        return (occurrence - marker.marker_date).days % value == 0
    if unit == "year":
        return (
            occurrence.month == marker.marker_date.month
            and occurrence.day == marker.marker_date.day
            and (occurrence.year - marker.marker_date.year) % value == 0
        )
    return False


def special_date_occurs_on(
    routine: BookmarkRoutine,
    occurrence: date,
) -> bool:
    if routine.frequency == "yearly":
        return (
            routine.month == occurrence.month
            and routine.day_of_month == occurrence.day
        )
    if routine.frequency == "once":
        return occurrence == routine.start_date
    return False


def _marker_targets(
    marker: BookmarkDateMarker,
) -> list[tuple[str, list[dict]]]:
    targets: list[tuple[str, list[dict]]] = []
    if marker.base_notify:
        targets.append(("base", marker.base_alarms or []))
    for interval in marker.intervals or []:
        if not isinstance(interval, dict) or not interval.get("notify"):
            continue
        unit = interval.get("unit")
        value = interval.get("value")
        if unit not in ("day", "year") or value is None:
            continue
        targets.append(
            (
                f"{unit}:{int(value)}",
                interval.get("alarms") or [],
            )
        )
    return targets


def _try_lock(db: Session) -> bool:
    bind = db.get_bind()
    if bind is None or bind.dialect.name != "postgresql":
        return True
    return bool(
        db.execute(
            text("SELECT pg_try_advisory_lock(:key)"),
            {"key": ADVISORY_LOCK_KEY},
        ).scalar()
    )


def _unlock(db: Session) -> None:
    bind = db.get_bind()
    if bind is None or bind.dialect.name != "postgresql":
        return
    db.execute(
        text("SELECT pg_advisory_unlock(:key)"),
        {"key": ADVISORY_LOCK_KEY},
    )
    db.commit()


def _delivery(
    db: Session,
    *,
    source_type: str,
    source_id: int,
    source_detail: str,
    fire_date: date,
    scheduled_at: datetime,
) -> CalendarNotificationDelivery | None:
    return (
        db.query(CalendarNotificationDelivery)
        .filter(
            CalendarNotificationDelivery.source_type == source_type,
            CalendarNotificationDelivery.source_id == source_id,
            CalendarNotificationDelivery.source_detail == source_detail,
            CalendarNotificationDelivery.fire_date == fire_date,
            CalendarNotificationDelivery.scheduled_at == scheduled_at,
        )
        .first()
    )


def dispatch_due_calendar_reminders(
    now_utc: datetime | None = None,
    sender: _sender_type | None = None,
    db: Session | None = None,
) -> int:
    """Send due D-day/anniversary alarms. Returns the sent count."""
    global _last_purge

    if not push_is_configured() and sender is None:
        return 0

    send = sender or send_web_push
    now_utc = now_utc or datetime.now(timezone.utc).replace(tzinfo=None)
    kst_now = now_utc.replace(tzinfo=timezone.utc).astimezone(KST)
    fire_date = kst_now.date()
    grace = timedelta(minutes=DISPATCH_GRACE_MINUTES)

    owns_session = db is None
    db = db or SessionLocal()
    sent = 0
    try:
        if not _try_lock(db):
            return 0

        if (
            _last_purge is None
            or now_utc - _last_purge >= DELIVERY_PURGE_INTERVAL
        ):
            try:
                purge_old_deliveries(
                    db,
                    before=now_utc
                    - timedelta(days=REMINDER_DELIVERY_RETENTION_DAYS),
                )
                _last_purge = now_utc
            except Exception:
                db.rollback()
                logger.exception(
                    "Could not purge old calendar deliveries"
                )

        targets: list[
            tuple[str, int, int, str, str, list[dict], object]
        ] = []
        for marker in (
            db.query(BookmarkDateMarker)
            .filter(BookmarkDateMarker.is_dday.is_(True))
            .all()
        ):
            for detail, alarms in _marker_targets(marker):
                targets.append(
                    (
                        "date_marker",
                        marker.id,
                        marker.user_id,
                        marker.title,
                        detail,
                        alarms,
                        marker,
                    )
                )
        for routine in (
            db.query(BookmarkRoutine)
            .filter(BookmarkRoutine.calendar_only.is_(True))
            .all()
        ):
            if not routine.notify_enabled:
                continue
            targets.append(
                (
                    "special_date",
                    routine.id,
                    routine.user_id,
                    routine.title,
                    "base",
                    routine.notify_alarms or [],
                    routine,
                )
            )

        for (
            source_type,
            source_id,
            user_id,
            title,
            detail,
            alarms,
            source,
        ) in targets:
            for alarm in alarms:
                if not isinstance(alarm, dict):
                    continue
                offset = int(alarm.get("offset", 0))
                time_value = alarm.get("time")
                if offset not in (0, -1):
                    continue
                if time_value not in CALENDAR_ALARM_TIMES:
                    continue
                occurrence = fire_date - timedelta(days=offset)
                if source_type == "date_marker":
                    due = date_marker_detail_occurs_on(
                        source,
                        detail,
                        occurrence,
                    )
                else:
                    due = special_date_occurs_on(source, occurrence)
                if not due:
                    continue

                hour, minute = (
                    int(part) for part in time_value.split(":")
                )
                scheduled_local = datetime.combine(
                    fire_date,
                    time(hour, minute),
                    tzinfo=KST,
                )
                scheduled_utc = scheduled_local.astimezone(
                    timezone.utc
                ).replace(tzinfo=None)
                if now_utc < scheduled_utc:
                    continue
                if now_utc - scheduled_utc > grace:
                    continue

                delivery = _delivery(
                    db,
                    source_type=source_type,
                    source_id=source_id,
                    source_detail=detail,
                    fire_date=fire_date,
                    scheduled_at=scheduled_utc,
                )
                if delivery is not None and delivery.sent_at is not None:
                    continue
                if (
                    delivery is not None
                    and delivery.status == "missing_subscription"
                ):
                    continue
                if delivery is not None and delivery.attempts >= MAX_ATTEMPTS:
                    continue

                if delivery is None:
                    delivery = CalendarNotificationDelivery(
                        user_id=user_id,
                        source_type=source_type,
                        source_id=source_id,
                        source_detail=detail,
                        fire_date=fire_date,
                        scheduled_at=scheduled_utc,
                        status="pending",
                        attempts=0,
                    )
                    db.add(delivery)
                    try:
                        db.commit()
                    except IntegrityError:
                        db.rollback()
                        continue

                subscriptions = _active_subscriptions(db, user_id)
                if not subscriptions:
                    delivery.status = "missing_subscription"
                    delivery.attempts = MAX_ATTEMPTS
                    delivery.error = "등록된 브라우저 구독이 없습니다."
                    db.commit()
                    continue

                payload = {
                    "title": (
                        "디데이 알림"
                        if source_type == "date_marker"
                        else "기념일 알림"
                    ),
                    "body": title,
                    "url": "/planner",
                    "tag": (
                        f"calendar-{source_type}-{source_id}-"
                        f"{detail}-{fire_date.isoformat()}"
                    ),
                    "icon": "/icons/icon-192.png",
                }
                successes = 0
                errors: list[str] = []
                for subscription in subscriptions:
                    try:
                        result = send(subscription, payload)
                    except Exception as exc:  # noqa: BLE001
                        errors.append(str(exc)[:300])
                        continue
                    if result == "ok":
                        successes += 1
                        subscription.last_success_at = now_utc
                    elif result == "gone":
                        subscription.disabled_at = now_utc
                    else:
                        errors.append(result)

                delivery.attempts += 1
                if successes:
                    delivery.status = "sent"
                    delivery.sent_at = now_utc
                    delivery.error = None
                    sent += 1
                else:
                    delivery.status = "failed"
                    delivery.error = (
                        "; ".join(errors)[:1000] or "전송에 실패했습니다."
                    )
                db.commit()
    except Exception:
        db.rollback()
        logger.exception("Calendar reminder dispatch failed")
    finally:
        try:
            _unlock(db)
        finally:
            if owns_session:
                db.close()
    return sent


async def calendar_reminder_loop() -> None:
    """Dispatch calendar alarms every 15 seconds, aligned to wall clock."""
    while True:
        try:
            await asyncio.to_thread(dispatch_due_calendar_reminders)
        except Exception:
            logger.exception("Calendar reminder loop iteration failed")
        now = time_module.monotonic()
        await asyncio.sleep(max(1.0, TICK_SECONDS - (now % TICK_SECONDS)))
