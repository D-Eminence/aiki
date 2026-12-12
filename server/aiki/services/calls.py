"""Calls and meetings: who is on a call, the permanent record of it, and the messages browsers pass to connect.

Audio and video travel straight between the people on the call (WebRTC); this server only introduces them (signals), keeps track of who
is present, and writes the record. The record is the point: every call keeps its people with when they joined and left and for how
long, its notes (added one at a time, never changed), and any recording someone chose to make. Nobody can delete a call.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import time
from datetime import datetime, timedelta
from urllib.parse import quote

import httpx
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Call, CallMessage, CallNote, CallPerson, CallReaction, CallRecording, CallSignal, User, Workspace, utcnow
from . import store, talk
from .storage import get_storage

REACTIONS = ("👍", "👏", "❤️", "😂", "😮", "🎉", "🙏", "🔥")  # the only emoji that can be sent as a reaction
PRESENT_FOR = 45  # seconds without a sign of life before someone counts as having left (a slow or patchy connection can go quiet for a while)
AWAY_FOR = 1800    # seconds. Someone whose phone locked or who switched to another app said so ("away"). The call goes on for them: their sound keeps
                   # playing and, while anyone else is still connected to them, they stay on it for as long as that lasts (see vouch). Only when nobody is
                   # connected to them any more and they are silent does this much time run out. Leaving, or being removed by the host, is always immediate.


def ms(t: datetime | None) -> int | None:
    return int(t.timestamp() * 1000) if t else None


def name_of(u: User) -> str:
    return talk.display(u)


# ------------------------------------------------------------------ connecting
log = logging.getLogger("aiki.calls")
_CF: dict = {"at": 0.0, "servers": None, "retry": 0.0}
CF_TTL = 86400          # how long a Cloudflare login lasts
CF_REUSE = 6 * 3600     # one login is shared by everyone for this long, so Cloudflare is asked about four times a day, not once per call


def cloudflare_on() -> bool:
    s = get_settings()
    return bool(s.call_cloudflare_turn_key_id.strip() and s.call_cloudflare_turn_secret.strip())


def relay_on() -> bool:
    """Is there a relay server for people whose network blocks direct calls?"""
    s = get_settings()
    return cloudflare_on() or bool([u for u in s.call_turn_urls.split(",") if u.strip()])


def cloudflare_ice() -> list[dict]:
    """Short-lived relay logins from Cloudflare (called only for signed-in people who are joining a call). [] when not set up or when Cloudflare cannot be reached."""
    if not cloudflare_on():
        return []
    now = time.time()
    fresh = _CF["servers"] and now - _CF["at"] < CF_TTL - 900
    if fresh and now - _CF["at"] < CF_REUSE:
        return _CF["servers"]
    if now < _CF["retry"]:
        return _CF["servers"] if fresh else []
    s = get_settings()
    try:
        r = httpx.post(f"https://rtc.live.cloudflare.com/v1/turn/keys/{quote(s.call_cloudflare_turn_key_id.strip(), safe='')}/credentials/generate-ice-servers",
                       headers={"Authorization": f"Bearer {s.call_cloudflare_turn_secret.strip()}"}, json={"ttl": CF_TTL}, timeout=4.0)
        r.raise_for_status()
        servers = [{k: x[k] for k in ("urls", "username", "credential") if k in x} for x in (r.json().get("iceServers") or []) if isinstance(x, dict) and x.get("urls")]
        if not any(x.get("username") and x.get("credential") for x in servers):
            raise ValueError("no relay login in the answer")
        _CF.update(at=now, servers=servers, retry=0.0)
        return servers
    except Exception as e:   # never log the secret or the answer
        log.warning("Cloudflare relay logins could not be fetched (%s); falling back", type(e).__name__)
        _CF["retry"] = now + 60
        return _CF["servers"] if fresh else []


def ice_servers(uid: str) -> list[dict]:
    s = get_settings()
    out: list[dict] = []
    stun = [u.strip() for u in s.call_stun_urls.split(",") if u.strip()]
    if stun:
        out.append({"urls": stun})
    cf = cloudflare_ice()
    if cf:
        return out + cf
    turn = [u.strip() for u in s.call_turn_urls.split(",") if u.strip()]
    if turn and s.call_turn_secret:
        user = f"{int(time.time()) + 86400}:{uid}"
        cred = base64.b64encode(hmac.new(s.call_turn_secret.encode(), user.encode(), hashlib.sha1).digest()).decode()
        out.append({"urls": turn, "username": user, "credential": cred})
    elif turn and s.call_turn_username:
        out.append({"urls": turn, "username": s.call_turn_username, "credential": s.call_turn_credential})
    return out


# ------------------------------------------------------------------ who may see a call
def visible_ids(db: Session, ws: Workspace, uid: str) -> tuple[set[str], set[str]]:
    rooms = {r.id for r in talk.visible_rooms(db, ws, uid)}
    mine = set(db.execute(select(CallPerson.call_id).where(CallPerson.user_id == uid)).scalars())
    return rooms, mine


def is_visible(db: Session, ws: Workspace, uid: str, call: Call) -> bool:
    if call.workspace_id != ws.id:
        return False
    if call.room_id:
        return talk.room_for(db, ws, uid, call.room_id) is not None
    return call.created_by == uid or db.get(CallPerson, (call.id, uid)) is not None


def get_for(db: Session, ws: Workspace, uid: str, cid: str, *, lock: bool = False) -> Call | None:
    c = db.get(Call, cid, with_for_update=lock)
    return c if c and is_visible(db, ws, uid, c) else None


# ------------------------------------------------------------------ presence
def _alive(p: CallPerson, now: datetime) -> bool:
    if p.joined_at is None or p.left_at is not None or p.last_seen_at is None:
        return False
    gap = (now - p.last_seen_at).total_seconds()
    return gap <= PRESENT_FOR or (gap <= AWAY_FOR and bool((p.state or {}).get("away")))


VOUCH_EVERY = 10   # seconds. How often the people connected to someone need to refresh their sign of life


def vouch(db: Session, call: Call, by: str, uids: list[str], now: datetime) -> bool:
    """A browser reports which other people it is connected to right now, sound and picture going straight between the two devices. That is a better
    sign that someone is still on the call than their own page being active: a phone with a locked screen cannot run the page, but the call
    carries on. Only people still on the call are refreshed (nobody who left or was removed comes back this way). True if anything changed."""
    want = {u for u in uids if u and u != by}
    if not want:
        return False
    changed = False
    for p in people_of(db, call):
        if p.user_id in want and p.joined_at is not None and p.left_at is None and (p.last_seen_at is None or (now - p.last_seen_at).total_seconds() >= VOUCH_EVERY):
            p.last_seen_at = now
            changed = True
    return changed


def people_of(db: Session, call: Call) -> list[CallPerson]:
    return list(db.execute(select(CallPerson).where(CallPerson.call_id == call.id).order_by(CallPerson.first_joined_at.is_(None), CallPerson.first_joined_at,
                                                                                         CallPerson.name)).scalars())


def present_of(db: Session, call: Call, now: datetime | None = None) -> list[CallPerson]:
    now = now or utcnow()
    return [p for p in people_of(db, call) if _alive(p, now)]


def _close_visit(p: CallPerson, at: datetime, db: Session | None = None, call: Call | None = None) -> None:
    if p.joined_at and p.left_at is None:
        if db is not None and call is not None:
            share_end(db, call, p, at, "when they left")
        p.seconds += max(0, int((at - p.joined_at).total_seconds()))
        p.left_at = at


def share_end(db: Session, call: Call, p: CallPerson, at: datetime, how: str = "") -> None:
    """Records that a screen share ended (who, how long, and why when it was not their own choice) and clears it from the person's state."""
    st = p.state or {}
    if not st.get("share"):
        return
    began = st.get("shareAt")
    secs = max(0, int((ms(at) - began) / 1000)) if began else 0
    took = f" after {secs // 60} min {secs % 60} s" if secs >= 60 else f" after {secs} s"
    p.state = {**st, "share": False, "shareAt": None}
    note(db, call, None, "Aiki", f"{p.name} stopped sharing their screen{took}{(' ' + how) if how else ''}.")


