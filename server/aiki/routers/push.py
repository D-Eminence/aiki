"""Web push: a device signs up for notifications, signs off again, or asks for a test."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import ratelimit
from ..db import get_db
from ..deps import current_user, err
from ..models import PushSubscription, User, utcnow
from ..services import push

router = APIRouter(prefix="/api/push", tags=["push"])


@router.get("/key")
def key(u: User = Depends(current_user)):
    """The server's public key, which the browser needs to sign up."""
    return {"key": push.public_key()}


class Keys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=8, max_length=100)


class SubIn(BaseModel):
    endpoint: str = Field(min_length=20, max_length=2000)
    keys: Keys


@router.post("/subscribe")
def subscribe(body: SubIn, request: Request, u: User = Depends(current_user), db: Session = Depends(get_db)):
    ratelimit.limit(request, "push_sub", 30, 3600, u.id)
    if not push.allowed_endpoint(body.endpoint):
        raise err(422, "bad_endpoint", "This browser's notification service is not supported.")
    try:
        push.unb64u(body.keys.p256dh), push.unb64u(body.keys.auth)
    except Exception:  # noqa: BLE001
        raise err(422, "bad_keys", "The notification keys are not valid.")
    sub = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    ua = (request.headers.get("user-agent") or "")[:200]
    if sub is None:
        sub = PushSubscription(user_id=u.id, endpoint=body.endpoint, p256dh=body.keys.p256dh, auth=body.keys.auth, ua=ua)
        db.add(sub)
    else:   # the same device, now used by another person (or the keys changed)
        sub.user_id, sub.p256dh, sub.auth, sub.ua, sub.fails = u.id, body.keys.p256dh, body.keys.auth, ua, 0
    db.flush()
    mine = db.execute(select(PushSubscription).where(PushSubscription.user_id == u.id).order_by(PushSubscription.created_at.desc())).scalars().all()
    for old in mine[push.MAX_DEVICES:]:
        db.delete(old)
    db.commit()
    return {"ok": True, "devices": min(len(mine), push.MAX_DEVICES)}


class UnsubIn(BaseModel):
    endpoint: str = Field(min_length=20, max_length=2000)


@router.post("/unsubscribe")
def unsubscribe(body: UnsubIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    db.execute(delete(PushSubscription).where(PushSubscription.endpoint == body.endpoint, PushSubscription.user_id == u.id))
    db.commit()
    return {"ok": True}


@router.post("/test")
def test(request: Request, u: User = Depends(current_user)):
    """A notification to this person's own devices, so they can see it works."""
    ratelimit.limit(request, "push_test", 6, 300, u.id)
    n = push.notify([u.id], "Aiki notifications are on", "This is a test. You will get messages, meetings and work for you like this.", "/?app=1#/today", tag="test", force=True)
    return {"sent": n}
