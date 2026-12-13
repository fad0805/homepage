"""External read-only calendar sources for the planner."""

from datetime import date

from .common import *  # noqa: F401,F403

from core.external_calendar import (
    KASI_SERVICE_KEY,
    PROVIDER_COLORS,
    PROVIDER_LABELS,
    PROVIDERS,
    collect_events,
    ensure_default_sources,
    normalize_feed_url,
)
from models.calendar_source import CalendarSource
from schemas.planner import PlannerExternalSourceUpdate


def _preview_secret(value: str | None) -> str | None:
    """Show only the tail of a feed URL; the address itself is a secret."""
    if not value:
        return None
    tail = value[-8:]
    return f"…{tail}"


def _serialize_source(source: CalendarSource) -> dict:
    return {
        "provider": source.provider,
        "name": source.name,
        "color": source.color or PROVIDER_COLORS.get(source.provider),
        "enabled": bool(source.enabled),
        "feed_url_set": bool(source.feed_url),
        "feed_url_preview": _preview_secret(source.feed_url),
        "last_synced_at": source.fetched_at,
        "last_error": source.last_error,
        "needs_feed_url": (
            source.provider in ("google", "ticktick")
            and not source.feed_url
        ),
    }


def _ordered_sources(db: Session, user_id: int) -> list[CalendarSource]:
    sources = (
        db.query(CalendarSource)
        .filter(CalendarSource.user_id == user_id)
        .all()
    )
    by_provider = {source.provider: source for source in sources}
    return [
        by_provider[provider]
        for provider in PROVIDERS
        if provider in by_provider
    ]


def get_sources(db: Session, user_id: int) -> dict:
    ensure_default_sources(db, user_id)
    sources = _ordered_sources(db, user_id)
    return {"sources": [_serialize_source(source) for source in sources]}


def _reset_cache(source: CalendarSource) -> None:
    source.cache_text = None
    source.etag = None
    source.last_modified = None
    source.fetched_at = None
    source.last_error = None


def upsert_source(
    db: Session,
    provider: str,
    payload: PlannerExternalSourceUpdate,
    user_id: int,
) -> dict:
    if provider not in PROVIDERS:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="지원하지 않는 캘린더입니다.",
        )
    source = (
        db.query(CalendarSource)
        .filter(
            CalendarSource.user_id == user_id,
            CalendarSource.provider == provider,
        )
        .first()
    )
    if source is None:
        source = CalendarSource(
            user_id=user_id,
            provider=provider,
            name=PROVIDER_LABELS[provider],
            color=PROVIDER_COLORS.get(provider),
        )
        db.add(source)

    if payload.color is not None:
        source.color = payload.color.lower()

    if provider == "holiday":
        if not KASI_SERVICE_KEY:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="공휴일 API 키가 설정되지 않았습니다.",
            )
    elif payload.feed_url is not None:
        try:
            normalized = normalize_feed_url(payload.feed_url)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc
        if normalized != source.feed_url:
            _reset_cache(source)
        source.feed_url = normalized

    if payload.enabled is not None:
        source.enabled = payload.enabled

    if provider != "holiday" and source.enabled and not source.feed_url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="캘린더 주소를 입력해주세요.",
        )

    db.commit()
    db.refresh(source)
    return {"sources": [_serialize_source(item) for item in _ordered_sources(db, user_id)]}


def delete_source(db: Session, provider: str, user_id: int) -> dict:
    if provider not in PROVIDERS:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="지원하지 않는 캘린더입니다.",
        )
    if provider == "holiday":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="공휴일은 끄기만 할 수 있습니다.",
        )
    source = (
        db.query(CalendarSource)
        .filter(
            CalendarSource.user_id == user_id,
            CalendarSource.provider == provider,
        )
        .first()
    )
    if source is not None:
        db.delete(source)
        db.commit()
    return {"sources": [_serialize_source(item) for item in _ordered_sources(db, user_id)]}


def get_external_events(
    db: Session,
    user_id: int,
    start: date,
    end: date,
) -> dict:
    return {"events": collect_events(db, user_id, start, end)}
