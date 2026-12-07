"""Sliding-window rate limiter.

Two places to keep the counts (RATE_LIMIT_BACKEND):
- "memory": in this process. Right for one server process (Docker, Render).
- "db": in the database, shared by every instance. Used automatically on Vercel, where each request can land on a
  different instance, so in-memory counts would never add up.
"""
from __future__ import annotations

import hashlib
import logging
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timezone

from fastapi import HTTPException, Request

log = logging.getLogger("aiki.ratelimit")
_lock = threading.Lock()
_hits: dict[str, deque] = defaultdict(deque)


def client_ip(request: Request) -> str:
    from .runtime import on_vercel
    if on_vercel():
        # Vercel puts the caller's address in these headers and overwrites whatever the caller sent.
        ip = request.headers.get("x-real-ip") or (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
        if ip:
            return ip[:64]
    return (request.client.host if request.client else "") or "unknown"


def _hit_memory(key: str, limit: int, window: float) -> bool:
    now = time.monotonic()
    with _lock:
        q = _hits[key]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        if len(_hits) > 20000:
            for k in [k for k, v in _hits.items() if not v][:5000]:
                _hits.pop(k, None)
        return True


def _hit_db(key: str, limit: int, window: float) -> bool:
    """Sliding window approximated from two fixed windows: this one, plus the share of the previous one still in range."""
    from sqlalchemy import select
    from .db import engine, session_scope
    from .models import RateHit

    w = max(1, int(window))
    now = time.time()
    cur = int(now // w)
    frac = (now - cur * w) / w
    if len(key) > 200:
        key = hashlib.sha256(key.encode()).hexdigest()
    with session_scope() as db:
        rows = dict(db.execute(select(RateHit.win, RateHit.hits).where(RateHit.key == key, RateHit.win.in_((cur - 1, cur)))).all())
        if rows.get(cur - 1, 0) * (1 - frac) + rows.get(cur, 0) >= limit:
            return False
        if engine().dialect.name == "postgresql":
            from sqlalchemy.dialects.postgresql import insert
        else:
            from sqlalchemy.dialects.sqlite import insert
        exp = datetime.fromtimestamp((cur + 2) * w, timezone.utc)
        stmt = insert(RateHit).values(key=key, win=cur, hits=1, expires_at=exp)
        db.execute(stmt.on_conflict_do_update(index_elements=[RateHit.key, RateHit.win], set_={"hits": RateHit.hits + 1}))
    return True


def hit(key: str, limit: int, window: float) -> bool:
    """Record a hit; return False when over the limit."""
    from .config import get_settings
    if get_settings().rate_limit_backend == "db":
        try:
            return _hit_db(key, limit, window)
        except Exception as e:  # noqa: BLE001  (never lock everyone out because the counter store had a hiccup)
            log.warning("rate limit check failed, allowing the request: %s", e)
            return True
    return _hit_memory(key, limit, window)


def limit(request: Request, name: str, limit_: int, window: float, extra: str = ""):
    if not hit(f"{name}|{client_ip(request)}|{extra}", limit_, window):
        raise HTTPException(429, detail={"code": "rate_limited", "message": "Too many attempts. Wait a minute and try again."})


def cleanup() -> int:
    """Delete expired database counters. Called by the scheduled tick."""
    from sqlalchemy import delete
    from .db import session_scope
    from .models import RateHit, utcnow
    with session_scope() as db:
        return db.execute(delete(RateHit).where(RateHit.expires_at < utcnow())).rowcount or 0


def reset():
    with _lock:
        _hits.clear()
