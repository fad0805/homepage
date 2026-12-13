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

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import models.users  # noqa: F401 - registers the users table
from core import ticktick
from crud.planner import ticktick as ticktick_crud
from db.base import Base
from models.ticktick import TickTickAccount  # noqa: F401 - table


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def task(**overrides) -> dict:
    values = {
        "id": "task-1",
        "projectId": "p1",
        "title": "보고서",
        "content": "",
        "status": 0,
        "isAllDay": False,
        "startDate": "2026-12-14T09:00:00+0900",
        "dueDate": "2026-12-14T10:00:00+0900",
        "timeZone": "Asia/Seoul",
    }
    values.update(overrides)
    return values


class NormalizeTaskTests(unittest.TestCase):
    def test_open_timed_task(self) -> None:
        event = ticktick.normalize_task(task(), "업무")
        assert event is not None
        self.assertEqual(event["title"], "보고서")
        self.assertEqual(event["source_name"], "업무")
        self.assertFalse(event["all_day"])
        self.assertEqual(event["start"], "2026-12-14T09:00:00+09:00")
        self.assertEqual(event["end"], "2026-12-14T10:00:00+09:00")

    def test_completed_task_is_skipped(self) -> None:
        self.assertIsNone(
            ticktick.normalize_task(task(status=2), "업무")
        )
        self.assertIsNone(
            ticktick.normalize_task(task(status=1), "업무")
        )

    def test_deleted_task_is_skipped(self) -> None:
        self.assertIsNone(
            ticktick.normalize_task(task(deleted=1), "업무")
        )

    def test_all_day_task(self) -> None:
        event = ticktick.normalize_task(
            task(
                isAllDay=True,
                startDate="2026-12-15T00:00:00+0900",
                dueDate="2026-12-15T00:00:00+0900",
            ),
            "업무",
        )
        assert event is not None
        self.assertTrue(event["all_day"])
        self.assertEqual(event["start"], "2026-12-15")
        self.assertEqual(event["end"], "2026-12-15")

    def test_due_only_task_gets_a_default_duration(self) -> None:
        event = ticktick.normalize_task(
            task(startDate=None, dueDate="2026-12-14T09:00:00+0900"),
            "업무",
        )
        assert event is not None
        self.assertEqual(event["start"], "2026-12-14T09:00:00+09:00")
        self.assertEqual(event["end"], "2026-12-14T09:30:00+09:00")

    def test_task_without_dates_is_skipped(self) -> None:
        self.assertIsNone(
            ticktick.normalize_task(
                task(startDate=None, dueDate=None),
                "업무",
            )
        )


class ProjectDataTests(unittest.TestCase):
    def test_project_data_tasks_are_read_from_the_wrapper(self) -> None:
        payload = {
            "project": {"id": "p1", "name": "업무"},
            "tasks": [task(), {"id": "done", "status": 2, "title": "끝"}],
        }
        with patch.object(ticktick, "_api_get", return_value=payload) as get:
            tasks = ticktick.fetch_project_tasks("access", "p1")
        get.assert_called_once_with("access", "/project/p1/data")
        self.assertEqual(len(tasks), 2)

    def test_unexpected_payload_is_empty(self) -> None:
        with patch.object(ticktick, "_api_get", return_value=[]):
            self.assertEqual(
                ticktick.fetch_project_tasks("access", "p1"),
                [],
            )

    def test_one_broken_project_does_not_abort_the_sync(self) -> None:
        tasks = [task()]
        with patch.object(
            ticktick,
            "fetch_projects",
            return_value=[{"id": "bad", "name": "실패"}, {"id": "ok", "name": "업무"}],
        ), patch.object(
            ticktick,
            "fetch_project_tasks",
            side_effect=[
                ticktick.TickTickError("HTTP 404"),
                tasks,
            ],
        ):
            events = ticktick.collect_active_events("access")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["source_name"], "업무")

    def test_auth_error_still_aborts(self) -> None:
        with patch.object(
            ticktick,
            "fetch_projects",
            return_value=[{"id": "p1", "name": "업무"}],
        ), patch.object(
            ticktick,
            "fetch_project_tasks",
            side_effect=ticktick.TickTickAuthError("expired"),
        ):
            with self.assertRaises(ticktick.TickTickAuthError):
                ticktick.collect_active_events("access")


class WindowTests(unittest.TestCase):
    def test_events_are_filtered_by_day(self) -> None:
        events = [
            {"start": "2026-12-14T09:00:00+09:00", "title": "a"},
            {"start": "2026-12-20", "title": "b"},
            {"start": "2027-01-05", "title": "c"},
        ]
        selected = ticktick.events_between(
            events,
            date(2026, 12, 1),
            date(2026, 12, 31),
        )
        self.assertEqual([item["title"] for item in selected], ["a", "b"])

    def test_cache_round_trip_tolerates_bad_json(self) -> None:
        events = [{"title": "a", "start": "2026-12-14"}]
        self.assertEqual(
            ticktick.decode_cache(ticktick.encode_cache(events)),
            events,
        )
        self.assertEqual(ticktick.decode_cache("not json"), [])
        self.assertEqual(ticktick.decode_cache(None), [])


