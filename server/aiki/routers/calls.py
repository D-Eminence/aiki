"""Calls and meetings: start, join, leave, signals, notes, recordings and the permanent history."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import ratelimit
from ..config import get_settings
from ..db import get_db
from ..deps import Ctx, err, meet_ctx, workspace_ctx
from ..models import Call, CallInvite, CallMessage, CallNote, CallPerson, CallReaction, CallRecording, CallSignal, User, utcnow
from ..services import calls, meetings, store, talk
from ..services.storage import get_storage
from .talk import _people

router = APIRouter(prefix="/api/w/{wid}/calls", tags=["calls"])

MAX_PIECE = 3_500_000  # a hosted function takes about 4.5 MB per request


def _on() -> None:
    if not get_settings().calls:
        raise err(404, "calls_off", "Calls are switched off.")


def _call(db: Session, c: Ctx, cid: str, *, lock: bool = False) -> Call:
    _on()
    call = calls.get_for(db, c.ws, c.user.id, cid, lock=lock)
    if not call:
        raise err(404, "not_found", "That call was not found.")
    return call


def _mine(db: Session, call: Call, uid: str) -> CallPerson | None:
    return db.get(CallPerson, (call.id, uid))


def _is_host(c: Ctx, call: Call) -> bool:
    return call.created_by == c.user.id or c.rank >= 2


# ------------------------------------------------------------------ history
@router.get("")
def history(before: int | None = None, limit: int = 30, ids: str = "", c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    _on()
    limit = max(1, min(limit, 60))
    rooms, mine = calls.visible_ids(db, c.ws, c.user.id)
    seen = or_(Call.room_id.in_(rooms), Call.created_by == c.user.id, Call.id.in_(mine)) if rooms else or_(Call.created_by == c.user.id, Call.id.in_(mine))
    q = select(Call).where(Call.workspace_id == c.ws.id, seen)
    if ids:
        q = q.where(Call.id.in_([i for i in ids.split(",") if re.fullmatch(r"[a-z0-9_]{3,32}", i)][:40]))
    else:
        if before:
            q = q.where(Call.created_at < datetime.fromtimestamp(before / 1000, timezone.utc))
        q = q.where(Call.status.in_(("live", "ended", "cancelled")))
    rows = db.execute(q.order_by(Call.created_at.desc()).limit(limit)).scalars().all()
    for r in rows:
        calls.reconcile(db, c.ws, r)
    if db.dirty or db.new:
        db.commit()
    upcoming = []
    if not ids and not before:
        upcoming = db.execute(select(Call).where(Call.workspace_id == c.ws.id, seen, Call.status == "scheduled").order_by(Call.scheduled_for).limit(30)).scalars().all()
    now = utcnow()
    allc = list(rows) + list(upcoming)
    people = calls.briefs(db, [x.id for x in allc])
    out = lambda x: {**calls.call_out(db, x, c.user.id, now), "people": people.get(x.id, [])}  # noqa: E731
    return {"calls": [out(x) for x in rows], "upcoming": [out(x) for x in upcoming], "now": calls.ms(now), "more": len(rows) == limit and not ids,
            "options": options(c.user.id)}


def options(uid: str) -> dict:
    s = get_settings()
    return {"max": s.call_max_people, "recordings": s.call_recordings, "relay": bool([u for u in s.call_turn_urls.split(",") if u.strip()])}


# ------------------------------------------------------------------ start
class CallIn(BaseModel):
    kind: Literal["audio", "video"] = "video"
    roomId: str | None = None
    people: list[str] = Field(default_factory=list, max_length=talk.MAX_GROUP)
    title: str = Field(default="", max_length=120)
    agenda: str = Field(default="", max_length=1000)
    scheduledFor: int | None = None  # milliseconds; a time in the future makes it a scheduled meeting
    sid: str = Field(default="", max_length=24)
    emails: list[str] = Field(default_factory=list, max_length=meetings.MAX_INVITES)   # invited by email: people in the workspace join as usual, anyone else with a PIN


def _present_out(db: Session, call: Call, uid: str) -> dict:
    return calls.detail(db, call, uid)


def _emails(raw: list[str]) -> list[str]:
    try:
        return meetings.clean_emails(raw)
    except ValueError as e:
        raise err(422, "bad_email", f"“{e}” is not an email address.")


def _invite(request: Request, db: Session, c: Ctx, call: Call, emails: list[str]) -> list[dict]:
    """Records the invitations (the emails go out after the commit). Each address counts against the host's hourly limit, so this cannot be used to send spam."""
    for _ in emails:
        ratelimit.limit(request, "call_invite_mail", 60, 3600, c.user.id)
    have = {r.email for r in db.execute(select(CallInvite).where(CallInvite.call_id == call.id)).scalars()}
    if len(have | set(emails)) > meetings.MAX_INVITES:
        raise err(409, "too_many_invites", f"A meeting can have up to {meetings.MAX_INVITES} email invitations.")
    return meetings.invite(db, c.ws, c.user, call, emails)


