"""TickTick Open API account linked to one planner."""

from datetime import date, datetime, timedelta, timezone

import jwt

from .common import *  # noqa: F401,F403

from core import ticktick
from core.config import ALGORITHM, SECRET_KEY, TICKTICK_SYNC_TTL_SECONDS
from models.ticktick import TickTickAccount

OAUTH_STATE_TTL_SECONDS = 600


def _utc_naive_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _load(db: Session, user_id: int) -> TickTickAccount | None:
    return (
        db.query(TickTickAccount)
        .filter(TickTickAccount.user_id == user_id)
        .first()
    )


def _state(account: TickTickAccount | None) -> dict:
    return {
        "configured": ticktick.is_configured(),
        "connected": account is not None,
        "enabled": bool(account.enabled) if account is not None else False,
        "last_synced_at": (
            account.fetched_at if account is not None else None
        ),
        "last_error": (
            account.last_error if account is not None else None
        ),
    }


def get_state(db: Session, user_id: int) -> dict:
    return _state(_load(db, user_id))


def create_oauth_state(username: str) -> str:
    return jwt.encode(
        {
            "sub": username,
            "scope": "ticktick",
            "exp": datetime.now(timezone.utc)
            + timedelta(seconds=OAUTH_STATE_TTL_SECONDS),
        },
        SECRET_KEY,
        algorithm=ALGORITHM,
    )


def read_oauth_state(token: str) -> str | None:
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None
    if payload.get("scope") != "ticktick":
        return None
    username = str(payload.get("sub") or "").strip()
    return username or None


def _apply_tokens(account: TickTickAccount, tokens: dict) -> None:
    account.access_token = tokens.get("access_token")
    if tokens.get("refresh_token"):
        account.refresh_token = tokens["refresh_token"]
    account.expires_at = tokens.get("expires_at")
    account.scope = tokens.get("scope")


def store_tokens(
    db: Session,
    user_id: int,
    tokens: dict,
) -> dict:
    account = _load(db, user_id)
    if account is None:
        account = TickTickAccount(user_id=user_id, enabled=True)
        db.add(account)
    _apply_tokens(account, tokens)
    account.cache_text = None
    account.fetched_at = None
    account.last_error = None
    db.commit()
    db.refresh(account)
    return _state(account)


def disconnect(db: Session, user_id: int) -> dict:
    account = _load(db, user_id)
    if account is not None:
        db.delete(account)
        db.commit()
    return _state(None)


def _expired(account: TickTickAccount) -> bool:
    if account.expires_at is None:
        return False
    return account.expires_at <= _utc_naive_now() + timedelta(days=1)


def _access_token(db: Session, account: TickTickAccount) -> str:
    if account.access_token and not _expired(account):
        return account.access_token
    refresh_token = (account.refresh_token or "").strip()
    if not refresh_token:
        raise ticktick.TickTickAuthError(
            "TickTick 연결이 만료되었습니다. 다시 연결해주세요."
        )
    tokens = ticktick.refresh_tokens(refresh_token)
    _apply_tokens(account, tokens)
    db.commit()
    return account.access_token or ""


def _stale(account: TickTickAccount) -> bool:
    if account.fetched_at is None:
        return True
    age = (_utc_naive_now() - account.fetched_at).total_seconds()
    return age >= TICKTICK_SYNC_TTL_SECONDS


def _error_text(exc: Exception) -> str:
    message = str(exc) or exc.__class__.__name__
    return message.strip()[:255]


def sync_account(db: Session, account: TickTickAccount) -> None:
    try:
        token = _access_token(db, account)
        try:
            events = ticktick.collect_active_events(token)
        except ticktick.TickTickAuthError:
            # The token may be revoked early; force one refresh and retry.
            account.expires_at = None
            token = _access_token(db, account)
            events = ticktick.collect_active_events(token)
        account.cache_text = ticktick.encode_cache(events)
        account.last_error = None
    except Exception as exc:  # noqa: BLE001 - shown to the owner
        account.last_error = _error_text(exc)
    account.fetched_at = _utc_naive_now()
    db.commit()


def sync_now(db: Session, user_id: int) -> dict:
    account = _load(db, user_id)
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="TickTick이 연결되어 있지 않습니다.",
        )
    if not ticktick.is_configured():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="TickTick 연결이 설정되지 않았습니다.",
        )
    sync_account(db, account)
    db.refresh(account)
    return _state(account)


def collect_events(
    db: Session,
    user_id: int,
    start: date,
    end: date,
) -> list[dict]:
    account = _load(db, user_id)
    if account is None or not account.enabled:
        return []
    if not ticktick.is_configured():
        return []
    if _stale(account):
        sync_account(db, account)
    events = ticktick.decode_cache(account.cache_text)
    return ticktick.events_between(events, start, end)
