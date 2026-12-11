"""How long requests take, and how much of that is the database. Kept in memory, one set per running instance.

Every API answer carries a Server-Timing header ("app" is the whole request, "db" is the time spent in database queries and
the description says how many queries ran), which shows up in the browser's Network tab under Timing. The /admin dashboard
shows the same numbers as percentiles. Each query is one round trip to the database, so the number of queries is what makes a
request slow when the database is far from the server.
"""
from __future__ import annotations

import time
from collections import deque
from contextvars import ContextVar

from sqlalchemy import event

STARTED = time.time()  # when this instance started
COLD_START_MS: float | None = None  # how long start-up took, set once the app is ready
_now: ContextVar[list | None] = ContextVar("aiki_db_stats", default=None)  # [queries, seconds in queries] of the request being served
_ring: deque = deque(maxlen=3000)  # (time, route, ms, queries, db_ms, status)
_slow: deque = deque(maxlen=20)
SLOW_MS = 1000
_NOT_TIMED = ("/events",)  # live streams stay open on purpose


def attach(engine) -> None:
    """Count and time every query the engine runs while a request is being served."""
    @event.listens_for(engine, "before_cursor_execute")
    def _before(conn, cur, stmt, params, ctx, many):  # noqa: ARG001
        ctx._aiki_t = time.perf_counter()

    @event.listens_for(engine, "after_cursor_execute")
    def _after(conn, cur, stmt, params, ctx, many):  # noqa: ARG001
        s = _now.get()
        if s is not None:
            s[0] += 1
            s[1] += time.perf_counter() - getattr(ctx, "_aiki_t", time.perf_counter())


def begin() -> list:
    s = [0, 0.0]
    _now.set(s)
    return s


def record(route: str, ms: float, status: int, s: list) -> None:
    if route.endswith(_NOT_TIMED):
        return
    row = (time.time(), route, ms, s[0], s[1] * 1000, status)
    _ring.append(row)
    if ms >= SLOW_MS:
        _slow.append(row)


def header(ms: float, s: list) -> str:
    return f'app;dur={ms:.0f}, db;dur={s[1] * 1000:.0f};desc="{s[0]} queries"'


def _pct(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    return sorted_vals[min(len(sorted_vals) - 1, int(round(p * (len(sorted_vals) - 1))))]


def summary(limit: int = 12) -> dict:
    rows = list(_ring)
    by: dict[str, list] = {}
    for r in rows:
        by.setdefault(r[1], []).append(r)
    out = []
    for route, rs in by.items():
        ms = sorted(r[2] for r in rs)
        out.append({"route": route, "count": len(rs), "p50": round(_pct(ms, .5)), "p95": round(_pct(ms, .95)), "max": round(ms[-1]),
                    "queries": round(sum(r[3] for r in rs) / len(rs), 1), "dbMs": round(sum(r[4] for r in rs) / len(rs)),
                    "errors": sum(1 for r in rs if r[5] >= 500)})
    out.sort(key=lambda x: (-x["p95"], -x["count"]))
    api = sorted(r[2] for r in rows if "/api/" in r[1])
    return {"since": int(STARTED * 1000), "uptimeS": int(time.time() - STARTED), "coldStartMs": round(COLD_START_MS) if COLD_START_MS else None,
            "requests": len(rows), "apiP50": round(_pct(api, .5)), "apiP95": round(_pct(api, .95)),
            "apiUnder200": round(100 * sum(1 for v in api if v < 200) / len(api)) if api else None,
            "routes": out[:limit],
            "slow": [{"at": int(r[0] * 1000), "route": r[1], "ms": round(r[2]), "queries": r[3], "status": r[5]} for r in list(_slow)[-8:][::-1]]}


def reset() -> None:
    _ring.clear()
    _slow.clear()
