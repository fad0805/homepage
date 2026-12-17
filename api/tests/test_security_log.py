import os

os.environ.setdefault("ENVIRONMENT", "development")

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from core import security_log


class SecurityDetectionTests(unittest.TestCase):
    def test_detects_common_attack_patterns(self) -> None:
        cases = {
            "/search?q=1 union select password from users": "sql_injection",
            "/search?q=' or 1=1 --": "sql_injection",
            "/search?q=<script>alert(1)</script>": "xss",
            "/search?q=javascript:alert(1)": "xss",
            "/files?path=../../etc/passwd": "path_traversal",
            "/files?path=%252e%252e%252fetc%252fpasswd": "path_traversal",
            "/search?q=; cat /etc/passwd": "command_injection",
            "/search?q=$(whoami)": "command_injection",
        }
        for path, expected in cases.items():
            with self.subTest(path=path):
                route, _, query = path.partition("?")
                matches = security_log.detect_suspicious(route, query)
                self.assertIn(expected, matches)

    def test_normal_queries_are_not_flagged(self) -> None:
        for path, query in (
            ("/search", "q=hello+world"),
            ("/characters/profile", "character=3"),
            ("/books", "mine=true"),
            ("/planner", "from=2026-01-01&to=2026-01-31"),
        ):
            with self.subTest(path=path, query=query):
                self.assertEqual(
                    security_log.detect_suspicious(path, query),
                    [],
                )
                self.assertFalse(security_log.is_sensitive_path(path))

    def test_sensitive_paths_include_encoded_probes(self) -> None:
        for path in (
            "/.env",
            "/.git/config",
            "/wp-admin/install.php",
            "/%2eenv",
            "/vendor/phpunit/src/Util/PHP/eval-stdin.php",
        ):
            with self.subTest(path=path):
                self.assertTrue(security_log.is_sensitive_path(path))

    def test_classify_prioritizes_attack_patterns(self) -> None:
        event, severity, detail = security_log.classify_request(
            method="GET",
            path="/books",
            query="q=union select * from users",
            status=404,
        )
        self.assertEqual(event, "suspicious_input")
        self.assertEqual(severity, "high")
        self.assertIn("sql_injection", detail)

        event, severity, _ = security_log.classify_request(
            method="GET",
            path="/.env",
            query="",
            status=404,
        )
        self.assertEqual(event, "sensitive_path")
        self.assertEqual(severity, "high")

    def test_classify_status_events(self) -> None:
        expected = {
            429: ("rate_limited", "high"),
            401: ("unauthorized", "warning"),
            403: ("forbidden", "warning"),
            413: ("oversized_request", "warning"),
            404: ("not_found", "info"),
            405: ("method_not_allowed", "info"),
        }
        for status, (event, severity) in expected.items():
            with self.subTest(status=status):
                classified = security_log.classify_request(
                    method="GET",
                    path="/books",
                    query="",
                    status=status,
                )
                self.assertIsNotNone(classified)
                self.assertEqual(classified[0], event)
                self.assertEqual(classified[1], severity)

        self.assertIsNone(
            security_log.classify_request(
                method="GET",
                path="/books",
                query="",
                status=200,
            )
        )

    def test_unusual_method_is_high_severity(self) -> None:
        event, severity, detail = security_log.classify_request(
            method="TRACE",
            path="/",
            query="",
            status=405,
        )
        self.assertEqual(event, "suspicious_method")
        self.assertEqual(severity, "high")
        self.assertEqual(detail, "TRACE")

    def test_route_logged_status_suppresses_duplicate_only(self) -> None:
        self.assertIsNone(
            security_log.classify_request(
                method="POST",
                path="/users/signin",
                query="",
                status=401,
                status_logged=True,
            )
        )
        event, _, _ = security_log.classify_request(
            method="POST",
            path="/users/signin",
            query="x=<script>alert(1)</script>",
            status=401,
            status_logged=True,
        )
        self.assertEqual(event, "suspicious_input")


class SecurityLogFileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.log_dir = Path(self.temp_dir.name)
        patcher = mock.patch.object(
            security_log,
            "SECURITY_LOG_DIR",
            self.log_dir,
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.alert_patcher = mock.patch.object(
            security_log,
            "enqueue_security_alert",
        )
        self.enqueue_alert = self.alert_patcher.start()
        self.addCleanup(self.alert_patcher.stop)

    def test_writes_json_lines_and_redacts_sensitive_query(self) -> None:
        record = security_log.log_security_event(
            "suspicious_input",
            severity="high",
            ip="203.0.113.7",
            method="GET",
            path="/search",
            query="q=hello&token=super-secret",
            status=400,
            user_agent="probe/1.0",
            detail="xss",
        )

        files = list(self.log_dir.glob("security-*.jsonl"))
        self.assertEqual(len(files), 1)
        lines = files[0].read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        stored = json.loads(lines[0])
        self.assertEqual(stored["event"], "suspicious_input")
        self.assertEqual(stored["ip"], "203.0.113.7")
        self.assertEqual(stored["detail"], "xss")
        self.assertNotIn("super-secret", stored["query"])
        self.assertIn("REDACTED", stored["query"])
        self.assertEqual(stored["timestamp"], record["timestamp"])
        self.enqueue_alert.assert_called_once_with(stored)

    def test_low_severity_event_is_not_pushed(self) -> None:
        security_log.log_security_event(
            "not_found",
            severity="info",
            ip="203.0.113.7",
            method="GET",
            path="/does-not-exist",
            status=404,
        )
        self.enqueue_alert.assert_not_called()

    def test_prunes_only_expired_daily_files(self) -> None:
        names = [
            "security-2026-01-01.jsonl",
            "security-2026-01-30.jsonl",
            "security-2026-02-01.jsonl",
            "security-2026-02-28.jsonl",
            "notes.txt",
        ]
        for name in names:
            (self.log_dir / name).write_text("{}\n", encoding="utf-8")

        deleted = security_log.prune_old_security_logs(
            now=datetime(2026, 3, 1, tzinfo=timezone.utc),
            retention_days=30,
        )

        self.assertEqual(deleted, 2)
        remaining = sorted(path.name for path in self.log_dir.iterdir())
        self.assertEqual(
            remaining,
            [
                "notes.txt",
                "security-2026-02-01.jsonl",
                "security-2026-02-28.jsonl",
            ],
        )


class SecurityLogMiddlewareTests(unittest.TestCase):
    def setUp(self) -> None:
        from fastapi import FastAPI

        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.log_dir = Path(self.temp_dir.name)
        patcher = mock.patch.object(
            security_log,
            "SECURITY_LOG_DIR",
            self.log_dir,
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        alert_patcher = mock.patch.object(
            security_log,
            "enqueue_security_alert",
        )
        self.enqueue_alert = alert_patcher.start()
        self.addCleanup(alert_patcher.stop)

        app = FastAPI()
        app.middleware("http")(security_log.security_log_middleware)

        @app.get("/forbidden")
        def forbidden():
            from fastapi import HTTPException

            raise HTTPException(status_code=403, detail="no")

        from fastapi import Request

        @app.post("/route-logged")
        def route_logged(request: Request):
            from fastapi import HTTPException

            request.state.security_status_logged = True
            raise HTTPException(status_code=401, detail="no")

        @app.get("/.env")
        def sensitive():
            from fastapi import HTTPException

            raise HTTPException(status_code=404, detail="missing")

        self.app = app

    def _records(self) -> list[dict]:
        records: list[dict] = []
        for path in sorted(self.log_dir.glob("security-*.jsonl")):
            for line in path.read_text(encoding="utf-8").splitlines():
                records.append(json.loads(line))
        return records

    def test_middleware_logs_status_events_once(self) -> None:
        from fastapi.testclient import TestClient

        with mock.patch(
            "routers.utils.get_client_ip",
            return_value="203.0.113.11",
        ):
            with TestClient(self.app) as client:
                response = client.get("/forbidden")

        self.assertEqual(response.status_code, 403)
        records = self._records()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["event"], "forbidden")
        self.assertEqual(records[0]["ip"], "203.0.113.11")
        self.enqueue_alert.assert_not_called()

    def test_route_logged_status_suppresses_duplicate_log(self) -> None:
        from fastapi.testclient import TestClient

        with mock.patch(
            "routers.utils.get_client_ip",
            return_value="203.0.113.12",
        ):
            with TestClient(self.app) as client:
                response = client.post("/route-logged")

        self.assertEqual(response.status_code, 401)
        self.assertEqual(self._records(), [])

    def test_middleware_logs_sensitive_path_and_queues_alert(self) -> None:
        from fastapi.testclient import TestClient

        with mock.patch(
            "routers.utils.get_client_ip",
            return_value="203.0.113.13",
        ):
            with TestClient(self.app) as client:
                response = client.get("/.env")

        self.assertEqual(response.status_code, 404)
        records = self._records()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["event"], "sensitive_path")
        self.assertEqual(records[0]["severity"], "high")
        self.enqueue_alert.assert_called_once()


class SecurityAlertTests(unittest.TestCase):
    def setUp(self) -> None:
        security_log.reset_alert_state()
        self.addCleanup(security_log.reset_alert_state)

    def test_cooldown_is_per_event_and_ip(self) -> None:
        with mock.patch.object(
            security_log,
            "SECURITY_ALERT_COOLDOWN_SECONDS",
            60,
        ):
            self.assertTrue(
                security_log._claim_alert_slot("login_locked", "203.0.113.1")
            )
            self.assertFalse(
                security_log._claim_alert_slot("login_locked", "203.0.113.1")
            )
            self.assertTrue(
                security_log._claim_alert_slot("login_locked", "203.0.113.2")
            )
            self.assertTrue(
                security_log._claim_alert_slot("suspicious_input", "203.0.113.1")
            )

    def test_alert_payload_contains_event_ip_and_path(self) -> None:
        payload = security_log._alert_payload(
            {
                "event": "suspicious_input",
                "severity": "high",
                "ip": "203.0.113.9",
                "path": "/search",
                "detail": "sql_injection",
            }
        )
        self.assertEqual(payload["title"], "보안 경고")
        self.assertIn("의심스러운 입력", payload["body"])
        self.assertIn("203.0.113.9", payload["body"])
        self.assertIn("/search", payload["body"])
        self.assertEqual(payload["url"], "/admin")


if __name__ == "__main__":
    unittest.main()
