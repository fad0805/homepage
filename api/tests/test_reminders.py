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

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import crud.reminders as reminders_crud
from core.reminders import (
    dispatch_due_reminders,
    routine_fires_on,
    task_fires_on,
)
from db.base import Base
from models.bookmark import (
    BookmarkRoutine,
    BookmarkRoutineCheck,
)
from models.planner import PlannerTask
from models.reminders import PushSubscription, ReminderDelivery
from models.users import User
from schemas.reminders import ReminderCreate, ReminderUpdate

KST = ZoneInfo("Asia/Seoul")


class ReminderDatabaseTestCase(unittest.TestCase):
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

    def make_routine(self, **overrides) -> BookmarkRoutine:
        values = {
            "user_id": self.user.id,
            "title": "테스트 루틴",
            "frequency": "daily",
            "tracking_mode": "date",
            "target_count": 1,
            "start_date": date(2026, 11, 1),
            "end_date": None,
            "position": 0,
            "calendar_only": False,
            "active": True,
        }
        values.update(overrides)
        routine = BookmarkRoutine(**values)
        self.db.add(routine)
        self.db.commit()
        self.db.refresh(routine)
        return routine

    def make_task(self, **overrides) -> PlannerTask:
        values = {
            "user_id": self.user.id,
            "title": "테스트 일정",
            "schedule_type": "range",
            "start_date": date(2026, 11, 29),
            "end_date": date(2026, 12, 5),
            "status": "active",
            "pinned": False,
        }
        values.update(overrides)
        task = PlannerTask(**values)
        self.db.add(task)
        self.db.commit()
        self.db.refresh(task)
        return task


