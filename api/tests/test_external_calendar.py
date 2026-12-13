import os
import unittest
from datetime import date, datetime, timezone
from unittest.mock import patch

os.environ.setdefault("DB_HOST", "127.0.0.1")
os.environ.setdefault("DB_PORT", "5432")
os.environ.setdefault("DB_NAME", "homepage_test")
os.environ.setdefault("DB_USER", "test")
os.environ.setdefault("DB_PASS", "test")
os.environ.setdefault("ENVIRONMENT", "development")

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from core import external_calendar
from core.external_calendar import (
    FeedError,
    collect_events,
    expand_ics,
    normalize_feed_url,
    parse_kasi_page,
)
from crud.planner import external as external_crud
from db.base import Base
from models.calendar_source import CalendarSource
from models.users import User  # noqa: F401 - registers the users table
from schemas.planner import PlannerExternalSourceUpdate

def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


SAMPLE_ICS = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//homepage//test//EN
BEGIN:VEVENT
UID:meeting@example.com
DTSTART;TZID=Asia/Seoul:20261214T090000
DTEND;TZID=Asia/Seoul:20261214T100000
RRULE:FREQ=WEEKLY;BYDAY=MO;COUNT=5
SUMMARY:주간 회의
LOCATION:회의실
END:VEVENT
BEGIN:VEVENT
UID:holiday@example.com
DTSTART;VALUE=DATE:20261215
DTEND;VALUE=DATE:20261216
SUMMARY:종일 행사
END:VEVENT
BEGIN:VEVENT
UID:meeting@example.com
RECURRENCE-ID;TZID=Asia/Seoul:20261221T090000
DTSTART;TZID=Asia/Seoul:20261221T110000
DTEND;TZID=Asia/Seoul:20261221T120000
SUMMARY:주간 회의(변경)
END:VEVENT
END:VCALENDAR
"""


class ExternalCalendarDatabaseTestCase(unittest.TestCase):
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

    def make_source(
        self,
        *,
        provider: str = "google",
        name: str = "구글 캘린더",
        color: str = "#4285f4",
        feed_url: str | None = "https://example.com/calendar.ics",
        enabled: bool = True,
        cache_text: str | None = None,
        fetched_at: datetime | None = None,
        user_id: int = 1,
    ) -> CalendarSource:
        source = CalendarSource(
            user_id=user_id,
            provider=provider,
            name=name,
            color=color,
            feed_url=feed_url,
            enabled=enabled,
            cache_text=cache_text,
            fetched_at=fetched_at,
        )
        self.db.add(source)
        self.db.commit()
        self.db.refresh(source)
        return source


class ExpandIcsTests(ExternalCalendarDatabaseTestCase, unittest.TestCase):
    def test_timed_all_day_and_recurrence_override(self) -> None:
        source = self.make_source()
        events = expand_ics(
            SAMPLE_ICS,
            date(2026, 12, 1),
            date(2027, 1, 10),
            source,
        )

        self.assertEqual(len(events), 5)
        recurring = [item for item in events if "주간 회의" in item["title"]]
        self.assertEqual(len(recurring), 4)
        override = [item for item in events if "변경" in item["title"]]
        self.assertEqual(len(override), 1)
        self.assertEqual(override[0]["start"], "2026-12-21T11:00:00+09:00")
        self.assertFalse(override[0]["all_day"])

        all_day = [item for item in events if item["all_day"]]
        self.assertEqual(len(all_day), 1)
        # DTEND is exclusive, so a one-day event ends on the same date.
        self.assertEqual(all_day[0]["start"], "2026-12-15")
        self.assertEqual(all_day[0]["end"], "2026-12-15")

    def test_events_are_limited_to_the_window(self) -> None:
        source = self.make_source()
        events = expand_ics(
            SAMPLE_ICS,
            date(2026, 12, 14),
            date(2026, 12, 14),
            source,
        )
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["title"], "주간 회의")

    def test_malformed_feed_raises(self) -> None:
        source = self.make_source()
        with self.assertRaises(Exception):
            expand_ics("not a calendar", date(2026, 12, 1), date(2026, 12, 31), source)


class KasiParsingTests(unittest.TestCase):
    def test_items_can_be_empty_string(self) -> None:
        holidays, total, page_size = parse_kasi_page(
            {
                "response": {
                    "header": {"resultCode": "00"},
                    "body": {
                        "items": "",
                        "numOfRows": 10,
                        "totalCount": 0,
                    },
                }
            }
        )
        self.assertEqual(holidays, [])
        self.assertEqual(total, 0)
        self.assertEqual(page_size, 10)

    def test_single_object_item(self) -> None:
        holidays, _, _ = parse_kasi_page(
            {
                "response": {
                    "header": {"resultCode": "00"},
                    "body": {
                        "items": {
                            "item": {
                                "locdate": 20260101,
                                "dateName": "신정",
                                "isHoliday": "Y",
                            }
                        },
                        "numOfRows": 10,
                        "totalCount": 1,
                    },
                }
            }
        )
        self.assertEqual(holidays, [{"date": "2026-01-01", "name": "신정"}])

    def test_list_items_and_non_holidays_are_filtered(self) -> None:
        holidays, total, _ = parse_kasi_page(
            {
                "response": {
                    "header": {"resultCode": "00"},
                    "body": {
                        "items": {
                            "item": [
                                {
                                    "locdate": "20260301",
                                    "dateName": "삼일절",
                                    "isHoliday": "Y",
                                },
                                {
                                    "locdate": "20260501",
                                    "dateName": "노동절",
                                    "isHoliday": "N",
                                },
                                {
                                    "locdate": "20260302",
                                    "dateName": "대체공휴일(삼일절)",
                                    "isHoliday": "Y",
                                },
                            ]
                        },
                        "numOfRows": 100,
                        "totalCount": 3,
                    },
                }
            }
        )
        self.assertEqual(total, 3)
        self.assertEqual(
            [item["date"] for item in holidays],
            ["2026-03-01", "2026-03-02"],
        )

    def test_error_code_raises(self) -> None:
        with self.assertRaises(FeedError):
            parse_kasi_page(
                {
                    "response": {
                        "header": {
                            "resultCode": "30",
                            "resultMsg": "등록되지 않은 서비스키",
                        }
                    }
                }
            )


class FeedUrlTests(unittest.TestCase):
    def test_accepts_plain_https_url(self) -> None:
        self.assertEqual(
            normalize_feed_url(" https://calendar.google.com/x.ics "),
            "https://calendar.google.com/x.ics",
        )

    def test_rejects_bad_scheme_and_credentials(self) -> None:
        for value in (
            "ftp://example.com/x.ics",
            "file:///etc/passwd",
            "https://user:pass@example.com/x.ics",
            "not a url",
        ):
            with self.assertRaises(FeedError):
                normalize_feed_url(value)

    def test_blank_becomes_none(self) -> None:
        self.assertIsNone(normalize_feed_url("   "))


class SourceCrudTests(ExternalCalendarDatabaseTestCase, unittest.TestCase):
    def test_enabling_without_url_is_rejected(self) -> None:
        with self.assertRaises(HTTPException) as raised:
            external_crud.upsert_source(
                self.db,
                "google",
                PlannerExternalSourceUpdate(enabled=True),
                1,
            )
        self.assertEqual(raised.exception.status_code, 400)

    def test_saving_a_feed_masks_the_url(self) -> None:
        result = external_crud.upsert_source(
            self.db,
            "ticktick",
            PlannerExternalSourceUpdate(feed_url="https://example.com/secret.ics"),
            1,
        )
        source = result["sources"][0]
        self.assertTrue(source["feed_url_set"])
        self.assertEqual(source["feed_url_preview"], "…cret.ics")
        self.assertNotIn("example.com", source["feed_url_preview"])

    def test_changing_the_url_resets_the_cache(self) -> None:
        source = self.make_source(cache_text="cached", fetched_at=datetime(2026, 1, 1))
        external_crud.upsert_source(
            self.db,
            "google",
            PlannerExternalSourceUpdate(feed_url="https://example.com/next.ics"),
            1,
        )
        self.db.refresh(source)
        self.assertIsNone(source.cache_text)
        self.assertIsNone(source.fetched_at)

    def test_holiday_source_cannot_be_deleted(self) -> None:
        self.make_source(provider="holiday", feed_url=None)
        with self.assertRaises(HTTPException) as raised:
            external_crud.delete_source(self.db, "holiday", 1)
        self.assertEqual(raised.exception.status_code, 400)

    def test_holiday_source_requires_a_service_key(self) -> None:
        with patch.object(external_crud, "KASI_SERVICE_KEY", None):
            with self.assertRaises(HTTPException) as raised:
                external_crud.upsert_source(
                    self.db,
                    "holiday",
                    PlannerExternalSourceUpdate(enabled=False),
                    1,
                )
        self.assertEqual(raised.exception.status_code, 400)


class CollectEventsTests(ExternalCalendarDatabaseTestCase, unittest.TestCase):
    def test_fetch_failure_keeps_the_cached_events(self) -> None:
        source = self.make_source(cache_text=SAMPLE_ICS, fetched_at=None)
        with patch.object(
            external_calendar,
            "fetch_feed",
            side_effect=FeedError("네트워크 오류"),
        ):
            events = collect_events(
                self.db,
                1,
                date(2026, 12, 14),
                date(2026, 12, 14),
            )
        self.assertEqual(len(events), 1)
        self.db.refresh(source)
        self.assertEqual(source.last_error, "네트워크 오류")

    def test_fresh_cache_skips_the_network(self) -> None:
        self.make_source(
            cache_text=SAMPLE_ICS,
            fetched_at=_utc_now(),
        )
        with patch.object(external_calendar, "fetch_feed") as fetch:
            collect_events(
                self.db,
                1,
                date(2026, 12, 14),
                date(2026, 12, 14),
            )
        fetch.assert_not_called()

    def test_holiday_cache_is_read_inside_the_window(self) -> None:
        self.make_source(
            provider="holiday",
            name="대한민국 공휴일",
            feed_url=None,
            cache_text=(
                '[{"date": "2026-12-25", "name": "기독탄신일"},'
                ' {"date": "2026-03-01", "name": "삼일절"}]'
            ),
            fetched_at=_utc_now(),
        )
        events = collect_events(
            self.db,
            1,
            date(2026, 12, 1),
            date(2026, 12, 31),
        )
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["title"], "기독탄신일")
        self.assertTrue(events[0]["all_day"])

    def test_disabled_sources_are_skipped(self) -> None:
        self.make_source(
            cache_text=SAMPLE_ICS,
            fetched_at=_utc_now(),
            enabled=False,
        )
        events = collect_events(
            self.db,
            1,
            date(2026, 12, 1),
            date(2026, 12, 31),
        )
        self.assertEqual(events, [])

    def test_holiday_source_is_created_when_a_key_exists(self) -> None:
        with patch.object(external_calendar, "KASI_SERVICE_KEY", "test-key"):
            with patch.object(
                external_calendar,
                "fetch_kasi_holidays",
                return_value=[{"date": "2026-12-25", "name": "기독탄신일"}],
            ):
                events = collect_events(
                    self.db,
                    1,
                    date(2026, 12, 1),
                    date(2026, 12, 31),
                )
        self.assertEqual(len(events), 1)
        source = (
            self.db.query(CalendarSource)
            .filter(CalendarSource.provider == "holiday")
            .one()
        )
        self.assertTrue(source.enabled)


if __name__ == "__main__":
    unittest.main()
