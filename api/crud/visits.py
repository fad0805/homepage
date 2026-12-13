from datetime import date, datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse, urlsplit
from zoneinfo import ZoneInfo

from sqlalchemy import func
from sqlalchemy.orm import Session

from models.visits import SiteVisit

SITE_TIMEZONE = ZoneInfo("Asia/Seoul")

# Client-side analytics should count people, not crawlers. The tracker runs in
# browsers, but JS-rendering crawlers and SEO tools execute it too. Cloudflare's
# verified-bot header is the most reliable signal; the UA markers are a cheap
# fallback for deployments without bot management.
BOT_USER_AGENT_MARKERS = (
    "bot",
    "crawler",
    "spider",
    "slurp",
    "headlesschrome",
    "phantomjs",
    "ahrefs",
    "semrush",
    "bingpreview",
    "facebookexternalhit",
    "embedly",
    "pinterest",
    "slackbot",
    "discordbot",
    "telegrambot",
    "whatsapp",
)


def site_today() -> date:
    return datetime.now(timezone.utc).astimezone(SITE_TIMEZONE).date()


def _normalize_host(value: str | None) -> str | None:
    """Return a lowercase hostname without a port or a leading ``www.``."""
    if not value:
        return None

    # ``X-Forwarded-Host`` can contain a comma-separated proxy chain.
    candidate = value.split(",", 1)[0].strip()
    if not candidate:
        return None

    if "://" not in candidate:
        candidate = f"//{candidate}"

    try:
        host = urlsplit(candidate).hostname
    except ValueError:
        return None

    if not host:
        return None

    host = host.lower()
    host = host.removeprefix("www.")
    return host or None


def normalize_source(referrer: str | None, request_host: str | None) -> str:
    """Reduce a referrer URL to a compact, displayable traffic source."""
    host = _normalize_host(referrer)
    if not host:
        return "direct"

    site_host = _normalize_host(request_host)
    if site_host and (
        host == site_host or host.endswith(f".{site_host}")
    ):
        return "internal"

    return host[:255]


def _search_query_parameter(host: str) -> str | None:
    """Return the query parameter used by a known search engine."""
    if host == "google.com" or host.startswith("google.") or ".google." in host:
        return "q"
    if host == "naver.com" or host.endswith(".naver.com"):
        return "query"
    if host == "daum.net" or host.endswith(".daum.net"):
        return "q"
    if host == "bing.com" or host.endswith(".bing.com"):
        return "q"
    if host == "duckduckgo.com" or host.endswith(".duckduckgo.com"):
        return "q"
    if host == "yahoo.com" or host.endswith(".yahoo.com"):
        return "p"
    if host == "zum.com" or host.endswith(".zum.com"):
        return "q"
    if host == "nate.com" or host.endswith(".nate.com"):
        return "q"
    if host == "baidu.com" or host.endswith(".baidu.com"):
        return "wd"
    if host.startswith("yandex.") or ".yandex." in host:
        return "text"
    return None


def extract_search_query(referrer: str | None) -> str | None:
    """Extract a normalized search term from a search engine referrer."""
    if not referrer:
        return None

    try:
        parsed = urlparse(referrer)
        host = parsed.hostname
    except ValueError:
        return None

    if not host:
        return None

    host = host.lower()
    host = host.removeprefix("www.")

    parameter = _search_query_parameter(host)
    if not parameter:
        return None

    values = parse_qs(parsed.query, keep_blank_values=False).get(parameter)
    if not values:
        return None

    term = " ".join(values[0].split())
    return term[:255] if term else None


def is_bot_request(
    user_agent: str | None,
    verified_bot_header: str | None,
) -> bool:
    """Return True when the request comes from a crawler or bot."""
    if (verified_bot_header or "").strip().lower() == "true":
        return True

    value = (user_agent or "").lower()
    if "cubot" in value:
        # Cubot is a phone brand, not a bot.
        return False
    return any(marker in value for marker in BOT_USER_AGENT_MARKERS)


def is_trackable_path(path: str | None) -> bool:
    """Return False for auth pages that must not count as site visits."""
    if not path:
        return True

    pathname = path.split("?", 1)[0].split("#", 1)[0].rstrip("/") or "/"
    return not pathname.endswith("/signin")


def record_visit(
    db: Session,
    *,
    ip_hash: str,
    source: str,
    referrer: str | None,
    path: str | None,
) -> None:
    visit = SiteVisit(
        ip_hash=ip_hash,
        source=source,
        referrer=referrer[:1024] if referrer else None,
        path=path[:512] if path else None,
        visited_on=site_today(),
    )
    db.add(visit)
    db.commit()


