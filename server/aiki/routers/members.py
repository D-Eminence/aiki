"""The Members page: pausing someone's access, and comments about a person.

A comment has an audience. "person": only the person it is about and whoever wrote it can read it. "everyone": everyone in the workspace who is
not a guest can read it. Nobody else sees a "person" comment, not even admins."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import ratelimit
from ..db import get_db
from ..deps import Ctx, err, workspace_ctx
from ..models import MemberNote, Membership, User, utcnow
from ..services import store

router = APIRouter(prefix="/api/w/{wid}", tags=["members"])

AUDIENCES = ("person", "everyone")
MAX_NOTES = 200


class SuspendIn(BaseModel):
    suspended: bool = True


@router.post("/members/{uid}/suspend")
def suspend(uid: str, body: SuspendIn, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """Pause someone (they stay on the list but cannot open the workspace) or resume them. Reversible; removing is not."""
    c.need("admin")
    m = db.get(Membership, (c.ws.id, uid))
    if not m:
        raise err(404, "not_found", "Member not found.")
    if uid == c.user.id:
        raise err(403, "forbidden", "You cannot pause yourself.")
    if m.role == "owner":
        raise err(403, "forbidden", "The owner cannot be paused.")
    if m.role == "admin" and c.role != "owner":
        raise err(403, "forbidden", "Only the owner can pause an admin.")
    if body.suspended and not m.suspended_at:
        m.suspended_at = utcnow()
        store.log_activity(db, c.ws, f"{store.display_name(db, uid)} was paused by {store.display_name(db, c.user.id)}.", user_id=c.user.id)
    elif not body.suspended and m.suspended_at:
        m.suspended_at = None
        store.log_activity(db, c.ws, f"{store.display_name(db, uid)} was resumed by {store.display_name(db, c.user.id)}.", user_id=c.user.id)
    store.next_change(db, c.ws.id)
    db.commit()
    return {"ok": True, "suspended": bool(m.suspended_at)}


# ------------------------------------------------------------------ comments about a person
class NoteIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)
    audience: str = "person"


def _out(n: MemberNote, viewer: str, names: dict[str, str]) -> dict:
    return {"id": n.id, "body": n.body, "audience": n.audience, "at": int(n.created_at.timestamp() * 1000),
            "by": "me" if n.author_id == viewer else n.author_id, "byName": names.get(n.author_id, "Former member"), "mine": n.author_id == viewer}


def _subject(db: Session, c: Ctx, uid: str) -> Membership:
    m = db.get(Membership, (c.ws.id, uid))
    if not m:
        raise err(404, "not_found", "Member not found.")
    return m


@router.get("/members/{uid}/notes")
def list_notes(uid: str, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    _subject(db, c, uid)
    me = c.user.id
    q = select(MemberNote).where(MemberNote.workspace_id == c.ws.id, MemberNote.subject_id == uid)
    # a "person" comment is for the person it is about and the one who wrote it, and nobody else
    q = q.where(or_(MemberNote.audience == "everyone", MemberNote.author_id == me, MemberNote.subject_id == me))
    rows = list(db.scalars(q.order_by(MemberNote.created_at.desc()).limit(MAX_NOTES)))[::-1]
    ids = {n.author_id for n in rows}
    names = {u.id: (u.name or u.email.split("@")[0]) for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}
    return {"notes": [_out(n, me, names) for n in rows]}


@router.post("/members/{uid}/notes")
def add_note(uid: str, body: NoteIn, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    ratelimit.limit(request, "member_note", 60, 3600, c.user.id)
    _subject(db, c, uid)
    if uid == c.user.id:
        raise err(422, "self", "Write a comment about someone else.")
    audience = (body.audience or "person").lower()
    if audience not in AUDIENCES:
        raise err(422, "bad_audience", "Choose who can read it: only that person, or everyone.")
    text = body.body.strip()
    if not text:
        raise err(422, "empty", "Write something first.")
    n = MemberNote(workspace_id=c.ws.id, subject_id=uid, author_id=c.user.id, body=text, audience=audience)
    db.add(n)
    db.flush()
    who = store.display_name(db, c.user.id)
    sub = db.get(Membership, (c.ws.id, uid))
    if sub and not sub.suspended_at:   # the person it is about is told, whichever audience it has
        store.inbox_item(db, c.ws, uid, f"{who} commented on you", ("Only you can read this: " if audience == "person" else "Everyone in the workspace can read this: ") + text[:300],
                         kind="system", ref={"type": "member", "id": c.user.id})
    db.commit()
    names = {c.user.id: c.user.name or c.user.email.split("@")[0]}
    return {"note": _out(n, c.user.id, names)}


@router.delete("/member-notes/{nid}")
def delete_note(nid: str, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """The writer can take back their comment. An admin can take down one that everyone can read."""
    c.need("member")
    n = db.get(MemberNote, nid)
    if not n or n.workspace_id != c.ws.id:
        raise err(404, "not_found", "Comment not found.")
    if n.author_id != c.user.id and not (n.audience == "everyone" and c.rank >= store.ROLE_RANK["admin"]):
        raise err(403, "forbidden", "You can only delete your own comments.")
    db.delete(n)
    db.commit()
    return {"ok": True}
