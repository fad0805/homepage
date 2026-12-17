"""Security event log written as daily JSON Lines files.

The site has no public signup and only one admin, so a full audit database is
unnecessary. Security-relevant requests are appended to
``security-YYYY-MM-DD.jsonl`` under ``SECURITY_LOG_DIR`` and files older than
``SECURITY_LOG_RETENTION_DAYS`` are removed automatically. High-severity
events are also pushed to every admin's registered browser subscription.

Logging must never break a request: every file/database/push failure is
caught and reported through the normal application logger.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
import time
from collections import OrderedDict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlencode

from core.config import (
    SECURITY_ALERT_COOLDOWN_SECONDS,
    SECURITY_LOG_DIR,
    SECURITY_LOG_RETENTION_DAYS,
)

logger = logging.getLogger("uvicorn.error")

LOG_PREFIX = "security-"
LOG_SUFFIX = ".jsonl"
CLEANUP_INTERVAL_SECONDS = 24 * 60 * 60

ALLOWED_METHODS = frozenset(
    {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}
)

# Query parameters that often carry credentials. Their values are redacted
# before writing, while the raw value is still checked for attack patterns.
_SENSITIVE_QUERY_KEY = re.compile(
    r"(pass|pwd|token|secret|key|auth|session|code|credit|card)",
    re.IGNORECASE,
)

_SQL_INJECTION = re.compile(
    r"(?:"
    r"\bunion\s+(?:all\s+)?select\b"
    r"|\binformation_schema\b"
    r"|\bsleep\s*\("
    r"|\bbenchmark\s*\("
    r"|\bload_file\s*\("
    r"|\binto\s+outfile\b"
    r"|\bxp_cmdshell\b"
    r"|(?:'|\")\s*(?:or|and)\s+(?:'|\")?\w+(?:'|\")?\s*=\s*(?:'|\")?\w+"
    r"|(?:'|\")\s*--"
    r"|\b(?:or|and)\s+\d+\s*=\s*\d+"
    r"|;\s*(?:drop|delete|update|insert|alter|truncate)\s+\w+"
    r")",
    re.IGNORECASE,
)

_XSS = re.compile(
    r"(?:"
    r"<\s*script\b"
    r"|<\s*iframe\b"
    r"|<\s*object\b"
    r"|<\s*embed\b"
    r"|javascript\s*:"
    r"|document\s*\.\s*cookie"
    r"|\bon(?:error|load|click|mouseover|focus|submit|toggle)\s*="
    r")",
    re.IGNORECASE,
)

_PATH_TRAVERSAL = re.compile(
    r"(?:"
    r"\.\.[/\\]"
    r"|/etc/passwd\b"
    r"|/etc/shadow\b"
    r"|/proc/self/"
    r"|\bwin\.ini\b"
    r"|\bboot\.ini\b"
    r")",
    re.IGNORECASE,
)

_COMMAND_INJECTION = re.compile(
    r"(?:"
    r"[;|&]\s*(?:cat|ls|id|whoami|uname|wget|curl|nc|netcat|bash|sh|python|perl)\b"
    r"|\$\([^)]*\)"
    r"|`[^`]*`"
    r")",
    re.IGNORECASE,
)

SENSITIVE_PATH_PREFIXES = (
    "/.env",
    "/.git",
    "/.svn",
    "/.hg",
    "/.aws",
    "/.ssh",
    "/.htaccess",
    "/.htpasswd",
    "/.ds_store",
    "/wp-admin",
    "/wp-login",
    "/wp-content",
    "/wp-includes",
    "/xmlrpc.php",
    "/phpmyadmin",
    "/phpinfo",
    "/pma",
    "/myadmin",
    "/server-status",
    "/actuator",
    "/cgi-bin",
    "/vendor/",
    "/config.json",
    "/config.yml",
    "/config.yaml",
    "/backup",
    "/docker-compose",
    "/composer.json",
    "/package.json",
    "/web.config",
    "/settings.py",
    "/credentials",
    "/admin.php",
)

EVENT_LABELS = {
    "login_failed": "로그인 실패",
    "login_locked": "로그인 시도 잠금",
    "rate_limited": "요청 빈도 제한",
    "unauthorized": "인증 실패",
    "forbidden": "접근 권한 없음",
    "suspicious_input": "의심스러운 입력",
    "sensitive_path_scan": "민감 경로 탐색",
    "sensitive_path": "민감 경로 탐색",
    "suspicious_method": "비정상 HTTP 메서드",
    "oversized_request": "과도한 요청 크기",
    "not_found": "없는 경로 요청",
    "method_not_allowed": "허용되지 않은 메서드",
}

_write_lock = threading.Lock()
_alert_cooldown_lock = threading.Lock()
_last_alert_at: OrderedDict[tuple[str, str], float] = OrderedDict()

_alert_loop: asyncio.AbstractEventLoop | None = None
_alert_queue: asyncio.Queue | None = None


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _log_path(day: date) -> Path:
    return SECURITY_LOG_DIR / f"{LOG_PREFIX}{day.isoformat()}{LOG_SUFFIX}"


def _decode_for_detection(value: str) -> str:
    decoded = value
    # Attackers often double-encode probes; decode twice before matching.
    for _ in range(2):
        next_value = unquote(decoded)
        if next_value == decoded:
            break
        decoded = next_value
    return decoded.lower()


def _redact_query(raw: str) -> str:
    if not raw:
        return ""
    try:
        pairs = parse_qsl(raw, keep_blank_values=True)
    except Exception:
        return raw[:512]
    redacted = [
        (key, "[REDACTED]" if _SENSITIVE_QUERY_KEY.search(key) else value[:200])
        for key, value in pairs[:50]
    ]
    return urlencode(redacted, doseq=True)[:512]


def detect_suspicious(path: str, query: str = "") -> list[str]:
    """Return the suspicious input categories found in path or query."""
    raw = f"{path}?{query}" if query else path
    text = _decode_for_detection(raw)
    matches: list[str] = []
    if _SQL_INJECTION.search(text):
        matches.append("sql_injection")
    if _XSS.search(text):
        matches.append("xss")
    if _PATH_TRAVERSAL.search(text):
        matches.append("path_traversal")
    if _COMMAND_INJECTION.search(text):
        matches.append("command_injection")
    return matches


def is_sensitive_path(path: str) -> bool:
    text = _decode_for_detection(path)
    return any(
        text == prefix or text.startswith(prefix)
        for prefix in SENSITIVE_PATH_PREFIXES
    )


def classify_request(
    *,
    method: str,
    path: str,
    query: str,
    status: int,
    status_logged: bool = False,
) -> tuple[str, str, str] | None:
    """Classify one request into a security event, if it is worth recording.

    ``status_logged`` lets a route record a more specific event (for example
    ``login_failed``) and suppress the duplicate status-based ``unauthorized``
    row. Suspicious input and sensitive-path probes are still always checked.
    """
    matches = detect_suspicious(path, query)
    if matches:
        return "suspicious_input", "high", ",".join(matches)
    if is_sensitive_path(path):
        return "sensitive_path", "high", path[:255]
    if status_logged:
        return None

    upper_method = (method or "").upper()
    if upper_method not in ALLOWED_METHODS:
        return "suspicious_method", "high", upper_method[:20] or "UNKNOWN"
    if status == 429:
        return "rate_limited", "high", "too_many_requests"
    if status == 401:
        return "unauthorized", "warning", "authentication_required"
    if status == 403:
        return "forbidden", "warning", "access_denied"
    if status == 413:
        return "oversized_request", "warning", "payload_too_large"
    if status == 404:
        return "not_found", "info", "route_not_found"
    if status == 405:
        return "method_not_allowed", "info", upper_method[:20] or "UNKNOWN"
    return None


def log_security_event(
    event: str,
    *,
    severity: str = "warning",
    ip: str | None = None,
    method: str | None = None,
    path: str | None = None,
    query: str | None = None,
    status: int | None = None,
    user: str | None = None,
    user_agent: str | None = None,
    detail: str | None = None,
    **extra,
) -> dict:
    """Append one security event to today's JSON Lines file.

    Returns the written record so callers (and tests) can inspect it.
    """
    now = _utc_now()
    record = {
        "timestamp": now.isoformat(timespec="milliseconds"),
        "event": event,
        "severity": severity,
        "ip": (ip or "unknown")[:45],
        "method": (method or "")[:16],
        "path": (path or "")[:512],
        "query": _redact_query(query or ""),
        "status": status,
        "user": (user or "")[:80] or None,
        "user_agent": (user_agent or "")[:255] or None,
        "detail": str(detail)[:500] if detail else None,
    }
    for key, value in extra.items():
        if value is not None:
            record[str(key)[:64]] = value

    line = json.dumps(record, ensure_ascii=False, separators=(",", ":"), default=str)
    try:
        with _write_lock:
            SECURITY_LOG_DIR.mkdir(parents=True, exist_ok=True)
            with _log_path(now.date()).open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
    except OSError:
        logger.exception("Failed to write security event log")

    if severity in ("high", "critical"):
        enqueue_security_alert(record)
    return record


async def security_log_middleware(request, call_next):
    """Record security-relevant API requests without affecting responses."""
    response = await call_next(request)
    try:
        status_logged = bool(
            getattr(request.state, "security_status_logged", False)
        )
        method = request.method
        path = request.url.path
        query = request.url.query or ""
        classified = classify_request(
            method=method,
            path=path,
            query=query,
            status=response.status_code,
            status_logged=status_logged,
        )
        if classified is not None:
            event, severity, detail = classified
            from routers.utils import get_client_ip

            log_security_event(
                event,
                severity=severity,
                ip=get_client_ip(request),
                method=method,
                path=path,
                query=query,
                status=response.status_code,
                user_agent=request.headers.get("user-agent"),
                detail=detail,
            )
    except Exception:
        logger.exception("Failed to classify security event")
    return response


def prune_old_security_logs(
    *,
    now: datetime | None = None,
    retention_days: int | None = None,
) -> int:
    """Delete daily log files older than the retention window."""
    current = now or _utc_now()
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    retention = (
        SECURITY_LOG_RETENTION_DAYS
        if retention_days is None
        else max(1, retention_days)
    )
    cutoff = current.astimezone(timezone.utc).date() - timedelta(days=retention)
    try:
        entries = list(SECURITY_LOG_DIR.iterdir())
    except FileNotFoundError:
        return 0
    except OSError:
        logger.exception("Failed to list security log directory")
        return 0

    deleted = 0
    for entry in entries:
        if not entry.is_file():
            continue
        prefix_ok = entry.name.startswith(LOG_PREFIX) and entry.name.endswith(
            LOG_SUFFIX
        )
        if not prefix_ok:
            continue
        date_part = entry.name[len(LOG_PREFIX) : -len(LOG_SUFFIX)]
        try:
            file_date = date.fromisoformat(date_part)
        except ValueError:
            continue
        if file_date > cutoff:
            continue
        try:
            entry.unlink()
            deleted += 1
        except OSError:
            logger.exception("Failed to remove old security log %s", entry)
    return deleted


async def security_log_cleanup_loop() -> None:
    while True:
        try:
            prune_old_security_logs()
        except Exception:
            logger.exception("Security log cleanup failed")
        await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)


def _claim_alert_slot(event: str, ip: str) -> bool:
    if SECURITY_ALERT_COOLDOWN_SECONDS <= 0:
        return True
    now = time.monotonic()
    key = (event, ip)
    with _alert_cooldown_lock:
        last = _last_alert_at.get(key)
        if last is not None and now - last < SECURITY_ALERT_COOLDOWN_SECONDS:
            return False
        _last_alert_at[key] = now
        _last_alert_at.move_to_end(key)
        while len(_last_alert_at) > 2048:
            _last_alert_at.popitem(last=False)
        return True


def reset_alert_state() -> None:
    with _alert_cooldown_lock:
        _last_alert_at.clear()


def enqueue_security_alert(record: dict) -> None:
    """Queue a Web Push alert when the alert loop is running."""
    if record.get("severity") not in ("high", "critical"):
        return
    loop = _alert_loop
    queue = _alert_queue
    if loop is None or queue is None or loop.is_closed() or not loop.is_running():
        return
    event = str(record.get("event") or "security")
    ip = str(record.get("ip") or "unknown")
    if not _claim_alert_slot(event, ip):
        return

    def _put() -> None:
        if queue.full():
            try:
                queue.get_nowait()
                queue.task_done()
            except Exception:
                pass
        try:
            queue.put_nowait(record)
        except asyncio.QueueFull:
            pass

    try:
        loop.call_soon_threadsafe(_put)
    except Exception:
        logger.exception("Failed to queue security alert")


def _alert_payload(record: dict) -> dict:
    event = str(record.get("event") or "security")
    label = EVENT_LABELS.get(event, "보안 이벤트")
    parts = [label]
    ip = str(record.get("ip") or "")
    if ip and ip != "unknown":
        parts.append(ip)
    path = str(record.get("path") or "")
    if path:
        parts.append(path[:100])
    body = " · ".join(parts)
    detail = str(record.get("detail") or "")
    if detail:
        body = f"{body} ({detail})"
    return {
        "title": "보안 경고",
        "body": body[:240],
        "url": "/admin",
        "tag": f"security-{event}",
        "icon": "/icons/icon-192.png",
    }


def deliver_security_alert(record: dict, *, sender=None) -> int:
    """Send one alert to every active push subscription of an admin."""
    from core.reminders import push_is_configured, send_web_push
    from db.session import SessionLocal
    from models.reminders import PushSubscription
    from models.users import User

    if sender is None and not push_is_configured():
        return 0
    send = sender or send_web_push
    payload = _alert_payload(record)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    sent = 0

    with SessionLocal() as db:
        subscriptions = (
            db.query(PushSubscription)
            .join(User, PushSubscription.user_id == User.id)
            .filter(
                User.role == "admin",
                PushSubscription.disabled_at.is_(None),
            )
            .all()
        )
        for subscription in subscriptions:
            try:
                result = send(subscription, payload)
            except Exception:
                logger.exception(
                    "Failed to send security alert to subscription %s",
                    subscription.id,
                )
                continue
            if result == "ok":
                subscription.last_success_at = now
                sent += 1
            elif result == "gone":
                subscription.disabled_at = now
        db.commit()
    return sent


async def security_alert_loop() -> None:
    global _alert_loop, _alert_queue
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue(maxsize=200)
    _alert_loop = loop
    _alert_queue = queue
    try:
        while True:
            record = await queue.get()
            try:
                await asyncio.to_thread(deliver_security_alert, record)
            except Exception:
                logger.exception("Security alert delivery failed")
            finally:
                queue.task_done()
    finally:
        if _alert_loop is loop:
            _alert_loop = None
            _alert_queue = None
