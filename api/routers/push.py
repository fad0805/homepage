from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from core.config import VAPID_PUBLIC_KEY
from core.push_security import PushEndpointError, validate_push_endpoint
from core.reminders import (
    push_is_configured,
    send_test_notification,
)
from db.session import get_db
from models.reminders import PushSubscription
from routers.utils import require_auth
from schemas.reminders import (
    PushPublicKeyRead,
    PushSubscriptionCreate,
    PushSubscriptionDelete,
    PushTestResult,
)

router = APIRouter()

MAX_SUBSCRIPTIONS_PER_USER = 20


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


@router.get("/public-key", response_model=PushPublicKeyRead)
def read_public_key(
    response: Response,
    user=Depends(require_auth),
):
    _no_store(response)
    return PushPublicKeyRead(
        enabled=push_is_configured(),
        public_key=VAPID_PUBLIC_KEY if push_is_configured() else None,
    )


@router.post("/subscribe")
def subscribe(
    payload: PushSubscriptionCreate,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    try:
        endpoint = validate_push_endpoint(payload.endpoint)
    except PushEndpointError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc
    subscription = (
        db.query(PushSubscription)
        .filter(PushSubscription.endpoint == endpoint)
        .first()
    )
    if subscription is None:
        subscription = PushSubscription(endpoint=endpoint)
        db.add(subscription)
    subscription.user_id = user.id
    subscription.p256dh = payload.keys.p256dh
    subscription.auth = payload.keys.auth
    subscription.user_agent = (
        payload.user_agent
        or request.headers.get("user-agent", "")[:512]
        or None
    )
    subscription.disabled_at = None
    db.commit()

    # Keep per-user growth bounded when the same browser re-subscribes often.
    active = (
        db.query(PushSubscription)
        .filter(
            PushSubscription.user_id == user.id,
            PushSubscription.disabled_at.is_(None),
        )
        .order_by(PushSubscription.updated_at.desc())
        .all()
    )
    for stale in active[MAX_SUBSCRIPTIONS_PER_USER:]:
        db.delete(stale)
    db.commit()
    return {"success": True}


@router.delete("/subscribe")
def unsubscribe(
    payload: PushSubscriptionDelete,
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    db.query(PushSubscription).filter(
        PushSubscription.endpoint == payload.endpoint,
        PushSubscription.user_id == user.id,
    ).delete(synchronize_session=False)
    db.commit()
    return {"success": True}


@router.post("/test", response_model=PushTestResult)
def test_notification(
    response: Response,
    db: Session = Depends(get_db),
    user=Depends(require_auth),
):
    _no_store(response)
    if not push_is_configured():
        return PushTestResult(
            total=0,
            sent=0,
            failed=0,
            message="서버에 VAPID 키가 설정되지 않았습니다.",
        )
    total, sent, failed = send_test_notification(db, user.id)
    message = None
    if total == 0:
        message = "이 브라우저에서 알림을 먼저 켜주세요."
    elif sent == 0:
        message = "테스트 알림을 보내지 못했습니다. 구독을 다시 등록해주세요."
    return PushTestResult(
        total=total,
        sent=sent,
        failed=failed,
        message=message,
    )
