"""Persistence helpers for calendar event notifications."""

from datetime import datetime

from sqlalchemy.orm import Session

from models.calendar_reminders import CalendarNotificationDelivery


def delete_for_source(
    db: Session,
    *,
    user_id: int,
    source_type: str,
    source_id: int,
) -> None:
    db.query(CalendarNotificationDelivery).filter(
        CalendarNotificationDelivery.user_id == user_id,
        CalendarNotificationDelivery.source_type == source_type,
        CalendarNotificationDelivery.source_id == source_id,
    ).delete(synchronize_session=False)


def purge_old_deliveries(db: Session, *, before: datetime) -> int:
    deleted = (
        db.query(CalendarNotificationDelivery)
        .filter(CalendarNotificationDelivery.scheduled_at < before)
        .delete(synchronize_session=False)
    )
    db.commit()
    return int(deleted or 0)
