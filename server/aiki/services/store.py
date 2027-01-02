"""The workspace store: entities, sync (snapshot, pull, push) and the rules around them.

The browser keeps a copy of the workspace and sends small changes ("ops") here. The server owns the truth:
it checks who may do what, assigns keys and next run times, and hands every change a number so other
devices can ask "what changed since N?".
"""
from __future__ import annotations

import copy
import json
import re
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from ..models import Connection, Entity, Membership, PolicyAck, PollVote, StoredFile, User, Workspace, new_id, utcnow
from . import access, bus
from . import penalties, plans

ROLE_RANK = {"guest": 0, "member": 1, "admin": 2, "owner": 3}
ROLE_LABEL = {"owner": "Owner", "admin": "Admin", "member": "Member", "guest": "Guest"}
LABEL_ROLE = {v: k for k, v in ROLE_LABEL.items()}

# kind -> (client collection, minimum role to write, newest-first in the client list)
KINDS: dict[str, tuple[str | None, str, bool]] = {
    "helper": ("helpers", "admin", False),
    "ability": ("customAbilities", "admin", False),
    "space": ("spaces", "admin", False),
    "todo": ("todos", "member", True),
    "folder": ("folders", "member", False),
    "file": ("files", "member", True),
    "inbox": ("inbox", "member", True),
    "routine": ("routines", "member", True),
    "chat": ("chats", "member", True),
    "msg": (None, "member", False),
    "approval": ("approvals", "member", True),
    "activity": ("activity", "member", True),
    "policy": ("policies", "admin", True),
    "poll": ("polls", "member", True),
    "doc": ("docs", "member", True),
}
PRIVATE_KINDS = {"chat", "msg", "inbox", "approval"}  # visible only to their owner
SERVER_ONLY: dict[str, set[str]] = {
    "routine": {"runs", "next", "last", "lastError", "running"},
    "file": {"size", "mime", "blob", "text", "sha", "kind_locked", "todo", "policy", "doc", "docOf"},
    "todo": {"assignedBy", "submittedAt", "firstSubmitted", "review", "doneAt", "penLate", "reworks", "application", "appStage", "appDue"},
    "policy": {"penAt", "ver", "by", "at"},
    "poll": {"by", "at"},
    "doc": {"by", "at", "ver", "history", "upAt", "upBy"},
    "approval": {"sentAt", "sentTo", "sentError"},
    "msg": set(),
}
MAX_ENTITY_BYTES = 200_000
MAX_POLL_OPTIONS = 10
ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,48}$")
PERSON_KEYS = {"assignee", "who", "from", "assignedBy"}
APPEND_FIELDS = {"comments", "log", "thread", "steps", "runs"}


