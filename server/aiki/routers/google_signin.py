"""Continue with Google: sign up or sign in to Aiki with a Google account.

This is separate from connecting Gmail, Calendar or Drive (routers/apps.py). It asks Google only for the basic profile
(openid, email, profile), so it needs no Google security review. Accounts are matched on Google's stable id first and on a
Google-verified email second."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import ratelimit
from ..config import get_settings
from ..db import get_db
from ..deps import current_user
from ..models import AuthSession, EmailToken, Invitation, User, utcnow
from ..security import hash_password, hash_token, random_token, safe_eq, sign, unsign
from ..services import access, google, store, usage
from .auth import _accept, _valid_tz, new_session, set_cookies

log = logging.getLogger("aiki.google_signin")
router = APIRouter(prefix="/api/auth/google", tags=["auth"])
STATE_COOKIE = "aiki_gs"
COOKIE_PATH = "/api/auth/google"


def _back(code: str) -> RedirectResponse:
    """Send the browser to the sign-in screen with a reason it can show."""
    r = RedirectResponse(f"/#/login?g={code}", status_code=303)
    r.delete_cookie(STATE_COOKIE, path=COOKIE_PATH)
    return r


@router.get("/start")
def start(request: Request, tz: str = "", invite: str = ""):
    s = get_settings()
    if not s.google_signin_enabled:
        return _back("off")
    try:
        ratelimit.limit(request, "gstart", 30, 300)
    except HTTPException:
        return _back("busy")
    nonce = random_token(24)
    # The state travels through Google and back; the nonce also sits in a cookie, so a callback that this browser did not
    # start (someone else's link) is refused.
    state = sign({"n": nonce, "i": invite[:200], "tz": tz[:64]}, "gsignin")
    resp = RedirectResponse(google.signin_url(state), status_code=303)
    resp.set_cookie(STATE_COOKIE, nonce, max_age=600, path=COOKIE_PATH, httponly=True, secure=bool(s.cookie_secure), samesite="lax")
    return resp


def _take_over(db: Session, u: User) -> None:
    """The account's email was never confirmed, so whoever made it may not own the address: they could have signed up with
    someone else's email and a password they know. Google has just proved the address belongs to this person, so cut off
    what the earlier holder had: the password, open sessions and unused links."""
    u.password_hash = hash_password(random_token(48))
    u.has_password = False
    u.failed_logins, u.locked_until = 0, None
    now = utcnow()
    for s in db.scalars(select(AuthSession).where(AuthSession.user_id == u.id, AuthSession.revoked_at.is_(None))):
        s.revoked_at = now
    for t in db.scalars(select(EmailToken).where(EmailToken.user_id == u.id, EmailToken.used_at.is_(None))):
        t.used_at = now


@router.get("/callback")
def callback(request: Request, code: str = "", state: str = "", error: str = "", db: Session = Depends(get_db)):
    st_ = get_settings()
    if not st_.google_signin_enabled:
        return _back("off")
    try:
        ratelimit.limit(request, "gcb", 30, 300)
    except HTTPException:
        return _back("busy")
    st = unsign(state, "gsignin", 600) if state else None
    cookie = request.cookies.get(STATE_COOKIE) or ""
    if not st or not cookie or not safe_eq(str(st.get("n", "")), cookie):
        # A link that was already used or has expired. The usual cause is the Back button after signing in: it returns to Google's page,
        # which sends the browser here again. If this browser is already signed in there is nothing to say, so carry on to the workspace.
        try:
            current_user(request, db)
            r = RedirectResponse("/#/today", status_code=303)
            r.delete_cookie(STATE_COOKIE, path=COOKIE_PATH)
            return r
        except HTTPException:
            return _back("state")
    if error or not code:
        return _back("denied")
    try:
        who = google.signin_identity(code)
    except google.GoogleError:
        return _back("failed")
    if not who["sub"] or not who["email"]:
        return _back("failed")
    if not who["email_verified"]:
        return _back("unverified")

    inv = None
    if st.get("i"):
        inv = db.scalar(select(Invitation).where(Invitation.token_hash == hash_token(st["i"])))
        if not inv or inv.accepted_at or inv.revoked_at or inv.expires_at < utcnow():
            return _back("invite")
        if inv.email.lower() != who["email"]:
            return _back("invite_email")

    u = db.scalar(select(User).where(User.google_sub == who["sub"]))
    took_over = False
    if not u:
        u = db.scalar(select(User).where(User.email == who["email"]))
        if u:
            if u.disabled:
                return _back("disabled")
            if u.google_sub and u.google_sub != who["sub"]:
                return _back("other")  # this email is already tied to a different Google account
            if not u.email_verified:
                _take_over(db, u)
                took_over = True
            u.google_sub = who["sub"]
            u.email_verified = True
    elif u.disabled:
        return _back("disabled")

    joined = not u
    if not u:
        if not inv and not st_.signups_enabled:
            return _back("closed")
        name = (who["name"] or who["email"].split("@")[0]).strip()[:80] or "Friend"
        u = User(email=who["email"], name=name, password_hash=hash_password(random_token(48)), has_password=False, google_sub=who["sub"],
                 email_verified=True, tz=_valid_tz(st.get("tz")), prefs={})
        db.add(u)
        db.flush()
        if inv:
            _accept(db, inv, u)
        else:
            store.create_workspace(db, u, f"{store.called(name)}'s workspace")
    elif inv:
        _accept(db, inv, u)

    sess, secret = new_session(db, u, request)
    u.last_login_at = utcnow()
    usage.seen(u.id, "signin")
    wid = inv.workspace_id if inv else None
    db.commit()
    if joined:
        access.tell_admins(db, u)
    q = [p for p in (f"joined={wid}" if wid else "", "gnote=takeover" if took_over else "") if p]
    resp = RedirectResponse("/#/today" + ("?" + "&".join(q) if q else ""), status_code=303)
    set_cookies(resp, sess, secret, u.id)
    resp.delete_cookie(STATE_COOKIE, path=COOKIE_PATH)
    return resp