class ReminderValidationTests(ReminderDatabaseTestCase):
    def test_time_accepts_any_minute(self) -> None:
        payload = ReminderCreate(
            source_type="routine",
            source_id=1,
            time_of_day="09:03",
        )
        self.assertEqual(payload.time_of_day, "09:03")

    def test_time_accepts_24_hour_values(self) -> None:
        payload = ReminderCreate(
            source_type="routine",
            source_id=1,
            time_of_day="23:55",
        )
        self.assertEqual(payload.time_of_day, "23:55")

    def test_create_limits_count_and_rejects_duplicates(self) -> None:
        routine = self.make_routine()
        times = [f"00:{minute:02d}" for minute in range(0, 50, 5)]
        for value in times:
            reminders_crud.create(
                self.db,
                ReminderCreate(
                    source_type="routine",
                    source_id=routine.id,
                    time_of_day=value,
                ),
                self.user.id,
            )
        self.assertEqual(
            len(
                reminders_crud.list_for_source(
                    self.db,
                    self.user.id,
                    "routine",
                    routine.id,
                )
            ),
            10,
        )

        with self.assertRaises(HTTPException):
            reminders_crud.create(
                self.db,
                ReminderCreate(
                    source_type="routine",
                    source_id=routine.id,
                    time_of_day="00:50",
                ),
                self.user.id,
            )

        other = self.make_routine(title="다른 루틴")
        reminders_crud.create(
            self.db,
            ReminderCreate(
                source_type="routine",
                source_id=other.id,
                time_of_day="09:00",
            ),
            self.user.id,
        )
        with self.assertRaises(HTTPException):
            reminders_crud.create(
                self.db,
                ReminderCreate(
                    source_type="routine",
                    source_id=other.id,
                    time_of_day="09:00",
                ),
                self.user.id,
            )

    def test_task_date_must_be_inside_range(self) -> None:
        task = self.make_task()
        allowed = reminders_crud.create(
            self.db,
            ReminderCreate(
                source_type="task",
                source_id=task.id,
                reminder_date=date(2026, 12, 1),
                time_of_day="09:00",
            ),
            self.user.id,
        )
        self.assertEqual(allowed.reminder_date, date(2026, 12, 1))

        for value in (date(2026, 11, 28), date(2026, 12, 6)):
            with self.assertRaises(HTTPException):
                reminders_crud.create(
                    self.db,
                    ReminderCreate(
                        source_type="task",
                        source_id=task.id,
                        reminder_date=value,
                        time_of_day="10:00",
                    ),
                    self.user.id,
                )

    def test_routine_rejects_date(self) -> None:
        routine = self.make_routine()
        with self.assertRaises(HTTPException):
            reminders_crud.create(
                self.db,
                ReminderCreate(
                    source_type="routine",
                    source_id=routine.id,
                    reminder_date=date(2026, 12, 1),
                    time_of_day="09:00",
                ),
                self.user.id,
            )

    def test_same_time_allowed_on_different_dates(self) -> None:
        task = self.make_task()
        for value in (None, date(2026, 11, 30), date(2026, 12, 1)):
            reminders_crud.create(
                self.db,
                ReminderCreate(
                    source_type="task",
                    source_id=task.id,
                    reminder_date=value,
                    time_of_day="09:00",
                ),
                self.user.id,
            )
        with self.assertRaises(HTTPException):
            reminders_crud.create(
                self.db,
                ReminderCreate(
                    source_type="task",
                    source_id=task.id,
                    reminder_date=date(2026, 11, 30),
                    time_of_day="09:00",
                ),
                self.user.id,
            )

    def test_update_date_and_clear_to_daily(self) -> None:
        task = self.make_task()
        reminder = reminders_crud.create(
            self.db,
            ReminderCreate(
                source_type="task",
                source_id=task.id,
                reminder_date=date(2026, 12, 1),
                time_of_day="09:00",
            ),
            self.user.id,
        )
        updated = reminders_crud.update(
            self.db,
            reminder.id,
            ReminderUpdate(reminder_date=date(2026, 12, 2)),
            self.user.id,
        )
        self.assertEqual(updated.reminder_date, date(2026, 12, 2))

        cleared = reminders_crud.update(
            self.db,
            reminder.id,
            ReminderUpdate(reminder_date=None),
            self.user.id,
        )
        self.assertIsNone(cleared.reminder_date)

    def test_old_deliveries_are_purged(self) -> None:
        routine = self.make_routine()
        reminder = reminders_crud.create(
            self.db,
            ReminderCreate(
                source_type="routine",
                source_id=routine.id,
                time_of_day="09:00",
            ),
            self.user.id,
        )
        now = datetime(2026, 11, 29, 12, 0)
        old = ReminderDelivery(
            reminder_id=reminder.id,
            user_id=self.user.id,
            source_type="routine",
            source_id=routine.id,
            fire_date=date(2026, 10, 1),
            scheduled_at=now - timedelta(days=30),
            status="sent",
            attempts=1,
        )
        recent = ReminderDelivery(
            reminder_id=reminder.id,
            user_id=self.user.id,
            source_type="routine",
            source_id=routine.id,
            fire_date=date(2026, 11, 28),
            scheduled_at=now - timedelta(days=1),
            status="sent",
            attempts=1,
        )
        self.db.add_all([old, recent])
        self.db.commit()

        deleted = reminders_crud.purge_old_deliveries(
            self.db,
            before=now - timedelta(days=7),
        )
        self.assertEqual(deleted, 1)
        remaining = (
            self.db.query(ReminderDelivery)
            .filter(ReminderDelivery.reminder_id == reminder.id)
            .all()
        )
        self.assertEqual([row.id for row in remaining], [recent.id])

    def test_ownership_is_enforced(self) -> None:
        other_user = User(username="other", hashed_password="x")
        self.db.add(other_user)
        self.db.commit()
        self.db.refresh(other_user)
        routine = self.make_routine()

        with self.assertRaises(HTTPException):
            reminders_crud.create(
                self.db,
                ReminderCreate(
                    source_type="routine",
                    source_id=routine.id,
                    time_of_day="09:00",
                ),
                other_user.id,
            )

    def test_update_time_and_enabled(self) -> None:
        routine = self.make_routine()
        reminder = reminders_crud.create(
            self.db,
            ReminderCreate(
                source_type="routine",
                source_id=routine.id,
                time_of_day="09:00",
            ),
            self.user.id,
        )
        updated = reminders_crud.update(
            self.db,
            reminder.id,
            ReminderUpdate(time_of_day="09:05", enabled=False),
            self.user.id,
        )
        self.assertEqual(updated.time_of_day, "09:05")
        self.assertFalse(updated.enabled)

        unchanged = reminders_crud.update(
            self.db,
            reminder.id,
            ReminderUpdate(time_of_day=None, enabled=None),
            self.user.id,
        )
        self.assertEqual(unchanged.time_of_day, "09:05")
        self.assertFalse(unchanged.enabled)

    def test_delete_for_source_removes_reminders(self) -> None:
        task = self.make_task()
        reminders_crud.create(
            self.db,
            ReminderCreate(
                source_type="task",
                source_id=task.id,
                time_of_day="09:00",
            ),
            self.user.id,
        )
        reminders_crud.delete_for_source(
            self.db,
            self.user.id,
            "task",
            task.id,
        )
        self.assertEqual(
            reminders_crud.list_for_source(
                self.db,
                self.user.id,
                "task",
                task.id,
            ),
            [],
        )


