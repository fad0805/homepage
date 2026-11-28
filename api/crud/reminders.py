"""Reminder persistence helpers shared by the API and the dispatcher."""

from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from models.bookmark import BookmarkRoutine
from models.planner import PlannerTask
from models.reminders import Reminder, ReminderDelivery
from schemas.reminders import (
    ReminderCreate,
    ReminderSourceType,
    ReminderUpdate,
)

KST = ZoneInfo("Asia/Seoul")
MAX_REMINDERS = 10
REMINDER_STEP_MINUTES = 1
# A tick that was delayed by a restart still sends a reminder inside this
# window. Older alarms are recorded as skipped instead of arriving hours late.
DISPATCH_GRACE_MINUTES = 15
MAX_ATTEMPTS = 8


def _source_or_404(
    db: Session,
    user_id: int,
    source_type: ReminderSourceType,
    source_id: int,
):
    if source_type == "routine":
        source = (
            db.query(BookmarkRoutine)
            .filter(
                BookmarkRoutine.id == source_id,
                BookmarkRoutine.user_id == user_id,
                BookmarkRoutine.calendar_only.is_(False),
            )
            .first()
        )
        if source is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="책갈피 루틴을 찾을 수 없습니다.",
            )
        return source
    source = (
        db.query(PlannerTask)
        .filter(
            PlannerTask.id == source_id,
            PlannerTask.user_id == user_id,
        )
        .first()
    )
    if source is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="일정을 찾을 수 없습니다.",
        )
    return source


def get_source(
    db: Session,
    user_id: int,
    source_type: ReminderSourceType,
    source_id: int,
):
    return _source_or_404(db, user_id, source_type, source_id)


def list_for_source(
    db: Session,
    user_id: int,
    source_type: ReminderSourceType,
    source_id: int,
) -> list[Reminder]:
    _source_or_404(db, user_id, source_type, source_id)
    return (
        db.query(Reminder)
        .filter(
            Reminder.user_id == user_id,
            Reminder.source_type == source_type,
            Reminder.source_id == source_id,
        )
        .order_by(
            Reminder.reminder_date.asc().nullsfirst(),
            Reminder.time_of_day,
            Reminder.id,
        )
        .all()
    )


def _validate_reminder_date(
    source_type: ReminderSourceType,
    source,
    value,
):
    """Normalize a reminder date against its source.

    Routines never use a date because their own schedule decides the days.
    Tasks may use one specific date inside their active range, or ``None`` to
    repeat on every active day.
    """
    if source_type == "routine":
        if value is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="루틴 알림은 날짜를 지정할 수 없습니다.",
            )
        return None
    if value is None:
        return None
    if source.start_date is None or source.end_date is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="날짜를 지정할 수 없는 일정입니다.",
        )
    if value < source.start_date or value > source.end_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="일정 기간 안의 날짜를 선택해주세요.",
        )
    return value


def _apply_date_filter(query, value):
    if value is None:
        return query.filter(Reminder.reminder_date.is_(None))
    return query.filter(Reminder.reminder_date == value)


def create(
    db: Session,
    payload: ReminderCreate,
    user_id: int,
) -> Reminder:
    source = _source_or_404(
        db,
        user_id,
        payload.source_type,
        payload.source_id,
    )
    reminder_date = _validate_reminder_date(
        payload.source_type,
        source,
        payload.reminder_date,
    )
    count = (
        db.query(func.count(Reminder.id))
        .filter(
            Reminder.user_id == user_id,
            Reminder.source_type == payload.source_type,
            Reminder.source_id == payload.source_id,
        )
        .scalar()
        or 0
    )
    if count >= MAX_REMINDERS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"알림은 최대 {MAX_REMINDERS}개까지 설정할 수 있습니다.",
        )
    duplicate = _apply_date_filter(
        db.query(Reminder).filter(
            Reminder.user_id == user_id,
            Reminder.source_type == payload.source_type,
            Reminder.source_id == payload.source_id,
            Reminder.time_of_day == payload.time_of_day,
        ),
        reminder_date,
    ).first()
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="이미 같은 시각의 알림이 있습니다.",
        )
    reminder = Reminder(
        user_id=user_id,
        source_type=payload.source_type,
        source_id=payload.source_id,
        reminder_date=reminder_date,
        time_of_day=payload.time_of_day,
        enabled=bool(payload.enabled),
    )
    db.add(reminder)
    db.commit()
    db.refresh(reminder)
    return reminder


