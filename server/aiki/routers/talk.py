"""Team chat: channels, groups and one-to-one messages inside a workspace."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import ratelimit
from ..db import get_db
from ..deps import Ctx, err, workspace_ctx
from ..models import Membership, Room, RoomMember, RoomPost, User, utcnow
from ..services import store, talk

router = APIRouter(prefix="/api/w/{wid}/talk", tags=["talk"])


def _room(db: Session, c: Ctx, rid: str, *, lock: bool = False) -> Room:
    r = talk.room_for(db, c.ws, c.user.id, rid, lock=lock)
    if not r:
        raise err(404, "not_found", "That conversation was not found.")
    return r


def _out(db: Session, c: Ctx, r: Room) -> dict:
    return talk.rooms_out(db, c.ws, c.user, [r])[0]


def _people(db: Session, c: Ctx, uids: list[str]) -> list[User]:
    """The people to add: each must be an active, non-guest member of this workspace."""
    want = [u for u in dict.fromkeys(uids) if u and u != c.user.id]
    if not want:
        return []
    rows = db.execute(select(User, Membership.role).join(Membership, Membership.user_id == User.id)
                      .where(Membership.workspace_id == c.ws.id, User.id.in_(want))).all()
    ok = {u.id: u for u, role in rows if role != "guest" and not u.disabled}
    if len(ok) != len(want):
        raise err(422, "bad_people", "Choose people who are members of this workspace. Guests cannot join groups or send direct messages.")
    return [ok[i] for i in want]


# ------------------------------------------------------------------ list
@router.get("")
def list_rooms(c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    talk.ensure_general(db, c.ws)
    rooms = talk.visible_rooms(db, c.ws, c.user.id)
    return {"rooms": talk.rooms_out(db, c.ws, c.user, rooms), "now": talk.ms(utcnow()), **talk.meta_for(db, c.ws, c.user, c.role)}


# ------------------------------------------------------------------ rooms
class RoomIn(BaseModel):
    kind: Literal["channel", "group", "dm"]
    name: str = Field(default="", max_length=80)
    topic: str = Field(default="", max_length=200)
    members: list[str] = Field(default_factory=list, max_length=talk.MAX_GROUP)
    open: bool = False  # a group anyone in the workspace can find and add themselves to


@router.post("/rooms")
def create_room(body: RoomIn, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    ratelimit.limit(request, "talk_room", 60, 3600, c.user.id)
    name = body.name.strip().lstrip("#").strip()
    if body.kind == "channel":
        c.need("admin")
        if not name:
            raise err(422, "name_needed", "Give the channel a name.")
        if db.scalar(select(func.count()).select_from(Room).where(Room.workspace_id == c.ws.id, Room.kind == "channel", Room.archived_at.is_(None),
                                                                func.lower(Room.name) == name.lower())):
            raise err(409, "name_taken", "There is already a channel with that name.")
        r = Room(workspace_id=c.ws.id, kind="channel", name=name, topic=body.topic.strip(), created_by=c.user.id)
        db.add(r)
        db.flush()
        talk.say(db, c.ws, r, c.user, f"{talk.display(c.user)} created this channel.")
        db.commit()
        return {"room": _out(db, c, r), "created": True}
    people = _people(db, c, body.members)
    if body.kind == "dm":
        if len(people) != 1:
            raise err(422, "bad_people", "Choose one person to message.")
        key = talk.dm_key(c.user.id, people[0].id)
        r = db.scalar(select(Room).where(Room.workspace_id == c.ws.id, Room.dm_key == key))
        if r:
            return {"room": _out(db, c, r), "created": False}
        r = Room(workspace_id=c.ws.id, kind="dm", dm_key=key, created_by=c.user.id)
        db.add(r)
        try:
            db.flush()
        except IntegrityError:  # both people opened it at the same moment
            db.rollback()
            r = db.scalar(select(Room).where(Room.workspace_id == c.ws.id, Room.dm_key == key))
            return {"room": _out(db, c, r), "created": False}
        for u in (c.user, people[0]):
            db.add(RoomMember(room_id=r.id, user_id=u.id, added_by=c.user.id))
        db.commit()
        return {"room": _out(db, c, r), "created": True}
    if body.open:
        # any member can start one: people find it under Groups and join it themselves, so it needs a name and does not need anyone else yet
        if not name:
            raise err(422, "name_needed", "Give the group a name so people can find it.")
        if _open_name_taken(db, c, name):
            raise err(409, "name_taken", "There is already an open group with that name.")
    elif not people:
        raise err(422, "bad_people", "Choose at least one other person for the group.")
    if len(people) + 1 > talk.MAX_GROUP:
        raise err(422, "too_many", f"A group can have up to {talk.MAX_GROUP} people.")
    r = Room(workspace_id=c.ws.id, kind="group", name=name, topic=body.topic.strip() if body.open else "", created_by=c.user.id, joinable=body.open)
    db.add(r)
    db.flush()
    for u in [c.user, *people]:
        db.add(RoomMember(room_id=r.id, user_id=u.id, added_by=c.user.id))
    talk.say(db, c.ws, r, c.user, f"{talk.display(c.user)} started this group" + (" with " + ", ".join(talk.display(u) for u in people) if people else "") + "."
             + (" Anyone in the workspace can find it under Groups and join." if body.open else ""))
    db.commit()
    return {"room": _out(db, c, r), "created": True}


def _open_name_taken(db: Session, c: Ctx, name: str, *, but: str | None = None) -> bool:
    """Open groups are found by name, so two of them should not share one."""
    q = select(func.count()).select_from(Room).where(Room.workspace_id == c.ws.id, Room.kind == "group", Room.joinable.is_(True),
                                                      Room.archived_at.is_(None), func.lower(Room.name) == name.lower())
    if but:
        q = q.where(Room.id != but)
    return bool(db.scalar(q))


@router.get("/rooms/browse")
def browse_groups(c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """The open groups this person has not joined yet."""
    c.need("member")
    mine = select(RoomMember.room_id).where(RoomMember.user_id == c.user.id)
    rooms = list(db.scalars(select(Room).where(Room.workspace_id == c.ws.id, Room.kind == "group", Room.joinable.is_(True), Room.archived_at.is_(None),
                                               Room.id.not_in(mine)).order_by(Room.last_at.desc()).limit(100)))
    out = []
    for r in rooms:
        maker = db.get(User, r.created_by) if r.created_by else None
        out.append({"id": r.id, "name": r.name, "topic": r.topic, "people": len(talk.member_ids(db, c.ws, r.id)), "by": talk.display(maker) if maker else ""})
    return {"groups": out}


@router.post("/rooms/{rid}/join")
def join_group(rid: str, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """A member adds themselves to an open group."""
    c.need("member")
    ratelimit.limit(request, "talk_join", 60, 3600, c.user.id)
    r = db.get(Room, rid, with_for_update=True)
    if not r or r.workspace_id != c.ws.id or r.kind != "group" or not r.joinable:  # a private group looks the same as a missing one
        raise err(404, "not_found", "That group was not found.")
    if r.archived_at:
        raise err(409, "archived", "This group is archived.")
    if db.get(RoomMember, (r.id, c.user.id)):
        return {"room": _out(db, c, r), "joined": False}
    if len(talk.member_ids(db, c.ws, r.id)) >= talk.MAX_GROUP:
        raise err(422, "too_many", f"A group can have up to {talk.MAX_GROUP} people.")
    db.add(RoomMember(room_id=r.id, user_id=c.user.id, added_by=c.user.id))
    talk.say(db, c.ws, r, c.user, f"{talk.display(c.user)} joined the group.")
    db.commit()
    return {"room": _out(db, c, r), "joined": True}


class RoomEdit(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    topic: str | None = Field(default=None, max_length=200)
    open: bool | None = None  # groups only: open it to the workspace, or make it private again


@router.patch("/rooms/{rid}")
def edit_room(rid: str, body: RoomEdit, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    r = _room(db, c, rid, lock=True)
    if r.kind == "dm":
        raise err(409, "not_allowed", "A one-to-one chat has no name to change.")
    if r.kind == "channel":
        c.need("admin")
    if r.archived_at:
        raise err(409, "archived", "This channel is archived.")
    said = []
    if body.name is not None:
        name = body.name.strip().lstrip("#").strip()
        if r.kind == "channel" and not name:
            raise err(422, "name_needed", "A channel needs a name.")
        if r.kind == "group" and r.joinable and not name:
            raise err(422, "name_needed", "An open group needs a name so people can find it.")
        if name != r.name:
            if r.kind == "group" and r.joinable and _open_name_taken(db, c, name, but=r.id):
                raise err(409, "name_taken", "There is already an open group with that name.")
            if r.kind == "channel" and db.scalar(select(func.count()).select_from(Room).where(
                    Room.workspace_id == c.ws.id, Room.kind == "channel", Room.archived_at.is_(None), Room.id != r.id, func.lower(Room.name) == name.lower())):
                raise err(409, "name_taken", "There is already a channel with that name.")
            r.name = name
            said.append(f"renamed this {r.kind} to {name or 'no name'}")
    if body.open is not None and body.open != r.joinable:
        if r.kind != "group":
            raise err(409, "not_allowed", "Only a group can be opened or made private.")
        if not (r.created_by == c.user.id or c.rank >= 2):
            raise err(403, "forbidden", "Only the person who started the group, or an admin, can change who can join it.")
        if body.open:
            if not r.name:
                raise err(422, "name_needed", "Give the group a name before opening it, so people can find it.")
            if _open_name_taken(db, c, r.name, but=r.id):
                raise err(409, "name_taken", "There is already an open group with that name.")
        r.joinable = body.open
        said.append("opened this group: anyone in the workspace can find it and join" if body.open else "made this group private: people now have to be added")
    if body.topic is not None and body.topic.strip() != r.topic:
        r.topic = body.topic.strip()
        said.append("changed the topic" + (f" to {r.topic}" if r.topic else " (cleared it)"))
    for t in said:
        talk.say(db, c.ws, r, c.user, f"{talk.display(c.user)} {t}.")
    db.commit()
    return {"room": _out(db, c, r)}


@router.delete("/rooms/{rid}")
def archive_room(rid: str, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """Archives a channel: it stays readable, and nobody can post in it any more."""
    c.need("admin")
    r = _room(db, c, rid, lock=True)
    if r.kind != "channel":
        raise err(409, "not_allowed", "Only channels can be archived. People can leave a group instead.")
    if r.archived_at:
        return {"room": _out(db, c, r)}
    talk.say(db, c.ws, r, c.user, f"{talk.display(c.user)} archived this channel.")
    r.archived_at = utcnow()
    db.commit()
    return {"room": _out(db, c, r)}


class AddIn(BaseModel):
    members: list[str] = Field(min_length=1, max_length=talk.MAX_GROUP)


@router.post("/rooms/{rid}/members")
def add_members(rid: str, body: AddIn, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    r = _room(db, c, rid, lock=True)
    if r.kind != "group":
        raise err(409, "not_allowed", "People can only be added to a group.")
    have = set(talk.member_ids(db, c.ws, r.id))
    new = [u for u in _people(db, c, body.members) if u.id not in have]
    if len(have) + len(new) > talk.MAX_GROUP:
        raise err(422, "too_many", f"A group can have up to {talk.MAX_GROUP} people.")
    for u in new:
        if db.get(RoomMember, (r.id, u.id)):  # a person who has since left the workspace still has a row
            continue
        db.add(RoomMember(room_id=r.id, user_id=u.id, added_by=c.user.id))
    if new:
        talk.say(db, c.ws, r, c.user, f"{talk.display(c.user)} added " + ", ".join(talk.display(u) for u in new) + ".")
    db.commit()
    return {"room": _out(db, c, r)}


@router.delete("/rooms/{rid}/members/{uid}")
def remove_member(rid: str, uid: str, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """Leave a group (uid is your own), or take someone out: whoever started the group, and admins."""
    c.need("member")
    r = _room(db, c, rid, lock=True)
    if r.kind != "group":
        raise err(409, "not_allowed", "Only groups can be left.")
    if uid != c.user.id and not (c.rank >= 2 or r.created_by == c.user.id):
        raise err(403, "forbidden", "Only the person who started the group, or an admin, can remove someone.")
    m = db.get(RoomMember, (r.id, uid))
    if not m:
        raise err(404, "not_found", "That person is not in the group.")
    u = db.get(User, uid)
    db.delete(m)
    db.flush()
    who = talk.display(u) if u else "Someone"
    if uid == c.user.id:
        talk.say(db, c.ws, r, c.user, f"{who} left the group.")
    else:
        talk.say(db, c.ws, r, c.user, f"{talk.display(c.user)} removed {who}.")
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ posts
@router.get("/rooms/{rid}/posts")
def posts(rid: str, before: int | None = None, since: int | None = None, limit: int = 50,
          c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """The latest posts; or older ones (before=id of the oldest you have); or what changed since a moment (since=milliseconds)."""
    r = _room(db, c, rid)
    limit = max(1, min(100, limit))
    now = talk.ms(utcnow())
    q = select(RoomPost).where(RoomPost.room_id == r.id)
    if since is not None:
        from datetime import datetime, timezone
        rows = db.execute(q.where(RoomPost.updated_at > datetime.fromtimestamp(max(0, since) / 1000, tz=timezone.utc))
                          .order_by(RoomPost.id).limit(300)).scalars().all()
        return {"posts": [talk.post_out(p) for p in rows], "more": False, "now": now}
    if before is not None:
        q = q.where(RoomPost.id < before)
    rows = list(db.execute(q.order_by(RoomPost.id.desc()).limit(limit + 1)).scalars())
    more = len(rows) > limit
    rows = rows[:limit][::-1]
    return {"posts": [talk.post_out(p) for p in rows], "more": more, "now": now}


def _push_post(db: Session, c: Ctx, r, text: str) -> None:
    """Tells the other people in the conversation, even if Aiki is closed on their device."""
    from ..services import push
    who = talk.display(c.user)
    if r.kind == "channel":
        ids = [i for i in talk.member_ids(db, c.ws, r.id)] or list(db.execute(select(Membership.user_id).where(Membership.workspace_id == c.ws.id, Membership.role != "guest")).scalars())
        title = f"{who} in #{r.name}"
    else:
        ids = talk.member_ids(db, c.ws, r.id)
        title = who
    push.notify(store.not_paused(db, c.ws.id, [i for i in ids if i != c.user.id])[:200], title, text[:160], f"/?app=1#/talk/{r.id}", tag="talk-" + r.id[:24], urgent=True, kind="message")


class PostIn(BaseModel):
    body: str = Field(min_length=1, max_length=talk.MAX_BODY * 2)
    cid: str | None = Field(default=None, max_length=40)


@router.post("/rooms/{rid}/posts")
def post(rid: str, body: PostIn, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    ratelimit.limit(request, "talk_post", 120, 60, c.user.id)
    r = _room(db, c, rid)
    if r.archived_at:
        raise err(409, "archived", "This channel is archived, so nobody can post in it.")
    text = body.body.strip()
    if not text:
        raise err(422, "empty", "Write something first.")
    if len(text) > talk.MAX_BODY:
        raise err(422, "too_long", f"That is too long. Keep a post under {talk.MAX_BODY} characters.")
    try:
        p, new = talk.add_post(db, c.ws, r, c.user, text, cid=body.cid)
        talk.mark_read(db, r, c.user.id, p.id)  # writing in a room means you have seen what came before
        db.commit()
        if new:
            _push_post(db, c, r, text)
    except IntegrityError:  # the same send arrived twice at once
        db.rollback()
        p = db.scalar(select(RoomPost).where(RoomPost.room_id == r.id, RoomPost.author_id == c.user.id, RoomPost.cid == body.cid))
        if not p:
            raise
    return {"post": talk.post_out(p)}


class EditIn(BaseModel):
    body: str = Field(min_length=1, max_length=talk.MAX_BODY * 2)


def _post(db: Session, c: Ctx, pid: int) -> tuple[RoomPost, Room]:
    p = db.get(RoomPost, pid, with_for_update=True)
    r = talk.room_for(db, c.ws, c.user.id, p.room_id) if p else None
    if not p or not r:
        raise err(404, "not_found", "That post was not found.")
    return p, r


@router.patch("/posts/{pid}")
def edit_post(pid: int, body: EditIn, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    p, r = _post(db, c, pid)
    if p.author_id != c.user.id or p.kind != "text":
        raise err(403, "forbidden", "You can only edit your own posts.")
    if p.deleted_at:
        raise err(409, "deleted", "That post was deleted.")
    if r.archived_at:
        raise err(409, "archived", "This channel is archived.")
    text = body.body.strip()
    if not text or len(text) > talk.MAX_BODY:
        raise err(422, "bad_body", f"Write between 1 and {talk.MAX_BODY} characters.")
    if text != p.body:
        talk.touch(db, c.ws, p, body=text, edited_at=utcnow())
    db.commit()
    return {"post": talk.post_out(p)}


@router.delete("/posts/{pid}")
def delete_post(pid: int, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """Your own post, or anyone's in a channel if you are an admin. Private groups and messages are never moderated by admins."""
    c.need("member")
    p, r = _post(db, c, pid)
    if p.kind == "system":
        raise err(403, "forbidden", "That line cannot be deleted.")
    if p.kind == "call":
        raise err(403, "forbidden", "Calls are kept in the call history, so this line stays.")
    if p.author_id != c.user.id and not (r.kind == "channel" and c.rank >= 2):
        raise err(403, "forbidden", "You can only delete your own posts.")
    if not p.deleted_at:
        talk.touch(db, c.ws, p, deleted_at=utcnow(), body="")
    db.commit()
    return {"post": talk.post_out(p)}


class ReadIn(BaseModel):
    upTo: int | None = None


@router.post("/rooms/{rid}/read")
def read(rid: str, body: ReadIn, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    r = _room(db, c, rid)
    talk.mark_read(db, r, c.user.id, body.upTo)
    db.commit()
    return talk.meta_for(db, c.ws, c.user, c.role)
