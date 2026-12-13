import os

os.environ.setdefault("ENVIRONMENT", "development")

import unittest
from dataclasses import dataclass

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from crud.visits import (
    get_visit_stats,
    is_bot_request,
    is_trackable_path,
    normalize_source,
    site_today,
)
from db.base import Base
from models.visits import SiteVisit
from routers.visits import VisitPayload, post_visit


@dataclass
class StubClient:
    host: str = "203.0.113.10"


class StubRequest:
    def __init__(
        self,
        headers: dict[str, str] | None = None,
        client_host: str = "203.0.113.10",
    ) -> None:
        self.headers = headers or {}
        self.client = StubClient(client_host)


class VisitRouteTests(unittest.TestCase):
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

    def _post(
        self,
        *,
        payload: VisitPayload | None,
        headers: dict[str, str],
    ) -> dict:
        request = StubRequest(headers=headers)
        return post_visit(
            request=request,
            payload=payload,
            db=self.db,
            current_user=None,
        )

    def _visit(self) -> SiteVisit:
        return self.db.query(SiteVisit).one()

    def test_empty_payload_referrer_is_recorded_as_direct(self) -> None:
        response = self._post(
            payload=VisitPayload(
                referrer="",
                path="/characters/profile?character=3",
            ),
            headers={
                "host": "api:8000",
                "referer": (
                    "https://my.daydream.ink/characters/profile?character=3"
                ),
            },
        )

        self.assertEqual(response, {"counted": True})
        visit = self._visit()
        self.assertEqual(visit.source, "direct")
        self.assertIsNone(visit.referrer)

    def test_missing_payload_uses_referer_header(self) -> None:
        response = self._post(
            payload=None,
            headers={
                "host": "api:8000",
                "referer": "https://search.example.com/page",
            },
        )

        self.assertEqual(response, {"counted": True})
        visit = self._visit()
        self.assertEqual(visit.source, "search.example.com")
        self.assertEqual(visit.referrer, "https://search.example.com/page")

    def test_external_payload_referrer_is_kept(self) -> None:
        response = self._post(
            payload=VisitPayload(
                referrer="https://mastodon.social/@writer/123",
                path="/",
            ),
            headers={"host": "api:8000"},
        )

        self.assertEqual(response, {"counted": True})
        visit = self._visit()
        self.assertEqual(visit.source, "mastodon.social")
        self.assertEqual(
            visit.referrer,
            "https://mastodon.social/@writer/123",
        )

    def test_internal_referrer_uses_forwarded_host(self) -> None:
        response = self._post(
            payload=VisitPayload(
                referrer="https://my.daydream.ink/characters",
                path="/characters/profile?character=3",
            ),
            headers={
                "host": "api:8000",
                "x-forwarded-host": "my.daydream.ink",
            },
        )

        self.assertEqual(response, {"counted": True})
        self.assertEqual(self._visit().source, "internal")

    def test_internal_referrer_matches_www_and_apex(self) -> None:
        response = self._post(
            payload=VisitPayload(
                referrer="https://my.daydream.ink/characters",
                path="/characters",
            ),
            headers={
                "host": "api:8000",
                "x-forwarded-host": "www.my.daydream.ink",
            },
        )

        self.assertEqual(response, {"counted": True})
        self.assertEqual(self._visit().source, "internal")

    def test_signin_pages_are_not_recorded(self) -> None:
        response = self._post(
            payload=VisitPayload(
                referrer="https://my.daydream.ink/admin",
                path="/signin?next=/admin",
            ),
            headers={
                "host": "api:8000",
                "x-forwarded-host": "my.daydream.ink",
            },
        )

        self.assertEqual(response, {"counted": False})
        self.assertEqual(self.db.query(SiteVisit).count(), 0)

    def test_author_signin_pages_are_not_recorded(self) -> None:
        response = self._post(
            payload=VisitPayload(
                referrer="https://my.daydream.ink/@writer/memo",
                path="/@writer/signin",
            ),
            headers={
                "host": "api:8000",
                "x-forwarded-host": "my.daydream.ink",
            },
        )

        self.assertEqual(response, {"counted": False})
        self.assertEqual(self.db.query(SiteVisit).count(), 0)

    def test_bot_user_agent_is_not_recorded(self) -> None:
        response = self._post(
            payload=VisitPayload(
                referrer="",
                path="/characters/profile?character=3",
            ),
            headers={
                "host": "api:8000",
                "x-forwarded-host": "my.daydream.ink",
                "user-agent": (
                    "Mozilla/5.0 (compatible; Googlebot/2.1; "
                    "+http://www.google.com/bot.html)"
                ),
            },
        )

        self.assertEqual(response, {"counted": False})
        self.assertEqual(self.db.query(SiteVisit).count(), 0)

    def test_verified_bot_header_is_not_recorded(self) -> None:
        response = self._post(
            payload=VisitPayload(referrer="", path="/"),
            headers={
                "host": "api:8000",
                "x-forwarded-host": "my.daydream.ink",
                "cf-verified-bot": "true",
            },
        )

        self.assertEqual(response, {"counted": False})
        self.assertEqual(self.db.query(SiteVisit).count(), 0)

    def test_normal_browser_is_recorded(self) -> None:
        response = self._post(
            payload=VisitPayload(referrer="", path="/"),
            headers={
                "host": "api:8000",
                "x-forwarded-host": "my.daydream.ink",
                "user-agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0.0.0 Safari/537.36"
                ),
            },
        )

        self.assertEqual(response, {"counted": True})
        self.assertEqual(self.db.query(SiteVisit).count(), 1)


