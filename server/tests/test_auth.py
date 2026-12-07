import time

from conftest import H, make_client
from aiki.services import mailer


def test_signup_login_me_logout(app, signup):
    a = signup()
    assert a.user["name"] == "Amina Bello" and a.user["workspaces"][0]["role"] == "owner"
    r = a.c.get("/api/auth/me")
    assert r.status_code == 200 and r.json()["user"]["email"] == "amina@example.com"
    assert a.c.post("/api/auth/logout").status_code == 200
    assert a.c.get("/api/auth/me").status_code == 401
    c = make_client(app)
    assert c.post("/api/auth/login", json={"email": "AMINA@example.com", "password": "correct-horse-9"}).status_code == 200
    assert c.get("/api/auth/me").status_code == 200


def test_weak_and_duplicate(app, signup):
    c = make_client(app)
    assert c.post("/api/auth/signup", json={"name": "A", "email": "a@example.com", "password": "short"}).json()["error"]["code"] == "weak_password"
    assert c.post("/api/auth/signup", json={"name": "A", "email": "a@example.com", "password": "password123"}).json()["error"]["code"] == "weak_password"
    assert c.post("/api/auth/signup", json={"name": "A", "email": "not-an-email", "password": "correct-horse-9"}).json()["error"]["code"] == "bad_email"
    signup("a@example.com")
    assert c.post("/api/auth/signup", json={"name": "A", "email": "A@Example.com", "password": "correct-horse-9"}).status_code == 409


def test_bad_login_and_lockout(app, signup):
    signup()
    c = make_client(app)
    for i in range(5):
        r = c.post("/api/auth/login", json={"email": "amina@example.com", "password": "wrong-wrong-1"})
        assert r.status_code == 401
    r = c.post("/api/auth/login", json={"email": "amina@example.com", "password": "correct-horse-9"})
    assert r.status_code == 429 and r.json()["error"]["code"] == "locked"
    # unknown email gives the same answer as a wrong password
    r = c.post("/api/auth/login", json={"email": "nobody@example.com", "password": "whatever-123"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "bad_credentials"


def test_csrf_header_required_for_cookie_writes(app, signup):
    a = signup()
    from fastapi.testclient import TestClient
    raw = TestClient(app)
    raw.cookies.update(a.c.cookies)
    r = raw.post(a.url("/sync/push"), json={"ops": []})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf"
    r = raw.post(a.url("/sync/push"), json={"ops": []}, headers=H)
    assert r.status_code == 200


def test_refresh_rotation_and_reuse_detection(app, signup):
    a = signup()
    old_rt = a.c.cookies.get("aiki_rt", path="/api/auth")
    assert a.c.post("/api/auth/refresh").status_code == 200
    new_rt = a.c.cookies.get("aiki_rt", path="/api/auth")
    assert new_rt != old_rt
    # the previous token still works for 30 seconds (two tabs refreshing at once)
    c2 = make_client(app)
    c2.cookies.set("aiki_rt", old_rt, path="/api/auth")
    assert c2.post("/api/auth/refresh").status_code == 200
    # a token that is older than the previous one means a copy: the whole session is revoked
    c3 = make_client(app)
    c3.cookies.set("aiki_rt", old_rt.split(".")[0] + ".forged-secret", path="/api/auth")
    assert c3.post("/api/auth/refresh").status_code == 401
    assert a.c.post("/api/auth/refresh").status_code == 401


def test_password_reset_flow(app, signup):
    a = signup()
    c = make_client(app)
    assert c.post("/api/auth/forgot", json={"email": "ghost@example.com"}).status_code == 200
    assert not mailer.OUTBOX
    assert c.post("/api/auth/forgot", json={"email": "amina@example.com"}).status_code == 200
    mail = mailer.OUTBOX[-1]
    tok = mail["text"].split("#/reset/")[1].split()[0]
    assert c.post("/api/auth/reset", json={"token": tok, "password": "a-new-password-7"}).status_code == 200
    assert c.post("/api/auth/reset", json={"token": tok, "password": "another-one-77"}).status_code == 400  # single use
    assert a.c.get("/api/auth/me").status_code == 401  # old sessions ended
    assert c.post("/api/auth/login", json={"email": "amina@example.com", "password": "a-new-password-7"}).status_code == 200


def test_change_password_keeps_this_session_only(app, signup):
    a = signup()
    other = make_client(app)
    other.post("/api/auth/login", json={"email": "amina@example.com", "password": "correct-horse-9"})
    assert a.c.post("/api/auth/password", json={"current": "wrong", "new": "brand-new-pass-1"}).status_code == 403
    assert a.c.post("/api/auth/password", json={"current": "correct-horse-9", "new": "brand-new-pass-1"}).status_code == 200
    assert a.c.get("/api/auth/me").status_code == 200
    assert other.get("/api/auth/me").status_code == 401


def test_sessions_list_and_revoke(app, signup):
    a = signup()
    other = make_client(app)
    other.post("/api/auth/login", json={"email": "amina@example.com", "password": "correct-horse-9"})
    ss = a.c.get("/api/auth/sessions").json()["sessions"]
    assert len(ss) == 2 and sum(s["current"] for s in ss) == 1
    assert a.c.post("/api/auth/sessions/revoke-others").status_code == 200
    assert other.get("/api/auth/me").status_code == 401


def test_email_verification_when_required(app, monkeypatch):
    from aiki.config import get_settings
    monkeypatch.setattr(get_settings(), "require_email_verification", True)
    c = make_client(app)
    r = c.post("/api/auth/signup", json={"name": "V", "email": "v@example.com", "password": "correct-horse-9"})
    assert r.json()["verificationRequired"] is True
    assert c.get("/api/auth/me").status_code == 401
    assert c.post("/api/auth/login", json={"email": "v@example.com", "password": "correct-horse-9"}).json()["error"]["code"] == "email_unverified"
    tok = mailer.OUTBOX[-1]["text"].split("#/verify/")[1].split()[0]
    assert c.post("/api/auth/verify", json={"token": tok}).status_code == 200
    assert c.post("/api/auth/login", json={"email": "v@example.com", "password": "correct-horse-9"}).status_code == 200


def test_profile_update(signup):
    a = signup()
    r = a.c.patch("/api/auth/me", json={"name": "Amina B", "tz": "Europe/London", "prefs": {"onboarded": True, "evil": 1}})
    u = r.json()["user"]
    assert u["name"] == "Amina B" and u["tz"] == "Europe/London" and u["onboarded"] and "evil" not in u["prefs"]
    assert a.c.patch("/api/auth/me", json={"name": "  "}).status_code == 422
    assert a.c.patch("/api/auth/me", json={"email": "new@example.com"}).status_code == 403  # needs password
    assert a.c.patch("/api/auth/me", json={"email": "new@example.com", "password": "correct-horse-9"}).json()["user"]["email"] == "new@example.com"


def test_signups_can_be_closed(app, monkeypatch):
    from aiki.config import get_settings
    monkeypatch.setattr(get_settings(), "signups_enabled", False)
    r = make_client(app).post("/api/auth/signup", json={"name": "A", "email": "a@example.com", "password": "correct-horse-9"})
    assert r.status_code == 403
