"""Continue with Google: sign up / sign in to Aiki with a Google account."""
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from sqlalchemy import func, select

from conftest import make_client
from helpers import set_plan
from aiki.config import get_settings
from aiki.db import session_scope
from aiki.models import AuthSession, User, utcnow
from aiki.services import google


class FakeGoogleSignin:
    def __init__(self):
        self.who = {"sub": "g-111", "email": "kemi@gmail.com", "email_verified": True, "name": "Kemi Ade"}
        self.token_ok = True
        self.redirects = []

    def handler(self, req: httpx.Request):
        u = str(req.url)
        if u.startswith("https://oauth2.googleapis.com/token"):
            self.redirects.append(parse_qs(req.content.decode()).get("redirect_uri", [""])[0])
            if not self.token_ok:
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": "ya29.signin", "scope": "openid email profile"})
        if "openidconnect" in u:
            return httpx.Response(200, json=self.who)
        return httpx.Response(404, json={})


@pytest.fixture
def gs(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "google_client_id", "cid.apps.googleusercontent.com")
    monkeypatch.setattr(s, "google_client_secret", "csecret")
    fg = FakeGoogleSignin()
    monkeypatch.setattr(google, "http", lambda: httpx.Client(transport=httpx.MockTransport(fg.handler)))
    return fg


def start(c, tz="Africa/Lagos", invite=""):
    r = c.get("/api/auth/google/start", params={"tz": tz, "invite": invite}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return r


def finish(c, state, code="authcode", **extra):
    return c.get("/api/auth/google/callback", params={"code": code, "state": state, **extra}, follow_redirects=False)


def state_of(r) -> str:
    return parse_qs(urlparse(r.headers["location"]).query)["state"][0]


def sign_in(app, gs, c=None, **kw):
    c = c or make_client(app)
    r = finish(c, state_of(start(c, **kw)))
    return c, r


def user_by(email) -> User:
    with session_scope() as db:
        u = db.scalar(select(User).where(User.email == email))
        if u:
            db.expunge(u)
        return u


def test_config_and_switches(app, gs, monkeypatch):
    c = make_client(app)
    assert c.get("/api/config").json()["googleSignin"] is True
    monkeypatch.setattr(get_settings(), "google_signin", False)
    assert c.get("/api/config").json()["googleSignin"] is False
    assert start_loc(c) == "/#/login?g=off"
    monkeypatch.setattr(get_settings(), "google_signin", True)
    monkeypatch.setattr(get_settings(), "google_client_secret", "")
    assert c.get("/api/config").json()["googleSignin"] is False


def start_loc(c):
    return c.get("/api/auth/google/start", follow_redirects=False).headers["location"]


def test_start_sends_the_right_request_to_google(app, gs):
    c = make_client(app)
    r = start(c)
    url = urlparse(r.headers["location"])
    q = parse_qs(url.query)
    assert url.netloc == "accounts.google.com"
    assert q["client_id"] == ["cid.apps.googleusercontent.com"] and q["response_type"] == ["code"] and q["prompt"] == ["select_account"]
    assert q["scope"] == ["openid email profile"]  # basic profile only: no Gmail, Calendar or Drive
    assert q["redirect_uri"] == ["http://testserver/api/auth/google/callback"]
    cookie = r.headers["set-cookie"].lower()
    assert "aiki_gs=" in cookie and "httponly" in cookie and "samesite=lax" in cookie


def test_new_person_gets_an_account_and_a_workspace(app, gs):
    c, r = sign_in(app, gs, tz="Europe/London")
    assert r.status_code == 303 and r.headers["location"] == "/#/today"
    assert gs.redirects == ["http://testserver/api/auth/google/callback"]
    me = c.get("/api/auth/me").json()["user"]
    assert me["name"] == "Kemi Ade" and me["email"] == "kemi@gmail.com" and me["emailVerified"] is True
    assert me["hasPassword"] is False and me["google"] is True and me["tz"] == "Europe/London"
    assert [w["name"] for w in me["workspaces"]] == ["Kemi's workspace"]
    # the state cookie is gone, so the same callback cannot be played again: it signs nobody in. This browser is already signed in,
    # so it is simply sent on to the workspace instead of being shown an "expired" error
    with session_scope() as db:
        sessions = db.scalar(select(func.count()).select_from(AuthSession))
    again = finish(c, state_of(start(make_client(app))))
    assert again.headers["location"] == "/#/today"
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(AuthSession)) == sessions


