"""Accounts: sign up, sign in, sessions, password reset, profile."""
from __future__ import annotations

import re
from datetime import timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import ratelimit
from ..config import get_settings
from ..db import get_db
from ..deps import ACCESS_COOKIE, ACCESS_TTL, REFRESH_COOKIE, current_user, err
from ..models import AuthSession, EmailToken, Invitation, Membership, User, Workspace, utcnow
from ..security import (hash_password, hash_token, needs_rehash, password_problem, random_token, safe_eq, sign,
                        verify_password)
from ..services import mailer, store

router = APIRouter(prefix="/api/auth", tags=["auth"])
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s.]{2,}$")
REFRESH_DAYS = 30
LOCK_AFTER = 5
LOCK_MINUTES = 15
PREF_KEYS = {"notif", "onboarded", "theme", "noteDismissed", "chatNoteDismissed", "twofa", "mode"}


class SignupIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    email: str
    password: str
    tz: str | None = None
    invite: str | None = None


class LoginIn(BaseModel):
    email: str
    password: str


def norm_email(e: str) -> str:
    e = (e or "").strip().lower()
    if not EMAIL_RE.match(e) or len(e) > 254:
        raise err(422, "bad_email", "Enter a valid email address.")
    return e


def set_cookies(resp: Response, s: AuthSession, secret: str, uid: str):
    st = get_settings()
    common = dict(httponly=True, secure=bool(st.cookie_secure), samesite="lax")
    resp.set_cookie(ACCESS_COOKIE, sign({"u": uid, "s": s.id}, "access"), max_age=ACCESS_TTL, path="/", **common)
    resp.set_cookie(REFRESH_COOKIE, f"{s.id}.{secret}", max_age=REFRESH_DAYS * 86400, path="/api/auth", **common)


def clear_cookies(resp: Response):
    resp.delete_cookie(ACCESS_COOKIE, path="/")
    resp.delete_cookie(REFRESH_COOKIE, path="/api/auth")


def new_session(db: Session, user: User, request: Request) -> tuple[AuthSession, str]:
    secret = random_token(32)
    s = AuthSession(user_id=user.id, token_hash=hash_token(secret), user_agent=(request.headers.get("user-agent") or "")[:300],
                    ip=ratelimit.client_ip(request), expires_at=utcnow() + timedelta(days=REFRESH_DAYS))
    db.add(s)
    db.flush()
    return s, secret


def user_out(db: Session, u: User) -> dict:
    rows = db.execute(select(Membership, Workspace).join(Workspace, Workspace.id == Membership.workspace_id)
                      .where(Membership.user_id == u.id).order_by(Membership.created_at)).all()
    prefs = u.prefs or {}
    return {"id": u.id, "name": u.name, "email": u.email, "emailVerified": u.email_verified, "tz": u.tz, "lang": u.lang,
            "prefs": prefs, "onboarded": bool(prefs.get("onboarded")),
            "workspaces": [{"id": w.id, "name": w.name, "role": m.role, "plan": w.plan} for m, w in rows]}


def _valid_tz(tz: str | None) -> str:
    try:
        ZoneInfo(tz or "")
        return tz or "Africa/Lagos"
    except Exception:  # noqa: BLE001
        return "Africa/Lagos"


def issue_email_token(db: Session, u: User, kind: str, hours: int) -> str:
    tok = random_token(32)
    db.add(EmailToken(user_id=u.id, kind=kind, token_hash=hash_token(tok), expires_at=utcnow() + timedelta(hours=hours)))
    return tok


