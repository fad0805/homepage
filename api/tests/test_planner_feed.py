import os
import unittest
from datetime import date, datetime

os.environ.setdefault("DB_HOST", "127.0.0.1")
os.environ.setdefault("DB_PORT", "5432")
os.environ.setdefault("DB_NAME", "homepage_test")
os.environ.setdefault("DB_USER", "test")
os.environ.setdefault("DB_PASS", "test")
os.environ.setdefault("ENVIRONMENT", "development")

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import models.bookmark  # noqa: F401 - registers bookmark tables
import models.users  # noqa: F401 - registers the users table
from core.planner_feed import (
    build_calendar,
    escape_text,
    fold_line,
    special_date_entry,
    task_entry,
)
from crud.planner.feed import (
    build_feed,
    disable_feed,
    enable_feed,
    get_feed_state,
    resolve_feed_token,
)
from db.base import Base
from models.bookmark import BookmarkRoutine
from models.planner import PlannerTask
from models.planner_feed import PlannerFeedToken  # noqa: F401 - table

STAMP = datetime(2026, 12, 13, 5, 0, 0)


class FeedFormatTests(unittest.TestCase):
    def test_escape_text(self) -> None:
        self.assertEqual(
            escape_text("회의; 점심, 커피\\경로\n둘째 줄"),
            "회의\\; 점심\\, 커피\\\\경로\\n둘째 줄",
        )

    def test_fold_line_keeps_every_line_within_75_octets(self) -> None:
        line = "SUMMARY:" + "가나다라마바사아자차" * 8
        folded = fold_line(line)
        parts = folded.split("\r\n")
        self.assertGreater(len(parts), 1)
        for part in parts:
            self.assertLessEqual(len(part.encode("utf-8")), 75)
        # Unfolding restores the original content line.
        unfolded = parts[0] + "".join(part[1:] for part in parts[1:])
        self.assertEqual(unfolded, line)

    def test_calendar_uses_crlf_and_exclusive_all_day_end(self) -> None:
        text = build_calendar(
            [
                {
                    "uid": "planner-task-1@example.com",
                    "title": "출장",
                    "description": "메모",
                    "start": date(2026, 12, 14),
                    "end": date(2026, 12, 16),
                    "rrule": None,
                    "stamp": STAMP,
                }
            ],
            now=STAMP,
        )
        self.assertTrue(text.endswith("END:VCALENDAR\r\n"))
        self.assertNotIn("\n", text.replace("\r\n", ""))
        self.assertIn("DTSTART;VALUE=DATE:20261214", text)
        self.assertIn("DTEND;VALUE=DATE:20261217", text)
        self.assertIn("SUMMARY:출장", text)
        self.assertIn("DESCRIPTION:메모", text)
        self.assertIn("DTSTAMP:20261213T050000Z", text)
        self.assertIn("X-WR-CALNAME:부록", text)

    def test_single_day_event_ends_the_next_day(self) -> None:
        text = build_calendar(
            [
                {
                    "uid": "u1",
                    "title": "하루",
                    "description": "",
                    "start": date(2026, 12, 14),
                    "end": date(2026, 12, 14),
                    "rrule": None,
                    "stamp": STAMP,
                }
            ]
        )
        self.assertIn("DTSTART;VALUE=DATE:20261214", text)
        self.assertIn("DTEND;VALUE=DATE:20261215", text)


