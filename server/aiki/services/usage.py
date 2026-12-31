"""What the /admin dashboard counts over time: how fast the API answers, who was active, what they did, and whether the
server was up. Numbers are gathered in memory and written in one go, after a response has been sent, so nobody waits for them.

Only counts are kept: a person's id, a day, the name of a part of Aiki and how often. Never what they wrote.
"""
from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy import case, delete
from sqlalchemy.dialects import postgresql, sqlite

from ..db import is_postgres, session_scope
from ..models import ApiHour, UptimeSlot, UseDay, utcnow

log = logging.getLogger("aiki.usage")
BOUNDS = (100, 200, 300, 500, 800, 1200, 2000, 4000)  # ms: the upper edge of each bucket; one more holds everything slower
FLUSH_S = 20          # write at most this often
OPEN_EVERY_S = 300    # "this person is here" is noted at most this often
POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="aiki-usage")

# a request that means somebody did something: "METHOD route" -> the part of Aiki it belongs to
ACTIONS = {
    "POST /api/w/{wid}/chats/{cid}/send": "ai",
    "POST /api/w/{wid}/approvals/{aid}/send": "ai",
    "POST /api/w/{wid}/applications": "applications",
    "POST /api/w/{wid}/applications/share": "applications",
    "POST /api/w/{wid}/applications/page": "applications",
    "PATCH /api/w/{wid}/applications/{item_id}": "applications",
    "POST /api/w/{wid}/applications/{item_id}/redo": "applications",
    "POST /api/w/{wid}/applications/find/run": "applications",
    "POST /api/share": "applications",
    "POST /api/w/{wid}/routines/{rid}/run": "routines",
    "POST /api/w/{wid}/files": "files",
    "POST /api/w/{wid}/files/uploads/{token}/complete": "files",
    "POST /api/w/{wid}/files/doc": "files",
    "POST /api/w/{wid}/talk/rooms": "talk",
    "POST /api/w/{wid}/talk/rooms/{rid}/posts": "talk",
    "POST /api/w/{wid}/calls": "calls",
    "POST /api/w/{wid}/calls/{cid}/join": "calls",
    "POST /api/meet/{cid}/enter": "calls",
    "POST /api/w/{wid}/apps/{app_id}/connect": "connections",
    "POST /api/w/{wid}/invites": "invite",
}
# saved changes that count as doing something (chat and calls are counted by the requests above)
SYNCED = ("todos", "routines", "files", "polls", "docs", "policies")

_lock = threading.Lock()
_uses: dict[tuple, list] = {}
_api: dict[tuple, list] = {}
_open: dict[str, float] = {}
_beaten: set[str] = set()
_last_flush = 0.0


def seen(uid: str, feature: str, n: int = 1) -> None:
    now = utcnow()
    with _lock:
        row = _uses.setdefault((now.strftime("%Y-%m-%d"), uid, feature), [0, now])
        row[0] += n
        row[1] = now


def opened(uid: str) -> None:
    """Somebody signed in is using Aiki right now."""
    t = time.monotonic()
    if t - _open.get(uid, -OPEN_EVERY_S) < OPEN_EVERY_S:
        return
    if len(_open) > 5000:
        _open.clear()
    _open[uid] = t
    seen(uid, "open")


def answered(route: str, ms: float, status: int) -> None:
    hour = utcnow().strftime("%Y-%m-%dT%H")
    b = next((i for i, edge in enumerate(BOUNDS) if ms <= edge), len(BOUNDS))
    with _lock:
        row = _api.setdefault((hour, route[:120]), [0, 0, 0.0, 0.0] + [0] * (len(BOUNDS) + 1))
        row[0] += 1
        row[1] += status >= 500
        row[2] += ms
        row[3] = max(row[3], ms)
        row[4 + b] += 1


def due() -> bool:
    return bool((_uses or _api) and time.monotonic() - _last_flush >= FLUSH_S)


def _insert(model):
    return (postgresql if is_postgres() else sqlite).insert(model)


def flush() -> None:
    global _last_flush
    with _lock:
        uses, api = dict(_uses), dict(_api)
        _uses.clear()
        _api.clear()
        _last_flush = time.monotonic()
    if not uses and not api:
        return
    try:
        with session_scope() as db:
            if uses:  # in key order, so two servers writing at once cannot block each other
                ins = _insert(UseDay).values([{"day": d, "user_id": u, "feature": f, "n": v[0], "last_at": v[1]} for (d, u, f), v in sorted(uses.items())])
                db.execute(ins.on_conflict_do_update(index_elements=["day", "user_id", "feature"],
                                                     set_={"n": UseDay.n + ins.excluded.n, "last_at": ins.excluded.last_at}))
            if api:
                cols = ["n", "errors", "ms_total", "ms_max"] + [f"b{i}" for i in range(len(BOUNDS) + 1)]
                ins = _insert(ApiHour).values([{"hour": h, "route": r, **dict(zip(cols, v))} for (h, r), v in sorted(api.items())])
                up = {c: getattr(ApiHour, c) + getattr(ins.excluded, c) for c in cols if c != "ms_max"}
                up["ms_max"] = case((ins.excluded.ms_max > ApiHour.ms_max, ins.excluded.ms_max), else_=ApiHour.ms_max)
                db.execute(ins.on_conflict_do_update(index_elements=["hour", "route"], set_=up))
    except Exception:  # noqa: BLE001  (counting must never break anything)
        log.exception("usage counts could not be saved")


def slot_of(t) -> str:
    """The five minutes `t` falls in."""
    return t.strftime("%Y-%m-%dT%H:") + f"{t.minute - t.minute % 5:02d}"


def beat() -> None:
    """The scheduled check reached the server and its database: note that these five minutes were up."""
    slot = slot_of(utcnow())
    if slot in _beaten:
        return
    try:
        with session_scope() as db:
            db.execute(_insert(UptimeSlot).values(slot=slot).on_conflict_do_nothing(index_elements=["slot"]))
        _beaten.clear()
        _beaten.add(slot)
    except Exception:  # noqa: BLE001
        log.exception("uptime could not be saved")


def cleanup(db) -> None:
    now = utcnow()
    old = (now - timedelta(days=90)).strftime("%Y-%m-%d")
    db.execute(delete(ApiHour).where(ApiHour.hour < old))
    db.execute(delete(UptimeSlot).where(UptimeSlot.slot < old))
    db.execute(delete(UseDay).where(UseDay.day < (now - timedelta(days=400)).strftime("%Y-%m-%d")))


def reset() -> None:
    global _last_flush
    with _lock:
        _uses.clear()
        _api.clear()
        _open.clear()
        _beaten.clear()
        _last_flush = 0.0