class OAuthStateTests(unittest.TestCase):
    def test_state_round_trip(self) -> None:
        state = ticktick_crud.create_oauth_state("alice")
        self.assertEqual(ticktick_crud.read_oauth_state(state), "alice")

    def test_tampered_state_is_rejected(self) -> None:
        state = ticktick_crud.create_oauth_state("alice")
        self.assertIsNone(ticktick_crud.read_oauth_state(state + "x"))
        self.assertIsNone(ticktick_crud.read_oauth_state(""))


class RouterShadowingTests(unittest.TestCase):
    def test_callback_decoder_is_not_shadowed_by_a_route(self) -> None:
        # `read_ticktick_state` must stay the CRUD decoder. If a route
        # function reuses the name, the callback calls it with a string and
        # crashes with AttributeError.
        from routers import planner as planner_routes

        self.assertIsNone(planner_routes.read_ticktick_state("not-a-token"))


class TickTickDatabaseTestCase(unittest.TestCase):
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


class AccountTests(TickTickDatabaseTestCase, unittest.TestCase):
    def test_store_and_disconnect(self) -> None:
        state = ticktick_crud.get_state(self.db, 1)
        self.assertFalse(state["connected"])

        stored = ticktick_crud.store_tokens(
            self.db,
            1,
            {
                "access_token": "access",
                "refresh_token": "refresh",
                "expires_at": utc_now(),
                "scope": "tasks:read",
            },
        )
        self.assertTrue(stored["connected"])

        self.assertTrue(ticktick_crud.get_state(self.db, 1)["connected"])
        self.assertFalse(
            ticktick_crud.disconnect(self.db, 1)["connected"]
        )

    def test_sync_caches_open_events(self) -> None:
        ticktick_crud.store_tokens(
            self.db,
            1,
            {"access_token": "access", "refresh_token": "refresh"},
        )
        account = (
            self.db.query(TickTickAccount)
            .filter(TickTickAccount.user_id == 1)
            .one()
        )
        events = [
            ticktick.normalize_task(task(), "업무"),
        ]
        with patch.object(
            ticktick,
            "collect_active_events",
            return_value=events,
        ):
            ticktick_crud.sync_account(self.db, account)
        self.db.refresh(account)
        self.assertIsNotNone(account.cache_text)
        self.assertIsNone(account.last_error)

    def test_failed_sync_keeps_the_previous_cache(self) -> None:
        ticktick_crud.store_tokens(
            self.db,
            1,
            {"access_token": "access", "refresh_token": "refresh"},
        )
        account = (
            self.db.query(TickTickAccount)
            .filter(TickTickAccount.user_id == 1)
            .one()
        )
        account.cache_text = ticktick.encode_cache(
            [{"title": "남은 일정", "start": "2026-12-14"}]
        )
        self.db.commit()

        with patch.object(
            ticktick,
            "collect_active_events",
            side_effect=ticktick.TickTickError("네트워크 오류"),
        ), patch.object(
            ticktick,
            "refresh_tokens",
            side_effect=ticktick.TickTickError("갱신 실패"),
        ):
            ticktick_crud.sync_account(self.db, account)

        self.db.refresh(account)
        self.assertEqual(account.last_error, "네트워크 오류")
        self.assertIn("남은 일정", account.cache_text or "")

    def test_collect_events_uses_the_cache(self) -> None:
        ticktick_crud.store_tokens(
            self.db,
            1,
            {"access_token": "access", "refresh_token": "refresh"},
        )
        account = (
            self.db.query(TickTickAccount)
            .filter(TickTickAccount.user_id == 1)
            .one()
        )
        account.cache_text = ticktick.encode_cache(
            [
                {
                    "id": "ticktick:1:2026-12-14T09:00:00+09:00",
                    "provider": "ticktick",
                    "source_name": "업무",
                    "color": "#4772fa",
                    "title": "보고서",
                    "start": "2026-12-14T09:00:00+09:00",
                    "end": "2026-12-14T10:00:00+09:00",
                    "all_day": False,
                    "location": None,
                }
            ]
        )
        account.fetched_at = utc_now()
        self.db.commit()

        with patch.object(ticktick, "is_configured", return_value=True):
            events = ticktick_crud.collect_events(
                self.db,
                1,
                date(2026, 12, 1),
                date(2026, 12, 31),
            )
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["title"], "보고서")

    def test_disabled_account_returns_nothing(self) -> None:
        ticktick_crud.store_tokens(
            self.db,
            1,
            {"access_token": "access", "refresh_token": "refresh"},
        )
        account = (
            self.db.query(TickTickAccount)
            .filter(TickTickAccount.user_id == 1)
            .one()
        )
        account.enabled = False
        self.db.commit()
        self.assertEqual(
            ticktick_crud.collect_events(
                self.db,
                1,
                date(2026, 12, 1),
                date(2026, 12, 31),
            ),
            [],
        )


if __name__ == "__main__":
    unittest.main()
