import os
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("DB_HOST", "127.0.0.1")
os.environ.setdefault("DB_PORT", "5432")
os.environ.setdefault("DB_NAME", "homepage_test")
os.environ.setdefault("DB_USER", "test")
os.environ.setdefault("DB_PASS", "test")

import unittest

from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from core.calendar_reminders import (
    date_marker_detail_occurs_on,
    dispatch_due_calendar_reminders,
    special_date_occurs_on,
)
from db.base import Base
from models.bookmark import (
    BookmarkDateMarker,
    BookmarkRoutine,
)
from models.calendar_reminders import CalendarNotificationDelivery
from models.reminders import PushSubscription
from models.users import User
from schemas.bookmark import (
    BookmarkCalendarAlarm,
    BookmarkDateMarkerCreate,
    BookmarkDateMarkerInterval,
    BookmarkSpecialDateCreate,
)

KST = ZoneInfo("Asia/Seoul")


class CalendarReminderTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.db = self.Session()

        self.user = User(username="owner", hashed_password="x")
        self.db.add(self.user)
        self.db.commit()
        self.db.refresh(self.user)

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()

    def make_marker(self, **overrides) -> BookmarkDateMarker:
        values = {
            "user_id": self.user.id,
            "title": "테스트 디데이",
            "marker_date": date(2026, 11, 1),
            "is_dday": True,
            "pinned": False,
            "intervals": [],
            "base_notify": False,
            "base_alarms": [],
        }
        values.update(overrides)
        marker = BookmarkDateMarker(**values)
        self.db.add(marker)
        self.db.commit()
        self.db.refresh(marker)
        return marker

    def make_special(self, **overrides) -> BookmarkRoutine:
        values = {
            "user_id": self.user.id,
            "title": "테스트 기념일",
            "frequency": "yearly",
            "tracking_mode": "date",
            "target_count": 1,
            "start_date": date(1900, 1, 1),
            "end_date": None,
            "month": 11,
            "day_of_month": 29,
            "calendar_only": True,
            "notify_enabled": True,
            "notify_alarms": [
                {"offset": 0, "time": "09:00"},
            ],
            "position": 0,
        }
        values.update(overrides)
        routine = BookmarkRoutine(**values)
        self.db.add(routine)
        self.db.commit()
        self.db.refresh(routine)
        return routine

    def add_subscription(self) -> PushSubscription:
        subscription = PushSubscription(
            user_id=self.user.id,
            endpoint="https://push.example/calendar",
            p256dh="p256dh",
            auth="auth",
        )
        self.db.add(subscription)
        self.db.commit()
        self.db.refresh(subscription)
        return subscription


class CalendarOccurrenceTests(CalendarReminderTestCase):
    def test_base_date_only_matches_marker_date(self) -> None:
        marker = self.make_marker(marker_date=date(2026, 11, 1))
        self.assertTrue(
            date_marker_detail_occurs_on(
                marker,
                "base",
                date(2026, 11, 1),
            )
        )
        self.assertFalse(
            date_marker_detail_occurs_on(
                marker,
                "base",
                date(2026, 11, 2),
            )
        )

    def test_day_interval(self) -> None:
        marker = self.make_marker(marker_date=date(2026, 11, 1))
        self.assertTrue(
            date_marker_detail_occurs_on(
                marker,
                "day:100",
                date(2027, 2, 9),
            )
        )
        self.assertFalse(
            date_marker_detail_occurs_on(
                marker,
                "day:100",
                date(2027, 2, 10),
            )
        )
        self.assertFalse(
            date_marker_detail_occurs_on(
                marker,
                "day:100",
                date(2026, 10, 31),
            )
        )

    def test_year_interval(self) -> None:
        marker = self.make_marker(marker_date=date(2020, 11, 29))
        self.assertTrue(
            date_marker_detail_occurs_on(
                marker,
                "year:2",
                date(2026, 11, 29),
            )
        )
        self.assertFalse(
            date_marker_detail_occurs_on(
                marker,
                "year:2",
                date(2027, 11, 29),
            )
        )

    def test_special_date_yearly_and_once(self) -> None:
        yearly = self.make_special(month=11, day_of_month=29)
        self.assertTrue(
            special_date_occurs_on(yearly, date(2026, 11, 29))
        )
        self.assertFalse(
            special_date_occurs_on(yearly, date(2026, 11, 28))
        )

        once = self.make_special(
            frequency="once",
            start_date=date(2026, 11, 29),
            end_date=date(2026, 11, 29),
            month=None,
            day_of_month=None,
        )
        self.assertTrue(special_date_occurs_on(once, date(2026, 11, 29)))
        self.assertFalse(special_date_occurs_on(once, date(2026, 11, 30)))