@router.post("/signup")
def signup(body: SignupIn, request: Request, response: Response, db: Session = Depends(get_db)):
    st = get_settings()
    ratelimit.limit(request, "signup", 10, 3600)
    email = norm_email(body.email)
    inv = None
    if body.invite:
        inv = db.scalar(select(Invitation).where(Invitation.token_hash == hash_token(body.invite)))
        if not inv or inv.accepted_at or inv.revoked_at or inv.expires_at < utcnow():
            raise err(400, "invite_invalid", "This invitation is no longer valid.")
        if inv.email.lower() != email:
            raise err(400, "invite_email", f"This invitation was sent to {inv.email}. Use that email address.")
    elif not st.signups_enabled:
        raise err(403, "signups_closed", "New sign-ups are closed right now.")
    prob = password_problem(body.password, email, body.name)
    if prob:
        raise err(422, "weak_password", prob)
    if db.scalar(select(User.id).where(User.email == email)):
        raise err(409, "email_taken", "An account with this email already exists. Try signing in.")
    u = User(email=email, name=body.name.strip()[:80], password_hash=hash_password(body.password), tz=_valid_tz(body.tz),
             email_verified=bool(inv), prefs={})
    db.add(u)
    db.flush()
    if inv:
        _accept(db, inv, u)
    else:
        first = (u.name.split() or ["My"])[0]
        store.create_workspace(db, u, f"{first}'s workspace")
    verify_tok = None
    if st.require_email_verification and not inv:
        verify_tok = issue_email_token(db, u, "verify", 48)
    s, secret = new_session(db, u, request)
    u.last_login_at = utcnow()
    out = {"user": user_out(db, u), "verificationRequired": bool(verify_tok)}
    db.commit()
    if verify_tok:
        mailer.verify_email(u.email, u.name, verify_tok)
        # no session until the email is confirmed
        return out
    set_cookies(response, s, secret, u.id)
    return out


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ratelimit.limit(request, "login", 30, 300)
    email = (body.email or "").strip().lower()
    u = db.scalar(select(User).where(User.email == email))
    if u and u.locked_until and u.locked_until > utcnow():
        raise err(429, "locked", "Too many wrong passwords. Wait 15 minutes or reset your password.")
    ok = verify_password(body.password or "", u.password_hash if u else None)
    if not u or not ok or u.disabled:
        if u:
            u.failed_logins += 1
            if u.failed_logins >= LOCK_AFTER:
                u.locked_until = utcnow() + timedelta(minutes=LOCK_MINUTES)
                u.failed_logins = 0
            db.commit()
        raise err(401, "bad_credentials", "That email and password do not match.")
    if get_settings().require_email_verification and not u.email_verified:
        raise err(403, "email_unverified", "Confirm your email first. We sent you a link.")
    u.failed_logins = 0
    u.locked_until = None
    if needs_rehash(u.password_hash):
        u.password_hash = hash_password(body.password)
    s, secret = new_session(db, u, request)
    u.last_login_at = utcnow()
    out = {"user": user_out(db, u)}
    db.commit()
    set_cookies(response, s, secret, u.id)
    return out


@router.post("/refresh")
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    ratelimit.limit(request, "refresh", 120, 300)
    rt = request.cookies.get(REFRESH_COOKIE) or ""
    sid, _, secret = rt.partition(".")
    s = db.get(AuthSession, sid, with_for_update=True) if sid else None
    if not s or s.revoked_at or s.expires_at < utcnow() or not secret:
        clear_cookies(response)
        raise err(401, "unauthenticated", "Sign in to continue.")
    h = hash_token(secret)
    now = utcnow()
    graced = bool(s.prev_hash and safe_eq(h, s.prev_hash) and s.rotated_at and now - s.rotated_at < timedelta(seconds=30))
    if not (safe_eq(h, s.token_hash) or graced):
        s.revoked_at = now  # an old token came back: someone may have copied it
        db.commit()
        clear_cookies(response)
        raise err(401, "unauthenticated", "Sign in to continue.")
    u = db.get(User, s.user_id)
    if not u or u.disabled:
        raise err(401, "unauthenticated", "Sign in to continue.")
    new_secret = random_token(32)
    if not graced:
        s.prev_hash, s.token_hash, s.rotated_at = s.token_hash, hash_token(new_secret), now
    else:
        s.token_hash, s.rotated_at = hash_token(new_secret), now
    s.last_used_at = now
    db.commit()
    set_cookies(response, s, new_secret, u.id)
    return {"ok": True}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    rt = request.cookies.get(REFRESH_COOKIE) or ""
    sid = rt.partition(".")[0]
    s = db.get(AuthSession, sid) if sid else None
    if s and not s.revoked_at:
        s.revoked_at = utcnow()
        db.commit()
    clear_cookies(response)
    return {"ok": True}


@router.get("/me")
def me(u: User = Depends(current_user), db: Session = Depends(get_db)):
    return {"user": user_out(db, u)}


