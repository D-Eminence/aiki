"""Request dependencies: who is calling, and which workspace may they touch."""
from __future__ import annotations

from datetime import timedelta

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import AuthSession, Membership, User, Workspace, utcnow
from .security import unsign
from .services import store

ACCESS_COOKIE = "aiki_at"
REFRESH_COOKIE = "aiki_rt"
ACCESS_TTL = 15 * 60
CSRF_HEADER = "x-requested-with"
CSRF_VALUE = "aiki-web"


def _token(request: Request) -> tuple[str | None, bool]:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip(), False
    return request.cookies.get(ACCESS_COOKIE), True


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    tok, via_cookie = _token(request)
    if not tok:
        raise HTTPException(401, detail={"code": "unauthenticated", "message": "Sign in to continue."})
    p = unsign(tok, "access", ACCESS_TTL)
    if not p:
        raise HTTPException(401, detail={"code": "expired", "message": "Your session expired."})
    if via_cookie and request.method not in ("GET", "HEAD", "OPTIONS"):
        if request.headers.get(CSRF_HEADER) != CSRF_VALUE:
            raise HTTPException(403, detail={"code": "csrf", "message": "Request blocked."})
    # the session and its person in ONE query: every request pays a round trip to the database for each query it runs
    row = db.execute(select(AuthSession, User).join(User, User.id == AuthSession.user_id).where(AuthSession.id == str(p.get("s") or ""))).first()
    s, u = row if row else (None, None)
    if not s or s.revoked_at or s.expires_at < utcnow() or s.user_id != p.get("u"):
        raise HTTPException(401, detail={"code": "revoked", "message": "Your session ended. Sign in again."})
    if not u or u.disabled:
        raise HTTPException(401, detail={"code": "revoked", "message": "Your session ended. Sign in again."})
    if utcnow() - s.last_used_at > timedelta(minutes=10):
        s.last_used_at = utcnow()
        db.commit()
    request.state.session_id = s.id
    return u


class Ctx:
    def __init__(self, ws: Workspace, user: User, role: str):
        self.ws, self.user, self.role = ws, user, role

    @property
    def rank(self) -> int:
        return store.ROLE_RANK[self.role]

    def need(self, role: str):
        if self.rank < store.ROLE_RANK[role]:
            raise HTTPException(403, detail={"code": "forbidden", "message": "You do not have permission to do that."})


def workspace_ctx(wid: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Ctx:
    # the workspace and this person's role in it in ONE query
    row = db.execute(select(Workspace, Membership.role).outerjoin(Membership, (Membership.workspace_id == Workspace.id) & (Membership.user_id == user.id))
                     .where(Workspace.id == wid)).first()
    ws, role = row if row else (None, None)
    if not ws or not role:  # same answer for "missing" and "not yours"
        raise HTTPException(404, detail={"code": "not_found", "message": "Workspace not found."})
    return Ctx(ws, user, role)


def err(status: int, code: str, message: str):
    return HTTPException(status, detail={"code": code, "message": message})


def settings():
    return get_settings()
