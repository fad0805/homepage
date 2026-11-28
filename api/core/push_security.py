"""Validation for Web Push endpoints.

Push endpoints are attacker-controlled URLs. Before storing one and again
before making an outbound request, require HTTPS, restrict the host to known
push services, and verify that every resolved address is public. Redirects are
disabled in the sending session as an additional guard.
"""

import ipaddress
import socket
from urllib.parse import urlsplit

ALLOWED_PUSH_HOST_SUFFIXES = (
    "fcm.googleapis.com",
    "android.googleapis.com",
    "updates.push.services.mozilla.com",
    "push.services.mozilla.com",
    "web.push.apple.com",
    "notify.windows.com",
)

MAX_ENDPOINT_LENGTH = 2048


class PushEndpointError(ValueError):
    """Base error for an unsafe or unusable push endpoint."""


class PushEndpointBlocked(PushEndpointError):
    """The endpoint is not an allowed public push service."""


class PushEndpointUnresolved(PushEndpointError):
    """The endpoint host could not be resolved right now."""


def _is_public_address(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value.split("%", 1)[0])
    except ValueError:
        return False
    return address.is_global


def _resolve_public_addresses(host: str) -> set[str]:
    try:
        infos = socket.getaddrinfo(
            host,
            443,
            type=socket.SOCK_STREAM,
        )
    except OSError as exc:
        raise PushEndpointUnresolved(
            "알림 주소를 확인할 수 없습니다."
        ) from exc
    addresses = {info[4][0] for info in infos if info[4]}
    if not addresses:
        raise PushEndpointUnresolved("알림 주소를 확인할 수 없습니다.")
    if any(not _is_public_address(address) for address in addresses):
        raise PushEndpointBlocked(
            "허용되지 않는 알림 주소입니다."
        )
    return addresses


def validate_push_endpoint(endpoint: str) -> str:
    """Return a normalized endpoint or raise PushEndpointError."""
    raw = (endpoint or "").strip()
    if not raw or len(raw) > MAX_ENDPOINT_LENGTH:
        raise PushEndpointBlocked("알림 주소가 올바르지 않습니다.")

    try:
        parts = urlsplit(raw)
        port = parts.port
    except ValueError as exc:
        raise PushEndpointBlocked("알림 주소가 올바르지 않습니다.") from exc

    if parts.scheme != "https":
        raise PushEndpointBlocked("알림 주소는 HTTPS여야 합니다.")
    if parts.username or parts.password:
        raise PushEndpointBlocked("알림 주소에 인증 정보를 넣을 수 없습니다.")
    if not parts.hostname:
        raise PushEndpointBlocked("알림 주소에 호스트가 없습니다.")
    if port not in (None, 443):
        raise PushEndpointBlocked("알림 주소는 443 포트만 사용할 수 있습니다.")

    try:
        host = parts.hostname.encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise PushEndpointBlocked("알림 주소의 호스트가 올바르지 않습니다.") from exc

    if not any(
        host == suffix or host.endswith(f".{suffix}")
        for suffix in ALLOWED_PUSH_HOST_SUFFIXES
    ):
        raise PushEndpointBlocked(
            "지원하지 않는 푸시 서비스 주소입니다."
        )

    _resolve_public_addresses(host)
    return raw