class CalendarDispatchTests(CalendarReminderTestCase):
    def test_base_alarm_is_sent_once(self) -> None:
        marker = self.make_marker(
            marker_date=date(2026, 11, 29),
            base_notify=True,
            base_alarms=[{"offset": 0, "time": "09:00"}],
        )
        self.add_subscription()
        scheduled_local = datetime.combine(
            date(2026, 11, 29),
            time(9, 0),
            tzinfo=KST,
        )
        now_utc = scheduled_local.astimezone(timezone.utc).replace(
            tzinfo=None
        )
        calls: list[dict] = []

        def sender(subscription, payload):
            calls.append(payload)
            return "ok"

        sent = dispatch_due_calendar_reminders(
            now_utc=now_utc + timedelta(minutes=1),
            sender=sender,
            db=self.db,
        )
        self.assertEqual(sent, 1)
        self.assertEqual(calls[0]["title"], "디데이 알림")

        again = dispatch_due_calendar_reminders(
            now_utc=now_utc + timedelta(minutes=2),
            sender=sender,
            db=self.db,
        )
        self.assertEqual(again, 0)
        self.assertEqual(
            self.db.query(CalendarNotificationDelivery)
            .filter(
                CalendarNotificationDelivery.source_type == "date_marker",
                CalendarNotificationDelivery.source_id == marker.id,
            )
            .count(),
            1,
        )

    def test_day_before_alarm_uses_tomorrow_occurrence(self) -> None:
        marker = self.make_marker(
            marker_date=date(2020, 11, 29),
            intervals=[
                {
                    "unit": "year",
                    "value": 1,
                    "notify": True,
                    "alarms": [{"offset": -1, "time": "18:00"}],
                }
            ],
        )
        self.add_subscription()
        scheduled_local = datetime.combine(
            date(2026, 11, 28),
            time(18, 0),
            tzinfo=KST,
        )
        now_utc = scheduled_local.astimezone(timezone.utc).replace(
            tzinfo=None
        )
        sent = dispatch_due_calendar_reminders(
            now_utc=now_utc + timedelta(minutes=1),
            sender=lambda subscription, payload: "ok",
            db=self.db,
        )
        self.assertEqual(sent, 1)
        self.assertEqual(
            self.db.query(CalendarNotificationDelivery)
            .filter(
                CalendarNotificationDelivery.source_id == marker.id,
                CalendarNotificationDelivery.source_type == "date_marker",
            )
            .one()
            .source_detail,
            "year:1",
        )

    def test_special_date_alarm(self) -> None:
        special = self.make_special()
        self.add_subscription()
        scheduled_local = datetime.combine(
            date(2026, 11, 29),
            time(9, 0),
            tzinfo=KST,
        )
        now_utc = scheduled_local.astimezone(timezone.utc).replace(
            tzinfo=None
        )
        sent = dispatch_due_calendar_reminders(
            now_utc=now_utc + timedelta(minutes=1),
            sender=lambda subscription, payload: "ok",
            db=self.db,
        )
        self.assertEqual(sent, 1)
        delivery = (
            self.db.query(CalendarNotificationDelivery)
            .filter(
                CalendarNotificationDelivery.source_type == "special_date",
                CalendarNotificationDelivery.source_id == special.id,
            )
            .one()
        )
        self.assertEqual(delivery.status, "sent")

    def test_missing_subscription_is_recorded(self) -> None:
        marker = self.make_marker(
            marker_date=date(2026, 11, 29),
            base_notify=True,
            base_alarms=[{"offset": 0, "time": "09:00"}],
        )
        scheduled_local = datetime.combine(
            date(2026, 11, 29),
            time(9, 0),
            tzinfo=KST,
        )
        now_utc = scheduled_local.astimezone(timezone.utc).replace(
            tzinfo=None
        )
        sent = dispatch_due_calendar_reminders(
            now_utc=now_utc + timedelta(minutes=1),
            sender=lambda subscription, payload: "ok",
            db=self.db,
        )
        self.assertEqual(sent, 0)
        delivery = (
            self.db.query(CalendarNotificationDelivery)
            .filter(
                CalendarNotificationDelivery.source_type == "date_marker",
                CalendarNotificationDelivery.source_id == marker.id,
            )
            .one()
        )
        self.assertEqual(delivery.status, "missing_subscription")


class CalendarSettingsValidationTests(CalendarReminderTestCase):
    def test_alarm_time_and_offset_validation(self) -> None:
        with self.assertRaises(ValidationError):
            BookmarkCalendarAlarm(offset=0, time="10:00")
        with self.assertRaises(ValidationError):
            BookmarkCalendarAlarm(offset=1, time="09:00")

    def test_marker_interval_keeps_alarm_settings(self) -> None:
        marker = BookmarkDateMarkerCreate(
            title="디데이",
            marker_date=date(2026, 11, 1),
            is_dday=True,
            intervals=[
                BookmarkDateMarkerInterval(
                    unit="day",
                    value=100,
                    notify=True,
                    alarms=[
                        BookmarkCalendarAlarm(offset=0, time="09:00"),
                        BookmarkCalendarAlarm(offset=-1, time="18:00"),
                    ],
                )
            ],
            base_notify=True,
            base_alarms=[
                BookmarkCalendarAlarm(offset=-1, time="09:00"),
            ],
        )
        self.assertTrue(marker.base_notify)
        self.assertEqual(len(marker.base_alarms), 1)
        self.assertTrue(marker.intervals[0].notify)

    def test_special_date_keeps_alarm_settings(self) -> None:
        payload = BookmarkSpecialDateCreate(
            title="생일",
            kind="yearly",
            month=11,
            day=29,
            notify=True,
            alarms=[BookmarkCalendarAlarm(offset=0, time="09:00")],
        )
        self.assertTrue(payload.notify)
        self.assertEqual(len(payload.alarms), 1)


if __name__ == "__main__":
    unittest.main()
