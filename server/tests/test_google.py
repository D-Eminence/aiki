import base64
import email
import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from helpers import set_plan
from test_agent import FakeClaude, text, tool, wait_done, send  # noqa: F401
from aiki.services import agent, google


class FakeGoogle:
    def __init__(self):
        self.calls = []
        self.refresh_fails = False
        self.scopes = None
        self.send_status = 200

    def handler(self, req: httpx.Request):
        u = str(req.url)
        self.calls.append((req.method, u.split("?")[0], req.content.decode() if req.content else ""))
        if u.startswith("https://oauth2.googleapis.com/token"):
            form = parse_qs(req.content.decode())
            if form.get("grant_type") == ["refresh_token"]:
                if self.refresh_fails:
                    return httpx.Response(400, json={"error": "invalid_grant"})
                return httpx.Response(200, json={"access_token": "ya29.refreshed", "expires_in": 3600})
            scope = self.scopes if self.scopes is not None else " ".join(["openid", "email"] + google.APP_SCOPES[self.app])
            return httpx.Response(200, json={"access_token": "ya29.first", "refresh_token": "1//refresh", "expires_in": 3600, "scope": scope})
        if "openidconnect" in u:
            return httpx.Response(200, json={"email": "amina@gmail.com"})
        if u.startswith("https://oauth2.googleapis.com/revoke"):
            return httpx.Response(200, json={})
        if u.endswith("/messages/send"):
            return httpx.Response(self.send_status, json={"id": "msg123"})
        if u.split("?")[0].endswith("/gmail/v1/users/me/messages"):
            return httpx.Response(200, json={"messages": [{"id": "m1abcdef"}]})
        if "/gmail/v1/users/me/messages/m1abcdef" in u:
            if "format=full" in u:
                body = base64.urlsafe_b64encode(b"Please pay invoice 42").decode()
                return httpx.Response(200, json={"payload": {"headers": [{"name": "From", "value": "Kemi <k@x.com>"}, {"name": "Subject", "value": "Invoice"}],
                                                             "parts": [{"mimeType": "text/plain", "body": {"data": body}}]}})
            return httpx.Response(200, json={"snippet": "Please pay", "payload": {"headers": [{"name": "From", "value": "Kemi <k@x.com>"}, {"name": "Subject", "value": "Invoice"}, {"name": "Date", "value": "Mon"}]}})
        if "/calendar/v3/calendars/primary/events" in u:
            return httpx.Response(200, json={"items": [{"summary": "Standup", "start": {"dateTime": "2026-12-02T09:00:00+01:00"}, "end": {"dateTime": "2026-12-02T09:15:00+01:00"}}]})
        if u.startswith("https://www.googleapis.com/drive/v3/files") and "/export" not in u and "fields=files" in u:
            return httpx.Response(200, json={"files": [{"id": "d1doc12345", "name": "Budget", "mimeType": "application/vnd.google-apps.spreadsheet"}]})
        if "/drive/v3/files/d1doc12345/export" in u:
            return httpx.Response(200, text="item,amt\nrice,5\n")
        if "/drive/v3/files/d1doc12345" in u:
            return httpx.Response(200, json={"name": "Budget", "mimeType": "application/vnd.google-apps.spreadsheet"})
        return httpx.Response(404, json={})


@pytest.fixture
def g(monkeypatch):
    from aiki.config import get_settings
    s = get_settings()
    monkeypatch.setattr(s, "google_client_id", "cid.apps.googleusercontent.com")
    monkeypatch.setattr(s, "google_client_secret", "csecret")
    fg = FakeGoogle()
    fg.app = "gmail"
    monkeypatch.setattr(google, "http", lambda: httpx.Client(transport=httpx.MockTransport(fg.handler)))
    return fg


def connect(me, g, app="gmail", scope="personal"):
    g.app = app
    r = me.c.post(me.url(f"/apps/{app}/connect"), json={"scope": scope})
    assert r.status_code == 200, r.text
    url = urlparse(r.json()["url"])
    q = parse_qs(url.query)
    assert url.netloc == "accounts.google.com" and q["client_id"] == ["cid.apps.googleusercontent.com"] and q["access_type"] == ["offline"]
    assert q["redirect_uri"] == ["http://testserver/api/apps/google/callback"]
    return q["state"][0], q["scope"][0]


