"""Change notifications.

Every committed write calls publish(workspace_id). Open event streams (SSE) get nudged and the browser
then pulls the changes. On PostgreSQL the nudge is also sent with NOTIFY so other instances hear it.
Correctness never depends on this: browsers also poll.
"""
from __future__ import annotations

import asyncio
import logging
import os
import threading

from sqlalchemy import event, text
from sqlalchemy.orm import Session

log = logging.getLogger("aiki.bus")
INSTANCE = os.urandom(4).hex()
_loop: asyncio.AbstractEventLoop | None = None
_subs: dict[str, set[asyncio.Queue]] = {}
_lock = threading.Lock()
_listener_started = False


def set_loop(loop: asyncio.AbstractEventLoop | None):
    global _loop
    _loop = loop


def subscribe(wid: str) -> asyncio.Queue:
    q: asyncio.Queue = asyncio.Queue(maxsize=50)
    with _lock:
        _subs.setdefault(wid, set()).add(q)
    return q


def unsubscribe(wid: str, q: asyncio.Queue):
    with _lock:
        s = _subs.get(wid)
        if s:
            s.discard(q)
            if not s:
                _subs.pop(wid, None)


def _deliver(wid: str, payload: dict):
    with _lock:
        qs = list(_subs.get(wid, ()))
    for q in qs:
        try:
            q.put_nowait(payload)
        except asyncio.QueueFull:
            pass


def publish_local(wid: str, payload: dict | None = None):
    payload = payload or {"t": "changed"}
    loop = _loop
    if loop and loop.is_running():
        loop.call_soon_threadsafe(_deliver, wid, payload)
    else:
        _deliver(wid, payload)


def mark(db: Session, wid: str):
    """Call inside a transaction; the nudge goes out only if the transaction commits."""
    db.info.setdefault("notify", set()).add(wid)


@event.listens_for(Session, "after_commit")
def _after_commit(session: Session):
    wids = session.info.pop("notify", None)
    if not wids:
        return
    for wid in wids:
        publish_local(wid)
    if _watch_mode():
        return  # other instances notice through their change-counter watcher instead
    try:
        if session.get_bind().dialect.name == "postgresql":
            with session.get_bind().connect() as c:
                for wid in wids:
                    c.execute(text("select pg_notify('aiki_changes', :p)"), {"p": f"{INSTANCE}|{wid}"})
                c.commit()
    except Exception as e:  # noqa: BLE001
        log.warning("pg_notify failed: %s", e)


@event.listens_for(Session, "after_rollback")
def _after_rollback(session: Session):
    session.info.pop("notify", None)


def _watch_mode() -> bool:
    from ..config import get_settings
    return get_settings().is_serverless


# ---------------------------------------------------------------- serverless: watch change counters
# On Vercel there is no long-lived process to hold a LISTEN connection, and Supabase's transaction pooler does not
# support LISTEN anyway. Instead, while this instance has open event streams, one thread reads the change counter of
# the workspaces those streams follow (one small query for all of them) and nudges the streams when a counter moves.
WATCH_INTERVAL = 1.5
_watch_thread: threading.Thread | None = None
_seen: dict[str, int] = {}


def _watch_loop():
    import time
    from sqlalchemy import select
    from ..db import session_scope
    from ..models import Workspace
    global _watch_thread
    while True:
        with _lock:
            wids = list(_subs)
            if not wids:
                _watch_thread = None  # stop; the next subscribe starts a fresh one
                _seen.clear()
                return
        try:
            with session_scope() as db:
                rows = db.execute(select(Workspace.id, Workspace.change_seq).where(Workspace.id.in_(wids))).all()
            nudge = []
            with _lock:
                for wid, seq in rows:
                    old = _seen.get(wid)
                    _seen[wid] = seq
                    if old is not None and seq != old:
                        nudge.append(wid)
                for gone in [w for w in _seen if w not in _subs]:
                    _seen.pop(gone, None)
            for wid in nudge:
                publish_local(wid)
        except Exception as e:  # noqa: BLE001
            log.warning("change watcher error: %s", e)
        time.sleep(WATCH_INTERVAL)


def _ensure_watcher():
    global _watch_thread
    with _lock:
        if _watch_thread is not None and _watch_thread.is_alive():
            return
        _watch_thread = threading.Thread(target=_watch_loop, daemon=True, name="aiki-watch")
        _watch_thread.start()


def watch(wid: str, seq: int | None = None) -> asyncio.Queue:
    """subscribe(), plus the cross-instance watcher when running serverless. seq is the workspace's change counter as
    read when the stream was authorised, so a change made before the watcher's first look still produces a nudge."""
    q = subscribe(wid)
    if _watch_mode():
        if seq is not None:
            with _lock:
                _seen.setdefault(wid, seq)
        _ensure_watcher()
    return q


def start_listener():
    """Listen for nudges from other instances (PostgreSQL only)."""
    global _listener_started
    from ..db import engine, is_postgres
    if _listener_started or not is_postgres() or _watch_mode():
        return
    _listener_started = True

    def run():
        import time
        import psycopg
        url = engine().url.render_as_string(hide_password=False).replace("postgresql+psycopg://", "postgresql://")
        while True:
            try:
                with psycopg.connect(url, autocommit=True) as conn:
                    conn.execute("LISTEN aiki_changes")
                    for n in conn.notifies():
                        inst, _, wid = n.payload.partition("|")
                        if inst != INSTANCE and wid:
                            publish_local(wid)
            except Exception as e:  # noqa: BLE001
                log.warning("listener error: %s", e)
                time.sleep(3)

    threading.Thread(target=run, daemon=True, name="aiki-listen").start()
