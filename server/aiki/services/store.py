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

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..models import Connection, Entity, Membership, StoredFile, User, Workspace, new_id, utcnow
from . import bus
from . import plans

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
}
PRIVATE_KINDS = {"chat", "msg", "inbox", "approval"}  # visible only to their owner
SERVER_ONLY: dict[str, set[str]] = {
    "routine": {"runs", "next", "last", "lastError", "running"},
    "file": {"size", "mime", "blob", "text", "sha", "kind_locked"},
    "approval": {"sentAt", "sentTo", "sentError"},
    "msg": set(),
}
MAX_ENTITY_BYTES = 200_000
ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,48}$")
PERSON_KEYS = {"assignee", "who", "from"}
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
        if o.get("by") == uid:
            o["by"] = "me"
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
        if o.get("by") == "me":
            o["by"] = uid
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
    for i in range(9):
        d = start.date() + timedelta(days=i)
        t = datetime(d.year, d.month, d.day, hh, mm, tzinfo=tz)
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


def members_list(db: Session, ws: Workspace, uid: str) -> list[dict]:
    rows = db.execute(select(Membership, User).join(User, User.id == Membership.user_id)
                      .where(Membership.workspace_id == ws.id).order_by(Membership.created_at)).all()
    out = []
    for m, u in rows:
        out.append({"id": "me" if u.id == uid else u.id, "uid": u.id, "name": u.name or u.email.split("@")[0],
                    "email": u.email, "role": ROLE_LABEL[m.role], "status": "active"})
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
        out[c.app_id] = {"state": "warn" if c.state != "on" else "on", "at": int(c.created_at.timestamp() * 1000),
                         "scope": c.scope, "account": c.account_email, "live": True}
    return out


def meta(db: Session, ws: Workspace, user: User, role: str) -> dict:
    p = plans.plan_of(ws)
    return {"id": ws.id, "name": ws.name, "template": ws.template, "role": role, "plan": ws.plan, "planStatus": ws.plan_status,
            "planRenews": int(ws.plan_renews_at.timestamp() * 1000) if ws.plan_renews_at else None,
            "seq": ws.todo_seq, "tz": ws.tz, "members": members_list(db, ws, user.id), "apps": apps_map(db, ws, user.id),
            "usage": {"day": plans.today_key(ws), "used": plans.used_today(db, ws), "limit": p["actions_per_day"],
                      "platformKey": plans.uses_platform_key(ws)},
            "ai": {"enabled": plans.ai_available(ws), "ownKey": plans.has_own_key(ws), "model": (ws.settings or {}).get("model") or "",
                   "webSearch": bool((ws.settings or {}).get("webSearch"))},
            "created": int(ws.created_at.timestamp() * 1000)}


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
    for e in rows:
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
    for e in rows:
        last = max(last, e.change_id)
        if e.deleted:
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
              "activity": "l", "helper": "h", "ability": "x", "space": "s"}[kind]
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
    db.add(e)
    db.flush()
    return e


def _pos_counter(db: Session) -> int:
    n = db.info.get("pos_n", 0) + 1
    if n >= 1000:
        n = 1
    db.info["pos_n"] = n
    return n


