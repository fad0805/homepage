import os

os.environ.setdefault("ENVIRONMENT", "development")

import unittest
from dataclasses import dataclass

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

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


if __name__ == "__main__":
    unittest.main()
