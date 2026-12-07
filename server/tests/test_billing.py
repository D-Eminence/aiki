import hashlib
import hmac
import json
from datetime import timedelta

import httpx
import pytest

from helpers import set_plan
from aiki.db import session_scope
from aiki.models import BillingEvent, Workspace, utcnow
from aiki.services import paystack, plans

SECRET = "sk_test_paystack_secret"


class FakePaystack:
    def __init__(self):
        self.calls = []
        self.verify_data = None
        self.fail = False

    def handler(self, req: httpx.Request):
        body = json.loads(req.content) if req.content else None
        self.calls.append((req.method, req.url.path, body, req.headers.get("authorization")))
        if self.fail:
            return httpx.Response(400, json={"status": False, "message": "Invalid key"})
        if req.url.path == "/transaction/initialize":
            return httpx.Response(200, json={"status": True, "data": {"authorization_url": "https://checkout.paystack.com/abc", "reference": body["reference"]}})
        if req.url.path.startswith("/transaction/verify/"):
            return httpx.Response(200, json={"status": True, "data": self.verify_data})
        if req.url.path == "/subscription/disable":
            return httpx.Response(200, json={"status": True, "message": "ok"})
        if req.url.path.endswith("/manage/link"):
            return httpx.Response(200, json={"status": True, "data": {"link": "https://paystack.com/manage/xyz"}})
        return httpx.Response(404, json={"status": False})


@pytest.fixture
def ps(monkeypatch):
    from aiki.config import get_settings
    s = get_settings()
    monkeypatch.setattr(s, "paystack_secret_key", SECRET)
    monkeypatch.setattr(s, "paystack_plan_plus", "PLN_plus")
    monkeypatch.setattr(s, "paystack_plan_business", "PLN_biz")
    fp = FakePaystack()
    monkeypatch.setattr(paystack, "http", lambda: httpx.Client(base_url="https://api.paystack.co", transport=httpx.MockTransport(fp.handler), headers={"Authorization": f"Bearer {SECRET}"}))
    return fp


def hook(client, event, secret=SECRET, sig=None):
    raw = json.dumps(event).encode()
    sig = sig or hmac.new(secret.encode(), raw, hashlib.sha512).hexdigest()
    return client.post("/api/billing/webhook", content=raw, headers={"x-paystack-signature": sig, "content-type": "application/json"})


def charge(wid, plan="plus", amount=500000, ref="r1", status="success", cur="NGN"):
    return {"event": "charge.success", "data": {"id": 11, "reference": ref, "status": status, "amount": amount, "currency": cur,
                                                "customer": {"customer_code": "CUS_1"}, "metadata": {"workspace_id": wid, "plan": plan}}}


def ws_row(wid):
    with session_scope() as db:
        w = db.get(Workspace, wid)
        db.expunge(w)
        return w


def test_checkout_needs_owner_and_config(me, signup, ps, monkeypatch):
    r = me.c.post(me.url("/billing/checkout"), json={"plan": "plus"})
    assert r.status_code == 200 and r.json()["url"] == "https://checkout.paystack.com/abc"
    call = ps.calls[0]
    assert call[1] == "/transaction/initialize" and call[2]["email"] == "amina@example.com" and call[2]["plan"] == "PLN_plus" and call[2]["amount"] == 500000 and call[2]["currency"] == "NGN"
    assert call[2]["metadata"]["workspace_id"] == me.wid and call[3] == f"Bearer {SECRET}"
    assert me.c.post(me.url("/billing/checkout"), json={"plan": "free"}).status_code == 422
    set_plan(me.wid, "plus")
    set_plan(me.wid, "business")
    assert me.c.post(me.url("/billing/checkout"), json={"plan": "business"}).json()["error"]["code"] == "already"
    ps.fail = True
    set_plan(me.wid, "free")
    assert me.c.post(me.url("/billing/checkout"), json={"plan": "plus"}).status_code == 502
    from aiki.config import get_settings
    monkeypatch.setattr(get_settings(), "paystack_secret_key", "")
    assert me.c.post(me.url("/billing/checkout"), json={"plan": "plus"}).status_code == 501


def test_members_cannot_buy(me, signup, ps):
    set_plan(me.wid, "plus")
    m = signup("m@example.com", "M")
    tok = me.c.post(me.url("/invites"), json={"email": "m@example.com"}).json()["link"].split("#/invite/")[1]
    m.c.post(f"/api/invites/{tok}/accept")
    assert m.c.post(me.url("/billing/checkout"), json={"plan": "business"}).status_code == 403
    assert m.c.post(me.url("/billing/cancel")).status_code == 403