class ReminderScheduleTests(ReminderDatabaseTestCase):
    def test_daily_routine_uses_every_day(self) -> None:
        routine = self.make_routine()
        self.assertFalse(routine_fires_on(routine, date(2026, 10, 31)))
        self.assertTrue(routine_fires_on(routine, date(2026, 11, 29)))
        self.assertTrue(routine_fires_on(routine, date(2026, 12, 15)))

    def test_routine_lifespan_and_active_flag(self) -> None:
        routine = self.make_routine(
            start_date=date(2026, 11, 30),
            end_date=date(2026, 12, 2),
        )
        self.assertFalse(routine_fires_on(routine, date(2026, 11, 29)))
        self.assertTrue(routine_fires_on(routine, date(2026, 12, 1)))
        self.assertFalse(routine_fires_on(routine, date(2026, 12, 3)))
        routine.active = False
        self.assertFalse(routine_fires_on(routine, date(2026, 12, 1)))

    def test_weekly_date_routine(self) -> None:
        routine = self.make_routine(
            frequency="weekly",
            weekdays=[0, 2],
            tracking_mode="date",
        )
        self.assertTrue(routine_fires_on(routine, date(2026, 11, 30)))
        self.assertFalse(routine_fires_on(routine, date(2026, 12, 1)))
        self.assertTrue(routine_fires_on(routine, date(2026, 12, 2)))

    def test_weekly_count_routine_respects_window(self) -> None:
        routine = self.make_routine(
            frequency="weekly",
            tracking_mode="count",
            target_count=2,
            window_start=1,
            window_end=3,
        )
        self.assertFalse(routine_fires_on(routine, date(2026, 11, 30)))
        self.assertTrue(routine_fires_on(routine, date(2026, 12, 1)))
        self.assertFalse(routine_fires_on(routine, date(2026, 12, 4)))

    def test_quarterly_date_routine_only_on_quarter_start(self) -> None:
        routine = self.make_routine(
            frequency="quarterly",
            tracking_mode="date",
            month=None,
            start_date=date(2025, 1, 1),
        )
        self.assertTrue(routine_fires_on(routine, date(2026, 1, 1)))
        self.assertFalse(routine_fires_on(routine, date(2026, 2, 1)))
        restricted = self.make_routine(
            frequency="quarterly",
            tracking_mode="date",
            month=4,
            start_date=date(2025, 1, 1),
        )
        self.assertFalse(routine_fires_on(restricted, date(2026, 1, 1)))
        self.assertTrue(routine_fires_on(restricted, date(2026, 4, 1)))

    def test_task_uses_active_range(self) -> None:
        task = self.make_task()
        self.assertFalse(task_fires_on(task, date(2026, 11, 28)))
        self.assertTrue(task_fires_on(task, date(2026, 11, 29)))
        self.assertTrue(task_fires_on(task, date(2026, 12, 5)))
        self.assertFalse(task_fires_on(task, date(2026, 12, 6)))
        task.status = "inactive"
        self.assertFalse(task_fires_on(task, date(2026, 12, 1)))

    def test_undated_task_never_fires(self) -> None:
        task = self.make_task(
            schedule_type="undated",
            start_date=None,
            end_date=None,
            status="inactive",
        )
        self.assertFalse(task_fires_on(task, date(2026, 11, 29)))


