"""Browser push reminders for bookmark routines and planner tasks.

A single asyncio loop runs inside the API container. It scans the small set of
enabled reminders every 15 seconds and sends Web Push messages for alarms that
are due now (or that were missed by a restart within a short grace window).
Delivery rows make every alarm idempotent per local date.
"""

import asyncio
import json
import logging
import time as time_module
from collections.abc import Callable
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.config import (
    REMINDER_DELIVERY_RETENTION_DAYS,
    VAPID_PRIVATE_KEY,
    VAPID_PUBLIC_KEY,
    VAPID_SUBJECT,
)
from core.push_security import (
    PushEndpointBlocked,
    PushEndpointUnresolved,
    validate_push_endpoint,
)
from crud.bookmark.common import (
    _check_period_start,
    _check_period_type,
    _quarter_start,
    _routine_window_bounds,
)
from crud.bookmark.schedule import _routine_due_on_day
from crud.reminders import (
    DISPATCH_GRACE_MINUTES,
    MAX_ATTEMPTS,
    delete_for_source,
    get_source,
    purge_old_deliveries,
)
from db.session import engine
from models.bookmark import BookmarkRoutine, BookmarkRoutineCheck
from models.planner import PlannerTask
from models.reminders import (
    PushSubscription,
    Reminder,
    ReminderDelivery,
)

logger = logging.getLogger("uvicorn.error")

KST = ZoneInfo("Asia/Seoul")
TICK_SECONDS = 15
ADVISORY_LOCK_KEY = 918273645
DELIVERY_PURGE_INTERVAL = timedelta(hours=6)
_last_delivery_purge: datetime | None = None
_sender_type = Callable[[PushSubscription, dict], str]


def push_is_configured() -> bool:
    return bool(VAPID_PRIVATE_KEY and VAPID_PUBLIC_KEY)


def routine_fires_on(routine: BookmarkRoutine, day: date) -> bool:
    """True when a routine has a scheduled slot on ``day`` (KST)."""
    if routine.calendar_only or not routine.active:
        return False
    if routine.start_date is not None and day < routine.start_date:
        return False
    if routine.end_date is not None and day > routine.end_date:
        return False

    if routine.tracking_mode == "count":
        period_start = _check_period_start(routine, day)
        bounds = _routine_window_bounds(routine, period_start)
        if bounds is not None and not (bounds[0] <= day <= bounds[1]):
            return False
        if routine.frequency == "quarterly" and routine.month is not None:
            return _quarter_start(day).month == routine.month
        return True

    if routine.frequency == "quarterly":
        return day == _quarter_start(day) and (
            routine.month is None
            or _quarter_start(day).month == routine.month
        )
    return _routine_due_on_day(routine, day)


def task_fires_on(task: PlannerTask, day: date) -> bool:
    """True when a task is active on ``day`` (KST)."""
    if task.status != "active" or task.schedule_type == "undated":
        return False
    if task.start_date is None or task.end_date is None:
        return False
    return task.start_date <= day <= task.end_date


def routine_is_done_on(
    db: Session,
    routine: BookmarkRoutine,
    day: date,
) -> bool:
    """True when this routine's current period is already complete.

    A weekly count routine stops reminding once its target is reached, and a
    daily/date routine stops once that day is checked. This keeps alarms from
    repeating after the user finished the task.
    """
    period_type = _check_period_type(routine)
    period_start = _check_period_start(routine, day)
    row = (
        db.query(BookmarkRoutineCheck)
        .filter(
            BookmarkRoutineCheck.user_id == routine.user_id,
            BookmarkRoutineCheck.routine_id == routine.id,
            BookmarkRoutineCheck.period_type == period_type,
            BookmarkRoutineCheck.period_start == period_start,
        )
        .first()
    )
    if row is None:
        return False
    count = int(row.count or 0)
    if bool(row.manual_done):
        return True
    if routine.tracking_mode == "count" and routine.frequency != "daily":
        return count >= max(1, int(routine.target_count or 1))
    return count > 0


def _source_for(db: Session, reminder: Reminder):
    return get_source(
        db,
        reminder.user_id,
        reminder.source_type,
        reminder.source_id,
    )


def _payload_for(reminder: Reminder, source) -> dict:
    if reminder.source_type == "routine":
        return {
            "title": "루틴 알림",
            "body": source.title,
            "url": "/bookmark",
            "tag": f"reminder-{reminder.id}-{reminder.time_of_day}",
            "icon": "/icons/icon-192.png",
        }
    return {
        "title": "일정 알림",
        "body": source.title,
        "url": "/planner",
        "tag": f"reminder-{reminder.id}-{reminder.time_of_day}",
        "icon": "/icons/icon-192.png",
    }