class OpError(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code
        self.message = message or code


def now_ms() -> int:
    return int(time.time() * 1000)


# ---------------------------------------------------------------- person ids ("me" for the viewer)
def _walk(obj, fn):
    if isinstance(obj, dict):
        fn(obj)
        for v in obj.values():
            _walk(v, fn)
    elif isinstance(obj, list):
        for v in obj:
            _walk(v, fn)


def to_client(kind: str, data: dict, uid: str) -> dict:
    d = copy.deepcopy(data)

    def f(o: dict):
        for k in PERSON_KEYS:
            p = o.get(k)
            if isinstance(p, dict) and p.get("type") == "person" and p.get("id") == uid:
                p["id"] = "me"
        for k in ("by", "upBy"):
            if o.get(k) == uid:
                o[k] = "me"
        if kind == "activity" and o.get("helper") == uid:
            o["helper"] = "me"

    _walk(d, f)
    if kind == "space" and isinstance(d.get("members"), list):
        d["members"] = ["me" if m == uid else m for m in d["members"]]
    return d


def from_client(kind: str, data: dict, uid: str) -> dict:
    def f(o: dict):
        for k in PERSON_KEYS:
            p = o.get(k)
            if isinstance(p, dict) and p.get("type") == "person" and p.get("id") == "me":
                p["id"] = uid
        for k in ("by", "upBy"):
            if o.get(k) == "me":
                o[k] = uid
        if kind == "activity" and o.get("helper") == "me":
            o["helper"] = uid

    _walk(data, f)
    if kind == "space" and isinstance(data.get("members"), list):
        data["members"] = [uid if m == "me" else m for m in data["members"]]
    return data


# ---------------------------------------------------------------- schedule maths (port of the web app)
def _zone(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "Africa/Lagos")
    except Exception:  # noqa: BLE001
        return ZoneInfo("Africa/Lagos")


# ---------------------------------------------------------------- prayer times, for reminders that follow the sun
PRAYERS = ("fajr", "dhuhr", "asr", "maghrib", "isha")


def solar_box(s) -> dict | None:
    """A routine's {"p": prayer, "lat", "lon", "after": minutes}, or None if it is not usable."""
    if not isinstance(s, dict) or s.get("p") not in PRAYERS:
        return None
    try:
        lat, lon, after = float(s["lat"]), float(s["lon"]), int(s.get("after") or 0)
    except (KeyError, TypeError, ValueError):
        return None
    if not (-60 <= lat <= 60 and -180 <= lon <= 180):   # nearer the poles the angles below are not reached every day
        return None
    return {"p": s["p"], "lat": lat, "lon": lon, "after": max(-180, min(180, after))}


def prayer_minutes(day, lat: float, lon: float, utc_hours: float, which: str) -> float:
    """Minutes after local midnight. Egyptian method (Fajr 19.5 degrees, Isha 17.5), Asr when a shadow equals the object plus its noon shadow."""
    from math import acos, asin, atan, atan2, cos, degrees, radians, sin, tan
    d = day.toordinal() - datetime(2000, 1, 1).toordinal() - lon / 360
    g, q = radians(357.529 + 0.98560028 * d), 280.459 + 0.98564736 * d
    ecl = radians(q + 1.915 * sin(g) + 0.020 * sin(2 * g))
    tilt = radians(23.439 - 0.00000036 * d)
    ra = (degrees(atan2(cos(tilt) * sin(ecl), cos(ecl))) / 15) % 24
    eqt = ((q % 360) / 15 - ra + 12) % 24 - 12
    decl = asin(sin(tilt) * sin(ecl))
    noon = 12 + utc_hours - lon / 15 - eqt
    phi = radians(lat)

    def hours_to(altitude: float) -> float:
        x = (sin(altitude) - sin(decl) * sin(phi)) / (cos(decl) * cos(phi))
        return degrees(acos(max(-1.0, min(1.0, x)))) / 15

    if which == "fajr":
        h = noon - hours_to(radians(-19.5))
    elif which == "isha":
        h = noon + hours_to(radians(-17.5))
    elif which == "maghrib":
        h = noon + hours_to(radians(-0.833))
    elif which == "asr":
        h = noon + hours_to(atan(1 / (1 + tan(abs(phi - decl)))))
    else:
        h = noon
    return h * 60


def follow_sun(d: dict, next_ms: int):
    """A routine that follows a prayer shows the time it will really ring next."""
    if d.get("solar"):
        d["time"] = datetime.fromtimestamp(next_ms / 1000, _zone(d.get("tz"))).strftime("%H:%M")


def compute_next(r: dict, from_ms: int | None = None) -> int:
    from_ms = from_ms if from_ms is not None else now_ms()
    tz = _zone(r.get("tz"))
    try:
        hh, mm = [int(x) for x in str(r.get("time") or "09:00").split(":")[:2]]
    except ValueError:
        hh, mm = 9, 0
    start = datetime.fromtimestamp(from_ms / 1000, tz)
    freq = r.get("freq") or "weekdays"
    if freq == "hourly":
        t = start.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        while t.timestamp() * 1000 <= from_ms:
            t += timedelta(hours=1)
        return int(t.timestamp() * 1000)
    if freq == "daily":
        days = [0, 1, 2, 3, 4, 5, 6]
    elif freq == "weekdays":
        days = [1, 2, 3, 4, 5]
    else:
        days = [int(d) for d in (r.get("days") or [1]) if str(d).lstrip("-").isdigit()] or [1]
    sun = solar_box(r.get("solar"))
    for i in range(9):
        d = start.date() + timedelta(days=i)
        t = datetime(d.year, d.month, d.day, hh, mm, tzinfo=tz)
        if sun:
            offset = datetime(d.year, d.month, d.day, 12, tzinfo=tz).utcoffset().total_seconds() / 3600
            minutes = round(prayer_minutes(d, sun["lat"], sun["lon"], offset, sun["p"])) + sun["after"]
            t = datetime(d.year, d.month, d.day, tzinfo=tz) + timedelta(minutes=minutes)
        js_wd = (d.weekday() + 1) % 7  # JS: Sunday = 0
        if js_wd in days and t.timestamp() * 1000 > from_ms:
            return int(t.timestamp() * 1000)
    return from_ms + 86_400_000


def sched_text(r: dict) -> str:
    hh, mm = [int(x) for x in str(r.get("time") or "09:00").split(":")[:2]]
    t = f"{hh % 12 or 12}:{mm:02d} {'AM' if hh < 12 else 'PM'}"
    f = r.get("freq")
    names = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
    if f == "hourly":
        return "Every hour"
    if f == "daily":
        return f"Every day at {t}"
    if f == "weekdays":
        return f"Weekdays at {t}"
    days = sorted(int(d) for d in (r.get("days") or [1]))
    if f == "weekly" and len(days) <= 1:
        return f"Every {names[days[0] if days else 1]} at {t}"
    return "On " + ", ".join(names[d][:3] for d in days) + f" at {t}"


# ---------------------------------------------------------------- assigned work: who reviews, and when it is late
def person_id(p) -> str | None:
    return p.get("id") if isinstance(p, dict) and p.get("type") == "person" and isinstance(p.get("id"), str) else None


def needs_review(d: dict) -> bool:
    """A to-do that someone gave to somebody else is not finished until the person who gave it has reviewed it.
    Your own to-dos, helper to-dos and unassigned ones need no review."""
    a, b = person_id(d.get("assignee")), person_id(d.get("assignedBy"))
    return bool(a and b and a != b)


def personal(d: dict) -> bool:
    """A to-do you keep for yourself: given to a person, and not by somebody else. It has no reviewer."""
    return bool(person_id(d.get("assignee"))) and not needs_review(d)


def day_start_ms(ws: Workspace) -> int:
    """00:00 today in the workspace's time zone."""
    t = datetime.now(_zone(ws.tz)).replace(hour=0, minute=0, second=0, microsecond=0)
    return int(t.timestamp() * 1000)


def deadline_ms(ws: Workspace, due: str | None) -> int | None:
    """The end of the due day in the workspace's time zone (a to-do due on the 12th is late from the 13th, 00:00)."""
    if not due or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(due)):
        return None
    try:
        y, m, d = (int(x) for x in str(due).split("-"))
        end = datetime(y, m, d, tzinfo=_zone(ws.tz)) + timedelta(days=1)
        return int(end.timestamp() * 1000)
    except ValueError:
        return None


def track(e: Entity, ws: Workspace):
    """Sets when the scheduler must look at this to-do or policy next: when its deadline passes. next_run_at is the
    column routines use; the scheduler picks by kind, so the same indexed column serves all three."""
    d = e.data or {}
    nxt = None
    if e.deleted:
        nxt = None
    elif e.kind == "todo":
        if d.get("status") in ("todo", "progress", "blocked") and not d.get("penLate") and not d.get("application"):
            if needs_review(d):
                nxt = deadline_ms(ws, d.get("due"))
            elif personal(d):  # only a deadline that was still ahead when it was set: a to-do made after its date is not punished
                dl = deadline_ms(ws, d.get("due"))
                nxt = dl if dl and dl > now_ms() else None
    elif e.kind == "policy":
        if d.get("penAt") != d.get("ver", 1):
            nxt = deadline_ms(ws, d.get("due"))
    e.next_run_at = nxt


SHARE_MSG = "Only an admin can give work to everyone or pin it so that everybody can see it."


def _share_flags(d: dict) -> None:
    """`everyone` and `pinned` are plain on/off switches. Work for everyone has no single person on it, so nobody is scored on it."""
    for f in ("everyone", "pinned"):
        if f in d and not d[f]:
            d.pop(f)
        elif d.get(f):
            d[f] = True
    if d.get("everyone"):
        d["assignee"] = None
        d.pop("assignedBy", None)


def _assigned_notice(user: User, to: str, d: dict) -> dict:
    """The words of the push notification that tells somebody work was given to them (sent after the change is saved)."""
    who = (user.name or (user.email or "").split("@")[0] or "Someone")[:40]
    title = str(d.get("title") or "A to-do")[:100]
    due = f" · due {d['due']}" if d.get("due") else ""
    return {"to": to, "title": f"{who} gave you work", "body": title + due, "url": "/?app=1#/todos", "tag": "work-" + str(d.get("id") or d.get("key") or title)[:20]}