def _announce(db: Session, c: Ctx, call: Call) -> None:
    """A meeting or call just started: push a notification to the people invited to it and to the chat it was started from."""
    from ..services import push
    ids = [p.user_id for p in calls.people_of(db, call) if p.invited]
    if call.room_id:
        ids += talk.member_ids(db, c.ws, call.room_id)
    ids = store.not_paused(db, c.ws.id, [i for i in dict.fromkeys(ids) if i != c.user.id and not i.startswith("g_")])
    if ids:
        who = talk.display(c.user)
        push.notify(ids[:200], f"{who} started {call.title or ('a video call' if call.kind == 'video' else 'a call')}", "Tap to join", f"/?app=1#/call/{call.id}",
                    tag=f"meet-{call.id}", urgent=True, kind="call", ttl=push.RING_TTL)


def _host_extras(db: Session, call: Call) -> dict:
    """What only the host sees: who was invited by email, and the PIN outsiders need."""
    inv = meetings.invites_of(db, call)
    return {"invites": inv, "pin": meetings.pin_of(call)} if inv or call.pin_enc else {}


@router.post("")
def start(body: CallIn, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    _on()
    c.need("member")
    ratelimit.limit(request, "call_new", 40, 3600, c.user.id)
    room = None
    if body.roomId:
        room = talk.room_for(db, c.ws, c.user.id, body.roomId, lock=True)
        if not room:
            raise err(404, "not_found", "That conversation was not found.")
        if room.archived_at:
            raise err(409, "archived", "That channel is archived, so it cannot start a call.")
        live = db.execute(select(Call).where(Call.room_id == room.id, Call.status == "live")).scalars().all()
        for x in live:
            calls.reconcile(db, c.ws, x)
        live = [x for x in live if x.status == "live"]
        if live and not body.scheduledFor:
            db.commit()
            return {"existing": True, "host": _is_host(c, live[0]), **_present_out(db, live[0], c.user.id)}
    emails = _emails(body.emails)
    invitees = _people(db, c, body.people) if (body.people or not (room or emails)) else []
    if not room and not invitees and not emails:
        raise err(422, "people_needed", "Choose at least one person to call.")
    when = None
    if body.scheduledFor:
        when = datetime.fromtimestamp(body.scheduledFor / 1000, timezone.utc)
        if when < utcnow() + timedelta(minutes=1):
            when = None  # a time that has already come means now
        elif when > utcnow() + timedelta(days=366):
            raise err(422, "too_far", "Pick a time within the next year.")
    title = body.title.strip() or (room.name if room and room.kind == "channel" else "")
    call = Call(workspace_id=c.ws.id, room_id=room.id if room else None, kind=body.kind, title=title, agenda=body.agenda.strip(), status="scheduled",
                created_by=c.user.id, created_by_name=talk.display(c.user), scheduled_for=when)
    db.add(call)
    db.flush()
    db.add(CallPerson(call_id=call.id, user_id=c.user.id, name=talk.display(c.user), invited=True, seconds=0, joins=0, sid="", state={}))
    for u in invitees:
        db.add(CallPerson(call_id=call.id, user_id=u.id, name=talk.display(u), invited=True, seconds=0, joins=0, sid="", state={}))
    db.flush()
    jobs = _invite(request, db, c, call, emails) if emails else []
    if when:
        if room:
            talk.add_post(db, c.ws, room, c.user, f"scheduled a meeting{': ' + title if title else ''}", kind="call", call_id=call.id)
        store.next_change(db, c.ws.id)
        db.commit()
        meetings.deliver(c.ws, c.user, call, jobs)
        return {"existing": False, **_present_out(db, call, c.user.id), **_host_extras(db, call)}
    calls.join(db, c.ws, c.user, call, body.sid or "x")
    db.commit()
    meetings.deliver(c.ws, c.user, call, jobs)
    _announce(db, c, call)
    return {"existing": False, "host": _is_host(c, call), "ice": calls.ice_servers(c.user.id), "others": [], "rmax": 0, "reactions": list(calls.REACTIONS), **_present_out(db, call, c.user.id),
            "options": options(c.user.id), **_host_extras(db, call)}


@router.get("/{cid}")
def one(cid: str, c: Ctx = Depends(meet_ctx), db: Session = Depends(get_db)):
    call = _call(db, c, cid)
    calls.reconcile(db, c.ws, call)
    db.commit()
    host = _is_host(c, call)
    d = {**calls.detail(db, call, c.user.id), "options": options(c.user.id), "host": host, "admin": c.rank >= 2}
    if c.visitor:
        return meetings.visitor_view(d)
    return {**d, **(_host_extras(db, call) if host else {})}


# ------------------------------------------------------------------ joining
class JoinIn(BaseModel):
    sid: str = Field(min_length=1, max_length=24)


@router.post("/{cid}/join")
def join(cid: str, body: JoinIn, request: Request, c: Ctx = Depends(meet_ctx), db: Session = Depends(get_db)):
    c.need_call()
    ratelimit.limit(request, "call_join", 60, 600, c.user.id)
    call = _call(db, c, cid, lock=True)
    if c.visitor:
        me = _mine(db, call, c.user.id)
        if me and (me.state or {}).get("removed"):
            raise err(403, "removed", "The host removed you from this meeting.")
        if call.status == "scheduled":
            raise err(409, "not_started", "The host has not started this meeting yet. This page joins as soon as they do.")
    was = call.status
    try:
        others = calls.join(db, c.ws, c.user, call, body.sid)
    except ValueError as e:
        db.commit()
        if str(e) == "full":
            raise err(409, "call_full", f"This call is full. Up to {get_settings().call_max_people} people can be on it at once.")
        raise err(409, "call_over", "This call has ended." if str(e) == "ended" else "This meeting was cancelled.")
    db.commit()
    if was == "scheduled" and call.status == "live" and not c.visitor:
        _announce(db, c, call)
    rmax = db.scalar(select(func.max(CallReaction.id)).where(CallReaction.call_id == call.id)) or 0
    out = {"ice": calls.ice_servers(c.user.id), "options": options(c.user.id), "host": _is_host(c, call), "rmax": rmax, "reactions": list(calls.REACTIONS),
           "others": [{"uid": p.user_id, "name": p.name, "sid": p.sid, "state": p.state} for p in others], **calls.detail(db, call, c.user.id)}
    return meetings.visitor_view(out) if c.visitor else out


@router.post("/{cid}/leave")
def leave(cid: str, c: Ctx = Depends(meet_ctx), db: Session = Depends(get_db)):
    call = _call(db, c, cid, lock=True)
    calls.leave(db, c.ws, c.user, call)
    db.commit()
    return {"ok": True}


@router.post("/{cid}/away")
def stepped_away(cid: str, c: Ctx = Depends(meet_ctx), db: Session = Depends(get_db)):
    """The page is going to the background (a locked screen, another app) and may not be able to say anything for a while. The person stays on the call,
    shown as away, for up to AWAY_FOR seconds. Coming back, the next poll clears it. Leaving on purpose still uses /leave."""
    c.need_call()
    call = _call(db, c, cid)
    me = _mine(db, call, c.user.id)
    if me and me.joined_at and me.left_at is None and call.status == "live":
        now = utcnow()
        me.state, me.last_seen_at = {**(me.state or {}), "away": calls.ms(now)}, now
        db.commit()
    return {"ok": True}


@router.post("/{cid}/end")
def end(cid: str, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    call = _call(db, c, cid, lock=True)
    if not _is_host(c, call):
        raise err(403, "host_only", "Only the person who started the call, or a workspace admin, can end it for everyone.")
    if call.status == "live":
        calls.finish_call(db, c.ws, call, talk.display(c.user))
        store.next_change(db, c.ws.id)
    db.commit()
    return {"ok": True}


@router.post("/{cid}/cancel")
def cancel(cid: str, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    call = _call(db, c, cid, lock=True)
    if not _is_host(c, call):
        raise err(403, "host_only", "Only the person who set up the meeting, or a workspace admin, can cancel it.")
    if call.status != "scheduled":
        raise err(409, "not_scheduled", "Only a meeting that has not started can be cancelled.")
    call.status = "cancelled"
    call.ended_at = utcnow()
    call.ended_by = talk.display(c.user)
    calls.note(db, call, c.user.id, talk.display(c.user), "Cancelled the meeting.")
    if call.room_id:
        room = db.get(talk.Room, call.room_id)
        if room:
            talk.add_post(db, c.ws, room, c.user, f"cancelled the meeting{': ' + call.title if call.title else ''}", kind="call", call_id=call.id)
    store.next_change(db, c.ws.id)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ inviting by email
class InviteIn(BaseModel):
    emails: list[str] = Field(min_length=1, max_length=meetings.MAX_INVITES)


@router.post("/{cid}/invite")
def invite(cid: str, body: InviteIn, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """Invites people by email. Someone already in the workspace gets a link and joins like anyone else; everyone else gets a link and the PIN.
    Sending an address again sends it again."""
    c.need("member")
    call = _call(db, c, cid, lock=True)
    if not _is_host(c, call):
        raise err(403, "host_only", "Only the person who set up the meeting, or a workspace admin, can invite people.")
    if call.status in ("ended", "cancelled"):
        raise err(409, "call_over", "This meeting is over.")
    emails = _emails(body.emails)
    if not emails:
        raise err(422, "bad_email", "Type at least one email address.")
    jobs = _invite(request, db, c, call, emails)
    db.commit()
    meetings.deliver(c.ws, c.user, call, jobs)
    return {"sent": len(jobs), **_host_extras(db, call)}


@router.post("/{cid}/pin")
def new_pin(cid: str, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """A fresh PIN: nobody can get in with the old one any more. People already inside stay (remove them if needed)."""
    c.need("member")
    call = _call(db, c, cid, lock=True)
    if not _is_host(c, call):
        raise err(403, "host_only", "Only the host can change the PIN.")
    pin = meetings.new_pin_for(call)
    db.commit()
    return {"pin": pin}


class RemoveIn(BaseModel):
    uid: str = Field(max_length=32)


@router.post("/{cid}/remove")
def remove_guest(cid: str, body: RemoveIn, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """The host takes a guest from outside the workspace off the call; they cannot come back in with the same pass."""
    c.need("member")
    call = _call(db, c, cid, lock=True)
    if not _is_host(c, call):
        raise err(403, "host_only", "Only the host can remove a guest.")
    p = _mine(db, call, body.uid)
    if not p or not body.uid.startswith("g_"):
        raise err(404, "not_found", "That guest is not on this meeting.")
    calls.leave(db, c.ws, User(id=p.user_id, name=p.name, email=""), call)
    p.state = {"removed": True}
    store.next_change(db, c.ws.id)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ while it is going on
@router.get("/{cid}/poll")
def poll(cid: str, request: Request, after: int = 0, mafter: int = 0, rafter: int = 0, away: int = 0, link: str = "", c: Ctx = Depends(meet_ctx), db: Session = Depends(get_db)):
    """What a browser asks about once a second or so on a call: it is also the sign of life that keeps the person counted as present."""
    c.need_call()
    ratelimit.limit(request, "call_poll", 400, 60, c.user.id)
    call = _call(db, c, cid)
    me = _mine(db, call, c.user.id)
    now = utcnow()
    if me and me.joined_at and me.left_at is None:
        st = me.state or {}
        stale = me.last_seen_at is None or (now - me.last_seen_at).total_seconds() >= 4
        if away and not st.get("away"):       # the page is in the background (a locked screen, another app): stay on the call, shown as away
            me.state, me.last_seen_at = {**st, "away": calls.ms(now)}, now
            db.commit()
        elif not away and st.get("away") and calls.ms(now) - (st["away"] if isinstance(st["away"], int) else 0) > 3000:   # back in the app (a poll sent a moment ago can still arrive late)
            me.state, me.last_seen_at = {k: v for k, v in st.items() if k != "away"}, now
            db.commit()
        elif stale:
            me.last_seen_at = now
            db.commit()
    if link and me and me.joined_at and me.left_at is None and call.status == "live":   # who this browser is connected to right now (see calls.vouch)
        if calls.vouch(db, call, c.user.id, [x[:32] for x in link.split(",")[:60]], now):
            db.commit()
    calls.reconcile(db, c.ws, call)
    db.commit()
    on = bool(me and me.joined_at and me.left_at is None and call.status == "live")
    sig = []
    if on:
        for s in db.execute(select(CallSignal).where(CallSignal.call_id == call.id, CallSignal.to_user == c.user.id, CallSignal.id > after)
                            .order_by(CallSignal.id).limit(200)).scalars():
            sig.append({"id": s.id, "from": s.from_user, "kind": s.kind, "payload": s.payload})
    msgs = calls.messages_of(db, call, mafter, 200) if on else []
    reacts = []
    if on:
        for r in db.execute(select(CallReaction).where(CallReaction.call_id == call.id, CallReaction.id > rafter, CallReaction.at > now - timedelta(seconds=60))
                            .order_by(CallReaction.id).limit(100)).scalars():
            reacts.append({"id": r.id, "by": r.user_id, "emoji": r.emoji})
    people = [calls.person_out(p, now) for p in calls.people_of(db, call) if p.joins]
    rec = db.get(CallRecording, call.recording_id) if call.recording_id else None
    notes = db.scalar(select(func.count()).select_from(CallNote).where(CallNote.call_id == call.id)) or 0
    return {"on": on, "status": call.status, "endedBy": call.ended_by, "signals": sig, "people": people, "now": calls.ms(now), "notes": notes, "msgs": msgs, "reacts": reacts,
            "recording": ({"id": rec.id, "by": rec.started_by, "byName": rec.started_by_name, "at": calls.ms(rec.started_at)} if rec else None)}


class SignalIn(BaseModel):
    to: str = Field(max_length=32)
    kind: Literal["offer", "answer", "ice"]
    payload: str = Field(max_length=20000)


@router.post("/{cid}/signal")
def signal(cid: str, body: SignalIn, request: Request, c: Ctx = Depends(meet_ctx), db: Session = Depends(get_db)):
    c.need_call()
    ratelimit.limit(request, "call_signal", 600, 60, c.user.id)
    call = _call(db, c, cid)
    me, to = _mine(db, call, c.user.id), _mine(db, call, body.to)
    now = utcnow()
    if call.status != "live" or not me or not calls._alive(me, now) or not to or not calls._alive(to, now):
        raise err(409, "not_on_call", "That person is not on the call any more.")
    db.add(CallSignal(call_id=call.id, from_user=c.user.id, to_user=body.to, kind=body.kind, payload=body.payload, created_at=now))
    db.commit()
    return {"ok": True}


class StateIn(BaseModel):
    mic: bool = True
    cam: bool = False
    hand: bool = False
    share: bool | None = None   # screen sharing: left out = leave it as it is


@router.post("/{cid}/state")
def state(cid: str, body: StateIn, c: Ctx = Depends(meet_ctx), db: Session = Depends(get_db)):
    c.need_call()
    call = _call(db, c, cid, lock=body.share is True)   # starting a share is checked under a lock, so two people cannot both start at once
    me = _mine(db, call, c.user.id)
    if me and me.joined_at and me.left_at is None:
        old = me.state or {}
        was = bool(old.get("hand"))
        st = {"mic": body.mic, "cam": body.cam, "hand": body.hand}
        if body.hand:   # the order hands went up in: keep the time of the first raise
            st["handAt"] = old.get("handAt") if was else calls.ms(utcnow())
        if old.get("share"):
            st["share"], st["shareAt"] = True, old.get("shareAt")
        me.state = st
        now = utcnow()
        if body.share is True and not st.get("share"):
            if call.status != "live":
                raise err(409, "not_live", "This call is not running.")
            busy = next((p for p in calls.present_of(db, call, now) if p.user_id != c.user.id and (p.state or {}).get("share")), None)
            if busy:
                db.rollback()
                raise err(409, "share_busy", f"{busy.name} is already sharing their screen. They need to stop first.")
            me.state = {**st, "share": True, "shareAt": calls.ms(now)}
            calls.note(db, call, None, "Aiki", f"{me.name} started sharing their screen.")
        elif body.share is False:
            calls.share_end(db, call, me, now)
        db.commit()
    return {"ok": True}


class StopShareIn(BaseModel):
    uid: str = Field(max_length=32)


@router.post("/{cid}/stop-share")
def stop_share(cid: str, body: StopShareIn, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """The host or an admin can stop someone else's screen share."""
    c.need("member")
    call = _call(db, c, cid, lock=True)
    if not _is_host(c, call):
        raise err(403, "host_only", "Only the host or an admin can stop someone else's screen share.")
    p = _mine(db, call, body.uid)
    if p and p.joined_at and p.left_at is None and (p.state or {}).get("share"):
        calls.share_end(db, call, p, utcnow(), f"by {calls.name_of(c.user)}")
        db.commit()
    return {"ok": True}


@router.get("/{cid}/calendar.ics")
def calendar_file(cid: str, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """A calendar file for a meeting (Google Calendar, Apple, Outlook can all import it). No Google permission is involved."""
    c.need("member")
    call = _call(db, c, cid)
    from fastapi.responses import Response
    return Response(calls.ics(call, get_settings().base_url), media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="meeting.ics"', "Cache-Control": "no-store"})


class LowerIn(BaseModel):
    uid: str = Field(max_length=32)


@router.post("/{cid}/lower-hand")
def lower_hand(cid: str, body: LowerIn, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """The host or an admin can put someone's hand down (once they have been called on)."""
    c.need("member")
    call = _call(db, c, cid)
    if not _is_host(c, call):
        raise err(403, "host_only", "Only the host or an admin can lower someone else's hand.")
    p = _mine(db, call, body.uid)
    if p and p.joined_at and p.left_at is None and (p.state or {}).get("hand"):
        p.state = {**p.state, "hand": False, "handAt": None}
        db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ chat and reactions during a call
class MsgIn(BaseModel):
    body: str = Field(min_length=1, max_length=1000)
    cid: str | None = Field(default=None, max_length=40)


@router.post("/{cid}/messages")
def send_message(cid: str, body: MsgIn, request: Request, c: Ctx = Depends(meet_ctx), db: Session = Depends(get_db)):
    c.need_call()
    ratelimit.limit(request, "call_msg", 90, 60, c.user.id)
    call = _call(db, c, cid)
    me = _mine(db, call, c.user.id)
    if call.status != "live" or not me or not calls._alive(me, utcnow()):
        raise err(409, "not_on_call", "You can only chat while you are on the call.")
    text = body.body.strip()
    if not text:
        raise err(422, "empty", "Write something first.")
    if body.cid:
        again = db.scalar(select(CallMessage).where(CallMessage.call_id == call.id, CallMessage.author_id == c.user.id, CallMessage.cid == body.cid))
        if again:
            return {"message": calls.message_out(again)}
    m = CallMessage(call_id=call.id, author_id=c.user.id, author_name=talk.display(c.user), body=text, cid=body.cid, at=utcnow())
    db.add(m)
    try:
        db.commit()
    except IntegrityError:   # the same message sent twice at once
        db.rollback()
        m = db.scalar(select(CallMessage).where(CallMessage.call_id == call.id, CallMessage.author_id == c.user.id, CallMessage.cid == body.cid))
        if not m:
            raise
    return {"message": calls.message_out(m)}


class ReactIn(BaseModel):
    emoji: str = Field(max_length=16)


@router.post("/{cid}/react")
def react(cid: str, body: ReactIn, request: Request, c: Ctx = Depends(meet_ctx), db: Session = Depends(get_db)):
    c.need_call()
    ratelimit.limit(request, "call_react", 40, 30, c.user.id)
    if body.emoji not in calls.REACTIONS:
        raise err(422, "bad_emoji", "That reaction is not available.")
    call = _call(db, c, cid)
    me = _mine(db, call, c.user.id)
    now = utcnow()
    if call.status != "live" or not me or not calls._alive(me, now):
        raise err(409, "not_on_call", "You can only react while you are on the call.")
    db.execute(delete(CallReaction).where(CallReaction.call_id == call.id, CallReaction.at < now - timedelta(minutes=2)))
    r = CallReaction(call_id=call.id, user_id=c.user.id, emoji=body.emoji, at=now)
    db.add(r)
    db.commit()
    return {"ok": True, "id": r.id}


# ------------------------------------------------------------------ notes
class NoteIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


@router.post("/{cid}/notes")
def add_note(cid: str, body: NoteIn, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    ratelimit.limit(request, "call_note", 90, 60, c.user.id)
    call = _call(db, c, cid)
    if call.status == "cancelled":
        raise err(409, "cancelled", "This meeting was cancelled.")
    text = body.body.strip()
    if not text:
        raise err(422, "empty", "Write something first.")
    n = calls.note(db, call, c.user.id, talk.display(c.user), text)
    db.flush()
    out = {"id": n.id, "by": n.author_id, "name": n.author_name, "body": n.body, "at": calls.ms(n.at)}
    db.commit()
    return {"note": out}


# ------------------------------------------------------------------ recordings
class RecIn(BaseModel):
    mime: str = Field(default="video/webm", max_length=60)


@router.post("/{cid}/recordings")
def start_recording(cid: str, body: RecIn, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    if not get_settings().call_recordings:
        raise err(403, "recording_off", "Recording calls is switched off for this Aiki.")
    ratelimit.limit(request, "call_rec", 20, 3600, c.user.id)
    call = _call(db, c, cid, lock=True)
    me = _mine(db, call, c.user.id)
    if call.status != "live" or not me or not calls._alive(me, utcnow()):
        raise err(409, "not_on_call", "You can only record a call you are on.")
    if call.recording_id:
        raise err(409, "already_recording", "This call is already being recorded.")
    mime = body.mime if re.fullmatch(r"(video|audio)/(webm|mp4|ogg)(;.*)?", body.mime) else "video/webm"
    rec = CallRecording(call_id=call.id, workspace_id=c.ws.id, started_by=c.user.id, started_by_name=talk.display(c.user), mime=mime.split(";")[0],
                        parts=0, size=0, seconds=0, started_at=utcnow(), deleted_by_name="")
    db.add(rec)
    db.flush()
    call.recording_id = rec.id
    calls.note(db, call, c.user.id, talk.display(c.user), "Started recording this call. Everyone on the call was shown a recording notice.")
    store.next_change(db, c.ws.id)
    db.commit()
    return {"recording": calls.recording_out(rec), "maxMb": get_settings().call_recording_max_mb}


@router.put("/{cid}/recordings/{rid}/{n}")
async def put_piece(cid: str, rid: str, n: int, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    ratelimit.limit(request, "call_rec_piece", 600, 3600, c.user.id)
    call = _call(db, c, cid)
    rec = db.get(CallRecording, rid)
    if not rec or rec.call_id != call.id or rec.deleted_at:
        raise err(404, "not_found", "That recording was not found.")
    if rec.started_by != c.user.id or rec.finished_at is not None:
        raise err(403, "not_yours", "Only the person who is recording can add to it.")
    if n < rec.parts:
        return {"ok": True, "parts": rec.parts}  # a retry of a piece that was already kept
    if n != rec.parts:
        raise err(409, "out_of_order", "A piece of the recording went missing. Stop the recording and start again.")
    data = bytearray()
    async for part in request.stream():
        data += part
        if len(data) > MAX_PIECE:
            raise err(413, "piece_too_big", "That piece of the recording is too large.")
    if not data:
        raise err(422, "empty", "That piece was empty.")
    cap = get_settings().call_recording_max_mb * 1024 * 1024
    if rec.size + len(data) > cap:
        raise err(413, "recording_full", f"The recording reached its {get_settings().call_recording_max_mb} MB limit and has been kept up to here.")
    await run_in_threadpool(get_storage().put, calls.rec_key(call, rec.id, n), bytes(data))
    rec.parts = n + 1
    rec.size += len(data)
    db.commit()
    return {"ok": True, "parts": rec.parts}


class StopIn(BaseModel):
    seconds: int = Field(default=0, ge=0, le=86400)


@router.post("/{cid}/recordings/{rid}/stop")
def stop_recording(cid: str, rid: str, body: StopIn, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    call = _call(db, c, cid, lock=True)
    rec = db.get(CallRecording, rid)
    if not rec or rec.call_id != call.id:
        raise err(404, "not_found", "That recording was not found.")
    if rec.started_by != c.user.id and not _is_host(c, call):
        raise err(403, "not_yours", "Only the person who is recording, the host or an admin can stop it.")
    if rec.finished_at is None:
        rec.seconds = body.seconds or max(0, int((utcnow() - rec.started_at).total_seconds()))
        calls.finish_recording(db, call, rec, f"stopped by {talk.display(c.user)}")
        store.next_change(db, c.ws.id)
    db.commit()
    return {"recording": calls.recording_out(rec)}


@router.get("/{cid}/recordings/{rid}/file")
def recording_file(cid: str, rid: str, download: int = 0, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    call = _call(db, c, cid)
    rec = db.get(CallRecording, rid)
    if not rec or rec.call_id != call.id or rec.deleted_at or not rec.parts:
        raise err(404, "not_found", "That recording was not found, or it was deleted.")
    keys = [calls.rec_key(call, rec.id, i) for i in range(rec.parts)]
    st = get_storage()
    day = (call.started_at or call.created_at).strftime("%Y-%m-%d")
    name = re.sub(r"[^A-Za-z0-9 _.-]+", "", (call.title or "call")).strip().replace(" ", "-")[:50] or "call"
    ext = "mp4" if rec.mime.endswith("mp4") else "ogg" if rec.mime.endswith("ogg") else "webm"

    def gen():
        for k in keys:
            yield st.get(k)

    return StreamingResponse(gen(), media_type=rec.mime, headers={
        "Content-Disposition": f'{"attachment" if download else "inline"}; filename="{name}-{day}.{ext}"', "Cache-Control": "private, no-store"})


@router.delete("/{cid}/recordings/{rid}")
def delete_recording(cid: str, rid: str, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("admin")
    call = _call(db, c, cid, lock=True)
    rec = db.get(CallRecording, rid)
    if not rec or rec.call_id != call.id:
        raise err(404, "not_found", "That recording was not found.")
    if rec.deleted_at is None:
        if rec.finished_at is None:
            raise err(409, "still_recording", "Stop the recording before deleting it.")
        calls.delete_recording_files(call, rec)
        rec.deleted_at = utcnow()
        rec.deleted_by_name = talk.display(c.user)
        calls.note(db, call, c.user.id, talk.display(c.user), "Deleted a recording of this call. The call itself and its record stay.")
        store.next_change(db, c.ws.id)
    db.commit()
    return {"recording": calls.recording_out(rec)}