def test_signing_in_again_finds_the_same_person_and_no_password_guesses_work(app, gs):
    c1, _ = sign_in(app, gs)
    uid = c1.get("/api/auth/me").json()["user"]["id"]
    c2, r = sign_in(app, gs)
    assert r.headers["location"] == "/#/today" and c2.get("/api/auth/me").json()["user"]["id"] == uid
    with session_scope() as db:
        assert db.scalar(select(func.count()).select_from(User)) == 1
    assert c2.patch("/api/auth/me", json={"name": "D Kemi"}).status_code == 200
    c3, _ = sign_in(app, gs)   # Google still sends "Kemi Ade": the chosen display name stays
    assert c3.get("/api/auth/me").json()["user"]["name"] == "D Kemi"
    bad = make_client(app).post("/api/auth/login", json={"email": "kemi@gmail.com", "password": "correct-horse-9"})
    assert bad.status_code == 401


def test_existing_confirmed_password_account_is_linked_and_keeps_its_password(app, gs, signup):
    a = signup(email="kemi@gmail.com")
    with session_scope() as db:
        db.scalar(select(User).where(User.email == "kemi@gmail.com")).email_verified = True
    c, r = sign_in(app, gs)
    assert r.headers["location"] == "/#/today"
    me = c.get("/api/auth/me").json()["user"]
    assert me["id"] == a.user["id"] and me["hasPassword"] is True and me["google"] is True
    assert make_client(app).post("/api/auth/login", json={"email": "kemi@gmail.com", "password": "correct-horse-9"}).status_code == 200
    assert a.c.get("/api/auth/me").status_code == 200  # nothing was signed out


def test_unconfirmed_account_is_taken_over_so_an_earlier_holder_loses_access(app, gs, signup):
    # someone signed up with Kemi's address and a password they know; Kemi never confirmed it
    squatter = signup(email="kemi@gmail.com", password="squatter-pass-1")
    wid = squatter.wid
    c, r = sign_in(app, gs)
    assert r.headers["location"] == "/#/today?gnote=takeover"
    assert squatter.c.get("/api/auth/me").status_code == 401  # their open session ended
    assert make_client(app).post("/api/auth/login", json={"email": "kemi@gmail.com", "password": "squatter-pass-1"}).status_code == 401
    me = c.get("/api/auth/me").json()["user"]
    assert me["hasPassword"] is False and me["emailVerified"] is True and me["workspaces"][0]["id"] == wid


def test_google_must_vouch_for_the_email(app, gs):
    gs.who["email_verified"] = False
    _, r = sign_in(app, gs)
    assert r.headers["location"] == "/#/login?g=unverified" and user_by("kemi@gmail.com") is None


def test_state_must_match_this_browser(app, gs):
    c = make_client(app)
    st = state_of(start(c))
    other = make_client(app)  # a different browser, no cookie
    assert finish(other, st).headers["location"] == "/#/login?g=state"
    assert finish(c, st[:-3] + "xyz").headers["location"] == "/#/login?g=state"
    assert finish(make_client(app), "").headers["location"] == "/#/login?g=state"


def test_the_back_button_after_signing_in_is_harmless(app, gs):
    """Back from the app returns to Google, which sends the already-used link here again. Someone who is signed in just goes on to the
    workspace (no "expired" error); someone who is not still gets the reason."""
    c = make_client(app)
    st = state_of(start(c))
    first = finish(c, st)
    assert first.status_code == 303 and first.headers["location"].startswith("/#/today")
    again = finish(c, st)  # the same link, a second time, in the browser that is now signed in
    assert again.status_code == 303 and again.headers["location"] == "/#/today"
    assert c.get("/api/auth/me").status_code == 200
    stranger = make_client(app)
    assert finish(stranger, st).headers["location"] == "/#/login?g=state"


def test_home_page_link_always_shows_the_welcome_page(app, monkeypatch):
    """"Back to home page" must work even for a browser that has signed in before, where "/" opens the app."""
    c = make_client(app)
    c.cookies.set("aiki_in", "1")
    assert c.get("/", follow_redirects=False).headers.get("x-aiki-page") == "app"
    r = c.get("/home", follow_redirects=False)
    assert r.status_code == 200 and r.headers.get("x-aiki-page") == "landing"
    assert c.get("/api/config").json()["landing"] is True
    monkeypatch.setattr(get_settings(), "landing_page", False)
    assert c.get("/api/config").json()["landing"] is False
    assert c.get("/home", follow_redirects=False).status_code == 307


def test_denied_and_failed(app, gs):
    c = make_client(app)
    assert finish(c, state_of(start(c)), code="", error="access_denied").headers["location"] == "/#/login?g=denied"
    gs.token_ok = False
    c = make_client(app)
    assert finish(c, state_of(start(c))).headers["location"] == "/#/login?g=failed"
    assert user_by("kemi@gmail.com") is None