def _todo_penalty_on_create(data: dict) -> None:
    """A penalty only makes sense on work given to somebody else. Anything else is dropped; a bad one is refused."""
    if "penalty" not in data:
        return
    try:
        pen = penalties.clean(data.get("penalty"))
    except ValueError as ex:
        raise OpError("bad_value", str(ex)) from ex
    if pen and needs_review(data):
        data["penalty"] = pen
    else:
        data.pop("penalty", None)


def check_todo_change(old: dict, st: dict, uid: str, rank: int, *, deleting: bool = False) -> tuple[dict, bool]:
    """The rules for a to-do that is assigned to somebody else. `st` holds the fields about to be set (canonical ids).
    Returns (extra fields the server sets, whether this hands the work in for review). A value of None in the extras
    means "remove that field". Raises OpError when the change is not allowed."""
    extra: dict = {}
    submitted = False
    req = needs_review(old)
    boss = rank >= 2 or uid == person_id(old.get("assignedBy"))
    closed = old.get("status") == "done" and bool(old.get("review"))
    if deleting:
        if req and not boss:
            raise OpError("forbidden", "Only the person who assigned this, or an admin, can delete it.")
        return extra, False
    for f in ("everyone", "pinned"):
        if f in st and bool(st[f]) != bool(old.get(f)) and rank < 2:
            raise OpError("forbidden", SHARE_MSG)
    if "assignee" in st:
        new_a = st["assignee"]
        if person_id(new_a) != person_id(old.get("assignee")) or (new_a or {}).get("type") != (old.get("assignee") or {}).get("type"):
            if closed:
                raise OpError("forbidden", "This to-do is fully done and closed. Add a new to-do instead.")
            if req and not boss:
                raise OpError("forbidden", "Only the person who assigned this, or an admin, can change who it is assigned to.")
            extra["assignedBy"] = {"type": "person", "id": uid} if person_id(new_a) and person_id(new_a) != uid else None
            for f in ("submittedAt", "firstSubmitted", "review", "doneAt", "penLate", "reworks"):
                extra[f] = None
            if old.get("status") in ("review", "done"):
                st["status"] = "progress"
            req = bool(person_id(new_a) and person_id(new_a) != uid)
    if "due" in st and st["due"] != old.get("due"):
        if closed:
            raise OpError("forbidden", "This to-do is fully done and closed.")
        if req and not boss:
            raise OpError("forbidden", "Only the person who assigned this, or an admin, can change the deadline.")
    if "penalty" in st:
        try:
            pen = penalties.clean(st["penalty"])
        except ValueError as ex:
            raise OpError("bad_value", str(ex)) from ex
        if pen != penalties.clean_or_none(old.get("penalty")):
            if closed:
                raise OpError("forbidden", "This to-do is fully done and closed.")
            if req and not boss:
                raise OpError("forbidden", "Only the person who assigned this, or an admin, can change the penalty.")
        st.pop("penalty")
        if pen and req:
            extra["penalty"] = pen
        elif old.get("penalty") is not None or "penalty" in old:
            extra["penalty"] = None
    elif not req and old.get("penalty"):   # it was handed back to yourself or to nobody: no one is on the other side any more
        extra["penalty"] = None
    if "status" in st and st["status"] != old.get("status"):
        new, was = st["status"], old.get("status")
        if closed:
            raise OpError("forbidden", "This to-do is fully done and closed. Add a new to-do instead.")
        if req and new == "done":
            raise OpError("review_needed", "This to-do needs a review before it is fully done. Hand it in for review first.")
        if req and new == "cancelled" and not boss:
            raise OpError("forbidden", "Only the person who assigned this, or an admin, can cancel it.")
        if req and new == "review":
            now = now_ms()
            extra["submittedAt"] = now
            extra["firstSubmitted"] = old.get("firstSubmitted") or now
            submitted = True
        elif req and was == "review":
            extra["submittedAt"] = None
    return extra, submitted


# ---------------------------------------------------------------- change numbers
def next_change(db: Session, ws_id: str) -> int:
    """Hands out the next change number. Locks the workspace row until commit, so numbers commit in order."""
    n = db.execute(update(Workspace).where(Workspace.id == ws_id).values(change_seq=Workspace.change_seq + 1)
                   .returning(Workspace.change_seq)).scalar_one()
    bus.mark(db, ws_id)
    return n


# ---------------------------------------------------------------- reading
def role_of(db: Session, ws_id: str, user_id: str) -> str | None:
    m = db.get(Membership, (ws_id, user_id))
    return m.role if m else None


def _visible(q, uid: str):
    return q.where((Entity.owner_id.is_(None)) | (Entity.owner_id == uid))


# ---- who may see a to-do ------------------------------------------------------------------------------------------
# Admins and owners see all work. Everybody else sees the to-dos they are on (assigned to them, assigned by them, or added by
# them), the ones an admin assigned to everyone, and the ones an admin pinned. A pinned to-do can be read by all but only
# changed by the people on it; one assigned to everyone can be worked on by all.
def on_todo(d: dict, created_by: str | None, uid: str) -> bool:
    return uid in {created_by, person_id(d.get("assignee")), person_id(d.get("assignedBy"))}


def todo_visible(d: dict, created_by: str | None, uid: str, rank: int) -> bool:
    if d.get("application"):   # made from a person's own applications (apptodos.py): theirs alone, admins included
        return created_by == uid
    return rank >= 2 or on_todo(d, created_by, uid) or bool(d.get("everyone")) or bool(d.get("pinned"))


def todo_editable(d: dict, created_by: str | None, uid: str, rank: int) -> bool:
    if d.get("application"):
        return created_by == uid
    return rank >= 2 or on_todo(d, created_by, uid) or bool(d.get("everyone"))


def withheld(db: Session, ws_id: str, rows: list, uid: str, rank: int) -> set[str]:
    """Ids of the rows this person must not receive: other people's to-dos, the files attached to them, and what the workspace
    log says about them (it names the to-dos). Admins and owners are shown everything."""
    todos = {e.id: e for e in rows if e.kind == "todo"}
    asked = {(e.data or {}).get("todo") for e in rows if e.kind == "file" and (e.data or {}).get("todo")} - set(todos)
    if asked:
        for t in db.execute(select(Entity).where(Entity.workspace_id == ws_id, Entity.kind == "todo", Entity.id.in_(asked))).scalars():
            todos[t.id] = t
    hidden = {i for i, t in todos.items() if not todo_visible(t.data or {}, t.created_by, uid, rank)}
    if rank >= 2:   # admins see all work; only other people's application to-dos (and their files) stay theirs
        return {e.id for e in rows if e.id in hidden or (e.kind == "file" and (e.data or {}).get("todo") in hidden)}
    out = {e.id for e in rows if e.id in hidden}
    for e in rows:
        if e.kind == "file" and (e.data or {}).get("todo") in hidden:
            out.add(e.id)
        elif e.kind == "activity" and e.created_by not in (uid, None):
            out.add(e.id)
    return out