def test_webhook_signature_is_checked(me, ps, client):
    ev = charge(me.wid)
    assert hook(client, ev, sig="deadbeef").status_code == 401
    assert hook(client, ev, secret="wrong-secret").status_code == 401
    raw = json.dumps(ev).encode()
    assert client.post("/api/billing/webhook", content=raw).status_code == 401
    assert ws_row(me.wid).plan == "free"
    assert hook(client, ev).status_code == 200
    assert ws_row(me.wid).plan == "plus"


def test_webhook_without_a_secret_configured_refuses_everything(me, client, monkeypatch):
    ev = charge(me.wid)
    raw = json.dumps(ev).encode()
    sig = hmac.new(b"", raw, hashlib.sha512).hexdigest()
    assert client.post("/api/billing/webhook", content=raw, headers={"x-paystack-signature": sig}).status_code == 401


def test_charge_success_upgrades_once(me, ps, client):
    assert hook(client, charge(me.wid)).json()["result"] == "plan:plus"
    w = ws_row(me.wid)
    assert w.plan == "plus" and w.plan_status == "active" and w.paystack_customer == "CUS_1" and w.plan_renews_at > utcnow() + timedelta(days=30)
    assert hook(client, charge(me.wid)).json()["result"] == "duplicate"
    with session_scope() as db:
        assert db.query(BillingEvent).count() == 1
    s = me.snap()
    assert s["plan"] == "plus" and s["usage"]["limit"] == 200


def test_bad_charges_are_ignored(me, ps, client):
    assert hook(client, charge(me.wid, amount=100, ref="r2")).json()["result"] == "mismatch"  # paid too little
    assert hook(client, charge(me.wid, status="failed", ref="r3")).json()["result"] == "mismatch"
    assert hook(client, charge(me.wid, cur="USD", ref="r4")).json()["result"] == "mismatch"
    assert hook(client, charge(me.wid, plan="enterprise", ref="r5")).json()["result"] == "ignored"
    assert hook(client, charge("w_nobody", ref="r6")).json()["result"] == "no_workspace"
    assert ws_row(me.wid).plan == "free"


def test_subscription_lifecycle(me, ps, client):
    hook(client, charge(me.wid, "business", 2500000))
    sub = {"event": "subscription.create", "data": {"subscription_code": "SUB_1", "email_token": "tok9", "customer": {"customer_code": "CUS_1"},
                                                    "plan": {"plan_code": "PLN_biz"}, "next_payment_date": "2027-01-01T00:00:00.000Z"}}
    assert hook(client, sub).json()["result"] == "subscription:business"
    w = ws_row(me.wid)
    assert w.paystack_subscription == "SUB_1" and w.paystack_email_token == "tok9" and w.plan == "business" and w.plan_renews_at.year == 2027
    failed = {"event": "invoice.payment_failed", "data": {"id": 5, "subscription": {"subscription_code": "SUB_1"}, "customer": {"customer_code": "CUS_1"}}}
    assert hook(client, failed).json()["result"] == "past_due"
    assert ws_row(me.wid).plan_status == "past_due" and me.snap()["planStatus"] == "past_due"
    paid = {"event": "invoice.update", "data": {"id": 6, "paid": True, "status": "success", "subscription": {"subscription_code": "SUB_1", "plan": {"plan_code": "PLN_biz"}},
                                                  "customer": {"customer_code": "CUS_1"}, "next_payment_date": "2027-02-01T00:00:00.000Z"}}
    assert hook(client, paid).json()["result"] == "renewed"
    assert ws_row(me.wid).plan_status == "active"
    nr = {"event": "subscription.not_renew", "data": {"id": 7, "subscription_code": "SUB_1", "customer": {"customer_code": "CUS_1"}, "next_payment_date": "2027-02-01T00:00:00.000Z"}}
    assert hook(client, nr).json()["result"] == "cancelling"
    assert ws_row(me.wid).plan == "business" and ws_row(me.wid).plan_status == "cancelling"  # paid time is kept