def _get_or_404(db: Session, reminder_id: int, user_id: int) -> Reminder:
    reminder = (
        db.query(Reminder)
        .filter(
            Reminder.id == reminder_id,
            Reminder.user_id == user_id,
        )
        .first()
    )
    if reminder is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="알림을 찾을 수 없습니다.",
        )
    return reminder


def update(
    db: Session,
    reminder_id: int,
    payload: ReminderUpdate,
    user_id: int,
) -> Reminder:
    reminder = _get_or_404(db, reminder_id, user_id)
    source = _source_or_404(
        db,
        user_id,
        reminder.source_type,
        reminder.source_id,
    )
    data = payload.model_dump(exclude_unset=True)

    next_time = data.get("time_of_day") or reminder.time_of_day
    if "reminder_date" in data:
        next_date = _validate_reminder_date(
            reminder.source_type,
            source,
            data["reminder_date"],
        )
    else:
        next_date = reminder.reminder_date
    time_changed = next_time != reminder.time_of_day
    date_changed = next_date != reminder.reminder_date

    if time_changed or date_changed:
        duplicate = _apply_date_filter(
            db.query(Reminder).filter(
                Reminder.user_id == user_id,
                Reminder.source_type == reminder.source_type,
                Reminder.source_id == reminder.source_id,
                Reminder.time_of_day == next_time,
                Reminder.id != reminder.id,
            ),
            next_date,
        ).first()
        if duplicate is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="이미 같은 시각의 알림이 있습니다.",
            )
        reminder.time_of_day = next_time
        reminder.reminder_date = next_date
        # Drop today's unsent attempt for the old schedule so only the new
        # schedule can fire today.
        today = datetime.now(KST).date()
        db.query(ReminderDelivery).filter(
            ReminderDelivery.reminder_id == reminder.id,
            ReminderDelivery.fire_date == today,
            ReminderDelivery.sent_at.is_(None),
        ).delete(synchronize_session=False)

    if data.get("enabled") is not None:
        reminder.enabled = bool(data["enabled"])
    db.commit()
    db.refresh(reminder)
    return reminder


def purge_old_deliveries(db: Session, *, before: datetime) -> int:
    """Delete dedupe/retry rows older than ``before`` (UTC naive)."""
    deleted = (
        db.query(ReminderDelivery)
        .filter(ReminderDelivery.scheduled_at < before)
        .delete(synchronize_session=False)
    )
    db.commit()
    return int(deleted or 0)


def _delete_deliveries_for(
    db: Session,
    *,
    reminder_id: int | None = None,
    user_id: int,
    source_type: str,
    source_id: int,
) -> None:
    query = db.query(ReminderDelivery).filter(
        ReminderDelivery.user_id == user_id,
        ReminderDelivery.source_type == source_type,
        ReminderDelivery.source_id == source_id,
    )
    if reminder_id is not None:
        query = query.filter(ReminderDelivery.reminder_id == reminder_id)
    query.delete(synchronize_session=False)


def delete(db: Session, reminder_id: int, user_id: int) -> dict:
    reminder = _get_or_404(db, reminder_id, user_id)
    _delete_deliveries_for(
        db,
        reminder_id=reminder.id,
        user_id=user_id,
        source_type=reminder.source_type,
        source_id=reminder.source_id,
    )
    db.delete(reminder)
    db.commit()
    return {"success": True}


def delete_for_source(
    db: Session,
    user_id: int,
    source_type: ReminderSourceType,
    source_id: int,
) -> None:
    _delete_deliveries_for(
        db,
        user_id=user_id,
        source_type=source_type,
        source_id=source_id,
    )
    db.query(Reminder).filter(
        Reminder.user_id == user_id,
        Reminder.source_type == source_type,
        Reminder.source_id == source_id,
    ).delete(synchronize_session=False)