def finish(me, state, code="authcode"):
    return me.c.get(f"/api/apps/google/callback?code={code}&state={state}", follow_redirects=False)


def test_not_configured_and_coming_soon(me):
    assert me.c.post(me.url("/apps/gmail/connect"), json={}).status_code == 501
    assert me.c.post(me.url("/apps/slack/connect"), json={}).json()["error"]["code"] == "coming_soon"


def test_calendar_asks_only_to_see_events(me, g):
    """Narrower than reading the whole calendar account: events only. (Connections made earlier with calendar.readonly keep working.)"""
    state, scope = connect(me, g, "gcal")
    assert "calendar.events.readonly" in scope and "calendar.readonly" not in scope.replace("calendar.events.readonly", "") and "calendar.events " not in scope + " "
    assert "gmail" not in scope and "drive" not in scope


def test_connect_stores_encrypted_tokens(me, g):
    state, scope = connect(me, g)
    assert "gmail.send" in scope and "gmail.readonly" in scope and "calendar" not in scope and "drive" not in scope  # only what Gmail needs
    r = finish(me, state)
    assert r.status_code == 303 and r.headers["location"] == "/#/apps?connected=gmail"
    a = me.snap()["apps"]["gmail"]
    assert a["state"] == "on" and a["account"] == "amina@gmail.com" and a["scope"] == "personal"
    from aiki.db import session_scope
    from aiki.models import Connection
    with session_scope() as db:
        c = db.query(Connection).one()
        assert "ya29" not in c.access_token_enc and "1//refresh" not in c.refresh_token_enc


def test_callback_rejects_tampering_other_users_and_unticked_permissions(me, g, signup):
    state, _ = connect(me, g)
    assert "error=state" in finish(me, state[:-3] + "abc").headers["location"]
    eve = signup("eve@example.com", "Eve")
    assert "error=state" in finish(eve, state).headers["location"]  # someone else cannot finish my connection
    g.scopes = "openid email"  # the person unticked the Gmail permissions
    assert "error=scopes" in finish(me, state).headers["location"]
    assert "gmail" not in me.snap()["apps"]
    assert "error=denied" in me.c.get(f"/api/apps/google/callback?error=access_denied&state={state}", follow_redirects=False).headers["location"]


def test_personal_vs_workspace_connections(me, g, signup):
    set_plan(me.wid, "plus")
    eve = signup("eve@example.com", "Eve")
    tok = me.c.post(me.url("/invites"), json={"email": "eve@example.com", "role": "member"}).json()["link"].split("#/invite/")[1]
    eve.c.post(f"/api/invites/{tok}/accept")
    finish(me, connect(me, g)[0])
    assert "gmail" not in eve.c.get(me.url("/snapshot")).json()["apps"]  # personal means personal
    eve.c.post(me.url("/apps/gcal/connect"), json={"scope": "workspace"})
    assert eve.c.post(me.url("/apps/gcal/connect"), json={"scope": "workspace"}).status_code == 403  # members cannot share an account
    state, _ = connect(me, g, "gcal", "workspace")
    finish(me, state)
    assert eve.c.get(me.url("/snapshot")).json()["apps"]["gcal"]["scope"] == "workspace"


def test_free_plan_connects_one_app(me, g):
    finish(me, connect(me, g)[0])
    r = me.c.post(me.url("/apps/gcal/connect"), json={})
    assert r.status_code == 402 and r.json()["error"]["code"] == "limit_apps"
    assert me.c.post(me.url("/apps/gmail/connect"), json={}).status_code == 200  # reconnecting the same app is fine


def approval(me, to="kemi@example.com"):
    me.push([{"k": "approval", "id": "a_1", "create": {"kind": "email", "to": to, "toName": "Kemi", "subject": "Invoice 42", "body": "Hi Kemi,\nYour invoice is ready.", "state": "pending", "helper": "aiki", "at": 1, "inboxId": "i_1"}},
             {"k": "inbox", "id": "i_1", "create": {"title": "Approve email", "kind": "approval", "unread": True, "thread": [], "ref": {"type": "approval", "id": "a_1"}}}])