def test_cancel_and_expiry(me, ps, client):
    hook(client, charge(me.wid))
    hook(client, {"event": "subscription.create", "data": {"subscription_code": "SUB_1", "email_token": "tok9", "customer": {"customer_code": "CUS_1"}, "plan": {"plan_code": "PLN_plus"},
                                                           "next_payment_date": "2027-01-01T00:00:00Z"}})
    r = me.c.post(me.url("/billing/cancel"))
    assert r.status_code == 200 and r.json()["status"] == "cancelling" and r.json()["plan"] == "plus"
    disable = [c for c in ps.calls if c[1] == "/subscription/disable"][0]
    assert disable[2] == {"code": "SUB_1", "token": "tok9"}
    with session_scope() as db:
        w = db.get(Workspace, me.wid)
        assert paystack.expire_plans(db) == 0  # paid until the renewal date
        w.plan_renews_at = utcnow() - timedelta(minutes=1)
        assert paystack.expire_plans(db) == 1
    w = ws_row(me.wid)
    assert w.plan == "free" and w.paystack_subscription is None
    assert me.c.post(me.url("/billing/cancel")).status_code == 409


def test_past_due_gets_a_grace_period(me, ps, client):
    hook(client, charge(me.wid))
    hook(client, {"event": "invoice.payment_failed", "data": {"id": 5, "metadata": {"workspace_id": me.wid}}})
    with session_scope() as db:
        w = db.get(Workspace, me.wid)
        w.plan_renews_at = utcnow() - timedelta(days=3)
        assert paystack.expire_plans(db) == 0
        w.plan_renews_at = utcnow() - timedelta(days=8)
        assert paystack.expire_plans(db) == 1


def test_verify_after_returning_from_paystack(me, ps):
    ps.verify_data = {"status": "success", "reference": "ref1", "id": 99, "amount": 500000, "currency": "NGN", "metadata": {"workspace_id": me.wid, "plan": "plus"}, "customer": {"customer_code": "CUS_2"}}
    r = me.c.get(me.url("/billing/verify?reference=ref1"))
    assert r.status_code == 200 and r.json()["plan"] == "plus"
    assert me.c.get(me.url("/billing/verify?reference=ref1")).json()["plan"] == "plus"  # idempotent
    ps.verify_data = {"status": "success", "reference": "ref2", "id": 100, "amount": 500000, "currency": "NGN", "metadata": {"workspace_id": "w_someone_else", "plan": "business"}}
    assert me.c.get(me.url("/billing/verify?reference=ref2")).status_code == 404  # cannot claim someone else's payment


def test_manage_link_and_billing_info(me, ps, client):
    assert me.c.post(me.url("/billing/manage")).status_code == 502  # nothing to manage yet
    hook(client, charge(me.wid))
    hook(client, {"event": "subscription.create", "data": {"subscription_code": "SUB_1", "email_token": "t", "customer": {"customer_code": "CUS_1"}, "plan": {"plan_code": "PLN_plus"}}})
    assert me.c.post(me.url("/billing/manage")).json()["url"] == "https://paystack.com/manage/xyz"
    b = me.c.get(me.url("/billing")).json()
    assert b["plan"] == "plus" and b["limits"]["actions_per_day"] == 200 and b["usage"]["seats"] == 1 and b["canManage"] and b["plans"]["plus"]["purchasable"]


def test_downgrade_keeps_data_but_enforces_limits(me, ps, client):
    hook(client, charge(me.wid))
    for i in range(5):
        me.push([{"k": "routine", "id": f"r_{i}", "create": {"name": f"R{i}", "prompt": "x", "freq": "daily"}}])
    assert len(me.snap()["routines"]) == 5
    set_plan(me.wid, "free")
    assert len(me.snap()["routines"]) == 5  # nothing is deleted
    assert me.push([{"k": "routine", "id": "r_new", "create": {"name": "N", "prompt": "x", "freq": "daily"}}])["rejected"][0]["code"] == "limit_routines"


def test_subscription_event_goes_to_the_workspace_awaiting_it(me, ps, client):
    """One customer paying for two workspaces: the subscription event has no workspace id, so it must find the right one."""
    r = me.c.post("/api/w", json={"name": "Second shop"})
    assert r.status_code == 200, r.text
    first, second = me.wid, r.json()["id"]
    hook(client, charge(first, ref="r_first"))
    sub = lambda code: {"event": "subscription.create", "data": {"subscription_code": code, "email_token": "t", "customer": {"customer_code": "CUS_1"},
                                                                  "plan": {"plan_code": "PLN_plus"}, "next_payment_date": "2027-01-01T00:00:00Z"}}
    hook(client, sub("SUB_A"))
    hook(client, charge(second, ref="r_second"))
    hook(client, sub("SUB_B"))
    assert ws_row(first).paystack_subscription == "SUB_A"
    assert ws_row(second).paystack_subscription == "SUB_B"