class EntryTests(unittest.TestCase):
    def make_task(self, **overrides) -> PlannerTask:
        values = {
            "id": 7,
            "user_id": 1,
            "title": "보고서",
            "notes": "초안",
            "schedule_type": "single",
            "start_date": date(2026, 12, 14),
            "end_date": date(2026, 12, 14),
            "status": "active",
            "created_at": STAMP,
            "updated_at": STAMP,
        }
        values.update(overrides)
        return PlannerTask(**values)

    def test_active_task_becomes_an_entry(self) -> None:
        entry = task_entry(
            self.make_task(),
            "example.com",
            today=date(2026, 12, 14),
        )
        self.assertIsNotNone(entry)
        assert entry is not None
        self.assertEqual(entry["uid"], "planner-task-7@example.com")
        self.assertEqual(entry["start"], date(2026, 12, 14))
        self.assertIsNone(entry["rrule"])

    def test_single_task_exports_only_its_start_date(self) -> None:
        entry = task_entry(
            self.make_task(
                schedule_type="single",
                start_date=date(2026, 12, 10),
                end_date=date(2026, 12, 16),
            ),
            "example.com",
            today=date(2026, 12, 10),
        )
        assert entry is not None
        self.assertEqual(entry["start"], date(2026, 12, 10))
        self.assertEqual(entry["end"], date(2026, 12, 10))

    def test_single_task_in_the_past_moves_to_today(self) -> None:
        entry = task_entry(
            self.make_task(
                schedule_type="single",
                start_date=date(2026, 12, 10),
                end_date=date(2026, 12, 16),
            ),
            "example.com",
            today=date(2026, 12, 13),
        )
        assert entry is not None
        self.assertEqual(entry["start"], date(2026, 12, 13))
        self.assertEqual(entry["end"], date(2026, 12, 13))

    def test_single_task_today_or_later_keeps_its_start_date(self) -> None:
        entry = task_entry(
            self.make_task(
                schedule_type="single",
                start_date=date(2026, 12, 14),
                end_date=date(2026, 12, 16),
            ),
            "example.com",
            today=date(2026, 12, 13),
        )
        assert entry is not None
        self.assertEqual(entry["start"], date(2026, 12, 14))
        self.assertEqual(entry["end"], date(2026, 12, 14))

    def test_range_task_keeps_its_period(self) -> None:
        entry = task_entry(
            self.make_task(
                schedule_type="range",
                start_date=date(2026, 12, 10),
                end_date=date(2026, 12, 16),
            ),
            "example.com",
        )
        assert entry is not None
        self.assertEqual(entry["start"], date(2026, 12, 10))
        self.assertEqual(entry["end"], date(2026, 12, 16))

    def test_inactive_or_undated_tasks_are_skipped(self) -> None:
        self.assertIsNone(
            task_entry(self.make_task(status="trashed"), "example.com")
        )
        self.assertIsNone(
            task_entry(self.make_task(status="inactive"), "example.com")
        )
        self.assertIsNone(
            task_entry(self.make_task(schedule_type="undated"), "example.com")
        )
        self.assertIsNone(
            task_entry(self.make_task(start_date=None), "example.com")
        )

    def test_expired_tasks_are_skipped_even_when_still_active(self) -> None:
        for schedule_type in ("single", "range"):
            with self.subTest(schedule_type=schedule_type):
                self.assertIsNone(
                    task_entry(
                        self.make_task(
                            schedule_type=schedule_type,
                            start_date=date(2026, 12, 10),
                            end_date=date(2026, 12, 12),
                        ),
                        "example.com",
                        today=date(2026, 12, 13),
                    )
                )

    def test_yearly_special_date_gets_rrule(self) -> None:
        routine = BookmarkRoutine(
            id=3,
            user_id=1,
            title="생일",
            frequency="yearly",
            start_date=date(1900, 1, 1),
            month=2,
            day_of_month=29,
            calendar_only=True,
            created_at=STAMP,
            updated_at=STAMP,
        )
        entry = special_date_entry(routine, "example.com")
        assert entry is not None
        self.assertEqual(entry["start"], date(2000, 2, 29))
        self.assertEqual(entry["rrule"], "FREQ=YEARLY")

    def test_dday_special_date_is_a_single_event(self) -> None:
        routine = BookmarkRoutine(
            id=4,
            user_id=1,
            title="기일",
            frequency="once",
            start_date=date(2026, 12, 20),
            calendar_only=True,
            created_at=STAMP,
            updated_at=STAMP,
        )
        entry = special_date_entry(routine, "example.com")
        assert entry is not None
        self.assertIsNone(entry["rrule"])
        self.assertEqual(entry["start"], date(2026, 12, 20))


class FeedDatabaseTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.db = self.Session()

    def tearDown(self) -> None:
        self.db.close()
        self.engine.dispose()


class FeedTokenTests(FeedDatabaseTestCase, unittest.TestCase):
    def test_enable_get_rotate_disable(self) -> None:
        self.assertFalse(get_feed_state(self.db, 1)["enabled"])

        first = enable_feed(self.db, 1)
        self.assertTrue(first["enabled"])
        self.assertTrue(first["token"])

        same = enable_feed(self.db, 1)
        self.assertEqual(same["token"], first["token"])

        rotated = enable_feed(self.db, 1, rotate=True)
        self.assertNotEqual(rotated["token"], first["token"])

        self.assertEqual(get_feed_state(self.db, 1)["token"], rotated["token"])

        self.assertFalse(disable_feed(self.db, 1)["enabled"])
        self.assertFalse(get_feed_state(self.db, 1)["enabled"])

    def test_resolve_returns_owner_and_records_access(self) -> None:
        token = enable_feed(self.db, 1)["token"]
        assert token is not None
        self.assertIsNone(resolve_feed_token(self.db, "wrong-token"))
        self.assertEqual(
            resolve_feed_token(self.db, token, "203.0.113.9"),
            1,
        )
        state = get_feed_state(self.db, 1)
        self.assertIsNotNone(state["last_used_at"])

    def test_rotated_token_stops_working(self) -> None:
        first = enable_feed(self.db, 1)["token"]
        enable_feed(self.db, 1, rotate=True)
        assert first is not None
        self.assertIsNone(resolve_feed_token(self.db, first))

    def test_build_feed_includes_tasks_and_special_dates(self) -> None:
        self.db.add(
            PlannerTask(
                user_id=1,
                title="발표",
                notes=None,
                schedule_type="single",
                start_date=date(2026, 12, 14),
                end_date=date(2026, 12, 14),
                status="active",
                created_at=STAMP,
                updated_at=STAMP,
            )
        )
        self.db.add(
            PlannerTask(
                user_id=1,
                title="마감 지난 일",
                schedule_type="single",
                start_date=date(2020, 1, 1),
                end_date=date(2020, 1, 2),
                status="active",
                created_at=STAMP,
                updated_at=STAMP,
            )
        )
        self.db.add(
            PlannerTask(
                user_id=1,
                title="지난 일",
                schedule_type="single",
                start_date=date(2026, 12, 10),
                end_date=date(2026, 12, 10),
                status="trashed",
                created_at=STAMP,
                updated_at=STAMP,
            )
        )
        self.db.add(
            BookmarkRoutine(
                user_id=1,
                title="생일",
                frequency="yearly",
                start_date=date(1900, 1, 1),
                month=3,
                day_of_month=9,
                calendar_only=True,
                created_at=STAMP,
                updated_at=STAMP,
            )
        )
        self.db.commit()

        text = build_feed(self.db, 1)
        self.assertIn("SUMMARY:발표", text)
        self.assertNotIn("SUMMARY:마감 지난 일", text)
        self.assertNotIn("SUMMARY:지난 일", text)
        self.assertIn("SUMMARY:생일", text)
        self.assertIn("RRULE:FREQ=YEARLY", text)


if __name__ == "__main__":
    unittest.main()