def entities_for(db: Session, ws_id: str, kind: str, uid: str, rank: int) -> list[Entity]:
    """Like `entities`, for one person: what they own or share, minus what `withheld` keeps from them."""
    rows = entities(db, ws_id, kind, uid)
    hide = withheld(db, ws_id, rows, uid, rank)
    return [e for e in rows if e.id not in hide]


def todos_for(db: Session, ws_id: str, uid: str, rank: int) -> list[Entity]:
    """The to-dos this person may see (what the helpers work from when they act for them)."""
    return [e for e in entities(db, ws_id, "todo") if todo_visible(e.data or {}, e.created_by, uid, rank)]


def member_rows(db: Session, ws: Workspace) -> list:
    """The workspace's members as (Membership, User) pairs, oldest first."""
    return db.execute(select(Membership, User).join(User, User.id == Membership.user_id)
                      .where(Membership.workspace_id == ws.id).order_by(Membership.created_at)).all()


def not_paused(db: Session, ws_id: str, ids: list[str]) -> list[str]:
    """These people minus the ones an admin has paused in this workspace: a paused person gets no alerts about it."""
    ids = [i for i in ids if i]
    if not ids:
        return []
    gone = set(db.scalars(select(Membership.user_id).where(Membership.workspace_id == ws_id, Membership.user_id.in_(ids), Membership.suspended_at.isnot(None))))
    return [i for i in ids if i not in gone]


def members_list(db: Session, ws: Workspace, uid: str, rows: list | None = None) -> list[dict]:
    out = []
    for m, u in (member_rows(db, ws) if rows is None else rows):
        out.append({"id": "me" if u.id == uid else u.id, "uid": u.id, "name": u.name or u.email.split("@")[0],
                    "email": u.email, "role": ROLE_LABEL[m.role], "status": "suspended" if m.suspended_at else "active",
                    "joined": int(m.created_at.timestamp() * 1000)})
    from ..models import Invitation
    inv = db.execute(select(Invitation).where(Invitation.workspace_id == ws.id, Invitation.accepted_at.is_(None),
                                              Invitation.revoked_at.is_(None), Invitation.expires_at > utcnow())).scalars()
    for i in inv:
        out.append({"id": i.id, "uid": None, "name": i.email.split("@")[0], "email": i.email, "role": ROLE_LABEL[i.role], "status": "invited"})
    return out


def apps_map(db: Session, ws: Workspace, uid: str) -> dict:
    out: dict = {}
    rows = db.execute(select(Connection).where(Connection.workspace_id == ws.id)).scalars()
    for c in rows:
        if c.scope == "personal" and c.user_id != uid:
            continue
        e = {"state": "warn" if c.state != "on" else "on", "at": int(c.created_at.timestamp() * 1000),
             "scope": c.scope, "account": c.account_email, "live": True}
        from . import google
        if c.state == "on" and google.holds_broader(c):
            e["broader"] = True  # still holds a read permission Aiki no longer asks for: the app offers "Reconnect to use the narrower permission"
        if c.app_id == "gdrive":
            # what helpers may do with this Drive: "all" (whole Drive), "picked" (only the listed files) or "off" (reconnect)
            from . import google
            acc = google.drive_access(c)
            e.update(access=acc or "off", mine=c.user_id == uid)
            if acc == "picked":
                e["files"] = [{"id": p.file_id, "name": p.name, "mime": p.mime, "at": int(p.picked_at.timestamp() * 1000)} for p in google.picks(db, c)]
        out[c.app_id] = e
    return out


def meta(db: Session, ws: Workspace, user: User, role: str) -> dict:
    rows = member_rows(db, ws)  # read once: the member list and the scores both need it
    p = plans.plan_of(ws)
    return {"id": ws.id, "name": ws.name, "template": ws.template, "role": role, "plan": ws.plan, "planStatus": ws.plan_status,
            "planRenews": int(ws.plan_renews_at.timestamp() * 1000) if ws.plan_renews_at else None,
            "seq": ws.todo_seq, "tz": ws.tz, "members": members_list(db, ws, user.id, rows), "apps": apps_map(db, ws, user.id),
            "usage": {"day": plans.today_key(ws), "used": plans.used_today(db, ws), "limit": p["actions_per_day"],
                      "platformKey": plans.uses_platform_key(ws)},
            "ai": {"enabled": plans.ai_available(ws), "ownKey": plans.has_own_key(ws), "model": (ws.settings or {}).get("model") or "",
                   "webSearch": bool((ws.settings or {}).get("webSearch"))},
            "created": int(ws.created_at.timestamp() * 1000), **_team_meta(db, ws, user, role, rows)}


def _team_meta(db: Session, ws: Workspace, user: User, role: str, rows: list | None = None) -> dict:
    from . import polls, scoring, talk, calls
    stats = scoring.stats_of(db, ws)  # read once for the person's own numbers and the leaderboard
    return {"rules": scoring.get_rules(ws), "scores": scoring.scores_for(db, ws, user.id, role, rows, stats), "board": scoring.board_for(db, ws, user.id, rows, stats),
            "ledger": scoring.ledger_for(db, ws, user.id, role), "policyAcks": scoring.acks_for(db, ws, user.id, role),
            "pollVotes": polls.results_for(db, ws, user.id, role), "talk": talk.meta_for(db, ws, user, role), "calls": calls.meta_for(db, ws, user, role)}


def _entity_out(e: Entity, uid: str) -> dict:
    return {"k": e.kind, "id": e.id, "parent": e.parent_id, "pos": e.pos, "rev": e.rev, "data": to_client(e.kind, e.data or {}, uid)}


def snapshot(db: Session, ws: Workspace, user: User, role: str) -> dict:
    """The whole workspace in the shape the web app keeps in memory."""
    cursor = ws.change_seq
    rows = db.execute(_visible(select(Entity).where(Entity.workspace_id == ws.id, Entity.deleted.is_(False)), user.id)
                      .order_by(Entity.pos)).scalars().all()
    out = meta(db, ws, user, role)
    out["cursor"] = cursor
    coll: dict[str, list] = {c: [] for c, _, _ in KINDS.values() if c}
    msgs: dict[str, list] = {}
    hide = withheld(db, ws.id, rows, user.id, ROLE_RANK[role])
    for e in rows:
        if e.id in hide:
            continue
        d = to_client(e.kind, e.data or {}, user.id)
        if e.kind == "msg":
            msgs.setdefault(e.parent_id or "", []).append(d)
        elif KINDS.get(e.kind, (None,))[0]:
            coll[KINDS[e.kind][0]].append(d)
    for c in coll["chats"]:
        c["msgs"] = msgs.get(c.get("id"), [])
    for kind, (name, _, newest_first) in KINDS.items():
        if name and newest_first:
            coll[name].reverse()  # rows came oldest first
    out.update(coll)
    return out


