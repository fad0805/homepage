"""Read-only external calendar feeds shown inside the planner.

Google Calendar and TickTick both publish iCal feeds, so one parser handles
them. Korean public holidays come from the KASI special-day API instead. The
raw response is cached on the source row; parsing happens on read so the cache
format stays simple and a parser fix applies to already-stored feeds.
"""

from __future__ import annotations

import ipaddress
import json
import socket
from datetime import date, datetime, time, timedelta, timezone
from typing import Iterable
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo

import httpx
import icalendar
import recurring_ical_events
from sqlalchemy.orm import Session

from core.config import (
    EXTERNAL_CALENDAR_TTL_SECONDS,
    HOLIDAY_CACHE_TTL_SECONDS,
    KASI_SERVICE_KEY,
)
from models.calendar_source import CalendarSource

KST = ZoneInfo("Asia/Seoul")

PROVIDERS = ("google", "ticktick", "holiday")
PROVIDER_LABELS = {
    "google": "구글 캘린더",
    "ticktick": "TickTick",
    "holiday": "대한민국 공휴일",
}
PROVIDER_COLORS = {
    "google": "#4285f4",
    "ticktick": "#4772fa",
    "holiday": "#c0392b",
}

MAX_FEED_BYTES = 2 * 1024 * 1024
MAX_REQUEST_SECONDS = 10.0
MAX_REDIRECTS = 3
MAX_WINDOW_DAYS = 62
MAX_EXPANDED_EVENTS = 2000

KASI_ENDPOINT = (
    "https://apis.data.go.kr/B090041/openapi/service/"
    "SpcdeInfoService/getRestDeInfo"
)

_BLOCKED_NETWORKS = tuple(
    ipaddress.ip_network(value)
    for value in (
        "0.0.0.0/8",
        "10.0.0.0/8",
        "100.64.0.0/10",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",
        "192.0.0.0/24",
        "192.168.0.0/16",
        "198.18.0.0/15",
        "224.0.0.0/4",
        "240.0.0.0/4",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
    )
)


class FeedError(RuntimeError):
    """A feed could not be fetched or understood."""


# --------------------------------------------------------------------------
# URL safety
# --------------------------------------------------------------------------


def normalize_feed_url(value: str | None) -> str | None:
    """Validate the shape of a feed URL before it is stored."""
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    parts = urlsplit(cleaned)
    if parts.scheme != "https" or not parts.hostname:
        raise FeedError("캘린더 주소는 https:// 로 시작해야 합니다.")
    if parts.username or parts.password:
        raise FeedError("주소에 사용자 정보를 넣을 수 없습니다.")
    return cleaned


