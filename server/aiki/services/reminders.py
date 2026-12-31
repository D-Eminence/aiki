"""Reminders: notifications that come from time passing, not from something that just happened.

The scheduler calls run() on every tick. For each person who turned push on it looks at what is waiting and sends, at most once each:

- a morning summary (about 8:00 their time): to-dos due today, overdue work, work waiting for their review, unread chat, Inbox items, meetings today;
- an afternoon nudge (about 15:00) when work due today, overdue, or waiting for review is still open;
- a reminder about an application's deadline a week, three days and one day before, and on the day;
- a heads-up an hour before a meeting they are invited to, and again 10 minutes before;
- a reminder about chat messages that have stayed unread for 10 minutes (at most one per hour, many rooms in one message).

Every reminder is recorded in push_sent first, so two servers, a late tick or a retry never send the same one twice. A person can switch all of
them off, or each kind (notif.remind, remindDigest, remindWork, remindApply, remindMeet, remindChat), and quiet hours still apply (see push.notify).
Nothing here sends email or reaches anyone who did not turn push on.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import session_scope
from ..models import Call, CallPerson, Entity, Membership, PushSent, PushSubscription, Room, RoomMember, RoomPost, User, Workspace, utcnow
from . import access, push, talk

log = logging.getLogger("aiki.remind")

MORNING = (8, 11)            # the summary goes out once, any time in these local hours
AFTERNOON = (15, 18)
CHAT_AFTER = timedelta(minutes=10)
CHAT_WINDOW = timedelta(hours=24)
MIN_GAP = 45.0               # seconds between two passes in one process (the scheduler ticks more often than that)
MAX_USERS = 2000
OPEN = ("todo", "progress", "blocked")
_last = 0.0


def _opted(user: User, kind: str) -> bool:
    n = (user.prefs or {}).get("notif") or {}
    return n.get("push") is not False and n.get("remind") is not False and n.get(kind) is not False


def _claim(db: Session, uid: str, key: str) -> bool:
    """True the first time a reminder is claimed for this person, False after that."""
    sp = db.begin_nested()
    try:
        db.add(PushSent(user_id=uid, key=key[:120], at=utcnow()))
        db.flush()
        sp.commit()
        return True
    except IntegrityError:
        sp.rollback()
        return False


def _zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "Africa/Lagos")
    except Exception:  # noqa: BLE001
        return ZoneInfo("Africa/Lagos")


def _first(u: User) -> str:
    return (talk.display(u).split() or ["there"])[0][:30]


def _plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


# ---------------------------------------------------------------------------- what is waiting for one person
def workload(db: Session, uid: str, wids: list[str], today: str) -> dict:
    """Open to-dos given to this person that are due today or late, and work they gave to others that waits for their review."""
    out = {"today": 0, "late": 0, "review": 0, "first": ""}
    if not wids:
        return out
    rows = db.execute(select(Entity.data).where(Entity.workspace_id.in_(wids), Entity.kind == "todo", Entity.deleted.is_(False),
                                                 Entity.data["status"].as_string().in_(OPEN + ("review",)))).scalars().all()
    for d in rows:
        d = d or {}
        st, due = d.get("status"), str(d.get("due") or "")
        a, by = d.get("assignee") or {}, d.get("assignedBy") or {}
        if st == "review":
            if by.get("type") == "person" and by.get("id") == uid and a.get("id") != uid:
                out["review"] += 1
        elif a.get("type") == "person" and a.get("id") == uid and not d.get("everyone"):
            if due and due < today:
                out["late"] += 1
            elif due == today:
                out["today"] += 1
            else:
                continue
            out["first"] = out["first"] or str(d.get("title") or "")[:60]
    return out


def unread_chats(db: Session, uid: str, wids: list[str]) -> int:
    n = 0
    for wid in wids:
        ws = db.get(Workspace, wid)
        if not ws:
            continue
        ids = [r.id for r in talk.visible_rooms(db, ws, uid, with_archived=False)]
        n += sum(talk.unread_by_room(db, ws, uid, ids).values())
    return n


def inbox_unread(db: Session, uid: str, wids: list[str]) -> int:
    if not wids:
        return 0
    return db.scalar(select(func.count()).select_from(Entity).where(Entity.workspace_id.in_(wids), Entity.kind == "inbox", Entity.owner_id == uid,
                                                                    Entity.deleted.is_(False), Entity.data["unread"].as_boolean().is_(True))) or 0


def meetings_today(db: Session, uid: str, now: datetime, end: datetime) -> list[Call]:
    mine = select(CallPerson.call_id).where(CallPerson.user_id == uid, CallPerson.invited.is_(True))
    rooms = select(RoomMember.room_id).where(RoomMember.user_id == uid)
    return list(db.scalars(select(Call).where(Call.status == "scheduled", Call.scheduled_for > now, Call.scheduled_for <= end,
                                              or_(Call.id.in_(mine), Call.created_by == uid, Call.room_id.in_(rooms))).order_by(Call.scheduled_for)))


# ---------------------------------------------------------------------------- the passes
def _meeting_pass(db: Session, users: dict[str, User], now: datetime, out: list) -> None:
    calls = db.scalars(select(Call).where(Call.status == "scheduled", Call.scheduled_for > now, Call.scheduled_for <= now + timedelta(minutes=62))).all()
    for call in calls:
        left = (call.scheduled_for - now).total_seconds() / 60
        stage = "meet10" if left <= 11 else ("meet60" if call.created_at and call.created_at <= call.scheduled_for - timedelta(minutes=70) else None)
        if not stage:
            continue
        ids = [p for p in db.scalars(select(CallPerson.user_id).where(CallPerson.call_id == call.id, CallPerson.invited.is_(True))) if not p.startswith("g_")]
        if call.room_id:
            ids += list(db.scalars(select(RoomMember.user_id).where(RoomMember.room_id == call.room_id)))
        host = call.created_by
        if host:
            ids.append(host)
        for uid in dict.fromkeys(ids):
            u = users.get(uid)
            if not u or not _opted(u, "remindMeet"):
                continue
            if stage == "meet10":
                _claim(db, uid, f"meet60:{call.id}")           # the earlier heads-up is no longer needed
            if not _claim(db, uid, f"{stage}:{call.id}"):
                continue
            at = call.scheduled_for.astimezone(_zone(u.tz)).strftime("%H:%M")
            name = call.title or "Meeting"
            title = f"{name} starts in {int(max(1, round(left)))} minutes" if stage == "meet10" else f"{name} is in an hour"
            out.append((uid, title, f"At {at}. Tap to open it" + (" and join." if stage == "meet10" else "."), f"/?app=1#/call/{call.id}", f"meet-{call.id}", stage == "meet10"))


def _daily_pass(db: Session, users: dict[str, User], member: dict[str, list[str]], now: datetime, out: list) -> None:
    window: list[tuple[User, datetime, str]] = []
    for uid, u in users.items():
        loc = now.astimezone(_zone(u.tz))
        if MORNING[0] <= loc.hour < MORNING[1] or AFTERNOON[0] <= loc.hour < AFTERNOON[1]:
            window.append((u, loc, loc.date().isoformat()))
    if not window:
        return
    have = {(r[0], r[1]) for r in db.execute(select(PushSent.user_id, PushSent.key).where(PushSent.user_id.in_([w[0].id for w in window]),
                                                                                           PushSent.at > now - timedelta(days=2),
                                                                                           or_(PushSent.key.like("digest:%"), PushSent.key.like("nudge:%")))).all()}
    for u, loc, day in window:
        morning = MORNING[0] <= loc.hour < MORNING[1]
        kind = "digest" if morning else "nudge"
        if (u.id, f"{kind}:{day}") in have or not _opted(u, "remindDigest" if morning else "remindWork"):
            continue
        wids = member.get(u.id, [])
        work = workload(db, u.id, wids, day)
        parts = []
        if work["today"]:
            parts.append(f"{_plural(work['today'], 'to-do')} due today")
        if work["late"]:
            parts.append(f"{work['late']} overdue")
        if work["review"]:
            parts.append(f"{work['review']} waiting for your review")
        if morning:
            chats = unread_chats(db, u.id, wids)
            if chats:
                parts.append(f"{_plural(chats, 'unread message')}")
            box = inbox_unread(db, u.id, wids)
            if box:
                parts.append(f"{box} new in your Inbox")
            end = loc.replace(hour=23, minute=59, second=59).astimezone(timezone.utc)
            cs = meetings_today(db, u.id, now, end)
            if cs:
                first = cs[0]
                at = first.scheduled_for.astimezone(_zone(u.tz)).strftime("%H:%M")
                parts.append(f"{first.title or 'Meeting'} at {at}" if len(cs) == 1 else f"{len(cs)} meetings today, first at {at}")
        if not parts:
            _claim(db, u.id, f"{kind}:{day}")       # nothing to say today: do not look again until tomorrow
            continue
        if not _claim(db, u.id, f"{kind}:{day}"):
            continue
        if morning:
            out.append((u.id, f"Good morning, {_first(u)}", " · ".join(parts), "/?app=1#/today", "digest", False))
        else:
            out.append((u.id, "Still on your list", " · ".join(parts), "/?app=1#/todos", "nudge", False))


DEADLINE_DAYS = {0: "Today", 1: "Tomorrow", 3: "In 3 days", 7: "In a week"}


def _deadline_pass(db: Session, users: dict[str, User], member: dict[str, list[str]], now: datetime, out: list) -> None:
    """Application deadlines: a morning reminder a week, three days and one day before, and on the day."""
    for uid, u in users.items():
        loc = now.astimezone(_zone(u.tz))
        wids = member.get(uid, [])
        if not (MORNING[0] <= loc.hour < MORNING[1]) or not wids or not _opted(u, "remindApply"):
            continue
        rows = db.execute(select(Entity.data).where(Entity.workspace_id.in_(wids), Entity.kind == "todo", Entity.deleted.is_(False),
                                                     Entity.created_by == uid, Entity.data["application"].as_string().is_not(None),
                                                     Entity.data["status"].as_string().in_(OPEN))).scalars().all()
        soon = []
        for d in rows:
            try:
                left = (date.fromisoformat(str(d.get("due") or "")) - loc.date()).days
            except ValueError:
                continue
            if left in DEADLINE_DAYS:
                soon.append((left, str(d.get("title") or "")[:70]))
        if not soon or not _claim(db, uid, f"apps:{loc.date().isoformat()}"):
            continue
        soon.sort()
        body = " · ".join(f"{DEADLINE_DAYS[left]}: {title}" for left, title in soon[:3]) + (f" (+{len(soon) - 3} more)" if len(soon) > 3 else "")
        out.append((uid, "Application deadline" + ("s" if len(soon) > 1 else ""), body, "/?app=1#/todos", "apps-due", soon[0][0] <= 1))


def _label(db: Session, room: Room, uid: str) -> str:
    if room.kind == "channel":
        return "#" + room.name
    if room.kind == "group":
        return room.name or "a group"
    other = db.scalar(select(RoomMember.user_id).where(RoomMember.room_id == room.id, RoomMember.user_id != uid))
    u = db.get(User, other) if other else None
    return talk.display(u) if u else "a chat"


def _chat_pass(db: Session, users: dict[str, User], member: dict[str, list[str]], now: datetime, out: list) -> None:
    for uid, u in users.items():
        if not _opted(u, "remindChat"):
            continue
        hour_key = f"chatrl:{now.astimezone(_zone(u.tz)).strftime('%Y-%m-%dT%H')}"
        if db.get(PushSent, (uid, hour_key)):
            continue
        found: list[tuple[Room, int, int]] = []        # room, unread, newest unread post id
        for wid in member.get(uid, []):
            ws = db.get(Workspace, wid)
            if not ws:
                continue
            rooms = {r.id: r for r in talk.visible_rooms(db, ws, uid, with_archived=False)}
            unread = talk.unread_by_room(db, ws, uid, list(rooms))
            if not unread:
                continue
            newest = db.execute(select(RoomPost.room_id, func.max(RoomPost.id), func.max(RoomPost.created_at)).where(
                RoomPost.room_id.in_(list(unread)), RoomPost.deleted_at.is_(None), RoomPost.kind != "system", RoomPost.created_at > now - CHAT_WINDOW,
                or_(RoomPost.author_id.is_(None), RoomPost.author_id != uid)).group_by(RoomPost.room_id)).all()
            for rid, pid, at in newest:
                if at <= now - CHAT_AFTER and unread.get(rid):
                    found.append((rooms[rid], unread[rid], pid))
        fresh = [f for f in found if not db.get(PushSent, (uid, f"chat:{f[0].id}:{f[2]}"))]
        if not fresh:
            continue
        for room, _n, pid in found:
            _claim(db, uid, f"chat:{room.id}:{pid}")
        if not _claim(db, uid, hour_key):
            continue
        total = sum(f[1] for f in fresh)
        names = [_label(db, f[0], uid) for f in fresh[:2]]
        more = len(fresh) - len(names)
        where = ", ".join(names) + (f" and {more} more" if more > 0 else "")
        link = f"/?app=1#/talk/{fresh[0][0].id}" if len(fresh) == 1 else "/?app=1#/talk"
        out.append((uid, f"{_plural(total, 'unread message')}", f"In {where}", link, "chat-unread", False))


def run(now: datetime | None = None, *, force: bool = False) -> dict:
    """One pass of all the reminders. Cheap when nobody uses push. `force` skips the once-a-minute limit (tests, manual runs)."""
    global _last
    t = time.monotonic()
    if now is None and not force and t - _last < MIN_GAP:
        return {"skipped": True}
    _last = t
    now = now or utcnow()
    out: list[tuple] = []
    sent = 0
    try:
        with session_scope() as db:
            ids = list(db.scalars(select(PushSubscription.user_id).distinct().limit(MAX_USERS)))
            if not ids:
                return {"sent": 0}
            users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids), User.disabled.is_(False)))}
            users = {k: u for k, u in users.items() if _opted(u, "remind")}
            member: dict[str, list[str]] = {}
            for uid, wid in db.execute(select(Membership.user_id, Membership.workspace_id).where(Membership.user_id.in_(list(users)), Membership.suspended_at.is_(None))).all():
                member.setdefault(uid, []).append(wid)
            for step in (_meeting_pass, _daily_pass, _deadline_pass, _chat_pass):
                sp = db.begin_nested()
                try:
                    part = {_meeting_pass: "calls", _deadline_pass: "todos", _chat_pass: "talk"}.get(step)
                    mine = {k: u for k, u in users.items() if part is None or access.can(u, part)}   # no reminders about a part switched off
                    if step is _meeting_pass:
                        step(db, mine, now, out)
                    else:
                        step(db, mine, member, now, out)
                    sp.commit()
                except Exception:  # noqa: BLE001
                    sp.rollback()
                    log.exception("reminder pass %s failed", step.__name__)
            db.execute(PushSent.__table__.delete().where(PushSent.at < now - timedelta(days=3)))
    except Exception:  # noqa: BLE001
        log.exception("reminders failed")
        return {"sent": 0, "error": True}
    for uid, title, body, url, tag, urgent in out:      # after the records are saved, so a failure here can never send a reminder twice
        sent += 1 if push.notify([uid], title, body, url, tag=tag, urgent=urgent) else 0
    return {"sent": sent, "reminders": len(out)}