def pull(db: Session, ws: Workspace, user: User, role: str, cursor: int) -> dict:
    cur_max = ws.change_seq
    rows = db.execute(_visible(select(Entity).where(Entity.workspace_id == ws.id, Entity.change_id > cursor), user.id)
                      .order_by(Entity.change_id, Entity.pos).limit(2000)).scalars().all()
    ups, dels = [], []
    last = cursor
    hide = withheld(db, ws.id, [e for e in rows if not e.deleted], user.id, ROLE_RANK[role])
    for e in rows:
        last = max(last, e.change_id)
        if e.deleted or e.id in hide:  # a to-do that was given to somebody else, or taken off this person, is removed from their screen
            dels.append({"k": e.kind, "id": e.id, "parent": e.parent_id})
        else:
            ups.append(_entity_out(e, user.id))
    more = len(rows) >= 2000
    return {"cursor": last if more else cur_max, "upserts": ups, "deletes": dels, "more": more, "meta": meta(db, ws, user, role)}


# ---------------------------------------------------------------- writing (server side helpers)
def _owner_for(kind: str, data: dict, user_id: str, parent_owner: str | None = None) -> str | None:
    if kind == "msg":
        return parent_owner or user_id
    if kind in PRIVATE_KINDS:
        return user_id
    if kind in ("file", "folder"):
        return user_id if (data.get("vis") or "private") == "private" else None
    return None


def _clean(kind: str, data: dict) -> dict:
    if not isinstance(data, dict):
        raise OpError("bad_data", "Data must be an object")
    d = {k: v for k, v in data.items() if not k.startswith("_")}
    d.pop("msgs", None)  # messages are their own rows
    if len(json.dumps(d, default=str)) > MAX_ENTITY_BYTES:
        raise OpError("too_big", "That item is too large")
    return d


def create_entity(db: Session, ws: Workspace, kind: str, data: dict, user_id: str | None, *, id: str | None = None,
                  parent: str | None = None, owner: str | None | bool = True, change: int | None = None) -> Entity:
    """Create an entity from server code (agent, scheduler, routers). `data` uses canonical user ids."""
    change = change or next_change(db, ws.id)
    prefix = {"todo": "t", "folder": "d", "file": "f", "inbox": "i", "routine": "r", "chat": "c", "msg": "m", "approval": "a",
              "activity": "l", "helper": "h", "ability": "x", "space": "s", "policy": "p", "poll": "q", "doc": "g"}[kind]
    id = id or new_id(prefix)
    d = _clean(kind, dict(data))
    d["id"] = id
    owner_id = _owner_for(kind, d, user_id or "") if owner is True else owner
    if kind == "msg" and owner is True and parent:
        c = db.get(Entity, (ws.id, parent))
        owner_id = c.owner_id if c else user_id
    if kind == "todo":
        _assign_todo_key(db, ws, d)
    e = Entity(workspace_id=ws.id, id=id, kind=kind, parent_id=parent, owner_id=owner_id, data=d, rev=1,
               pos=change * 1000 + _pos_counter(db), change_id=change, created_by=user_id, updated_by=user_id,
               created_at=utcnow(), updated_at=utcnow())
    if kind == "routine":
        _routine_fix(e, d, user_tz=ws.tz, creating=True)
    if kind in ("todo", "policy"):
        track(e, ws)
    db.add(e)
    db.flush()
    return e


def _pos_counter(db: Session) -> int:
    n = db.info.get("pos_n", 0) + 1
    if n >= 1000:
        n = 1
    db.info["pos_n"] = n
    return n


def update_entity(db: Session, ws: Workspace, id: str, *, set: dict | None = None, append: dict | None = None, unset: list | None = None,
                  user_id: str | None = None, change: int | None = None, force: bool = False) -> Entity | None:
    """Change an entity from server code. `force` allows touching server-only fields."""
    e = db.get(Entity, (ws.id, id), with_for_update=True)
    if not e or e.deleted:
        return None
    change = change or next_change(db, ws.id)
    d = dict(e.data or {})
    for k, v in (set or {}).items():
        d[k] = v
    for k, items in (append or {}).items():
        d[k] = list(d.get(k) or []) + list(items)
    for k in unset or ():
        d.pop(k, None)
    e.data = d
    e.rev += 1
    e.change_id = change
    e.updated_by = user_id
    e.updated_at = utcnow()
    if e.kind == "routine":
        _routine_fix(e, d, user_tz=ws.tz, creating=False, server=True)
    if e.kind in ("todo", "policy"):
        track(e, ws)
    db.flush()
    return e


def delete_entity(db: Session, ws: Workspace, id: str, change: int | None = None) -> list[str]:
    """Soft-delete an entity (and the messages of a chat). Returns storage keys to purge after commit."""
    e = db.get(Entity, (ws.id, id), with_for_update=True)
    if not e or e.deleted:
        return []
    change = change or next_change(db, ws.id)
    keys: list[str] = []
    ids = [e]
    if e.kind == "chat":
        ids += list(db.execute(select(Entity).where(Entity.workspace_id == ws.id, Entity.parent_id == e.id, Entity.deleted.is_(False))).scalars())
    if e.kind == "todo":  # files attached to the to-do go with it
        ids += list(db.execute(select(Entity).where(Entity.workspace_id == ws.id, Entity.kind == "file", Entity.deleted.is_(False),
                                                    Entity.data["todo"].as_string() == e.id)).scalars())
    if e.kind == "policy":
        db.execute(delete(PolicyAck).where(PolicyAck.workspace_id == ws.id, PolicyAck.policy_id == e.id))
    if e.kind == "poll":
        db.execute(delete(PollVote).where(PollVote.workspace_id == ws.id, PollVote.poll_id == e.id))
    if e.kind == "doc":  # every version of the document goes with it
        ids += list(db.execute(select(Entity).where(Entity.workspace_id == ws.id, Entity.kind == "file", Entity.deleted.is_(False),
                                                    Entity.data["docOf"].as_string() == e.id)).scalars())
    for x in ids:
        x.deleted = True
        link = (x.data or {}).get("application") if x.kind == "todo" else None   # so apptodos.py does not add it again
        x.data = {"id": x.id, "application": link} if link else {"id": x.id}
        x.next_run_at = None
        x.rev += 1
        x.change_id = change
        x.updated_at = utcnow()
        if x.kind == "file":
            sf = db.get(StoredFile, (ws.id, x.id))
            if sf:
                keys.append(sf.storage_key)
                db.delete(sf)
    db.flush()
    return keys