def send_web_push(subscription: PushSubscription, payload: dict) -> str:
    """Send one Web Push message.

    Returns ``ok``, ``gone`` (subscription expired) or ``not_configured``.
    Other failures raise and are recorded by the caller.
    """
    if not push_is_configured():
        return "not_configured"

    try:
        validate_push_endpoint(subscription.endpoint)
    except PushEndpointUnresolved:
        # A transient DNS failure should be retried, not treated as a
        # permanently invalid subscription.
        raise
    except PushEndpointBlocked:
        return "gone"

    # Imported lazily so the API and tests can run without the optional
    # dependency until browser notifications are actually enabled.
    import requests
    from pywebpush import WebPushException, webpush

    class NoRedirectSession(requests.Session):
        def request(self, method, url, **kwargs):
            # Never follow a redirect from a push endpoint.
            kwargs["allow_redirects"] = False
            return super().request(method, url, **kwargs)

    session = NoRedirectSession()
    session.trust_env = False

    try:
        webpush(
            subscription_info={
                "endpoint": subscription.endpoint,
                "keys": {
                    "p256dh": subscription.p256dh,
                    "auth": subscription.auth,
                },
            },
            data=json.dumps(payload, ensure_ascii=False),
            vapid_private_key=VAPID_PRIVATE_KEY,
            vapid_claims={"sub": VAPID_SUBJECT},
            ttl=600,
            timeout=10,
            headers={"Urgency": "high"},
            requests_session=session,
        )
        return "ok"
    except WebPushException as exc:
        response = getattr(exc, "response", None)
        if getattr(response, "status_code", None) in (404, 410):
            return "gone"
        raise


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


def _due_delivery(
    db: Session,
    reminder: Reminder,
    fire_date: date,
    scheduled_at: datetime,
) -> ReminderDelivery | None:
    return (
        db.query(ReminderDelivery)
        .filter(
            ReminderDelivery.reminder_id == reminder.id,
            ReminderDelivery.fire_date == fire_date,
            ReminderDelivery.scheduled_at == scheduled_at,
        )
        .first()
    )


def _active_subscriptions(
    db: Session,
    user_id: int,
) -> list[PushSubscription]:
    return (
        db.query(PushSubscription)
        .filter(
            PushSubscription.user_id == user_id,
            PushSubscription.disabled_at.is_(None),
        )
        .all()
    )


def _subscription_ids(values) -> set[int]:
    ids: set[int] = set()
    for value in values or []:
        try:
            ids.add(int(value))
        except (TypeError, ValueError):
            continue
    return ids


def _deliver_to_subscriptions(
    delivery,
    subscriptions: list[PushSubscription],
    payload: dict,
    send: _sender_type,
    now_utc: datetime,
) -> bool:
    """Send to devices that have not received this delivery yet.

    Devices that already succeeded are recorded on the delivery row and never
    receive the same notification again. Failed devices are retried on the next
    tick until MAX_ATTEMPTS or the grace window ends.
    """
    delivered = _subscription_ids(delivery.delivered_subscription_ids)
    failed = _subscription_ids(delivery.failed_subscription_ids)

    if not subscriptions:
        delivery.attempts += 1
        delivery.delivered_subscription_ids = sorted(delivered)
        delivery.failed_subscription_ids = sorted(failed)
        if delivered:
            delivery.status = "sent"
            delivery.sent_at = now_utc
            delivery.error = None
            return True
        delivery.status = "missing_subscription"
        delivery.attempts = MAX_ATTEMPTS
        delivery.error = "등록된 브라우저 구독이 없습니다."
        return False

    errors: list[str] = []
    for subscription in subscriptions:
        if subscription.id in delivered:
            continue
        try:
            result = send(subscription, payload)
        except Exception as exc:  # noqa: BLE001 - log per endpoint
            errors.append(str(exc)[:300])
            failed.add(subscription.id)
            continue
        if result == "ok":
            delivered.add(subscription.id)
            failed.discard(subscription.id)
            subscription.last_success_at = now_utc
        elif result == "gone":
            delivered.add(subscription.id)
            failed.discard(subscription.id)
            subscription.disabled_at = now_utc
        else:
            errors.append(result)
            failed.add(subscription.id)

    delivery.attempts += 1
    delivery.delivered_subscription_ids = sorted(delivered)
    delivery.failed_subscription_ids = sorted(failed)
    remaining = [
        subscription
        for subscription in subscriptions
        if subscription.id not in delivered
    ]
    if remaining:
        delivery.status = "partial"
        delivery.sent_at = None
        delivery.error = "; ".join(errors)[:1000] or None
    else:
        delivery.status = "sent"
        delivery.sent_at = now_utc
        delivery.error = None
    return bool(delivered)