class ReminderDispatchTests(ReminderDatabaseTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.fire_date = date(2026, 11, 29)
        scheduled_local = datetime.combine(
            self.fire_date,
            time(9, 0),
            tzinfo=KST,
        )
        self.scheduled_utc = scheduled_local.astimezone(
            timezone.utc
        ).replace(tzinfo=None)
        self.now_utc = self.scheduled_utc + timedelta(minutes=1)

    def _add_subscription(self) -> PushSubscription:
        subscription = PushSubscription(
            user_id=self.user.id,
            endpoint="https://push.example/subscription",
            p256dh="p256dh-key",
            auth="auth-key",
        )
        self.db.add(subscription)
        self.db.commit()
        self.db.refresh(subscription)
        return subscription

    def test_dispatch_sends_once_per_day(self) -> None:
        routine = self.make_routine(start_date=self.fire_date)
        reminder = reminders_crud.create(
            self.db,
            ReminderCreate(
                source_type="routine",
                source_id=routine.id,
                time_of_day="09:00",
            ),
            self.user.id,
        )
        self._add_subscription()
        calls: list[dict] = []

        def sender(subscription, payload):
            calls.append(payload)
            return "ok"

        sent = dispatch_due_reminders(
            now_utc=self.now_utc,
            sender=sender,
            db=self.db,
        )
        self.assertEqual(sent, 1)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["title"], "루틴 알림")

        delivery = (
            self.db.query(ReminderDelivery)
            .filter(ReminderDelivery.reminder_id == reminder.id)
            .one()
        )
        self.assertEqual(delivery.status, "sent")
        self.assertIsNotNone(delivery.sent_at)

        again = dispatch_due_reminders(
            now_utc=self.now_utc + timedelta(seconds=30),
            sender=sender,
            db=self.db,
        )
        self.assertEqual(again, 0)
        self.assertEqual(len(calls), 1)

    def test_partial_device_failure_retries_only_failed_device(self) -> None:
        routine = self.make_routine(start_date=self.fire_date)
        reminder = reminders_crud.create(
            self.db,
            ReminderCreate(
                source_type="routine",
                source_id=routine.id,
                time_of_day="09:00",
            ),
            self.user.id,
        )
        first = PushSubscription(
            user_id=self.user.id,
            endpoint="https://fcm.googleapis.com/push/first",
            p256dh="p256dh-1",
            auth="auth-1",
        )
        second = PushSubscription(
            user_id=self.user.id,
            endpoint="https://fcm.googleapis.com/push/second",
            p256dh="p256dh-2",
            auth="auth-2",
        )
        self.db.add_all([first, second])
        self.db.commit()
        self.db.refresh(first)
        self.db.refresh(second)

        calls: list[int] = []

        def failing_sender(subscription, payload):
            calls.append(subscription.id)
            if subscription.id == second.id:
                raise RuntimeError("temporary failure")
            return "ok"

        sent = dispatch_due_reminders(
            now_utc=self.now_utc,
            sender=failing_sender,
            db=self.db,
        )
        self.assertEqual(sent, 1)
        self.assertEqual(sorted(calls), sorted([first.id, second.id]))

        delivery = (
            self.db.query(ReminderDelivery)
            .filter(ReminderDelivery.reminder_id == reminder.id)
            .one()
        )
        self.assertEqual(delivery.status, "partial")
        self.assertIsNone(delivery.sent_at)
        self.assertEqual(delivery.delivered_subscription_ids, [first.id])
        self.assertEqual(delivery.failed_subscription_ids, [second.id])

        calls.clear()

        def succeeding_sender(subscription, payload):
            calls.append(subscription.id)
            return "ok"

        again = dispatch_due_reminders(
            now_utc=self.now_utc + timedelta(seconds=30),
            sender=succeeding_sender,
            db=self.db,
        )
        self.assertEqual(again, 1)
        self.assertEqual(calls, [second.id])

        self.db.refresh(delivery)
        self.assertEqual(delivery.status, "sent")
        self.assertIsNotNone(delivery.sent_at)
        self.assertEqual(
            sorted(delivery.delivered_subscription_ids or []),
            sorted([first.id, second.id]),
        )

    def test_missing_subscription_is_recorded_without_sending(self) -> None:
        task = self.make_task(
            start_date=self.fire_date,
            end_date=self.fire_date,
        )
        reminder = reminders_crud.create(
            self.db,
            ReminderCreate(
                source_type="task",
                source_id=task.id,
                time_of_day="09:00",
            ),
            self.user.id,
        )
        calls = []

        def sender(subscription, payload):
            calls.append(payload)
            return "ok"

        sent = dispatch_due_reminders(
            now_utc=self.now_utc,
            sender=sender,
            db=self.db,
        )
        self.assertEqual(sent, 0)
        self.assertEqual(calls, [])
        delivery = (
            self.db.query(ReminderDelivery)
            .filter(ReminderDelivery.reminder_id == reminder.id)
            .one()
        )
        self.assertEqual(delivery.status, "missing_subscription")

    def test_disabled_and_inactive_sources_are_skipped(self) -> None:
        task = self.make_task(
            start_date=self.fire_date,
            end_date=self.fire_date,
            status="inactive",
        )
        reminder = reminders_crud.create(
            self.db,
            ReminderCreate(
                source_type="task",
                source_id=task.id,
                time_of_day="09:00",
            ),
            self.user.id,
        )
        self._add_subscription()

        sent = dispatch_due_reminders(
            now_utc=self.now_utc,
            sender=lambda subscription, payload: "ok",
            db=self.db,
        )
        self.assertEqual(sent, 0)
        self.assertEqual(
            self.db.query(ReminderDelivery)
            .filter(ReminderDelivery.reminder_id == reminder.id)
            .count(),
            0,
        )

    def test_completed_routine_is_not_reminded(self) -> None:
        routine = self.make_routine(start_date=self.fire_date)
        check = BookmarkRoutineCheck(
            user_id=self.user.id,
            routine_id=routine.id,
            period_type="day",
            period_start=self.fire_date,
            done=True,
            count=1,
        )
        self.db.add(check)
        self.db.commit()
        reminder = reminders_crud.create(
            self.db,
            ReminderCreate(
                source_type="routine",
                source_id=routine.id,
                time_of_day="09:00",
            ),
            self.user.id,
        )
        self._add_subscription()

        sent = dispatch_due_reminders(
            now_utc=self.now_utc,
            sender=lambda subscription, payload: "ok",
            db=self.db,
        )
        self.assertEqual(sent, 0)
        self.assertEqual(
            self.db.query(ReminderDelivery)
            .filter(ReminderDelivery.reminder_id == reminder.id)
            .count(),
            0,
        )

    def test_count_routine_stops_after_target_is_reached(self) -> None:
        routine = self.make_routine(
            frequency="weekly",
            tracking_mode="count",
            target_count=2,
            start_date=self.fire_date,
            window_start=0,
            window_end=6,
        )
        check = BookmarkRoutineCheck(
            user_id=self.user.id,
            routine_id=routine.id,
            period_type="week",
            period_start=date(2026, 11, 23),
            done=True,
            count=2,
        )
        self.db.add(check)
        self.db.commit()
        reminders_crud.create(
            self.db,
            ReminderCreate(
                source_type="routine",
                source_id=routine.id,
                time_of_day="09:00",
            ),
            self.user.id,
        )
        self._add_subscription()

        sent = dispatch_due_reminders(
            now_utc=self.now_utc,
            sender=lambda subscription, payload: "ok",
            db=self.db,
        )
        self.assertEqual(sent, 0)

    def test_dated_task_alarm_only_fires_on_that_date(self) -> None:
        task = self.make_task(
            start_date=date(2026, 11, 29),
            end_date=date(2026, 12, 5),
        )
        reminder = reminders_crud.create(
            self.db,
            ReminderCreate(
                source_type="task",
                source_id=task.id,
                reminder_date=date(2026, 12, 1),
                time_of_day="09:00",
            ),
            self.user.id,
        )
        self._add_subscription()
        calls: list[dict] = []

        def sender(subscription, payload):
            calls.append(payload)
            return "ok"

        # The alarm's date is Dec 1, so Nov 29 must stay silent.
        before = dispatch_due_reminders(
            now_utc=self.now_utc,
            sender=sender,
            db=self.db,
        )
        self.assertEqual(before, 0)

        scheduled_local = datetime.combine(
            date(2026, 12, 1),
            time(9, 0),
            tzinfo=KST,
        )
        scheduled_utc = scheduled_local.astimezone(
            timezone.utc
        ).replace(tzinfo=None)
        sent = dispatch_due_reminders(
            now_utc=scheduled_utc + timedelta(minutes=1),
            sender=sender,
            db=self.db,
        )
        self.assertEqual(sent, 1)
        self.assertEqual(len(calls), 1)
        # The same alarm must not fire again on Dec 2.
        again = dispatch_due_reminders(
            now_utc=scheduled_utc + timedelta(days=1),
            sender=sender,
            db=self.db,
        )
        self.assertEqual(again, 0)
        self.assertEqual(
            self.db.query(ReminderDelivery)
            .filter(ReminderDelivery.reminder_id == reminder.id)
            .count(),
            1,
        )

    def test_old_due_time_is_outside_grace_window(self) -> None:
        routine = self.make_routine(start_date=self.fire_date)
        reminder = reminders_crud.create(
            self.db,
            ReminderCreate(
                source_type="routine",
                source_id=routine.id,
                time_of_day="09:00",
            ),
            self.user.id,
        )
        self._add_subscription()

        sent = dispatch_due_reminders(
            now_utc=self.scheduled_utc + timedelta(minutes=30),
            sender=lambda subscription, payload: "ok",
            db=self.db,
        )
        self.assertEqual(sent, 0)
        self.assertEqual(
            self.db.query(ReminderDelivery)
            .filter(ReminderDelivery.reminder_id == reminder.id)
            .count(),
            0,
        )


if __name__ == "__main__":
    unittest.main()
