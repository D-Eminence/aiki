"""Team chat: channels everyone in the workspace can read, private groups, and one-to-one messages.

What a person may see:
- a channel: every member of the workspace (guests can read it but not post);
- a group or a one-to-one chat: only the people listed in room_members. Admins cannot read them.

Every post, edit, deletion or change to a room also leaves a post behind (a quiet "system" line for changes), so a single number,
the newest `updated_at` among the posts someone can see, tells their browser that something moved. That number rides along with
the workspace's normal sync (see meta_for), so chat needs no connection of its own.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from ..models import Membership, Room, RoomMember, RoomPost, RoomRead, User, Workspace, utcnow
from . import store

MAX_BODY = 4000
MAX_GROUP = 50


def ms(t: datetime | None) -> int | None:
    return int(t.timestamp() * 1000) if t else None


def display(u: User) -> str:
    return (u.name or u.email.split("@")[0])[:80]


def dm_key(a: str, b: str) -> str:
    return ":".join(sorted([a, b]))


# ------------------------------------------------------------------ who can see what
def ensure_general(db: Session, ws: Workspace) -> None:
    """A workspace always has a #general channel, made the first time anyone opens chat."""
    if db.scalar(select(func.count()).select_from(Room).where(Room.workspace_id == ws.id, Room.kind == "channel")):
        return
    db.execute(select(Workspace.id).where(Workspace.id == ws.id).with_for_update())  # two first visitors must not each make one
    if db.scalar(select(func.count()).select_from(Room).where(Room.workspace_id == ws.id, Room.kind == "channel")):
        return
    r = Room(workspace_id=ws.id, kind="channel", name="general", topic="Everyone in the workspace is here", created_by=None)
    db.add(r)
    db.flush()
    add_post(db, ws, r, None, "This is the start of the general channel. Everyone in the workspace can read and write here.", kind="system")
    db.commit()


def visible_rooms(db: Session, ws: Workspace, uid: str, *, with_archived: bool = True) -> list[Room]:
    mine = select(RoomMember.room_id).where(RoomMember.user_id == uid)
    q = select(Room).where(Room.workspace_id == ws.id, or_(Room.kind == "channel", Room.id.in_(mine)))
    if not with_archived:
        q = q.where(Room.archived_at.is_(None))
    return list(db.execute(q.order_by(Room.last_at.desc())).scalars())


def room_for(db: Session, ws: Workspace, uid: str, rid: str, *, lock: bool = False) -> Room | None:
    """The room, if this person may see it. Same answer for "missing" and "not yours"."""
    r = db.get(Room, rid, with_for_update=lock)
    if not r or r.workspace_id != ws.id:
        return None
    if r.kind != "channel" and not db.get(RoomMember, (r.id, uid)):
        return None
    return r


def member_ids(db: Session, ws: Workspace, rid: str) -> list[str]:
    """Current members of a group or one-to-one chat who are still in the workspace."""
    return list(db.execute(select(RoomMember.user_id).join(Membership, and_(Membership.user_id == RoomMember.user_id, Membership.workspace_id == ws.id))
                           .where(RoomMember.room_id == rid).order_by(RoomMember.joined_at)).scalars())


# ------------------------------------------------------------------ unread
def _unread_query(uid: str, ws_joined: datetime, room_ids: list[str]):
    rr = RoomRead.__table__.alias("rr")
    rm = RoomMember.__table__.alias("rm")
    since_join = RoomPost.created_at > func.coalesce(rm.c.joined_at, ws_joined)
    return (select(RoomPost.room_id, func.count()).select_from(RoomPost)
            .outerjoin(rr, and_(rr.c.room_id == RoomPost.room_id, rr.c.user_id == uid))
            .outerjoin(rm, and_(rm.c.room_id == RoomPost.room_id, rm.c.user_id == uid))
            .where(RoomPost.room_id.in_(room_ids), RoomPost.deleted_at.is_(None), RoomPost.kind != "system",
                   or_(RoomPost.author_id.is_(None), RoomPost.author_id != uid),
                   or_(and_(rr.c.last_read_id.is_not(None), RoomPost.id > rr.c.last_read_id),
                       and_(rr.c.last_read_id.is_(None), since_join)))
            .group_by(RoomPost.room_id))


def unread_by_room(db: Session, ws: Workspace, uid: str, room_ids: list[str]) -> dict[str, int]:
    if not room_ids:
        return {}
    m = db.get(Membership, (ws.id, uid))
    joined = m.created_at if m else utcnow()
    return {rid: n for rid, n in db.execute(_unread_query(uid, joined, room_ids)).all()}


