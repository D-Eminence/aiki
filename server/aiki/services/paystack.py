"""Paystack: subscriptions in naira.

Flow: the owner picks a plan -> we initialise a transaction against that Paystack plan -> the browser pays on
Paystack's page -> Paystack calls our webhook (signed with HMAC-SHA512) -> we set the workspace plan.
The webhook is the source of truth; the return page also asks us to verify the transaction so it feels instant.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import BillingEvent, Workspace, utcnow
from . import plans, store

log = logging.getLogger("aiki.paystack")
GRACE_DAYS = 7


class PaystackError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def http() -> httpx.Client:
    """Replaced in tests."""
    s = get_settings()
    return httpx.Client(base_url=s.paystack_base_url, timeout=httpx.Timeout(25, connect=10), headers={"Authorization": f"Bearer {s.paystack_secret_key}"})


def plan_code(plan: str) -> str:
    s = get_settings()
    return {"plus": s.paystack_plan_plus, "business": s.paystack_plan_business}.get(plan, "")


def plan_from_code(code: str | None) -> str | None:
    if not code:
        return None
    for p in ("plus", "business"):
        if plan_code(p) and plan_code(p) == code:
            return p
    return None


def _call(method: str, path: str, **kw) -> dict:
    try:
        with http() as c:
            r = c.request(method, path, **kw)
    except httpx.HTTPError as e:
        raise PaystackError("Paystack is not answering right now. Try again in a moment.") from e
    try:
        j = r.json()
    except Exception:  # noqa: BLE001
        j = {}
    if r.status_code >= 400 or not j.get("status"):
        log.warning("paystack %s %s -> %s %s", method, path, r.status_code, str(j)[:200])
        raise PaystackError(str(j.get("message") or "Paystack could not do that.")[:160])
    return j.get("data") or {}


def initialize(ws: Workspace, email: str, plan: str, user_id: str) -> dict:
    code = plan_code(plan)
    if plan not in plans.PAID or not code:
        raise PaystackError("That plan is not available to buy yet.")
    ref = "aiki_" + uuid.uuid4().hex[:20]
    d = _call("POST", "/transaction/initialize", json={
        "email": email, "amount": plans.PLANS[plan]["price"] * 100, "currency": "NGN", "plan": code, "reference": ref,
        "callback_url": get_settings().base_url.rstrip("/") + "/#/settings/billing",
        "metadata": {"workspace_id": ws.id, "plan": plan, "user_id": user_id}})
    return {"url": d.get("authorization_url"), "reference": d.get("reference") or ref}


def verify_transaction(reference: str) -> dict:
    return _call("GET", f"/transaction/verify/{reference}")


def manage_link(ws: Workspace) -> str:
    if not ws.paystack_subscription:
        raise PaystackError("There is no subscription to manage.")
    return _call("GET", f"/subscription/{ws.paystack_subscription}/manage/link").get("link", "")


def cancel_subscription(ws: Workspace):
    if not (ws.paystack_subscription and ws.paystack_email_token):
        return
    _call("POST", "/subscription/disable", json={"code": ws.paystack_subscription, "token": ws.paystack_email_token})


def verify_signature(raw: bytes, signature: str | None) -> bool:
    key = get_settings().paystack_secret_key
    if not key or not signature:
        return False
    mac = hmac.new(key.encode(), raw, hashlib.sha512).hexdigest()
    return hmac.compare_digest(mac, signature.strip().lower())


def _ts(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _find_ws(db: Session, data: dict) -> Workspace | None:
    meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    wid = meta.get("workspace_id")
    if wid:  # an explicit workspace must exist; never fall back to guessing from the customer
        return db.get(Workspace, wid)
    nested = data.get("subscription") if isinstance(data.get("subscription"), dict) else {}
    sub = data.get("subscription_code") or nested.get("subscription_code")
    if sub:
        ws = db.scalar(select(Workspace).where(Workspace.paystack_subscription == sub))
        if ws:
            return ws
    cust = (data.get("customer") or {}).get("customer_code")
    if cust:
        # One Paystack customer can pay for several workspaces. Subscription events carry no workspace id, so prefer the one still
        # waiting for its subscription, then the most recently renewed.
        rows = db.scalars(select(Workspace).where(Workspace.paystack_customer == cust)
                          .order_by(Workspace.paystack_subscription.is_(None).desc(), Workspace.plan_renews_at.desc().nullslast())).all()
        return rows[0] if rows else None
    return None


def _set_plan(db: Session, ws: Workspace, plan: str, renews: datetime | None):
    ws.plan, ws.plan_status = plan, "active"
    if renews:
        ws.plan_renews_at = renews
    store.next_change(db, ws.id)


def apply_event(db: Session, event: dict) -> str:
    """Apply one Paystack event. Returns what happened (used by tests and logs)."""
    kind = event.get("event", "")
    data = event.get("data") or {}
    key = f"{kind}|{data.get('id', '')}|{data.get('reference') or data.get('subscription_code') or data.get('invoice_code') or ''}"
    if db.get(BillingEvent, key):
        return "duplicate"
    ws = _find_ws(db, data)
    db.add(BillingEvent(id=key[:120], kind=kind, workspace_id=ws.id if ws else None, payload={"event": kind, "data": {k: data.get(k) for k in ("id", "reference", "status", "amount", "currency")}}))
    if not ws:
        return "no_workspace"
    cust = (data.get("customer") or {}).get("customer_code")
    if cust:
        ws.paystack_customer = cust
    if kind == "charge.success":
        meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
        plan = plan_from_code((data.get("plan") or {}).get("plan_code") if isinstance(data.get("plan"), dict) else None) or meta.get("plan")
        if plan not in plans.PAID:
            return "ignored"
        if data.get("status") != "success" or data.get("currency", "NGN") != "NGN" or int(data.get("amount") or 0) < plans.PLANS[plan]["price"] * 100:
            log.warning("charge for %s did not match the %s plan: %s", ws.id, plan, {k: data.get(k) for k in ("status", "amount", "currency")})
            return "mismatch"
        _set_plan(db, ws, plan, utcnow() + timedelta(days=31))
        return f"plan:{plan}"
    if kind == "subscription.create":
        ws.paystack_subscription = data.get("subscription_code") or ws.paystack_subscription
        ws.paystack_email_token = data.get("email_token") or ws.paystack_email_token
        plan = plan_from_code((data.get("plan") or {}).get("plan_code"))
        if plan:
            _set_plan(db, ws, plan, _ts(data.get("next_payment_date")) or utcnow() + timedelta(days=31))
        return f"subscription:{plan}"
    if kind == "invoice.payment_failed":
        ws.plan_status = "past_due"
        store.next_change(db, ws.id)
        return "past_due"
    if kind == "invoice.update" and (data.get("status") == "success" or data.get("paid") is True):
        plan = plan_from_code(((data.get("subscription") or {}).get("plan") or {}).get("plan_code") if isinstance(data.get("subscription"), dict) else None) or ws.plan
        _set_plan(db, ws, plan if plan in plans.PAID else ws.plan, _ts(data.get("next_payment_date")) or utcnow() + timedelta(days=31))
        return "renewed"
    if kind == "subscription.not_renew":
        ws.plan_status = "cancelling"
        ws.plan_renews_at = _ts(data.get("next_payment_date")) or ws.plan_renews_at
        store.next_change(db, ws.id)
        return "cancelling"
    if kind == "subscription.disable":
        if not ws.plan_renews_at or ws.plan_renews_at <= utcnow():
            ws.plan, ws.plan_status = "free", "active"
            ws.paystack_subscription = ws.paystack_email_token = None
        else:
            ws.plan_status = "cancelling"
        store.next_change(db, ws.id)
        return "disabled"
    return "ignored"


def expire_plans(db: Session) -> int:
    """Downgrade workspaces whose paid time ended (cancelled) or whose failed payment was not fixed within the grace period."""
    n = 0
    now = utcnow()
    for ws in db.scalars(select(Workspace).where(Workspace.plan.in_(plans.PAID), Workspace.plan_status.in_(("cancelling", "past_due")))):
        end = (ws.plan_renews_at or now) + (timedelta(days=GRACE_DAYS) if ws.plan_status == "past_due" else timedelta(0))
        if end <= now:
            ws.plan, ws.plan_status = "free", "active"
            ws.paystack_subscription = ws.paystack_email_token = None
            store.next_change(db, ws.id)
            n += 1
    return n