def _ensure_public_https(url: str) -> None:
    """Reject local targets so a feed URL cannot reach metadata services."""
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise FeedError("캘린더 주소는 https:// 만 허용합니다.")
    host = parts.hostname
    if not host:
        raise FeedError("캘린더 주소의 호스트를 확인할 수 없습니다.")
    try:
        infos = socket.getaddrinfo(host, parts.port or 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise FeedError("캘린더 주소의 호스트를 찾을 수 없습니다.") from exc
    for info in infos:
        address = info[4][0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            raise FeedError("캘린더 주소의 호스트를 확인할 수 없습니다.")
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or any(ip in network for network in _BLOCKED_NETWORKS)
        ):
            raise FeedError("내부 주소로는 연결할 수 없습니다.")


# --------------------------------------------------------------------------
# Fetching
# --------------------------------------------------------------------------


def fetch_feed(
    url: str,
    etag: str | None = None,
    last_modified: str | None = None,
) -> tuple[bytes | None, dict[str, str]]:
    """Download one feed. Returns ``(None, headers)`` when the cache is fresh."""
    headers = {
        "User-Agent": "homepage-planner/1.0 (+calendar feed)",
        "Accept": "text/calendar, application/ical, */*",
    }
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified

    current = url
    with httpx.Client(
        timeout=MAX_REQUEST_SECONDS,
        follow_redirects=False,
    ) as client:
        for _ in range(MAX_REDIRECTS + 1):
            _ensure_public_https(current)
            with client.stream("GET", current, headers=headers) as response:
                if response.status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get("location")
                    if not location:
                        raise FeedError("캘린더 주소가 잘못된 곳으로 이동합니다.")
                    current = urljoin(current, location)
                    continue
                if response.status_code == 304:
                    return None, dict(response.headers)
                if response.status_code != 200:
                    raise FeedError(
                        f"캘린더를 불러오지 못했습니다 (HTTP {response.status_code})."
                    )
                chunks: list[bytes] = []
                size = 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > MAX_FEED_BYTES:
                        raise FeedError("캘린더 파일이 너무 큽니다.")
                    chunks.append(chunk)
                return b"".join(chunks), dict(response.headers)
    raise FeedError("캘린더 주소가 너무 여러 번 이동합니다.")


def _utc_naive_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _error_text(exc: Exception) -> str:
    message = str(exc) or exc.__class__.__name__
    return message.strip()[:255]


# --------------------------------------------------------------------------
# KASI special days
# --------------------------------------------------------------------------


def _as_int(value: object) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return 0


def _kasi_items(items: object) -> list[dict]:
    """KASI returns ``""``, a single object, or a list for the same field."""
    if not items:
        return []
    if isinstance(items, dict):
        item = items.get("item")
        if not item:
            return []
        if isinstance(item, list):
            return [entry for entry in item if isinstance(entry, dict)]
        if isinstance(item, dict):
            return [item]
        return []
    if isinstance(items, list):
        return [entry for entry in items if isinstance(entry, dict)]
    return []


def parse_kasi_page(payload: object) -> tuple[list[dict], int, int]:
    """Normalize one KASI response into ``(holidays, total, page_size)``."""
    if not isinstance(payload, dict):
        return [], 0, 0
    response = payload.get("response")
    if not isinstance(response, dict):
        return [], 0, 0
    header = response.get("header") or {}
    code = str(header.get("resultCode") or "00").strip()
    if code not in ("00", ""):
        message = str(header.get("resultMsg") or "공휴일 정보를 불러오지 못했습니다.")
        raise FeedError(message[:200])
    body = response.get("body") or {}
    if not isinstance(body, dict):
        return [], 0, 0
    total = _as_int(body.get("totalCount"))
    page_size = _as_int(body.get("numOfRows"))
    holidays: list[dict] = []
    for entry in _kasi_items(body.get("items")):
        if str(entry.get("isHoliday") or "Y").strip().upper() != "Y":
            continue
        raw_date = str(entry.get("locdate") or "").strip()
        if len(raw_date) != 8 or not raw_date.isdigit():
            continue
        name = str(entry.get("dateName") or "").strip() or "공휴일"
        holidays.append(
            {
                "date": f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:]}",
                "name": name[:80],
            }
        )
    return holidays, total, page_size


def fetch_kasi_holidays(year: int) -> list[dict]:
    """Fetch every public holiday of one year, following pagination."""
    if not KASI_SERVICE_KEY:
        raise FeedError("공휴일 API 키가 설정되지 않았습니다.")
    collected: list[dict] = []
    seen: set[tuple[str, str]] = set()
    total = 0
    for page in range(1, 11):
        params = {
            "serviceKey": KASI_SERVICE_KEY,
            "solYear": str(year),
            "numOfRows": "100",
            "pageNo": str(page),
            "_type": "json",
        }
        try:
            with httpx.Client(timeout=MAX_REQUEST_SECONDS) as client:
                response = client.get(KASI_ENDPOINT, params=params)
                response.raise_for_status()
                payload = response.json()
        except httpx.HTTPError as exc:
            raise FeedError("공휴일 정보를 불러오지 못했습니다.") from exc
        except ValueError as exc:
            raise FeedError("공휴일 응답을 읽지 못했습니다.") from exc
        holidays, total, page_size = parse_kasi_page(payload)
        added = 0
        for holiday in holidays:
            key = (holiday["date"], holiday["name"])
            if key in seen:
                continue
            seen.add(key)
            collected.append(holiday)
            added += 1
        if not holidays or not added or page_size <= 0:
            break
        if total and len(collected) >= total:
            break
    return collected


# --------------------------------------------------------------------------
# Refresh
# --------------------------------------------------------------------------