def _assign_todo_key(db: Session, ws: Workspace, d: dict) -> None:
    """The next number, always given out here: AK-1, AK-2, ... so the highest one is how many to-dos there have ever been.
    A device's own guess (it may be offline, or behind) is replaced; apply_ops sends the real number back to it."""
    d["key"] = f"AK-{ws.todo_seq}"
    ws.todo_seq += 1


def _routine_fix(e: Entity, d: dict, user_tz: str, creating: bool, server: bool = False):
    """Normalise a routine and set when it runs next."""
    if d.get("freq") not in ("hourly", "daily", "weekdays", "weekly"):
        d["freq"] = "weekdays"
    t = str(d.get("time") or "09:00")
    if not re.fullmatch(r"\d{1,2}:\d{2}", t) or int(t.split(":")[0]) > 23 or int(t.split(":")[1]) > 59:
        t = "09:00"
    d["time"] = f"{int(t.split(':')[0]):02d}:{t.split(':')[1]}"
    days = d.get("days")
    d["days"] = sorted({int(x) for x in days if str(x).lstrip("-").isdigit() and 0 <= int(x) <= 6}) if isinstance(days, list) else [1]
    if not d["days"]:
        d["days"] = [1]
    try:
        ZoneInfo(d.get("tz") or "")
    except Exception:  # noqa: BLE001
        d["tz"] = user_tz or "Africa/Lagos"
    d["on"] = bool(d.get("on", True))
    d["askFirst"] = bool(d.get("askFirst", True))
    d.setdefault("runs", [])
    d["name"] = str(d.get("name") or "Routine")[:80]
    d["prompt"] = str(d.get("prompt") or "")[:4000]
    sun = solar_box(d.get("solar")) if d["freq"] != "hourly" else None
    if sun:
        d["solar"] = sun
    else:
        d.pop("solar", None)
    d["nudge"] = bool(d.get("nudge"))
    nxt = compute_next(d)
    follow_sun(d, nxt)
    d["next"] = nxt
    e.next_run_at = nxt if d["on"] else None


def _policy_fields(db: Session, ws: Workspace, d: dict):
    title = str(d.get("title") or "").strip()[:120]
    if not title:
        raise OpError("bad_data", "Give the policy a title.")
    d["title"] = title
    d["desc"] = str(d.get("desc") or "")[:2000]
    due = d.get("due") or None
    if due is not None and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(due)):
        raise OpError("bad_data", "That date is not valid.")
    d["due"] = due
    fid = d.get("fileId") or None
    if fid:
        f = db.get(Entity, (ws.id, str(fid)))
        if not f or f.kind != "file" or f.deleted or not (f.data or {}).get("policy"):
            raise OpError("bad_data", "Upload the policy file first, then save the policy.")
    d["fileId"] = fid


_DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _poll_fields(d: dict, old: dict | None = None, voted: bool = False):
    """Checks and tidies a poll. Once somebody has voted, the options and the way votes are counted can no longer change."""
    title = str(d.get("title") or "").strip()[:200]
    if not title:
        raise OpError("bad_data", "Write the question for the poll.")
    d["title"] = title
    d["desc"] = str(d.get("desc") or "")[:1000]
    raw = d.get("options")
    if not isinstance(raw, list):
        raise OpError("bad_data", "Add at least two options.")
    opts, seen = [], set()
    for o in raw[:MAX_POLL_OPTIONS + 1]:
        text = str((o.get("text") if isinstance(o, dict) else o) or "").strip()[:100]
        if not text:
            continue
        oid = str(o.get("id") or "") if isinstance(o, dict) else ""
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,24}", oid) or oid in seen:
            oid = new_id("o")[:12]
        seen.add(oid)
        opts.append({"id": oid, "text": text})
    if len(opts) < 2:
        raise OpError("bad_data", "Add at least two options.")
    if len(opts) > MAX_POLL_OPTIONS:
        raise OpError("bad_data", f"A poll can have up to {MAX_POLL_OPTIONS} options.")
    d["options"] = opts
    d["multi"], d["anon"], d["closed"] = bool(d.get("multi")), bool(d.get("anon")), bool(d.get("closed"))
    closes = d.get("closes") or None
    if closes is not None and not _DAY_RE.fullmatch(str(closes)):
        raise OpError("bad_data", "That date is not valid.")
    d["closes"] = closes
    if voted and old is not None and (old.get("options") != opts or bool(old.get("multi")) != d["multi"] or bool(old.get("anon")) != d["anon"]):
        raise OpError("locked", "Votes have been cast, so the options and how votes count can no longer change.")


def _doc_fields(db: Session, ws: Workspace, d: dict, uid: str, rank: int, doc_id: str):
    """Checks and tidies a document in the workspace library and returns the file id that is new to it (or None)."""
    title = str(d.get("title") or "").strip()[:120]
    if not title:
        raise OpError("bad_data", "Give the document a title.")
    d["title"] = title
    d["desc"] = str(d.get("desc") or "")[:2000]
    d["group"] = str(d.get("group") or "").strip()[:60]
    fid = str(d.get("fileId") or "")
    f = db.get(Entity, (ws.id, fid)) if fid else None
    if not f or f.kind != "file" or f.deleted or not (f.data or {}).get("doc"):
        raise OpError("bad_data", "Upload the document first, then save it.")
    if (f.data or {}).get("docOf") not in (None, doc_id):
        raise OpError("bad_data", "That file already belongs to another document.")
    if f.created_by != uid and rank < 2:
        raise OpError("forbidden", "You can only add files you uploaded yourself.")
    return fid


# ---------------------------------------------------------------- applying client ops
def _can_see(e: Entity, uid: str, rank: int = 2) -> bool:
    if e.kind == "todo" and not todo_visible(e.data or {}, e.created_by, uid, rank):
        return False
    return e.owner_id is None or e.owner_id == uid


