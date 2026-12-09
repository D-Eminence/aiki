"""Plans and payments (Paystack)."""
from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import ratelimit
from ..config import get_settings
from ..db import get_db
from ..deps import Ctx, err, workspace_ctx
from ..services import paystack, plans, store

log = logging.getLogger("aiki.billing")
router = APIRouter(tags=["billing"])


def _info(db: Session, ws) -> dict:
    p = plans.plan_of(ws)
    return {"plan": ws.plan, "status": ws.plan_status, "renews": int(ws.plan_renews_at.timestamp() * 1000) if ws.plan_renews_at else None,
            "price": p["price"], "limits": {k: p[k] for k in ("actions_per_day", "routines", "members", "apps", "storage_mb")},
            "usage": {"actionsToday": plans.used_today(db, ws), "storageBytes": plans.storage_used(db, ws.id), "routines": plans.count_routines(db, ws.id),
                      "seats": plans.count_seats(db, ws.id)},
            "plans": plans.public_plans(), "canManage": bool(ws.paystack_subscription), "paystack": get_settings().paystack_enabled,
            "freeForAll": plans.free_for_all()}


@router.get("/api/w/{wid}/billing")
def billing(c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    return _info(db, c.ws)


class CheckoutIn(BaseModel):
    plan: str


@router.post("/api/w/{wid}/billing/checkout")
def checkout(body: CheckoutIn, request: Request, c: Ctx = Depends(workspace_ctx)):
    c.need("owner")
    ratelimit.limit(request, "checkout", 10, 600, c.user.id)
    if not get_settings().paystack_enabled:
        raise err(501, "not_configured", "Payments are not set up on this server yet.")
    if body.plan not in plans.PAID:
        raise err(422, "bad_plan", "Pick Plus or Business.")
    if c.ws.plan == body.plan and c.ws.plan_status == "active":
        raise err(409, "already", "You are already on that plan.")
    try:
        return paystack.initialize(c.ws, c.user.email, body.plan, c.user.id)
    except paystack.PaystackError as e:
        raise err(502, "paystack", e.message) from e


@router.get("/api/w/{wid}/billing/verify")
def verify(reference: str, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """The browser comes back from Paystack's page: confirm the payment right away instead of waiting for the webhook."""
    c.need("owner")
    ratelimit.limit(request, "pverify", 30, 600, c.user.id)
    if not get_settings().paystack_enabled:
        raise err(501, "not_configured", "Payments are not set up on this server yet.")
    try:
        data = paystack.verify_transaction(reference)
    except paystack.PaystackError as e:
        raise err(502, "paystack", e.message) from e
    meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    if meta.get("workspace_id") != c.ws.id:
        raise err(404, "not_found", "That payment belongs to another workspace.")
    if data.get("status") == "success":
        paystack.apply_event(db, {"event": "charge.success", "data": data})
        db.commit()
        db.refresh(c.ws)
    return _info(db, c.ws)


@router.post("/api/w/{wid}/billing/manage")
def manage(c: Ctx = Depends(workspace_ctx)):
    c.need("owner")
    try:
        return {"url": paystack.manage_link(c.ws)}
    except paystack.PaystackError as e:
        raise err(502, "paystack", e.message) from e


@router.post("/api/w/{wid}/billing/cancel")
def cancel(c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("owner")
    if c.ws.plan not in plans.PAID:
        raise err(409, "not_paid", "You are on the Free plan.")
    try:
        paystack.cancel_subscription(c.ws)
    except paystack.PaystackError as e:
        raise err(502, "paystack", e.message) from e
    c.ws.plan_status = "cancelling"
    store.next_change(db, c.ws.id)
    db.commit()
    return _info(db, c.ws)


@router.post("/api/billing/webhook")
async def webhook(request: Request, db: Session = Depends(get_db), x_paystack_signature: str | None = Header(default=None)):
    raw = await request.body()
    if not paystack.verify_signature(raw, x_paystack_signature):
        raise err(401, "bad_signature", "Bad signature.")
    try:
        event = json.loads(raw)
    except ValueError:
        raise err(400, "bad_json", "Bad body.")
    try:
        result = paystack.apply_event(db, event)
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()
        log.exception("webhook failed")
        raise err(500, "failed", "Could not process the event.")  # Paystack retries
    return {"ok": True, "result": result}
