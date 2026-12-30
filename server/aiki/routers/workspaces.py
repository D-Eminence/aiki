"""Workspaces, members, invitations and workspace settings."""
from __future__ import annotations

import logging
from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import ratelimit
from ..config import get_settings
from ..db import get_db
from ..deps import Ctx, current_user, err, workspace_ctx
from ..models import ApplyFact, ApplyItem, ApplyPref, Connection, Entity, Invitation, MemberNote, Membership, StoredFile, User, Workspace, utcnow
from ..security import encrypt, hash_token, random_token
from ..services import google, mailer, plans, store
from ..services.storage import get_storage
from .auth import _accept, norm_email, send_verification, user_out

log = logging.getLogger("aiki.ws")
router = APIRouter(prefix="/api", tags=["workspaces"])
MAX_OWNED = 5
ROLES = ("admin", "member", "guest")


@router.get("/w")
def list_workspaces(u: User = Depends(current_user), db: Session = Depends(get_db)):
    return {"workspaces": user_out(db, u)["workspaces"]}


# a to-do in one of these is not waiting on anybody: finished, dropped, or handed in and waiting on the reviewer
SETTLED = ("done", "cancelled", "review")


@router.get("/workspace-badges")
def workspace_badges(request: Request, u: User = Depends(current_user), db: Session = Depends(get_db)):
    """What is waiting for the person in each of their workspaces, so the list can show a number beside every name before they open it:
    unread Inbox items, unread team chat, and open work that someone gave them or that was given to everyone.
    Only counts, nothing from inside the workspaces."""
    from ..services import talk
    ratelimit.limit(request, "ws_badges", 120, 60, u.id)
    rows = db.execute(select(Membership, Workspace).join(Workspace, Workspace.id == Membership.workspace_id)
                      .where(Membership.user_id == u.id, Membership.suspended_at.is_(None))).all()
    ids = [w.id for _, w in rows]
    live = (Entity.workspace_id.in_(ids), Entity.deleted.is_(False))
    inbox = dict(db.execute(select(Entity.workspace_id, func.count()).where(*live, Entity.kind == "inbox", Entity.owner_id == u.id,
                                                                           Entity.data["unread"].as_boolean().is_(True)).group_by(Entity.workspace_id)).all())
    status = func.coalesce(Entity.data["status"].as_string(), "")
    given = dict(db.execute(select(Entity.workspace_id, func.count()).where(
        *live, Entity.kind == "todo", status.notin_(SETTLED), Entity.data["assignee"]["id"].as_string() == u.id,
        Entity.data["assignedBy"]["id"].as_string().isnot(None), Entity.data["assignedBy"]["id"].as_string() != u.id).group_by(Entity.workspace_id)).all())
    everyone = dict(db.execute(select(Entity.workspace_id, func.count()).where(
        *live, Entity.kind == "todo", status.notin_(SETTLED), Entity.data["everyone"].as_boolean().is_(True)).group_by(Entity.workspace_id)).all())
    out = {}
    for m, w in rows:
        n = int(inbox.get(w.id, 0)) + int(given.get(w.id, 0)) + int(everyone.get(w.id, 0))
        try:
            n += int(talk.meta_for(db, w, u, m.role).get("unread") or 0)
        except Exception:  # noqa: BLE001  one broken workspace must not hide the others
            log.exception("badge count failed for %s", w.id)
        out[w.id] = n
    return {"counts": out}


class WsIn(BaseModel):
    name: str = Field(default="My workspace", max_length=80)
    template: str | None = Field(default=None, max_length=32)