def apply_ops(db: Session, ws: Workspace, user: User, role: str, ops: list[dict]) -> dict:
    out: dict = {"applied": [], "rejected": [], "patches": [], "purge": []}
    rank = ROLE_RANK[role]
    change = next_change(db, ws.id)
    ai_on = plans.ai_available(ws)
    created_activity = False
    for op in ops[:200]:
        k, id_ = op.get("k"), op.get("id")
        try:
            if k not in KINDS or not isinstance(id_, str) or not ID_RE.match(id_):
                raise OpError("bad_op", "Unknown item")
            if rank < ROLE_RANK[KINDS[k][1]]:
                raise OpError("forbidden", "You do not have permission to do that here.")
            part = access.KIND_PARTS.get(k)
            if part and not access.can(user, part):
                raise OpError("feature_off", access.UNAVAILABLE)
            sp = db.begin_nested()
            try:
                created_activity |= _one(db, ws, user, op, k, id_, change, ai_on, out, rank)
                sp.commit()
            except Exception:
                sp.rollback()
                raise
            out["applied"].append({"k": k, "id": id_})
        except OpError as e:
            cur = db.get(Entity, (ws.id, id_)) if isinstance(id_, str) else None
            ent = None
            if cur and _can_see(cur, user.id, rank):
                ent = _entity_out(cur, user.id) if not cur.deleted else {"k": cur.kind, "id": cur.id, "deleted": True, "parent": cur.parent_id}
            out["rejected"].append({"k": k, "id": id_, "code": e.code, "message": e.message, "current": ent})
    if created_activity:
        _trim_activity(db, ws, change)
    db.flush()
    return out


def _one(db, ws, user, op, k, id_, change, ai_on, out, rank) -> bool:
    uid = user.id
    row = db.get(Entity, (ws.id, id_), with_for_update=True)
    if row is not None and row.kind != k:
        raise OpError("bad_op", "Wrong kind")
    if row is not None and not _can_see(row, uid, rank):
        raise OpError("not_found", "Not found")
    if k == "todo" and row is not None and not todo_editable(row.data or {}, row.created_by, uid, rank):
        raise OpError("forbidden", "This to-do is pinned for everyone to read. Only the people on it, or an admin, can change it.")
    if k == "msg" and ai_on and not op.get("del"):
        raise OpError("server_owned", "Messages are written by the server")
    if op.get("del"):
        if row and not row.deleted:
            if k == "helper" and (row.data or {}).get("builtin"):
                raise OpError("forbidden", "The main helper cannot be deleted.")
            if row.owner_id is None and k in ("file", "folder") and row.created_by not in (uid, None) and rank < 2:
                raise OpError("forbidden", "Only the owner or an admin can delete that.")
            if k in ("poll", "doc") and row.created_by not in (uid, None) and rank < 2:
                raise OpError("forbidden", "Only the person who added this, or an admin, can delete it.")
            if k == "todo":
                check_todo_change(row.data or {}, {}, uid, rank, deleting=True)
            out["purge"] += delete_entity(db, ws, id_, change)
        return False
    created_activity = False
    if row is None:
        if "create" not in op:
            raise OpError("not_found", "That item no longer exists")
        if k == "file":
            raise OpError("use_upload", "Files are added by uploading them")
        data = _clean(k, from_client(k, copy.deepcopy(op["create"]), uid))
        data["id"] = id_
        for f in SERVER_ONLY.get(k, ()):
            if k != "routine" or f not in ("runs",):
                data.pop(f, None)
        parent = None
        if k == "msg":
            parent = str(op.get("parent") or "")
            c = db.get(Entity, (ws.id, parent))
            if not c or c.kind != "chat" or not _can_see(c, uid):
                raise OpError("not_found", "Chat not found")
        if k == "routine":
            try:
                plans.check_routines(db, ws)
            except Exception as ex:  # noqa: BLE001
                raise OpError("limit_routines", getattr(ex, "detail", {}).get("message", "Routine limit reached")) from ex
            data["runs"] = []
        if k == "approval":
            data["state"] = "pending"
        if k == "todo":
            if (data.get("everyone") or data.get("pinned")) and rank < 2:
                raise OpError("forbidden", SHARE_MSG)
            _share_flags(data)
            who = person_id(data.get("assignee"))
            if who and who != uid:  # you gave this to somebody else, so you are the one who reviews it
                data["assignedBy"] = {"type": "person", "id": uid}
                if data.get("status") in ("review", "done"):
                    data["status"] = "todo"
                out.setdefault("notices", []).append(_assigned_notice(user, who, data))
            _todo_penalty_on_create(data)
        if k == "policy":
            _policy_fields(db, ws, data)
            data.update(ver=1, by=uid, at=now_ms())
        new_file = None
        if k == "poll":
            _poll_fields(data)
            data.update(by=uid, at=now_ms())
        if k == "doc":
            new_file = _doc_fields(db, ws, data, uid, rank, id_)
            data.update(ver=1, by=uid, at=now_ms(), upAt=now_ms(), upBy=uid, history=[])
        if k == "msg":
            parent_owner = db.get(Entity, (ws.id, parent)).owner_id
            create_entity(db, ws, k, data, uid, id=id_, parent=parent, owner=parent_owner, change=change)
        else:
            before = data.get("key")
            e = create_entity(db, ws, k, data, uid, id=id_, change=change)
            if k == "poll":
                from . import polls
                polls.notify_new(db, ws, e, uid)
            if new_file:
                update_entity(db, ws, new_file, set={"docOf": id_}, user_id=uid, change=change)
            if k == "todo" and e.data.get("key") != before:
                out["patches"].append({"k": k, "id": id_, "set": {"key": e.data["key"]}})
            if k == "routine":
                out["patches"].append({"k": k, "id": id_, "set": {"next": e.data["next"]}})
        return k == "activity"
    if row.deleted:
        raise OpError("gone", "That item was deleted")
    if k in ("poll", "doc") and row.created_by not in (uid, None) and rank < 2:
        raise OpError("forbidden", "Only the person who added this, or an admin, can change it.")
    # existing: apply field changes
    old_d = dict(row.data or {})
    d = dict(row.data or {})
    st = from_client(k, copy.deepcopy(op.get("set") or {}), uid)
    ap = from_client(k, copy.deepcopy(op.get("app") or {}), uid)
    blocked = SERVER_ONLY.get(k, set())
    for f in list(st):
        if f in blocked or f.startswith("_") or f in ("id", "msgs") or (k == "todo" and f == "key"):  # a number is never changed
            st.pop(f)
    for f in list(ap):
        if f in blocked or f not in APPEND_FIELDS and not isinstance(d.get(f), list):
            ap.pop(f)
    if k == "approval":
        if (st or ap) and d.get("state") != "pending":
            raise OpError("locked", "That email is no longer waiting for approval.")
        if "state" in st and st["state"] not in ("pending", "declined"):
            raise OpError("forbidden", "Approving happens through the Send button.")
        if st.get("state") == "declined":
            pass
    if k == "file" and "vis" in st and row.created_by not in (uid, None):
        st.pop("vis")
    extra, submitted = ({}, False)
    if k == "todo":
        extra, submitted = check_todo_change(d, st, uid, rank)
        if extra.get("assignedBy") and person_id(st.get("assignee")):   # handed to somebody else just now
            out.setdefault("notices", []).append(_assigned_notice(user, person_id(st.get("assignee")), {**d, **st}))
    for f, v in st.items():
        d[f] = v
    for f, v in extra.items():
        if v is None:
            d.pop(f, None)
        else:
            d[f] = v
    if k == "todo":
        _share_flags(d)
    if k == "policy":
        _policy_fields(db, ws, d)
    new_file = None
    if k == "poll":
        from . import polls
        _poll_fields(d, old=old_d, voted=polls.count_votes(db, ws.id, id_) > 0)
    if k == "doc":
        new_file = _doc_fields(db, ws, d, uid, rank, id_)
        if new_file != old_d.get("fileId"):  # a new version: the one it replaces is kept in the history
            prev = db.get(Entity, (ws.id, old_d.get("fileId") or ""))
            d["history"] = (old_d.get("history") or [])[-49:] + [{"fileId": old_d.get("fileId"), "ver": old_d.get("ver", 1), "at": old_d.get("upAt") or old_d.get("at"),
                                                                    "by": old_d.get("upBy") or old_d.get("by"), "name": ((prev.data or {}).get("name") if prev else "") or ""}]
            d["ver"], d["upAt"], d["upBy"] = int(old_d.get("ver", 1)) + 1, now_ms(), uid
        else:
            new_file = None
        for f in ("by", "at", "ver", "history", "upAt", "upBy"):  # kept as the server has them, whatever was sent
            d.setdefault(f, old_d.get(f))
    for f, items in ap.items():
        cur = list(d.get(f) or [])
        for it in items if isinstance(items, list) else []:
            if it not in cur[-50:]:  # a retried push must not append twice
                cur.append(it)
        d[f] = cur
    d = _clean(k, d)
    if k == "todo" and "key" in st:
        d["key"] = (row.data or {}).get("key")  # keys never change
    if k == "routine":
        if "time" in st and st["time"] != (row.data or {}).get("time"):
            d.pop("solar", None)   # a time typed by hand replaces following the sun
        _routine_fix(row, d, user_tz=ws.tz, creating=False)
        out["patches"].append({"k": k, "id": id_, "set": {"next": d["next"], "time": d["time"]}})
    row.data = d
    if k in ("file", "folder") and "vis" in st and row.created_by in (uid, None):
        row.owner_id = _owner_for(k, d, row.created_by or uid)
    row.rev += 1
    row.change_id = change
    row.updated_by = uid
    row.updated_at = utcnow()
    if k in ("todo", "policy"):
        track(row, ws)
    if new_file:
        update_entity(db, ws, new_file, set={"docOf": id_}, user_id=uid, change=change)
    if submitted:
        from . import scoring
        scoring.notify_submitted(db, ws, row, uid)
    if k == "todo" and d.get("status") == "done" and (old_d or {}).get("status") != "done":
        from . import scoring
        scoring.personal_done(db, ws, row, uid)
    return created_activity