class BotDetectionTests(unittest.TestCase):
    def test_verified_bot_header(self) -> None:
        self.assertTrue(is_bot_request(None, "true"))
        self.assertTrue(is_bot_request(None, "TRUE"))

    def test_bot_user_agents(self) -> None:
        for user_agent in (
            "Googlebot/2.1",
            "Mozilla/5.0 (compatible; bingbot/2.0)",
            "Mozilla/5.0 (compatible; AhrefsBot/7.0)",
            "Mozilla/5.0 HeadlessChrome/131.0.0.0",
            "GPTBot/1.0",
        ):
            with self.subTest(user_agent=user_agent):
                self.assertTrue(is_bot_request(user_agent, None))

    def test_regular_user_agents(self) -> None:
        for user_agent in (
            None,
            "",
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
            "Mozilla/5.0 (Linux; Android 13; CUBOT X30) AppleWebKit/537.36",
        ):
            with self.subTest(user_agent=user_agent):
                self.assertFalse(is_bot_request(user_agent, None))


class VisitStatsTests(unittest.TestCase):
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

    def test_source_lists_are_not_truncated_to_five(self) -> None:
        today = site_today()
        sources = (
            "direct",
            "internal",
            "a.example",
            "b.example",
            "c.example",
            "d.example",
            "e.example",
            "f.example",
        )
        for index, source in enumerate(sources):
            self.db.add(
                SiteVisit(
                    ip_hash=f"ip-{index}",
                    source=source,
                    referrer=None,
                    path="/",
                    visited_on=today,
                )
            )
        self.db.commit()

        stats = get_visit_stats(self.db)
        self.assertEqual(len(stats["sources"]), len(sources))
        self.assertEqual(
            {entry["source"] for entry in stats["sources"]},
            set(sources),
        )

        today_entry = next(
            day
            for day in stats["daily"]
            if day["date"] == today.isoformat()
        )
        self.assertEqual(len(today_entry["sources"]), len(sources))


class TrackablePathTests(unittest.TestCase):
    def test_signin_paths_are_untracked(self) -> None:
        for path in (
            "/signin",
            "/signin/",
            "/signin?next=/admin",
            "/@writer/signin",
            "/@writer/signin?next=/memo",
        ):
            with self.subTest(path=path):
                self.assertFalse(is_trackable_path(path))

    def test_public_paths_are_tracked(self) -> None:
        for path in (
            None,
            "/",
            "/characters",
            "/characters/profile?character=3",
            "/illustrations/13",
        ):
            with self.subTest(path=path):
                self.assertTrue(is_trackable_path(path))


class NormalizeSourceTests(unittest.TestCase):
    def test_empty_referrer_is_direct(self) -> None:
        self.assertEqual(normalize_source(None, "example.com"), "direct")
        self.assertEqual(normalize_source("", "example.com"), "direct")

    def test_same_host_is_internal(self) -> None:
        self.assertEqual(
            normalize_source(
                "https://example.com/characters",
                "example.com",
            ),
            "internal",
        )

    def test_www_and_apex_match_in_either_direction(self) -> None:
        self.assertEqual(
            normalize_source(
                "https://www.example.com/characters",
                "example.com",
            ),
            "internal",
        )
        self.assertEqual(
            normalize_source(
                "https://example.com/characters",
                "www.example.com",
            ),
            "internal",
        )

    def test_forwarded_host_list_and_port_are_normalized(self) -> None:
        self.assertEqual(
            normalize_source(
                "https://example.com/characters",
                "example.com:443, proxy.internal:8000",
            ),
            "internal",
        )

    def test_external_host_is_returned(self) -> None:
        self.assertEqual(
            normalize_source(
                "https://kitsunesoba.com/page",
                "api:8000",
            ),
            "kitsunesoba.com",
        )

    def test_subdomain_of_site_is_internal(self) -> None:
        self.assertEqual(
            normalize_source(
                "https://sub.example.com/page",
                "example.com",
            ),
            "internal",
        )

    def test_lookalike_domain_is_external(self) -> None:
        self.assertEqual(
            normalize_source(
                "https://example.com.evil.test/page",
                "example.com",
            ),
            "example.com.evil.test",
        )


if __name__ == "__main__":
    unittest.main()