def _is_stale(source: CalendarSource) -> bool:
    if source.fetched_at is None:
        return True
    if source.provider == "holiday":
        ttl = HOLIDAY_CACHE_TTL_SECONDS
    else:
        ttl = EXTERNAL_CALENDAR_TTL_SECONDS
    age = (_utc_naive_now() - source.fetched_at).total_seconds()
    return age >= ttl


def _refresh_ics_source(db: Session, source: CalendarSource) -> None:
    try:
        if not source.feed_url:
            raise FeedError("캘린더 주소가 비어 있습니다.")
        body, headers = fetch_feed(
            source.feed_url,
            source.etag,
            source.last_modified,
        )
        if body is not None:
            text = body.decode("utf-8", errors="replace")
            source.cache_text = text
            source.etag = (headers.get("etag") or "")[:255] or None
            source.last_modified = (
                (headers.get("last-modified") or "")[:255] or None
            )
            display_name = calendar_display_name(text)
            if display_name:
                source.name = display_name
        source.last_error = None
    except Exception as exc:  # noqa: BLE001 - stored for the owner to see
        source.last_error = _error_text(exc)
    source.fetched_at = _utc_naive_now()
    db.commit()


def calendar_display_name(text: str) -> str | None:
    """Read ``X-WR-CALNAME`` so feeds show the calendar's real name."""
    try:
        calendar = icalendar.Calendar.from_ical(text)
    except Exception:  # noqa: BLE001 - a broken name must not fail the sync
        return None
    value = calendar.get("X-WR-CALNAME")
    if value is None:
        return None
    name = str(value).strip()
    return name[:80] or None


def _refresh_holiday_source(db: Session, source: CalendarSource) -> None:
    try:
        if not KASI_SERVICE_KEY:
            raise FeedError("공휴일 API 키가 설정되지 않았습니다.")
        year = datetime.now(KST).year
        holidays: list[dict] = []
        seen: set[tuple[str, str]] = set()
        for target in (year - 1, year, year + 1):
            for holiday in fetch_kasi_holidays(target):
                key = (str(holiday.get("date")), str(holiday.get("name")))
                if key in seen:
                    continue
                seen.add(key)
                holidays.append(
                    {
                        "date": str(holiday.get("date")),
                        "name": str(holiday.get("name")),
                    }
                )
        source.cache_text = json.dumps(holidays, ensure_ascii=False)
        source.last_error = None
    except Exception as exc:  # noqa: BLE001 - stored for the owner to see
        source.last_error = _error_text(exc)
    source.fetched_at = _utc_naive_now()
    db.commit()


def refresh_source(db: Session, source: CalendarSource) -> None:
    if source.provider == "holiday":
        _refresh_holiday_source(db, source)
    else:
        _refresh_ics_source(db, source)


def ensure_default_sources(db: Session, user_id: int) -> None:
    """Create the holiday source once a KASI key is configured."""
    if not KASI_SERVICE_KEY:
        return
    existing = (
        db.query(CalendarSource)
        .filter(
            CalendarSource.user_id == user_id,
            CalendarSource.provider == "holiday",
        )
        .first()
    )
    if existing is not None:
        return
    db.add(
        CalendarSource(
            user_id=user_id,
            provider="holiday",
            name=PROVIDER_LABELS["holiday"],
            color=PROVIDER_COLORS["holiday"],
        )
    )
    db.commit()


# --------------------------------------------------------------------------
# Expansion and normalization
# --------------------------------------------------------------------------


def _as_kst(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=KST)
    return value.astimezone(KST)


def _event_bounds(component) -> tuple[object, object] | None:
    start_prop = component.get("DTSTART")
    if start_prop is None:
        return None
    start = start_prop.dt
    end_prop = component.get("DTEND")
    duration_prop = component.get("DURATION")
    if end_prop is not None:
        end = end_prop.dt
    elif duration_prop is not None:
        end = start + duration_prop.dt
    else:
        end = start
    return start, end


