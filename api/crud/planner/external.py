"""External read-only calendar sources for the planner."""

from datetime import date

from .common import *  # noqa: F401,F403

from core.external_calendar import (
    PROVIDER_COLORS,
    PROVIDER_LABELS,
    PROVIDERS,
    collect_events,
    ensure_default_sources,
    normalize_feed_url,
)
from models.calendar_source import CalendarSource
from schemas.planner import PlannerExternalSourceUpdate

from . import ticktick as ticktick_crud

FEED_PROVIDERS = ("google",)


def _serialize_source(source: CalendarSource) -> dict:
    return {
        "id": source.id,
        "provider": source.provider,
        "name": source.name,
        "color": source.color or PROVIDER_COLORS.get(source.provider),
        "enabled": bool(source.enabled),
        # The owner manages these addresses, so the value is returned to the
        # authenticated planner page and nowhere else.
        "feed_url": source.feed_url,
        "last_synced_at": source.fetched_at,
        "last_error": source.last_error,
    }


def _ordered_sources(db: Session, user_id: int) -> list[CalendarSource]:
    sources = (
        db.query(CalendarSource)
        .filter(CalendarSource.user_id == user_id)
        .all()
    )
    order = {provider: index for index, provider in enumerate(PROVIDERS)}
    return sorted(
        sources,
        key=lambda source: (
            order.get(source.provider, len(PROVIDERS)),
            source.id,
        ),
    )


def _serialized_sources(db: Session, user_id: int) -> dict:
    return {
        "sources": [
            _serialize_source(source)
            for source in _ordered_sources(db, user_id)
        ]
    }


def get_sources(db: Session, user_id: int) -> dict:
    ensure_default_sources(db, user_id)
    return _serialized_sources(db, user_id)


def _reset_cache(source: CalendarSource) -> None:
    source.cache_text = None
    source.etag = None
    source.last_modified = None
    source.fetched_at = None
    source.last_error = None


def _normalize_or_400(value: str) -> str:
    try:
        normalized = normalize_feed_url(value)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    if not normalized:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="캘린더 주소를 입력해주세요.",
        )
    return normalized


def _load_source(db: Session, source_id: int, user_id: int) -> CalendarSource:
    source = (
        db.query(CalendarSource)
        .filter(
            CalendarSource.id == source_id,
            CalendarSource.user_id == user_id,
        )
        .first()
    )
    if source is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="캘린더를 찾을 수 없습니다.",
        )
    return source


def replace_sources(
    db: Session,
    provider: str,
    feed_urls: list[str],
    user_id: int,
) -> dict:
    """Replace every feed of one provider with the given URLs.

    Unchanged URLs keep their row (and its cache); removed URLs delete their
    row; new URLs get a fresh row. Blank lines are ignored so a textarea can be
    pasted straight in.
    """
    if provider not in FEED_PROVIDERS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="지원하지 않는 캘린더입니다.",
        )

    normalized: list[str] = []
    for raw in feed_urls:
        cleaned = (raw or "").strip()
        if not cleaned:
            continue
        value = _normalize_or_400(cleaned)
        if value not in normalized:
            normalized.append(value)

    existing = (
        db.query(CalendarSource)
        .filter(
            CalendarSource.user_id == user_id,
            CalendarSource.provider == provider,
        )
        .order_by(CalendarSource.id.asc())
        .all()
    )
    by_url = {source.feed_url: source for source in existing}
    kept: set[int] = set()

    for index, url in enumerate(normalized):
        source = by_url.get(url)
        if source is not None:
            if not source.enabled:
                source.enabled = True
            kept.add(source.id)
            continue
        db.add(
            CalendarSource(
                user_id=user_id,
                provider=provider,
                name=_source_name(provider, index),
                color=PROVIDER_COLORS.get(provider),
                feed_url=url,
                enabled=True,
            )
        )

    for source in existing:
        if source.id not in kept:
            db.delete(source)

    db.commit()
    return _serialized_sources(db, user_id)


def _source_name(provider: str, index: int) -> str:
    label = PROVIDER_LABELS[provider]
    return label if index == 0 else f"{label} {index + 1}"


def update_source(
    db: Session,
    source_id: int,
    payload: PlannerExternalSourceUpdate,
    user_id: int,
) -> dict:
    source = _load_source(db, source_id, user_id)

    if payload.color is not None:
        source.color = payload.color.lower()

    if payload.enabled is not None:
        source.enabled = payload.enabled

    db.commit()
    return _serialized_sources(db, user_id)


def delete_source(db: Session, source_id: int, user_id: int) -> dict:
    source = _load_source(db, source_id, user_id)
    if source.provider == "holiday":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="공휴일은 끄기만 할 수 있습니다.",
        )
    db.delete(source)
    db.commit()
    return _serialized_sources(db, user_id)


def get_external_events(
    db: Session,
    user_id: int,
    start: date,
    end: date,
) -> dict:
    events = collect_events(db, user_id, start, end)
    events.extend(ticktick_crud.collect_events(db, user_id, start, end))
    events.sort(key=lambda item: (item["start"], item["title"]))
    return {"events": events}