def meta_for(db: Session, ws: Workspace, user: User, role: str) -> dict:
    """Small enough to travel with every sync: how many unread, and a stamp that changes when anything in chat does."""
    rooms = visible_rooms(db, ws, user.id)
    ids = [r.id for r in rooms]
    if not ids:
        return {"unread": 0, "stamp": 0}
    stamp = db.scalar(select(func.max(RoomPost.updated_at)).where(RoomPost.room_id.in_(ids)))
    unread = sum(unread_by_room(db, ws, user.id, ids).values())
    # a room that was archived or whose people changed leaves a post, so the stamp covers those too
    return {"unread": unread, "stamp": ms(stamp) or 0}


# ------------------------------------------------------------------ output
def post_out(p: RoomPost) -> dict:
    gone = p.deleted_at is not None
    return {"id": p.id, "by": p.author_id, "name": p.author_name, "kind": p.kind, "body": "" if gone else p.body, "callId": p.call_id,
            "at": ms(p.created_at), "edited": ms(p.edited_at), "deleted": gone, "cid": p.cid}


def rooms_out(db: Session, ws: Workspace, user: User, rooms: list[Room]) -> list[dict]:
    ids = [r.id for r in rooms]
    unread = unread_by_room(db, ws, user.id, ids)
    last: dict[str, RoomPost] = {}
    if ids:
        newest = select(func.max(RoomPost.id)).where(RoomPost.room_id.in_(ids), RoomPost.deleted_at.is_(None)).group_by(RoomPost.room_id)
        for p in db.execute(select(RoomPost).where(RoomPost.id.in_(newest))).scalars():
            last[p.room_id] = p
    people: dict[str, list[dict]] = {}
    pm = [r.id for r in rooms if r.kind != "channel"]
    if pm:
        rows = db.execute(select(RoomMember.room_id, User).join(User, User.id == RoomMember.user_id)
                          .join(Membership, and_(Membership.user_id == RoomMember.user_id, Membership.workspace_id == ws.id))
                          .where(RoomMember.room_id.in_(pm)).order_by(RoomMember.joined_at)).all()
        for rid, u in rows:
            people.setdefault(rid, []).append({"uid": u.id, "name": display(u)})
    out = []
    for r in rooms:
        lp = last.get(r.id)
        out.append({"id": r.id, "kind": r.kind, "name": r.name, "topic": r.topic, "archived": r.archived_at is not None, "open": bool(r.joinable),
                    "by": r.created_by, "unread": unread.get(r.id, 0), "lastAt": ms(r.last_at),
                    "last": ({"name": lp.author_name, "by": lp.author_id, "body": lp.body[:140], "kind": lp.kind, "at": ms(lp.created_at)} if lp else None),
                    "people": people.get(r.id, [])})
    return out


# ------------------------------------------------------------------ writing
def add_post(db: Session, ws: Workspace, room: Room, author: User | None, body: str, *, kind: str = "text", call_id: str | None = None,
             cid: str | None = None) -> tuple[RoomPost, bool]:
    """Adds a post and nudges everyone's open stream. A repeated cid from the same person returns the earlier post."""
    if cid and author:
        again = db.scalar(select(RoomPost).where(RoomPost.room_id == room.id, RoomPost.author_id == author.id, RoomPost.cid == cid))
        if again:
            return again, False
    now = utcnow()
    p = RoomPost(room_id=room.id, workspace_id=ws.id, author_id=author.id if author else None, author_name=display(author) if author else "",
                 kind=kind, body=body, call_id=call_id, cid=cid, created_at=now, updated_at=now)
    db.add(p)
    room.last_at = now
    db.flush()
    store.next_change(db, ws.id)
    return p, True


def say(db: Session, ws: Workspace, room: Room, who: User, text: str) -> RoomPost:
    """A quiet line in the room, for changes ("Ada added Tunde")."""
    return add_post(db, ws, room, who, text, kind="system")[0]


def touch(db: Session, ws: Workspace, p: RoomPost, **fields) -> None:
    for k, v in fields.items():
        setattr(p, k, v)
    p.updated_at = utcnow()
    store.next_change(db, ws.id)


def mark_read(db: Session, room: Room, uid: str, up_to: int | None = None) -> int:
    top = db.scalar(select(func.max(RoomPost.id)).where(RoomPost.room_id == room.id)) or 0
    n = min(top, up_to) if up_to is not None else top
    rr = db.get(RoomRead, (room.id, uid))
    if rr is None:
        db.add(RoomRead(room_id=room.id, user_id=uid, last_read_id=n, at=utcnow()))
    elif n > rr.last_read_id:  # never move backwards
        rr.last_read_id = n
        rr.at = utcnow()
    return n