def test_closed_signups_block_new_people_but_not_existing_ones(app, gs, monkeypatch):
    monkeypatch.setattr(get_settings(), "signups_enabled", False)
    _, r = sign_in(app, gs)
    assert r.headers["location"] == "/#/login?g=closed" and user_by("kemi@gmail.com") is None
    monkeypatch.setattr(get_settings(), "signups_enabled", True)
    sign_in(app, gs)
    monkeypatch.setattr(get_settings(), "signups_enabled", False)
    _, r = sign_in(app, gs)
    assert r.headers["location"] == "/#/today"


def test_disabled_and_other_google_account(app, gs):
    sign_in(app, gs)
    with session_scope() as db:
        db.scalar(select(User).where(User.email == "kemi@gmail.com")).disabled = True
    assert sign_in(app, gs)[1].headers["location"] == "/#/login?g=disabled"
    with session_scope() as db:
        u = db.scalar(select(User).where(User.email == "kemi@gmail.com"))
        u.disabled = False
    gs.who["sub"] = "g-222"  # same email, a different Google account
    assert sign_in(app, gs)[1].headers["location"] == "/#/login?g=other"


def test_invitation_through_google(app, gs, me):
    set_plan(me.wid, "plus")
    tok = me.c.post(me.url("/invites"), json={"email": "kemi@gmail.com", "role": "member"}).json()["link"].split("#/invite/")[1]
    gs.who["email"] = "someone.else@gmail.com"
    assert sign_in(app, gs, invite=tok)[1].headers["location"] == "/#/login?g=invite_email"
    assert sign_in(app, gs, invite="not-a-real-token")[1].headers["location"] == "/#/login?g=invite"
    gs.who["email"] = "kemi@gmail.com"
    c, r = sign_in(app, gs, invite=tok)
    assert r.headers["location"] == f"/#/today?joined={me.wid}"
    u = c.get("/api/auth/me").json()["user"]
    assert [w["id"] for w in u["workspaces"]] == [me.wid]  # joined, and no workspace of their own
    assert sign_in(app, gs, invite=tok)[1].headers["location"] == "/#/login?g=invite"  # used up


def test_google_only_account_can_set_a_password_but_must_have_signed_in_recently(app, gs):
    c, _ = sign_in(app, gs)
    r = c.post("/api/auth/password", json={"new": "kemi-new-pass-8"})
    assert r.status_code == 200
    assert c.get("/api/auth/me").json()["user"]["hasPassword"] is True
    assert make_client(app).post("/api/auth/login", json={"email": "kemi@gmail.com", "password": "kemi-new-pass-8"}).status_code == 200
    assert c.post("/api/auth/password", json={"new": "kemi-newer-pass-9"}).status_code == 403  # now the current password is needed again
    # an old sign-in is not enough to add a password
    c2, _ = sign_in(app, gs, c=make_client(app))
    with session_scope() as db:
        db.scalar(select(User).where(User.email == "kemi@gmail.com")).has_password = False
        for s in db.scalars(select(AuthSession)):
            s.created_at = utcnow() - timedelta(hours=2)
    r = c2.post("/api/auth/password", json={"new": "kemi-third-pass-1"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "stale_session"


def test_google_only_account_cannot_change_email_and_deletes_with_a_typed_confirmation(app, gs):
    c, _ = sign_in(app, gs)
    r = c.patch("/api/auth/me", json={"email": "new@example.com", "password": ""})
    assert r.status_code == 403 and r.json()["error"]["code"] == "no_password"
    assert c.post("/api/account/delete", json={"password": ""}).status_code == 422
    assert c.post("/api/account/delete", json={"confirm": "delete"}).status_code == 422
    with session_scope() as db:
        for s in db.scalars(select(AuthSession)):
            s.created_at = utcnow() - timedelta(hours=2)
    assert c.post("/api/account/delete", json={"confirm": "DELETE"}).json()["error"]["code"] == "stale_session"
    c2, _ = sign_in(app, gs, c=make_client(app))
    assert c2.post("/api/account/delete", json={"confirm": "DELETE"}).status_code == 200
    assert user_by("kemi@gmail.com") is None


def test_password_reset_gives_a_google_account_a_password(app, gs):
    from aiki.services import mailer
    sign_in(app, gs)
    c = make_client(app)
    c.post("/api/auth/forgot", json={"email": "kemi@gmail.com"})
    tok = mailer.OUTBOX[-1]["text"].split("#/reset/")[1].split()[0]
    assert c.post("/api/auth/reset", json={"token": tok, "password": "kemi-reset-pass-3"}).status_code == 200
    r = c.post("/api/auth/login", json={"email": "kemi@gmail.com", "password": "kemi-reset-pass-3"})
    assert r.status_code == 200 and r.json()["user"]["hasPassword"] is True