@router.post("/w")
def create_ws(body: WsIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    owned = db.scalar(select(func.count()).select_from(Workspace).where(Workspace.owner_id == u.id)) or 0
    if owned >= MAX_OWNED:
        raise err(402, "limit_workspaces", f"You can own up to {MAX_OWNED} workspaces.")
    ws = store.create_workspace(db, u, body.name.strip() or "My workspace")
    ws.template = body.template
    db.commit()
    return {"id": ws.id}


@router.get("/w/{wid}/snapshot")
def snapshot(c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    return store.snapshot(db, c.ws, c.user, c.role)


class WsPatch(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    template: str | None = Field(default=None, max_length=32)


@router.patch("/w/{wid}")
def patch_ws(body: WsPatch, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("admin")
    if body.name is not None:
        if not body.name.strip():
            raise err(422, "bad_name", "Give the workspace a name.")
        c.ws.name = body.name.strip()[:80]
    if body.template is not None:
        c.ws.template = body.template
    store.next_change(db, c.ws.id)
    db.commit()
    return {"ok": True}


def purge_workspace(db: Session, ws: Workspace):
    st = get_storage()
    for sf in db.scalars(select(StoredFile).where(StoredFile.workspace_id == ws.id)):
        try:
            st.delete(sf.storage_key)
        except Exception as e:  # noqa: BLE001
            log.warning("could not delete %s: %s", sf.storage_key, e)
    if ws.paystack_subscription:
        from ..services import paystack
        try:
            paystack.cancel_subscription(ws)
        except Exception as e:  # noqa: BLE001
            log.warning("could not cancel subscription for %s: %s", ws.id, e)
    for conn in db.scalars(select(Connection).where(Connection.workspace_id == ws.id)).all():
        google.revoke(conn)  # end Aiki's access with Google too, not only our copy of the token
    db.execute(delete(Entity).where(Entity.workspace_id == ws.id))
    db.delete(ws)


@router.delete("/w/{wid}")
def delete_ws(c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("owner")
    purge_workspace(db, c.ws)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ members
class RoleIn(BaseModel):
    role: str


@router.patch("/w/{wid}/members/{uid}")
def set_role(uid: str, body: RoleIn, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("admin")
    role = body.role.lower()
    if role not in ROLES:
        raise err(422, "bad_role", "Pick Admin, Member or Guest.")
    m = db.get(Membership, (c.ws.id, uid))
    if not m:
        raise err(404, "not_found", "Member not found.")
    if m.role == "owner":
        raise err(403, "forbidden", "The owner's role cannot be changed.")
    if (m.role == "admin" or role == "admin") and c.role != "owner":
        raise err(403, "forbidden", "Only the owner can make or change admins.")
    m.role = role
    store.next_change(db, c.ws.id)
    db.commit()
    return {"ok": True}


@router.delete("/w/{wid}/members/{uid}")
def remove_member(uid: str, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    m = db.get(Membership, (c.ws.id, uid))
    if not m:
        raise err(404, "not_found", "Member not found.")
    if m.role == "owner":
        raise err(403, "forbidden", "The owner cannot be removed. Delete the workspace instead.")
    if uid != c.user.id:
        c.need("admin")
        if m.role == "admin" and c.role != "owner":
            raise err(403, "forbidden", "Only the owner can remove an admin.")
    db.delete(m)
    db.execute(delete(MemberNote).where(MemberNote.workspace_id == c.ws.id, MemberNote.subject_id == uid))   # what was written about them goes with them
    for conn in db.scalars(select(Connection).where(Connection.workspace_id == c.ws.id, Connection.user_id == uid)):
        db.delete(conn)  # their connected apps leave with them
    for table in (ApplyItem, ApplyFact, ApplyPref):   # their applications and saved answers were private to them
        db.execute(delete(table).where(table.workspace_id == c.ws.id, table.user_id == uid))
    store.next_change(db, c.ws.id)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ invitations
class InviteIn(BaseModel):
    email: str
    role: str = "member"


@router.post("/w/{wid}/invites")
def invite(body: InviteIn, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("admin")
    ratelimit.limit(request, "invite", 30, 3600, c.user.id)
    email = norm_email(body.email)
    role = body.role.lower()
    if role not in ROLES or (role == "admin" and c.role != "owner"):
        raise err(422, "bad_role", "Pick Member or Guest. Only the owner can invite admins.")
    u = db.scalar(select(User).where(User.email == email))
    if u and db.get(Membership, (c.ws.id, u.id)):
        raise err(409, "already_member", "That person is already in this workspace.")
    db.execute(delete(Invitation).where(Invitation.workspace_id == c.ws.id, Invitation.email == email, Invitation.accepted_at.is_(None)))
    plans.check_seats(db, c.ws)
    tok = random_token(32)
    inv = Invitation(workspace_id=c.ws.id, email=email, role=role, token_hash=hash_token(tok), invited_by=c.user.id,
                     expires_at=utcnow() + timedelta(days=7))
    db.add(inv)
    store.next_change(db, c.ws.id)
    db.commit()
    mailer.invite(email, c.user.name or c.user.email, c.ws.name, tok)
    out = {"id": inv.id}
    if not get_settings().smtp_enabled:
        out["link"] = mailer.link(f"/#/invite/{tok}")  # no email service: the inviter shares the link by hand
    return out


@router.delete("/w/{wid}/invites/{iid}")
def revoke_invite(iid: str, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("admin")
    inv = db.get(Invitation, iid)
    if not inv or inv.workspace_id != c.ws.id:
        raise err(404, "not_found", "Invitation not found.")
    inv.revoked_at = utcnow()
    store.next_change(db, c.ws.id)
    db.commit()
    return {"ok": True}


def _inv(db: Session, token: str) -> Invitation:
    inv = db.scalar(select(Invitation).where(Invitation.token_hash == hash_token(token or "")))
    if not inv or inv.accepted_at or inv.revoked_at or inv.expires_at < utcnow():
        raise err(404, "invite_invalid", "This invitation is no longer valid.")
    return inv


def _mine(db: Session, u: User) -> list[Invitation]:
    """Invitations sent to this person's email address that are still open, for workspaces they are not already in."""
    rows = db.scalars(select(Invitation).where(Invitation.email == norm_email(u.email), Invitation.accepted_at.is_(None),
                                               Invitation.revoked_at.is_(None), Invitation.expires_at > utcnow())
                      .order_by(Invitation.created_at.desc())).all()
    return [i for i in rows if not db.get(Membership, (i.workspace_id, u.id))]


@router.get("/invites/mine")
def my_invites(u: User = Depends(current_user), db: Session = Depends(get_db)):
    """Invitations waiting for the signed-in person, so a workspace they were invited to shows up without the email link.
    Only for an address they have confirmed: someone who signed up with another person's address must not see that person's invitations."""
    rows = _mine(db, u)
    if not u.email_verified:
        return {"invites": [], "needsVerify": bool(rows)}
    out = []
    for i in rows:
        ws = db.get(Workspace, i.workspace_id)
        who = db.get(User, i.invited_by)
        if ws:
            out.append({"id": i.id, "workspace": ws.name, "role": i.role, "inviter": (who.name or who.email) if who else "", "expiresAt": int(i.expires_at.timestamp() * 1000)})
    return {"invites": out, "needsVerify": False}


@router.post("/invites/mine/confirm")
def confirm_for_invites(request: Request, u: User = Depends(current_user), db: Session = Depends(get_db)):
    """Sends the 6-digit code to the person's address, so invitations sent to it can be shown. The code is then entered at /api/auth/verify-code."""
    if u.email_verified:
        return {"ok": True, "verified": True}
    ratelimit.limit(request, "invconfirm", 5, 3600, u.id)
    send_verification(db, u)
    return {"ok": True, "verified": False, "emailed": get_settings().smtp_enabled}  # false: this server has no email service, so no code will arrive


def _my_invite(db: Session, u: User, iid: str) -> Invitation:
    if not u.email_verified:
        raise err(403, "email_unverified", "Confirm your email address first, or open the link in the invitation email.")
    inv = db.get(Invitation, iid)
    if not inv or inv.accepted_at or inv.revoked_at or inv.expires_at < utcnow() or inv.email.lower() != norm_email(u.email):
        raise err(404, "invite_invalid", "This invitation is no longer valid.")
    return inv


@router.post("/invites/mine/{iid}/accept")
def accept_mine(iid: str, request: Request, u: User = Depends(current_user), db: Session = Depends(get_db)):
    ratelimit.limit(request, "invmine", 30, 600, u.id)
    inv = _my_invite(db, u, iid)
    _accept(db, inv, u)
    db.commit()
    return {"workspaceId": inv.workspace_id}


@router.post("/invites/mine/{iid}/decline")
def decline_mine(iid: str, request: Request, u: User = Depends(current_user), db: Session = Depends(get_db)):
    ratelimit.limit(request, "invmine", 30, 600, u.id)
    inv = _my_invite(db, u, iid)
    inv.revoked_at = utcnow()
    store.next_change(db, inv.workspace_id)
    db.commit()
    return {"ok": True}


@router.get("/invites/{token}")
def invite_info(token: str, request: Request, db: Session = Depends(get_db)):
    ratelimit.limit(request, "invinfo", 60, 600)
    inv = _inv(db, token)
    ws = db.get(Workspace, inv.workspace_id)
    inviter = db.get(User, inv.invited_by)
    exists = db.scalar(select(User.id).where(User.email == inv.email)) is not None
    return {"workspace": ws.name, "email": inv.email, "role": inv.role, "inviter": (inviter.name if inviter else ""), "hasAccount": exists}


@router.post("/invites/{token}/accept")
def accept_invite(token: str, u: User = Depends(current_user), db: Session = Depends(get_db)):
    inv = _inv(db, token)
    if inv.email.lower() != u.email.lower():
        raise err(403, "invite_email", f"This invitation was sent to {inv.email}. Sign in with that email to accept it.")
    _accept(db, inv, u)
    db.commit()
    return {"workspaceId": inv.workspace_id}


# ------------------------------------------------------------------ AI settings
class AiIn(BaseModel):
    key: str | None = None  # "" removes the key
    model: str | None = Field(default=None, max_length=60)
    webSearch: bool | None = None


@router.put("/w/{wid}/ai")
def set_ai(body: AiIn, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("admin")
    s = dict(c.ws.settings or {})
    if body.key is not None:
        k = body.key.strip()
        if k and not get_settings().allow_own_key:
            raise err(403, "own_key_off", "Aiki provides the AI for everyone, so adding your own Claude key is not available.")
        if k and (not k.startswith("sk-") or len(k) < 20):
            raise err(422, "bad_key", "That does not look like a Claude API key. It starts with sk-ant-.")
        c.ws.ai_key_enc = encrypt(k) if k else None
    if body.model is not None:
        s["model"] = body.model.strip()
    if body.webSearch is not None:
        s["webSearch"] = bool(body.webSearch)
    c.ws.settings = s
    store.next_change(db, c.ws.id)
    db.commit()
    return {"ok": True}


@router.post("/w/{wid}/ai/test")
def test_ai(request: Request, c: Ctx = Depends(workspace_ctx)):
    c.need("admin")
    ratelimit.limit(request, "aitest", 10, 600, c.user.id)
    from ..services import agent
    return agent.test_connection(c.ws)