def get_visit_stats(db: Session) -> dict:
    today = site_today()
    week_start = today - timedelta(days=6)

    def _count_distinct(*filters):
        query = db.query(
            func.count(func.distinct(SiteVisit.ip_hash))
        )
        if filters:
            query = query.filter(*filters)
        return int(query.scalar() or 0)

    def _count_rows(*filters):
        query = db.query(func.count(SiteVisit.id))
        if filters:
            query = query.filter(*filters)
        return int(query.scalar() or 0)

    today_visitors = _count_distinct(SiteVisit.visited_on == today)
    today_visits = _count_rows(SiteVisit.visited_on == today)
    week_visitors = _count_distinct(SiteVisit.visited_on >= week_start)
    week_visits = _count_rows(SiteVisit.visited_on >= week_start)
    total_visitors = _count_distinct()
    total_visits = _count_rows()

    daily_rows = (
        db.query(
            SiteVisit.visited_on,
            func.count(func.distinct(SiteVisit.ip_hash)),
            func.count(SiteVisit.id),
        )
        .filter(SiteVisit.visited_on >= week_start)
        .group_by(SiteVisit.visited_on)
        .all()
    )
    daily_map = {
        row[0]: {"visitors": int(row[1] or 0), "visits": int(row[2] or 0)}
        for row in daily_rows
    }
    traffic_rows = (
        db.query(
            SiteVisit.visited_on,
            SiteVisit.source,
            SiteVisit.referrer,
            SiteVisit.ip_hash,
        )
        .filter(SiteVisit.visited_on >= week_start)
        .all()
    )
    daily_source_map: dict[date, dict[str, dict]] = {}
    daily_search_map: dict[date, dict[str, dict]] = {}
    for visited_on, source, referrer, ip_hash in traffic_rows:
        source_entry = daily_source_map.setdefault(
            visited_on, {}
        ).setdefault(source, {"visits": 0, "visitors": set()})
        source_entry["visits"] += 1
        source_entry["visitors"].add(ip_hash)

        term = extract_search_query(referrer)
        if not term:
            continue
        search_entry = daily_search_map.setdefault(
            visited_on, {}
        ).setdefault(term, {"visits": 0, "visitors": set()})
        search_entry["visits"] += 1
        search_entry["visitors"].add(ip_hash)

    daily = []
    for offset in range(7):
        day = week_start + timedelta(days=offset)
        values = daily_map.get(day, {"visitors": 0, "visits": 0})
        day_sources = [
            {
                "source": source,
                "visits": entry["visits"],
                "visitors": len(entry["visitors"]),
            }
            for source, entry in sorted(
                daily_source_map.get(day, {}).items(),
                key=lambda item: (-item[1]["visits"], item[0]),
            )[:20]
        ]
        day_searches = [
            {
                "query": term,
                "visits": entry["visits"],
                "visitors": len(entry["visitors"]),
            }
            for term, entry in sorted(
                daily_search_map.get(day, {}).items(),
                key=lambda item: (-item[1]["visits"], item[0]),
            )[:5]
        ]
        daily.append(
            {
                "date": day.isoformat(),
                "visitors": values["visitors"],
                "visits": values["visits"],
                "sources": day_sources,
                "searches": day_searches,
            }
        )

    source_rows = (
        db.query(
            SiteVisit.source,
            func.count(SiteVisit.id),
            func.count(func.distinct(SiteVisit.ip_hash)),
        )
        .filter(SiteVisit.visited_on >= week_start)
        .group_by(SiteVisit.source)
        .order_by(func.count(SiteVisit.id).desc())
        .limit(20)
        .all()
    )
    sources = [
        {
            "source": row[0],
            "visits": int(row[1] or 0),
            "visitors": int(row[2] or 0),
        }
        for row in source_rows
    ]

    search_rows = (
        db.query(SiteVisit.referrer, SiteVisit.ip_hash)
        .filter(
            SiteVisit.visited_on >= week_start,
            SiteVisit.referrer.isnot(None),
        )
        .all()
    )
    search_map: dict[str, dict] = {}
    for referrer, ip_hash in search_rows:
        term = extract_search_query(referrer)
        if not term:
            continue
        entry = search_map.setdefault(term, {"visits": 0, "visitors": set()})
        entry["visits"] += 1
        entry["visitors"].add(ip_hash)

    searches = [
        {
            "query": term,
            "visits": entry["visits"],
            "visitors": len(entry["visitors"]),
        }
        for term, entry in sorted(
            search_map.items(),
            key=lambda item: (-item[1]["visits"], item[0]),
        )[:5]
    ]

    return {
        "today": {
            "date": today.isoformat(),
            "visitors": today_visitors,
            "visits": today_visits,
        },
        "week": {
            "from": week_start.isoformat(),
            "to": today.isoformat(),
            "visitors": week_visitors,
            "visits": week_visits,
        },
        "total": {
            "visitors": total_visitors,
            "visits": total_visits,
        },
        "daily": daily,
        "sources": sources,
        "searches": searches,
    }