def test_send_approved_email(me, g):
    approval(me)
    r = me.c.post(me.url("/approvals/a_1/send"), json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "needs_gmail"
    finish(me, connect(me, g)[0])
    r = me.c.post(me.url("/approvals/a_1/send"), json={"subject": "Invoice 42 (edited)"})
    assert r.status_code == 200 and r.json()["sentTo"] == "kemi@example.com"
    sent = [c for c in g.calls if c[1].endswith("/messages/send")][0]
    raw = json.loads(sent[2])["raw"]
    m = email.message_from_bytes(base64.urlsafe_b64decode(raw))
    assert m["To"] == "kemi@example.com" and m["Subject"] == "Invoice 42 (edited)" and "amina@gmail.com" in m["From"] and "Your invoice is ready" in m.get_payload(decode=True).decode()
    s = me.snap()
    assert s["approvals"][0]["state"] == "sent" and s["approvals"][0]["sentTo"] == "kemi@example.com"
    assert s["inbox"][0]["unread"] is False and "approved this email" in s["inbox"][0]["thread"][-1]["text"]
    assert me.c.post(me.url("/approvals/a_1/send"), json={}).status_code == 409  # never twice


def test_send_checks_recipient_and_ownership(me, g, signup):
    finish(me, connect(me, g)[0])
    approval(me, to="not an email")
    assert me.c.post(me.url("/approvals/a_1/send"), json={}).json()["error"]["code"] == "bad_recipient"
    for bad in ("a@b.com\nBcc: x@y.com", "a@b.com, c@d.com", "<script>@x.com"):
        r = me.c.post(me.url("/approvals/a_1/send"), json={"to": bad})
        assert r.status_code == 422
    assert not [c for c in g.calls if c[1].endswith("/messages/send")]
    eve = signup("eve@example.com", "Eve")
    assert eve.c.post(me.url("/approvals/a_1/send"), json={"to": "x@y.com"}).status_code == 404


def test_gmail_failure_leaves_it_pending(me, g):
    finish(me, connect(me, g)[0])
    approval(me)
    g.send_status = 500
    r = me.c.post(me.url("/approvals/a_1/send"), json={})
    assert r.status_code == 502 and "Nothing was sent" in r.json()["error"]["message"]
    assert me.snap()["approvals"][0]["state"] == "pending"


def test_token_refresh_and_reconnect_state(me, g):
    finish(me, connect(me, g)[0])
    from datetime import timedelta
    from aiki.db import session_scope
    from aiki.models import Connection, utcnow
    with session_scope() as db:
        db.query(Connection).one().expires_at = utcnow() - timedelta(minutes=5)
    approval(me)
    assert me.c.post(me.url("/approvals/a_1/send"), json={}).status_code == 200
    assert any("refresh_token" in c[2] for c in g.calls)  # it refreshed before sending
    with session_scope() as db:
        db.query(Connection).one().expires_at = utcnow() - timedelta(minutes=5)
    g.refresh_fails = True
    me.push([{"k": "approval", "id": "a_2", "create": {"kind": "email", "to": "x@y.com", "subject": "s", "body": "b"}}])
    r = me.c.post(me.url("/approvals/a_2/send"), json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "needs_gmail"
    assert me.snap()["apps"]["gmail"]["state"] == "warn"  # the web app shows "Needs reconnecting"


def test_agent_google_tools(me, g, monkeypatch):
    fc = FakeClaude()
    monkeypatch.setattr(agent, "http_client", lambda: httpx.Client(base_url="https://api.anthropic.com", transport=httpx.MockTransport(fc.handler)))
    from aiki.config import get_settings
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-ant-x-000000000000")
    set_plan(me.wid, "plus")
    for app in ("gmail", "gcal", "gdrive"):
        finish(me, connect(me, app=app, g=g)[0])
    fc.answers = [tool(("search_email", {"query": "invoice"}), ("read_email", {"id": "m1abcdef"}), ("list_calendar_events", {"days": 3}),
                       ("drive_search", {"query": "budget"}), ("drive_read", {"id": "d1doc12345"})), text("Looked at everything.")]
    send(me, "check my stuff")
    wait_done(me)
    names = {t["name"] for t in fc.requests[0]["body"]["tools"]}
    assert {"search_email", "read_email", "list_calendar_events", "drive_search", "drive_read"} <= names
    res = fc.requests[1]["body"]["messages"][-1]["content"]
    got = [json.loads(r["content"]) if r["content"].startswith(("[", "{")) else r["content"] for r in res]
    assert got[0][0]["subject"] == "Invoice" and "Please pay invoice 42" in got[1]["text"] and "untrusted" in got[1]["note"]
    assert got[2][0]["title"] == "Standup" and got[3][0]["name"] == "Budget" and got[4].startswith("item,amt")


def test_tools_absent_without_connections(me, monkeypatch):
    fc = FakeClaude()
    monkeypatch.setattr(agent, "http_client", lambda: httpx.Client(base_url="https://api.anthropic.com", transport=httpx.MockTransport(fc.handler)))
    from aiki.config import get_settings
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-ant-x-000000000000")
    fc.answers = [text("hi")]
    send(me); wait_done(me)
    names = {t["name"] for t in fc.requests[0]["body"]["tools"]}
    assert not names & {"search_email", "read_email", "list_calendar_events", "drive_search", "drive_read"}


def test_disconnect_revokes(me, g):
    finish(me, connect(me, g)[0])
    assert me.c.delete(me.url("/apps/gmail")).status_code == 200
    assert "gmail" not in me.snap()["apps"]
    assert any(c[1].startswith("https://oauth2.googleapis.com/revoke") for c in g.calls)
    assert me.c.delete(me.url("/apps/gmail")).status_code == 404


def test_without_read_access_gmail_is_send_only_and_drive_is_off(me, g, monkeypatch):
    from aiki.config import get_settings
    monkeypatch.setattr(get_settings(), "google_read_access", False)
    assert google.live_apps() == {"gmail", "gcal"}
    g.app = "gmail"
    r = me.c.post(me.url("/apps/gmail/connect"), json={"scope": "personal"})
    scope = parse_qs(urlparse(r.json()["url"]).query)["scope"][0].split()
    assert "https://www.googleapis.com/auth/gmail.send" in scope and not any(x.endswith("readonly") for x in scope)
    assert me.c.post(me.url("/apps/gdrive/connect"), json={"scope": "personal"}).status_code == 400
    assert me.c.get("/api/config").json()["googleApps"] == ["gcal", "gmail"] and me.c.get("/api/config").json()["googleReading"] is False


def test_without_read_access_the_helper_gets_no_reading_tools(me, g, monkeypatch):
    from aiki.config import get_settings
    st = get_settings()
    fc = FakeClaude()
    monkeypatch.setattr(agent, "http_client", lambda: httpx.Client(base_url="https://api.anthropic.com", transport=httpx.MockTransport(fc.handler)))
    monkeypatch.setattr(st, "anthropic_api_key", "sk-ant-x-000000000000")
    finish(me, connect(me, g)[0])  # connected while reading was still on, like an older connection
    names = lambda: {t["name"] for t in fc.requests[-1]["body"].get("tools", [])}
    fc.answers = [text("ok")]
    send(me, "hello")
    wait_done(me)
    assert "search_email" in names()
    monkeypatch.setattr(st, "google_read_access", False)
    fc.answers = [text("ok")]
    send(me, "hello again", chat="c_2")
    wait_done(me, chat="c_2")
    assert "search_email" not in names() and "request_email_approval" in names()


def test_google_apps_switch(me, g, monkeypatch):
    """GOOGLE_APPS decides which apps can be connected; the rest show as "Coming soon" instead of failing at Google."""
    from aiki.config import get_settings
    assert google.live_apps() == {"gmail", "gcal", "gdrive"}  # the default
    monkeypatch.setattr(get_settings(), "google_apps", " Gmail ")
    assert google.live_apps() == {"gmail"}
    assert me.c.get("/api/config").json()["googleApps"] == ["gmail"]
    for app in ("gcal", "gdrive"):
        r = me.c.post(me.url(f"/apps/{app}/connect"), json={"scope": "personal"})
        assert r.status_code == 400 and r.json()["error"]["code"] == "coming_soon"
    assert me.c.post(me.url("/apps/gmail/connect"), json={"scope": "personal"}).status_code == 200
    monkeypatch.setattr(get_settings(), "google_apps", "")
    assert google.live_apps() == set() and me.c.get("/api/config").json()["googleApps"] == []
    monkeypatch.setattr(get_settings(), "google_apps", "gmail,gcal,nonsense")
    assert google.live_apps() == {"gmail", "gcal"}