def reconcile(db: Session, ws: Workspace, call: Call) -> None:
    """Someone whose browser vanished (no sign of life for a while) is recorded as having left when they were last seen. A live call
    with nobody left on it ends. Called whenever a call is looked at, so the record is right without a background job."""
    if call.status != "live":
        return
    now = utcnow()
    changed = False
    for p in people_of(db, call):
        if p.joined_at and p.left_at is None and not _alive(p, now):
            _close_visit(p, p.last_seen_at or now, db, call)
            changed = True
    rid = call.recording_id
    if rid:
        rec = db.get(CallRecording, rid)
        if rec and rec.started_by and not any(p.user_id == rec.started_by and _alive(p, now) for p in people_of(db, call)):
            finish_recording(db, call, rec, "the person recording left", now)
            changed = True
    if not any(_alive(p, now) for p in people_of(db, call)):
        finish_call(db, ws, call, "everyone left", now)
        changed = True
    if changed:
        store.next_change(db, ws.id)


def finish_call(db: Session, ws: Workspace, call: Call, by: str, now: datetime | None = None) -> None:
    now = now or utcnow()
    for p in people_of(db, call):
        _close_visit(p, p.last_seen_at if (p.last_seen_at and p.last_seen_at < now and not _alive(p, now)) else now, db, call)
    if call.recording_id:
        rec = db.get(CallRecording, call.recording_id)
        if rec:
            finish_recording(db, call, rec, "the call ended", now)
    call.status = "ended"
    call.ended_at = now
    call.ended_by = by
    db.execute(delete(CallSignal).where(CallSignal.call_id == call.id))
    db.execute(delete(CallReaction).where(CallReaction.call_id == call.id))
    mins = max(0, int(((call.ended_at - (call.started_at or call.created_at)).total_seconds() + 30) // 60))
    if call.room_id:
        room = db.get(talk.Room, call.room_id)
        if room:
            n = sum(1 for p in people_of(db, call) if p.joins)
            talk.add_post(db, ws, room, None, f"{'Video' if call.kind == 'video' else 'Audio'} call ended after {mins} min with {n} {'person' if n == 1 else 'people'}.",
                          kind="call", call_id=call.id)


def finish_recording(db: Session, call: Call, rec: CallRecording, why: str, now: datetime | None = None) -> None:
    now = now or utcnow()
    if rec.finished_at is None:
        rec.finished_at = now
        rec.seconds = rec.seconds or max(0, int((now - rec.started_at).total_seconds()))
        note(db, call, None, "Aiki", f"The recording stopped ({why}). It ran for {rec.seconds // 60} min {rec.seconds % 60} s.")
    if call.recording_id == rec.id:
        call.recording_id = None


def note(db: Session, call: Call, author_id: str | None, author_name: str, body: str) -> CallNote:
    n = CallNote(call_id=call.id, author_id=author_id, author_name=author_name, body=body, at=utcnow())
    db.add(n)
    return n


# ------------------------------------------------------------------ starting, joining, leaving
def start_now(db: Session, ws: Workspace, call: Call, now: datetime | None = None) -> None:
    now = now or utcnow()
    call.status = "live"
    call.started_at = now
    if call.room_id:
        room = db.get(talk.Room, call.room_id)
        author = db.get(User, call.created_by) if call.created_by else None
        if room:
            talk.add_post(db, ws, room, author, f"started a {'video' if call.kind == 'video' else 'audio'} call", kind="call", call_id=call.id)


def join(db: Session, ws: Workspace, user: User, call: Call, sid: str) -> list[CallPerson]:
    """Puts the person on the call and returns who else is on it. Raises ValueError("full") when it is full."""
    now = utcnow()
    reconcile(db, ws, call)
    if call.status in ("ended", "cancelled"):
        raise ValueError(call.status)
    others = [p for p in present_of(db, call, now) if p.user_id != user.id]
    if len(others) + 1 > get_settings().call_max_people:
        raise ValueError("full")
    p = db.get(CallPerson, (call.id, user.id))
    if p is None:
        p = CallPerson(call_id=call.id, user_id=user.id, name=name_of(user), invited=False, seconds=0, joins=0, sid="", state={})
        db.add(p)
    elif p.joined_at and p.left_at is None:  # opened again (a reload, a second tab): the earlier visit ends where it was last seen
        _close_visit(p, p.last_seen_at or now, db, call)
    p.name = name_of(user)
    p.joined_at, p.left_at, p.last_seen_at = now, None, now
    p.first_joined_at = p.first_joined_at or now
    p.joins = (p.joins or 0) + 1
    p.sid = sid[:24]
    p.state = {"mic": True, "cam": call.kind == "video", "hand": False}
    db.execute(delete(CallSignal).where(CallSignal.call_id == call.id, or_(CallSignal.to_user == user.id, CallSignal.from_user == user.id)))
    db.flush()
    if call.status == "scheduled":
        start_now(db, ws, call, now)
    call.most_people = max(call.most_people or 0, len(others) + 1)
    store.next_change(db, ws.id)
    return others


def leave(db: Session, ws: Workspace, user: User, call: Call) -> None:
    p = db.get(CallPerson, (call.id, user.id))
    if p is None or p.left_at is not None:
        return
    now = utcnow()
    _close_visit(p, now, db, call)
    db.execute(delete(CallSignal).where(CallSignal.call_id == call.id, or_(CallSignal.to_user == user.id, CallSignal.from_user == user.id)))
    db.flush()
    if call.status == "live" and not present_of(db, call, now):
        finish_call(db, ws, call, "everyone left", now)
    elif call.recording_id:
        rec = db.get(CallRecording, call.recording_id)
        if rec and rec.started_by == user.id:
            finish_recording(db, call, rec, "the person recording left", now)
    store.next_change(db, ws.id)


# ------------------------------------------------------------------ output
def person_out(p: CallPerson, now: datetime) -> dict:
    present = _alive(p, now)
    secs = p.seconds + (max(0, int((now - p.joined_at).total_seconds())) if present and p.joined_at else 0)
    return {"uid": p.user_id, "name": p.name, "invited": p.invited, "present": present, "joins": p.joins, "seconds": secs,
            "firstJoined": ms(p.first_joined_at), "joinedAt": ms(p.joined_at), "leftAt": ms(p.left_at), "state": p.state if present else {}}


def recording_out(r: CallRecording) -> dict:
    return {"id": r.id, "by": r.started_by, "byName": r.started_by_name, "mime": r.mime, "parts": r.parts, "size": r.size, "seconds": r.seconds,
            "startedAt": ms(r.started_at), "finishedAt": ms(r.finished_at), "running": r.finished_at is None and r.deleted_at is None,
            "deleted": r.deleted_at is not None, "deletedBy": r.deleted_by_name or None, "deletedAt": ms(r.deleted_at)}


def call_out(db: Session, call: Call, uid: str, now: datetime | None = None) -> dict:
    now = now or utcnow()
    room = db.get(talk.Room, call.room_id) if call.room_id else None
    n = sum(1 for p in people_of(db, call) if _alive(p, now)) if call.status == "live" else 0
    return {"id": call.id, "kind": call.kind, "title": call.title, "agenda": call.agenda, "status": call.status,
            "roomId": call.room_id, "roomKind": room.kind if room else None, "roomName": room.name if room else None,
            "by": call.created_by, "byName": call.created_by_name, "createdAt": ms(call.created_at), "scheduledFor": ms(call.scheduled_for),
            "startedAt": ms(call.started_at), "endedAt": ms(call.ended_at), "endedBy": call.ended_by, "mostPeople": call.most_people,
            "now": n, "recording": call.recording_id, "mine": call.created_by == uid}


def message_out(m: CallMessage) -> dict:
    return {"id": m.id, "by": m.author_id, "name": m.author_name, "body": m.body, "at": ms(m.at), "cid": m.cid}


def messages_of(db: Session, call: Call, after: int = 0, limit: int = 1000) -> list[dict]:
    rows = db.execute(select(CallMessage).where(CallMessage.call_id == call.id, CallMessage.id > after).order_by(CallMessage.id).limit(limit)).scalars().all()
    return [message_out(m) for m in rows]


def detail(db: Session, call: Call, uid: str) -> dict:
    now = utcnow()
    people = [person_out(p, now) for p in people_of(db, call)]
    notes = db.execute(select(CallNote).where(CallNote.call_id == call.id).order_by(CallNote.at, CallNote.id)).scalars().all()
    recs = db.execute(select(CallRecording).where(CallRecording.call_id == call.id).order_by(CallRecording.started_at)).scalars().all()
    return {"call": call_out(db, call, uid, now), "people": people,
            "notes": [{"id": n.id, "by": n.author_id, "name": n.author_name, "body": n.body, "at": ms(n.at)} for n in notes],
            "recordings": [recording_out(r) for r in recs], "messages": messages_of(db, call)}


def meta_for(db: Session, ws: Workspace, user: User, role: str) -> dict:
    """What travels with every sync: calls going on now that this person may join, meetings about to start (the next 15 minutes), and
    the meetings coming up in the next 24 hours, which the Home screen counts down to."""
    if not get_settings().calls:
        return {"live": [], "soon": [], "upcoming": []}
    now = utcnow()
    soon_to = now + timedelta(minutes=15)
    day_to = now + timedelta(hours=24)
    cand = db.execute(select(Call).where(Call.workspace_id == ws.id, or_(Call.status == "live", (Call.status == "scheduled") & (Call.scheduled_for <= day_to)))
                      .order_by(Call.created_at.desc()).limit(40)).scalars().all()
    if not cand:
        return {"live": [], "soon": [], "upcoming": []}
    rooms, mine = visible_ids(db, ws, user.id)
    live, soon, upcoming = [], [], []
    for c in cand:
        ok = (c.room_id in rooms) if c.room_id else (c.created_by == user.id or c.id in mine)
        if not ok:
            continue
        if c.status == "live":
            ps = people_of(db, c)
            n = sum(1 for p in ps if _alive(p, now))
            if n == 0:
                continue  # nobody is on it any more; the record is tidied up the next time someone opens it
            me = next((p for p in ps if p.user_id == user.id), None)
            live.append({"id": c.id, "title": c.title, "kind": c.kind, "by": c.created_by, "byName": c.created_by_name, "roomId": c.room_id, "n": n,
                         "on": bool(me and _alive(me, now))})
        else:
            row = {"id": c.id, "title": c.title, "kind": c.kind, "at": ms(c.scheduled_for), "byName": c.created_by_name}
            if c.scheduled_for <= soon_to:
                soon.append(row)
            if c.scheduled_for >= now - timedelta(minutes=30):  # a meeting nobody started is not "coming up" half an hour after its time
                upcoming.append(row)
    upcoming.sort(key=lambda r: r["at"])
    return {"live": live[:8], "soon": soon[:5], "upcoming": upcoming[:8]}


# ------------------------------------------------------------------ recordings
def rec_key(call: Call, rid: str, n: int) -> str:
    return f"calls/{call.workspace_id}/{call.id}/{rid}/{n:05d}"


def delete_recording_files(call: Call, rec: CallRecording) -> None:
    st = get_storage()
    for n in range(rec.parts):
        try:
            st.delete(rec_key(call, rec.id, n))
        except Exception:  # noqa: BLE001
            pass


def purge_old_signals(db: Session, call: Call) -> None:
    db.execute(delete(CallSignal).where(CallSignal.call_id == call.id, CallSignal.created_at < utcnow() - timedelta(minutes=5)))


def briefs(db: Session, ids: list[str]) -> dict[str, list[dict]]:
    """Who took part in each call, for the history list (one query for all of them)."""
    out: dict[str, list[dict]] = {}
    if not ids:
        return out
    for p in db.execute(select(CallPerson).where(CallPerson.call_id.in_(ids)).order_by(CallPerson.first_joined_at.is_(None), CallPerson.first_joined_at)).scalars():
        if p.joins or p.invited:
            out.setdefault(p.call_id, []).append({"uid": p.user_id, "name": p.name, "joined": bool(p.joins), "seconds": p.seconds})
    return out


# ------------------------------------------------------------------ a calendar file for a meeting
MEETING_MINUTES = 30   # Aiki does not ask how long a meeting is, so the calendar entry is half an hour; people can change it in their calendar


def _ics_text(v: str) -> str:
    return (v or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\\n")


def _ics_fold(line: str) -> list[str]:
    """Lines are limited to 75 bytes; a longer one continues on the next line after a space."""
    raw, out = line.encode("utf-8"), []
    while len(raw) > 75:
        cut = 75
        while cut > 0 and (raw[cut] & 0xC0) == 0x80:   # never split inside a character
            cut -= 1
        out.append(raw[:cut].decode("utf-8")); raw = b" " + raw[cut:]
    out.append(raw.decode("utf-8"))
    return out


def ics(call: Call, base_url: str) -> str:
    start = call.scheduled_for or call.started_at or call.created_at
    end = start + timedelta(minutes=MEETING_MINUTES)
    fmt = lambda d: d.strftime("%Y%m%dT%H%M%SZ")  # noqa: E731
    link = f"{(base_url or '').rstrip('/')}/?app=1#/call/{call.id}"
    desc = ((call.agenda or "").strip() + "\n\n" if (call.agenda or "").strip() else "") + f"Join in Aiki: {link}"
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Aiki//Meetings//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH", "BEGIN:VEVENT",
             f"UID:{call.id}@aiki", f"DTSTAMP:{fmt(utcnow())}", f"DTSTART:{fmt(start)}", f"DTEND:{fmt(end)}",
             f"SUMMARY:{_ics_text(call.title or 'Aiki meeting')}", f"DESCRIPTION:{_ics_text(desc)}", f"LOCATION:{_ics_text(link)}", f"URL:{link}",
             f"STATUS:{'CANCELLED' if call.status == 'cancelled' else 'CONFIRMED'}", "END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(x for l in lines for x in _ics_fold(l)) + "\r\n"
