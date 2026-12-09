"""6-digit email confirmation codes (and the old one-click link next to them)."""
import re
from datetime import timedelta

import pytest
from sqlalchemy import select

from conftest import make_client
from aiki.config import get_settings
from aiki.db import session_scope
from aiki.models import EmailToken, User, utcnow
from aiki.services import mailer

PW = "correct-horse-9"


@pytest.fixture
def verify_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "require_email_verification", True)


def code_of(mail) -> str:
    return re.search(r"confirmation code is (\d{6})", mail["text"]).group(1)


def signup(app, email="v@example.com"):
    c = make_client(app)
    r = c.post("/api/auth/signup", json={"name": "Vee", "email": email, "password": PW})
    assert r.status_code == 200 and r.json()["verificationRequired"] is True, r.text
    return c


def age_codes(email, seconds=120):
    """Pretend the codes were sent a while ago (the app does not resend within a minute)."""
    with session_scope() as db:
        u = db.scalar(select(User).where(User.email == email))
        for t in db.scalars(select(EmailToken).where(EmailToken.user_id == u.id, EmailToken.kind == "vcode")):
            t.expires_at = t.expires_at - timedelta(seconds=seconds)


def verify(c, email, code):
    return c.post("/api/auth/verify-code", json={"email": email, "code": code})


def test_signup_email_has_code_and_link_and_code_confirms(app, verify_on):
    c = signup(app)
    mail = mailer.OUTBOX[-1]
    code = code_of(mail)
    assert code in mail["subject"] and "#/verify/" in mail["text"] and code in mail["html"]
    assert c.get("/api/auth/me").status_code == 401  # no session until confirmed
    assert c.post("/api/auth/login", json={"email": "v@example.com", "password": PW}).status_code == 403
    assert verify(c, "v@example.com", " " + code[:3] + " " + code[3:]).status_code == 200  # spaces are fine
    r = c.post("/api/auth/login", json={"email": "v@example.com", "password": PW})
    assert r.status_code == 200 and r.json()["user"]["emailVerified"] is True
    assert verify(c, "v@example.com", code).status_code == 400  # single use


def test_wrong_codes_burn_the_code_after_five_tries(app, verify_on):
    c = signup(app)
    good = code_of(mailer.OUTBOX[-1])
    wrong = "000000" if good != "000000" else "111111"
    for _ in range(4):
        r = verify(c, "v@example.com", wrong)
        assert r.status_code == 400 and "did not work" in r.json()["error"]["message"]
    assert verify(c, "v@example.com", wrong).json()["error"]["message"].startswith("Too many wrong tries")
    r = verify(c, "v@example.com", good)  # even the right code is dead now
    assert r.status_code == 400
    age_codes("v@example.com")
    assert c.post("/api/auth/resend", json={"email": "v@example.com"}).status_code == 200
    fresh = code_of(mailer.OUTBOX[-1])
    assert verify(c, "v@example.com", fresh).status_code == 200


def test_expired_code_and_new_code_replaces_old(app, verify_on):
    c = signup(app)
    old = code_of(mailer.OUTBOX[-1])
    n = len(mailer.OUTBOX)
    c.post("/api/auth/resend", json={"email": "v@example.com"})
    assert len(mailer.OUTBOX) == n  # asked again straight away: no pile of emails
    age_codes("v@example.com")
    c.post("/api/auth/resend", json={"email": "v@example.com"})
    new = code_of(mailer.OUTBOX[-1])
    if new != old:
        assert verify(c, "v@example.com", old).status_code == 400  # the old code stopped working
    with session_scope() as db:
        for t in db.scalars(select(EmailToken).where(EmailToken.kind == "vcode", EmailToken.used_at.is_(None))):
            t.expires_at = utcnow() - timedelta(minutes=1)
    assert verify(c, "v@example.com", new).status_code == 400  # expired
    age_codes("v@example.com")
    c.post("/api/auth/resend", json={"email": "v@example.com"})
    assert verify(c, "v@example.com", code_of(mailer.OUTBOX[-1])).status_code == 200


def test_every_bad_case_gets_the_same_answer(app, verify_on):
    signup(app, "someone@example.com")
    c = make_client(app)
    msgs = {verify(c, "ghost@example.com", "123456").json()["error"]["message"],  # no such account
            verify(c, "someone@example.com", "12ab56").json()["error"]["message"],  # not six digits
            verify(c, "someone@example.com", "").json()["error"]["message"]}
    assert len(msgs) == 1 and "did not work" in msgs.pop()


def test_guessing_is_rate_limited_per_address(app, verify_on):
    c = make_client(app)
    codes = [verify(c, "nobody@example.com", "123456").status_code for _ in range(11)]
    assert codes[:10] == [400] * 10 and codes[10] == 429


def test_old_unconfirmed_account_gets_a_code_when_it_signs_in(app, monkeypatch):
    # an account made while confirmation was off, confirmation switched on later
    c = make_client(app)
    assert c.post("/api/auth/signup", json={"name": "Old", "email": "old@example.com", "password": PW}).status_code == 200
    monkeypatch.setattr(get_settings(), "require_email_verification", True)
    mailer.OUTBOX.clear()
    assert c.post("/api/auth/login", json={"email": "old@example.com", "password": "not-the-password"}).status_code == 401
    assert not mailer.OUTBOX  # a wrong password sends nothing
    r = c.post("/api/auth/login", json={"email": "old@example.com", "password": PW})
    assert r.status_code == 403 and "6-digit code" in r.json()["error"]["message"]
    assert len(mailer.OUTBOX) == 1
    code = code_of(mailer.OUTBOX[-1])
    c.post("/api/auth/login", json={"email": "old@example.com", "password": PW})
    assert len(mailer.OUTBOX) == 1  # trying again at once does not send again
    assert verify(c, "old@example.com", code).status_code == 200
    assert c.post("/api/auth/login", json={"email": "old@example.com", "password": PW}).status_code == 200


def test_link_still_works_and_email_change_sends_code(app, verify_on):
    c = signup(app)
    tok = mailer.OUTBOX[-1]["text"].split("#/verify/")[1].split()[0]
    assert c.post("/api/auth/verify", json={"token": tok}).status_code == 200
    assert c.post("/api/auth/login", json={"email": "v@example.com", "password": PW}).status_code == 200
    n = len(mailer.OUTBOX)
    r = c.patch("/api/auth/me", json={"email": "v2@example.com", "password": PW})
    assert r.status_code == 200 and r.json()["user"]["emailVerified"] is False
    assert len(mailer.OUTBOX) == n + 1 and mailer.OUTBOX[-1]["to"] == "v2@example.com" and re.search(r"code is \d{6}", mailer.OUTBOX[-1]["text"])
