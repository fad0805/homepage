import os
import unittest
from unittest import mock

os.environ.setdefault("ENVIRONMENT", "development")

from core.push_security import (
    PushEndpointBlocked,
    PushEndpointUnresolved,
    validate_push_endpoint,
)


def _addresses(*values: str):
    return [
        (
            None,
            None,
            None,
            None,
            (value, 443),
        )
        for value in values
    ]


class PushEndpointSecurityTests(unittest.TestCase):
    def test_requires_https(self) -> None:
        with self.assertRaises(PushEndpointBlocked):
            validate_push_endpoint("http://fcm.googleapis.com/push/1")

    def test_rejects_credentials_and_ports(self) -> None:
        with self.assertRaises(PushEndpointBlocked):
            validate_push_endpoint(
                "https://user:pass@fcm.googleapis.com/push/1"
            )
        with self.assertRaises(PushEndpointBlocked):
            validate_push_endpoint(
                "https://fcm.googleapis.com:8443/push/1"
            )

    def test_rejects_unknown_hosts(self) -> None:
        with self.assertRaises(PushEndpointBlocked):
            validate_push_endpoint("https://example.com/push/1")

    @mock.patch("core.push_security.socket.getaddrinfo")
    def test_accepts_public_push_service(self, getaddrinfo) -> None:
        getaddrinfo.return_value = _addresses("142.250.1.1")
        endpoint = "https://fcm.googleapis.com/push/abc"
        self.assertEqual(validate_push_endpoint(endpoint), endpoint)

    @mock.patch("core.push_security.socket.getaddrinfo")
    def test_rejects_private_resolution(self, getaddrinfo) -> None:
        for value in (
            "127.0.0.1",
            "10.0.0.5",
            "192.168.0.10",
            "169.254.169.254",
            "::1",
            "fd00::1",
        ):
            getaddrinfo.return_value = _addresses(value)
            with self.subTest(value=value):
                with self.assertRaises(PushEndpointBlocked):
                    validate_push_endpoint(
                        "https://fcm.googleapis.com/push/abc"
                    )

    @mock.patch("core.push_security.socket.getaddrinfo")
    def test_unresolved_host(self, getaddrinfo) -> None:
        getaddrinfo.side_effect = OSError("dns failure")
        with self.assertRaises(PushEndpointUnresolved):
            validate_push_endpoint(
                "https://fcm.googleapis.com/push/abc"
            )

    @mock.patch("core.push_security.socket.getaddrinfo")
    def test_windows_push_subdomain(self, getaddrinfo) -> None:
        getaddrinfo.return_value = _addresses("13.107.1.1")
        endpoint = "https://wns2-abc.notify.windows.com/push/1"
        self.assertEqual(validate_push_endpoint(endpoint), endpoint)


if __name__ == "__main__":
    unittest.main()