class ProfileIn(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    tz: str | None = None
    lang: str | None = None
    prefs: dict | None = None
    email: str | None = None
    password: str | None = None  # needed to change email


@router.patch("/me")
def update_me(body: ProfileIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.name is not None:
        if not body.name.strip():
            raise err(422, "bad_name", "Your name cannot be empty.")
        u.name = body.name.strip()[:80]
    if body.tz:
        u.tz = _valid_tz(body.tz)
    if body.lang and body.lang in ("en", "pcm", "ha", "yo", "ig"):
        u.lang = body.lang
    if body.prefs:
        p = dict(u.prefs or {})
        for k, v in body.prefs.items():
            if k in PREF_KEYS:
                p[k] = v
        u.prefs = p
    if body.email and body.email.strip().lower() != u.email:
        if not verify_password(body.password or "", u.password_hash):
            raise err(403, "bad_password", "Enter your current password to change your email.")
        new = norm_email(body.email)
        if db.scalar(select(User.id).where(User.email == new)):
            raise err(409, "email_taken", "Another account already uses that email.")
        u.email = new
        u.email_verified = False
        if get_settings().require_email_verification:
            mailer.verify_email(u.email, u.name, issue_email_token(db, u, "verify", 48))
    db.commit()
    return {"user": user_out(db, u)}


class PasswordIn(BaseModel):
    current: str
    new: str


@router.post("/password")
def change_password(body: PasswordIn, request: Request, u: User = Depends(current_user), db: Session = Depends(get_db)):
    ratelimit.limit(request, "pw", 10, 600, u.id)
    if not verify_password(body.current, u.password_hash):
        raise err(403, "bad_password", "Your current password is not right.")
    prob = password_problem(body.new, u.email, u.name)
    if prob:
        raise err(422, "weak_password", prob)
    u.password_hash = hash_password(body.new)
    for s in db.scalars(select(AuthSession).where(AuthSession.user_id == u.id, AuthSession.revoked_at.is_(None))):
        if s.id != getattr(request.state, "session_id", None):
            s.revoked_at = utcnow()
    db.commit()
    return {"ok": True}


class EmailIn(BaseModel):
    email: str


@router.post("/forgot")
def forgot(body: EmailIn, request: Request, db: Session = Depends(get_db)):
    ratelimit.limit(request, "forgot", 8, 3600)
    email = (body.email or "").strip().lower()
    u = db.scalar(select(User).where(User.email == email))
    if u and not u.disabled:
        tok = issue_email_token(db, u, "reset", 1)
        db.commit()
        mailer.reset_password(u.email, u.name, tok)
    return {"ok": True}  # same answer whether or not the account exists


class ResetIn(BaseModel):
    token: str
    password: str


def _token_row(db: Session, tok: str, kind: str) -> EmailToken | None:
    t = db.scalar(select(EmailToken).where(EmailToken.token_hash == hash_token(tok or ""), EmailToken.kind == kind))
    if not t or t.used_at or t.expires_at < utcnow():
        return None
    return t


@router.post("/reset")
def reset(body: ResetIn, request: Request, db: Session = Depends(get_db)):
    ratelimit.limit(request, "reset", 20, 3600)
    t = _token_row(db, body.token, "reset")
    if not t:
        raise err(400, "bad_token", "This link has expired. Ask for a new one.")
    u = db.get(User, t.user_id)
    prob = password_problem(body.password, u.email, u.name)
    if prob:
        raise err(422, "weak_password", prob)
    u.password_hash = hash_password(body.password)
    u.failed_logins, u.locked_until = 0, None
    t.used_at = utcnow()
    for s in db.scalars(select(AuthSession).where(AuthSession.user_id == u.id, AuthSession.revoked_at.is_(None))):
        s.revoked_at = utcnow()
    db.commit()
    return {"ok": True}


class TokenIn(BaseModel):
    token: str


@router.post("/verify")
def verify(body: TokenIn, db: Session = Depends(get_db)):
    t = _token_row(db, body.token, "verify")
    if not t:
        raise err(400, "bad_token", "This link has expired. Ask for a new one.")
    u = db.get(User, t.user_id)
    u.email_verified = True
    t.used_at = utcnow()
    db.commit()
    return {"ok": True}


@router.post("/resend")
def resend(body: EmailIn, request: Request, db: Session = Depends(get_db)):
    ratelimit.limit(request, "resend", 5, 3600)
    u = db.scalar(select(User).where(User.email == (body.email or "").strip().lower()))
    if u and not u.email_verified and get_settings().require_email_verification:
        tok = issue_email_token(db, u, "verify", 48)
        db.commit()
        mailer.verify_email(u.email, u.name, tok)
    return {"ok": True}


@router.get("/sessions")
def sessions(request: Request, u: User = Depends(current_user), db: Session = Depends(get_db)):
    cur = getattr(request.state, "session_id", None)
    rows = db.scalars(select(AuthSession).where(AuthSession.user_id == u.id, AuthSession.revoked_at.is_(None),
                                                 AuthSession.expires_at > utcnow()).order_by(AuthSession.last_used_at.desc()))
    return {"sessions": [{"id": s.id, "current": s.id == cur, "userAgent": s.user_agent, "ip": s.ip,
                          "created": int(s.created_at.timestamp() * 1000), "lastUsed": int(s.last_used_at.timestamp() * 1000)} for s in rows]}


@router.delete("/sessions/{sid}")
def end_session(sid: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    s = db.get(AuthSession, sid)
    if not s or s.user_id != u.id:
        raise err(404, "not_found", "Not found.")
    s.revoked_at = utcnow()
    db.commit()
    return {"ok": True}


@router.post("/sessions/revoke-others")
def revoke_others(request: Request, u: User = Depends(current_user), db: Session = Depends(get_db)):
    cur = getattr(request.state, "session_id", None)
    for s in db.scalars(select(AuthSession).where(AuthSession.user_id == u.id, AuthSession.revoked_at.is_(None))):
        if s.id != cur:
            s.revoked_at = utcnow()
    db.commit()
    return {"ok": True}


def _accept(db: Session, inv: Invitation, u: User):
    if not db.get(Membership, (inv.workspace_id, u.id)):
        db.add(Membership(workspace_id=inv.workspace_id, user_id=u.id, role=inv.role))
    inv.accepted_at = utcnow()
    store.next_change(db, inv.workspace_id)