def dispatch_due_reminders(
    now_utc: datetime | None = None,
    sender: _sender_type | None = None,
    db: Session | None = None,
) -> int:
    """Send every reminder that is due right now. Returns sent count."""
    global _last_delivery_purge

    if not push_is_configured() and sender is None:
        return 0

    send = sender or send_web_push
    now_utc = now_utc or datetime.now(timezone.utc).replace(tzinfo=None)
    kst_now = now_utc.replace(tzinfo=timezone.utc).astimezone(KST)
    fire_date = kst_now.date()
    grace = timedelta(minutes=DISPATCH_GRACE_MINUTES)

    owns_session = db is None
    lock_connection = None
    if db is None:
        # Keep a single physical connection for the whole dispatch. Session
        # commits would otherwise return the connection to the pool and the
        # session-level PostgreSQL advisory lock could be unlocked on a
        # different connection.
        lock_connection = engine.connect()
        db = Session(bind=lock_connection)
    sent = 0
    try:
        if not _try_lock(db):
            return 0

        if (
            _last_delivery_purge is None
            or now_utc - _last_delivery_purge >= DELIVERY_PURGE_INTERVAL
        ):
            try:
                purge_old_deliveries(
                    db,
                    before=now_utc
                    - timedelta(days=REMINDER_DELIVERY_RETENTION_DAYS),
                )
                _last_delivery_purge = now_utc
            except Exception:
                db.rollback()
                logger.exception(
                    "Could not purge old reminder deliveries"
                )

        reminders = (
            db.query(Reminder)
            .filter(Reminder.enabled.is_(True))
            .order_by(Reminder.id)
            .all()
        )
        source_cache: dict[tuple[str, int], object] = {}
        for reminder in reminders:
            try:
                # Dated task alarms only fire on their chosen KST date.
                if (
                    reminder.reminder_date is not None
                    and reminder.reminder_date != fire_date
                ):
                    continue

                key = (reminder.source_type, reminder.source_id)
                source = source_cache.get(key)
                if source is None:
                    try:
                        source = _source_for(db, reminder)
                    except HTTPException:
                        # The routine or task was removed without cleaning up
                        # its alarms. Drop the orphan so it stops being
                        # scanned on every tick.
                        db.rollback()
                        delete_for_source(
                            db,
                            reminder.user_id,
                            reminder.source_type,
                            reminder.source_id,
                        )
                        db.commit()
                        continue
                    source_cache[key] = source

                if reminder.source_type == "routine":
                    due_today = routine_fires_on(source, fire_date)
                else:
                    due_today = task_fires_on(source, fire_date)
                if not due_today:
                    continue
                if (
                    reminder.source_type == "routine"
                    and routine_is_done_on(db, source, fire_date)
                ):
                    continue

                hour, minute = (
                    int(part) for part in reminder.time_of_day.split(":")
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

                delivery = _due_delivery(
                    db,
                    reminder,
                    fire_date,
                    scheduled_utc,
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
                    delivery = ReminderDelivery(
                        reminder_id=reminder.id,
                        user_id=reminder.user_id,
                        source_type=reminder.source_type,
                        source_id=reminder.source_id,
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

                subscriptions = _active_subscriptions(
                    db,
                    reminder.user_id,
                )
                payload = _payload_for(reminder, source)
                if _deliver_to_subscriptions(
                    delivery,
                    subscriptions,
                    payload,
                    send,
                    now_utc,
                ):
                    sent += 1
                db.commit()
            except Exception:
                db.rollback()
                logger.exception(
                    "Reminder dispatch failed for reminder %s",
                    reminder.id,
                )
    finally:
        try:
            _unlock(db)
        finally:
            if owns_session:
                db.close()
                if lock_connection is not None:
                    lock_connection.close()
    return sent


async def reminder_loop() -> None:
    """Dispatch due reminders every 15 seconds, aligned to the wall clock."""
    while True:
        try:
            await asyncio.to_thread(dispatch_due_reminders)
        except Exception:
            logger.exception("Reminder loop iteration failed")
        # Align ticks to :00/:15/:30/:45 so the period never accumulates the
        # duration of the work itself.
        now = time_module.monotonic()
        await asyncio.sleep(max(1.0, TICK_SECONDS - (now % TICK_SECONDS)))


def send_test_notification(
    db: Session,
    user_id: int,
    sender: _sender_type | None = None,
) -> tuple[int, int, int]:
    """Send a test notification to every active subscription of one user."""
    if not push_is_configured() and sender is None:
        return 0, 0, 0
    send = sender or send_web_push
    subscriptions = _active_subscriptions(db, user_id)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    payload = {
        "title": "알림 테스트",
        "body": "브라우저 알림이 정상적으로 설정되었습니다.",
        "url": "/planner",
        "tag": "reminder-test",
        "icon": "/icons/icon-192.png",
    }
    sent = 0
    failed = 0
    for subscription in subscriptions:
        try:
            result = send(subscription, payload)
        except Exception:  # noqa: BLE001
            failed += 1
            continue
        if result == "ok":
            sent += 1
            subscription.last_success_at = now
        elif result == "gone":
            subscription.disabled_at = now
            failed += 1
        else:
            failed += 1
    db.commit()
    return len(subscriptions), sent, failed