def _trim_activity(db: Session, ws: Workspace, change: int, keep: int = 100):
    rows = db.execute(select(Entity).where(Entity.workspace_id == ws.id, Entity.kind == "activity", Entity.deleted.is_(False))
                      .order_by(Entity.pos.desc()).offset(keep)).scalars().all()
    for e in rows:
        e.deleted = True
        e.data = {"id": e.id}
        e.rev += 1
        e.change_id = change


# ---------------------------------------------------------------- helpers for server code
def entities(db: Session, ws_id: str, kind: str, uid: str | None = None, parent: str | None = None) -> list[Entity]:
    q = select(Entity).where(Entity.workspace_id == ws_id, Entity.kind == kind, Entity.deleted.is_(False))
    if parent is not None:
        q = q.where(Entity.parent_id == parent)
    if uid is not None:
        q = _visible(q, uid)
    return list(db.execute(q.order_by(Entity.pos)).scalars())


def default_helper() -> dict:
    return {"id": "aiki", "name": "Aiki", "job": "Your main helper. Reads across your workspace and can suggest new helpers for special jobs.",
            "abilities": ["write_doc", "plan", "todo", "routine", "sheet", "notes", "email", "followup", "research"],
            "scope": "Workspace", "builtin": True, "conc": 1, "instr": ""}


def display_name(db: Session, uid: str | None) -> str:
    u = db.get(User, uid) if uid else None
    return ((u.name or u.email.split("@")[0]) if u else "Someone")


def log_activity(db: Session, ws: Workspace, text: str, helper: str = "aiki", user_id: str | None = None):
    create_entity(db, ws, "activity", {"at": now_ms(), "text": text, "helper": helper}, user_id, owner=None)


def store_not_paused(db: Session, ws_id: str, uid: str) -> bool:
    return bool(not_paused(db, ws_id, [uid]))


def inbox_item(db: Session, ws: Workspace, owner_id: str, title: str, text: str, *, helper: str = "aiki", kind: str = "system", ref=None) -> Entity:
    e = create_entity(db, ws, "inbox", {"title": title, "kind": kind, "from": {"type": "helper", "id": helper}, "at": now_ms(), "unread": True,
                                        "thread": [{"who": {"type": "helper", "id": helper}, "at": now_ms(), "text": text}], "ref": ref},
                      owner_id, owner=owner_id)
    from . import push
    if store_not_paused(db, ws.id, owner_id):
        push.notify([owner_id], title, text, "/?app=1#/inbox", tag="inbox-" + e.id[:24])
    return e


def called(name: str) -> str:
    """What a person goes by, for their workspace's name: the first word, or the whole name when that word is only an initial ("D Eminence")."""
    words = (name or "").split()
    if not words:
        return "My"
    return " ".join(words) if len(words[0].replace(".", "")) <= 2 else words[0]


def create_workspace(db: Session, owner: User, name: str) -> Workspace:
    ws = Workspace(name=(name or "My workspace")[:80], owner_id=owner.id, tz=owner.tz or "Africa/Lagos", change_seq=0, todo_seq=1, settings={})
    db.add(ws)
    db.flush()
    db.add(Membership(workspace_id=ws.id, user_id=owner.id, role="owner"))
    create_entity(db, ws, "helper", default_helper(), owner.id, id="aiki", owner=None)
    return ws