def update_entity(db: Session, ws: Workspace, id: str, *, set: dict | None = None, append: dict | None = None,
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
    e.data = d
    e.rev += 1
    e.change_id = change
    e.updated_by = user_id
    e.updated_at = utcnow()
    if e.kind == "routine":
        _routine_fix(e, d, user_tz=ws.tz, creating=False, server=True)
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
    for x in ids:
        x.deleted = True
        x.data = {"id": x.id}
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


def _assign_todo_key(db: Session, ws: Workspace, d: dict) -> bool:
    key = str(d.get("key") or "")
    m = re.fullmatch(r"AK-(\d+)", key)
    taken = False
    if m:
        taken = db.scalar(select(Entity.id).where(Entity.workspace_id == ws.id, Entity.kind == "todo", Entity.deleted.is_(False),
                                                   Entity.data["key"].as_string() == key).limit(1)) is not None
    if not m or taken:
        d["key"] = f"AK-{ws.todo_seq}"
        ws.todo_seq += 1
        return True
    ws.todo_seq = max(ws.todo_seq, int(m.group(1)) + 1)
    return False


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
    nxt = compute_next(d)
    d["next"] = nxt
    e.next_run_at = nxt if d["on"] else None


# ---------------------------------------------------------------- applying client ops
def _can_see(e: Entity, uid: str) -> bool:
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
            sp = db.begin_nested()
            try:
                created_activity |= _one(db, ws, user, op, k, id_, change, ai_on, out)
                sp.commit()
            except Exception:
                sp.rollback()
                raise
            out["applied"].append({"k": k, "id": id_})
        except OpError as e:
            cur = db.get(Entity, (ws.id, id_)) if isinstance(id_, str) else None
            ent = None
            if cur and _can_see(cur, user.id):
                ent = _entity_out(cur, user.id) if not cur.deleted else {"k": cur.kind, "id": cur.id, "deleted": True, "parent": cur.parent_id}
            out["rejected"].append({"k": k, "id": id_, "code": e.code, "message": e.message, "current": ent})
    if created_activity:
        _trim_activity(db, ws, change)
    db.flush()
    return out


def _one(db, ws, user, op, k, id_, change, ai_on, out) -> bool:
    uid = user.id
    row = db.get(Entity, (ws.id, id_), with_for_update=True)
    if row is not None and row.kind != k:
        raise OpError("bad_op", "Wrong kind")
    if row is not None and not _can_see(row, uid):
        raise OpError("not_found", "Not found")
    if k == "msg" and ai_on and not op.get("del"):
        raise OpError("server_owned", "Messages are written by the server")
    if op.get("del"):
        if row and not row.deleted:
            if k == "helper" and (row.data or {}).get("builtin"):
                raise OpError("forbidden", "The main helper cannot be deleted.")
            if row.owner_id is None and k in ("file", "folder") and row.created_by not in (uid, None) and ROLE_RANK[role_of(db, ws.id, uid) or "member"] < 2:
                raise OpError("forbidden", "Only the owner or an admin can delete that.")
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
        if k == "msg":
            parent_owner = db.get(Entity, (ws.id, parent)).owner_id
            create_entity(db, ws, k, data, uid, id=id_, parent=parent, owner=parent_owner, change=change)
        else:
            before = data.get("key")
            e = create_entity(db, ws, k, data, uid, id=id_, change=change)
            if k == "todo" and e.data.get("key") != before:
                out["patches"].append({"k": k, "id": id_, "set": {"key": e.data["key"]}})
            if k == "routine":
                out["patches"].append({"k": k, "id": id_, "set": {"next": e.data["next"]}})
        return k == "activity"
    if row.deleted:
        raise OpError("gone", "That item was deleted")
    # existing: apply field changes
    d = dict(row.data or {})
    st = from_client(k, copy.deepcopy(op.get("set") or {}), uid)
    ap = from_client(k, copy.deepcopy(op.get("app") or {}), uid)
    blocked = SERVER_ONLY.get(k, set())
    for f in list(st):
        if f in blocked or f.startswith("_") or f in ("id", "msgs"):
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
    for f, v in st.items():
        d[f] = v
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
        _routine_fix(row, d, user_tz=ws.tz, creating=False)
        out["patches"].append({"k": k, "id": id_, "set": {"next": d["next"]}})
    row.data = d
    if k in ("file", "folder") and "vis" in st and row.created_by in (uid, None):
        row.owner_id = _owner_for(k, d, row.created_by or uid)
    row.rev += 1
    row.change_id = change
    row.updated_by = uid
    row.updated_at = utcnow()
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


def log_activity(db: Session, ws: Workspace, text: str, helper: str = "aiki", user_id: str | None = None):
    create_entity(db, ws, "activity", {"at": now_ms(), "text": text, "helper": helper}, user_id, owner=None)


def inbox_item(db: Session, ws: Workspace, owner_id: str, title: str, text: str, *, helper: str = "aiki", kind: str = "system", ref=None) -> Entity:
    return create_entity(db, ws, "inbox", {"title": title, "kind": kind, "from": {"type": "helper", "id": helper}, "at": now_ms(), "unread": True,
                                           "thread": [{"who": {"type": "helper", "id": helper}, "at": now_ms(), "text": text}], "ref": ref},
                         owner_id, owner=owner_id)


def create_workspace(db: Session, owner: User, name: str) -> Workspace:
    ws = Workspace(name=(name or "My workspace")[:80], owner_id=owner.id, tz=owner.tz or "Africa/Lagos", change_seq=0, todo_seq=100, settings={})
    db.add(ws)
    db.flush()
    db.add(Membership(workspace_id=ws.id, user_id=owner.id, role="owner"))
    create_entity(db, ws, "helper", default_helper(), owner.id, id="aiki", owner=None)
    return ws