def _normalize_component(
    component,
    source: CalendarSource,
) -> dict | None:
    bounds = _event_bounds(component)
    if bounds is None:
        return None
    start, end = bounds

    if isinstance(start, datetime):
        start_dt = _as_kst(start)
        end_dt = _as_kst(end) if isinstance(end, datetime) else start_dt
        if end_dt < start_dt:
            end_dt = start_dt
        starts_at = start_dt.isoformat()
        ends_at = end_dt.isoformat()
        all_day = False
        day_start = start_dt.date()
    else:
        day_start = start
        if isinstance(end, datetime):
            day_end = end.date()
        elif isinstance(end, date):
            day_end = end
        else:
            day_end = day_start
        # iCal's DTEND is exclusive for all-day events.
        if day_end > day_start:
            day_end -= timedelta(days=1)
        starts_at = day_start.isoformat()
        ends_at = day_end.isoformat()
        all_day = True

    summary = str(component.get("SUMMARY") or "").strip() or "제목 없는 일정"
    location = str(component.get("LOCATION") or "").strip() or None
    uid = str(component.get("UID") or "").strip()
    if not uid:
        uid = f"{source.provider}-{day_start.isoformat()}-{summary}"
    return {
        "id": f"{source.provider}:{uid}:{starts_at}",
        "provider": source.provider,
        "source_name": source.name,
        "color": source.color,
        "title": summary[:255],
        "start": starts_at,
        "end": ends_at,
        "all_day": all_day,
        "location": location[:200] if location else None,
    }


def expand_ics(
    text: str,
    start: date,
    end: date,
    source: CalendarSource,
) -> list[dict]:
    """Expand an iCal feed into concrete occurrences inside the window."""
    calendar = icalendar.Calendar.from_ical(text)
    window_start = datetime.combine(start, time.min, tzinfo=KST)
    window_end = datetime.combine(end + timedelta(days=1), time.min, tzinfo=KST)
    components = recurring_ical_events.of(calendar).between(
        window_start,
        window_end,
    )
    events: list[dict] = []
    for component in components:
        # TickTick (and others) may leave finished items in the feed; only
        # what still matters on the calendar should reach the planner.
        status = str(component.get("STATUS") or "").strip().upper()
        if status in ("CANCELLED", "COMPLETED"):
            continue
        normalized = _normalize_component(component, source)
        if normalized is None:
            continue
        events.append(normalized)
        if len(events) >= MAX_EXPANDED_EVENTS:
            break
    return events


def _holiday_events(
    source: CalendarSource,
    start: date,
    end: date,
) -> list[dict]:
    if not source.cache_text:
        return []
    try:
        holidays = json.loads(source.cache_text)
    except ValueError:
        return []
    events: list[dict] = []
    for entry in holidays:
        if not isinstance(entry, dict):
            continue
        raw = str(entry.get("date") or "")
        try:
            day = date.fromisoformat(raw)
        except ValueError:
            continue
        if day < start or day > end:
            continue
        name = str(entry.get("name") or "공휴일")
        events.append(
            {
                "id": f"holiday:{raw}:{name}",
                "provider": "holiday",
                "source_name": source.name,
                "color": source.color,
                "title": name[:255],
                "start": raw,
                "end": raw,
                "all_day": True,
                "location": None,
            }
        )
    return events


# --------------------------------------------------------------------------
# Read path
# --------------------------------------------------------------------------


def collect_events(
    db: Session,
    user_id: int,
    start: date,
    end: date,
) -> list[dict]:
    """Return every external occurrence in ``[start, end]`` for one account."""
    ensure_default_sources(db, user_id)
    sources: Iterable[CalendarSource] = (
        db.query(CalendarSource)
        .filter(
            CalendarSource.user_id == user_id,
            CalendarSource.enabled.is_(True),
        )
        .order_by(CalendarSource.id.asc())
        .all()
    )
    events: list[dict] = []
    for source in sources:
        if _is_stale(source):
            refresh_source(db, source)
        if source.provider == "holiday":
            events.extend(_holiday_events(source, start, end))
            continue
        if not source.cache_text:
            continue
        try:
            events.extend(expand_ics(source.cache_text, start, end, source))
        except Exception as exc:  # noqa: BLE001 - keep the rest of the view
            source.last_error = _error_text(exc)
            db.commit()
    events.sort(key=lambda item: (item["start"], item["title"]))
    return events
