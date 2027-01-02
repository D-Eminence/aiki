"""Routines that run by themselves, even when nobody has Aiki open.

A routine row has next_run_at. Every few seconds the scheduler claims routines that are due
(FOR UPDATE SKIP LOCKED, so several server instances never run the same one twice), moves
next_run_at forward, and runs them. A run that is more than two hours late is recorded as missed.

In a normal server process a thread calls tick() every SCHEDULER_INTERVAL seconds. On Vercel there is no process that
stays up, so something outside calls /api/internal/tick on a schedule (Supabase Cron, or Vercel Cron on Pro), and each
routine it claims runs in the background of that request.
"""
from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select

from .. import runtime
from ..config import get_settings
from ..db import session_scope
from ..models import Entity, Membership, User, Workspace
from . import access, agent, mailer, plans, push, store

log = logging.getLogger("aiki.sched")
POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="aiki-routine")
MISSED_AFTER_MS = 2 * 3600 * 1000
_stop = threading.Event()
_thread: threading.Thread | None = None


def start():
    global _thread
    if _thread and _thread.is_alive():
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, daemon=True, name="aiki-scheduler")
    _thread.start()


def stop():
    _stop.set()


def _loop():
    iv = get_settings().scheduler_interval
    while not _stop.is_set():
        try:
            tick()
        except Exception:  # noqa: BLE001
            log.exception("scheduler tick failed")
        _stop.wait(iv)


def stuck_after_ms() -> int:
    """How old a 'working' reply must be before we treat it as abandoned. On Vercel a reply can legitimately run for
    the whole function duration, so wait for that plus a margin."""
    s = get_settings()
    if s.is_serverless:
        return (s.function_max_seconds + 120) * 1000
    return 10 * 60 * 1000


def recover_stuck(older_than_ms: int | None = None):
    """After a restart (or a Vercel invocation that was stopped): messages left 'working' become errors."""
    cutoff = store.now_ms() - (older_than_ms if older_than_ms is not None else stuck_after_ms())
    try:
        with session_scope() as db:
            rows = db.scalars(select(Entity).where(Entity.kind == "msg", Entity.deleted.is_(False), Entity.data["state"].as_string() == "working")).all()
            for e in rows:
                if int((e.data or {}).get("at") or 0) < cutoff:
                    ws = db.get(Workspace, e.workspace_id)
                    store.update_entity(db, ws, e.id, set={"state": "error", "text": "That was interrupted when the server restarted. Please ask again.",
                                                           "steps": [dict(s, state="fail") if s.get("state") == "run" else s for s in (e.data.get("steps") or [])]})
    except Exception:  # noqa: BLE001
        log.exception("recover_stuck failed")


def claim_due(limit: int = 20) -> list[tuple[str, str, int]]:
    """Returns (workspace, routine, due_at) for routines whose time has come, and schedules their next run."""
    now = store.now_ms()
    out = []
    with session_scope() as db:
        rows = db.scalars(select(Entity).where(Entity.kind == "routine", Entity.deleted.is_(False), Entity.next_run_at.is_not(None), Entity.next_run_at <= now)
                          .order_by(Entity.next_run_at).limit(limit).with_for_update(skip_locked=True)).all()
        for e in rows:
            due = e.next_run_at
            d = dict(e.data or {})
            nxt = store.compute_next(d, now)
            d["next"] = nxt
            store.follow_sun(d, nxt)
            e.data = d
            e.next_run_at = nxt
            ws = db.get(Workspace, e.workspace_id)
            e.change_id = store.next_change(db, ws.id)
            e.rev += 1
            out.append((e.workspace_id, e.id, due))
    return out


def tick() -> dict:
    from . import paystack
    with session_scope() as db:
        paystack.expire_plans(db)
    claimed = claim_due()
    for ws_id, rid, due in claimed:
        late = store.now_ms() - due
        runtime.background(POOL, _run_safe, ws_id, rid, late > MISSED_AFTER_MS, False, None)
    from . import reminders, scoring
    out = {"routines": len(claimed), "deadlines": scoring.run_deadlines()}
    try:
        out["reminders"] = reminders.run().get("reminders", 0)   # morning summary, nudges, meetings about to start, unread chat (push)
    except Exception:  # noqa: BLE001
        log.exception("reminders failed")
    try:
        from . import applications, applymail, apptodos, zoho
        out["applications"] = applications.tick()   # daily search for new calls, and drafts still waiting
        out["replies"] = applymail.tick()   # answers to sent applications, from the Gmail chosen for them
        out["zoho"] = zoho.tick()           # and from a connected Zoho mailbox
        out["todos"] = apptodos.tick()      # what is waiting on the person goes on their to-do list
    except Exception:  # noqa: BLE001
        log.exception("applications tick failed")
    return out


def housekeeping() -> dict:
    """Serverless chores that a long-lived process does not need: replies abandoned by stopped invocations, expired
    rate-limit counters, and pieces of uploads that were never completed."""
    from sqlalchemy import delete
    from datetime import timedelta
    from .. import ratelimit
    from ..models import UploadChunk, utcnow
    out = {}
    recover_stuck()
    try:
        out["rateHits"] = ratelimit.cleanup()
        with session_scope() as db:
            from . import usage
            usage.cleanup(db)
            out["uploadChunks"] = db.execute(delete(UploadChunk).where(UploadChunk.created_at < utcnow() - timedelta(days=1))).rowcount or 0
    except Exception:  # noqa: BLE001
        log.exception("housekeeping failed")
    return out


def run_async(ws_id: str, rid: str, manual: bool = False, as_user: str | None = None):
    runtime.background(POOL, _run_safe, ws_id, rid, False, manual, as_user)


def _run_safe(ws_id: str, rid: str, missed: bool, manual: bool, as_user: str | None):
    try:
        run_routine(ws_id, rid, missed=missed, manual=manual, as_user=as_user)
    except Exception:  # noqa: BLE001
        log.exception("routine %s failed", rid)


def _quiet_now(user: User) -> bool:
    if not (user.prefs or {}).get("notif", {}).get("quiet"):
        return False
    try:
        h = datetime.now(ZoneInfo(user.tz)).hour
    except Exception:  # noqa: BLE001
        return False
    return h >= 22 or h < 7


def run_routine(ws_id: str, rid: str, *, missed: bool = False, manual: bool = False, as_user: str | None = None) -> dict:
    t0 = store.now_ms()
    with session_scope() as db:
        r = db.get(Entity, (ws_id, rid))
        ws = db.get(Workspace, ws_id)
        if not r or r.deleted or not ws:
            return {"skipped": True}
        d = dict(r.data or {})
        owner_id = as_user or r.created_by
        mem = db.get(Membership, (ws_id, owner_id)) if owner_id else None
        if not mem:  # the person who made it has left: use the workspace owner
            owner_id = ws.owner_id
        user = db.get(User, owner_id)
        name, prompt, helper = d.get("name", "Routine"), d.get("prompt", ""), d.get("helper") or "aiki"
        user_tz, notif = user.tz, dict((user.prefs or {}).get("notif") or {})
        user_email, user_name, quiet = user.email, user.name, _quiet_now(user)
        ai_ok = plans.ai_available(ws)
        allowed, ai_mine = access.can(user, "routines"), access.can(user, "ai")
        over = False
        if not manual:
            try:
                plans.check_actions(db, ws)
            except Exception:  # noqa: BLE001
                over = True
        db.expunge_all()
    reminder = prompt.lower().startswith("remind me to")
    status, text, blocks, refs = "ok", "", [], {}
    if not allowed:
        status, text = "failed", access.UNAVAILABLE
    elif missed:
        status, text = "missed", f"This routine was due while Aiki was not running, so I skipped it. The next run is already scheduled."
    elif reminder:
        text = prompt[len("remind me to"):].strip(" .") or name
        text = f"Reminder: {text}"
    elif not ai_mine:
        status, text = "failed", access.UNAVAILABLE
    elif not ai_ok:
        status, text = "failed", "AI is not set up for this workspace yet, so I could not run this. A workspace admin can add a Claude API key in Settings."
    elif over:
        status, text = "failed", "The helper-action limit for today was used up, so this run was skipped."
    else:
        try:
            text, blocks, refs = agent.run_prompt(ws_id, owner_id, helper, prompt or name)
        except agent.AgentError as e:
            status, text = "failed", e.friendly
        except Exception:  # noqa: BLE001
            log.exception("routine run crashed")
            status, text = "failed", "Something went wrong while I was working on that."
    now = store.now_ms()
    # a nudge is a tap on the shoulder at a time of day: it goes to the phone and nowhere else, so the Inbox does not fill with them
    nudge = reminder and bool(d.get("nudge")) and status in ("ok", "missed")
    if nudge and status == "ok":
        text = text.removeprefix("Reminder: ")
        text = text[:1].upper() + text[1:]
        push.notify([owner_id], name, text, "/?app=1#/routines", tag="rt-" + rid[:24], urgent=True, ttl=3600)
    run = {"at": now, "status": status, "preview": " ".join(text.split())[:140], "manual": manual, "ms": now - t0}
    with session_scope() as db:
        ws = db.get(Workspace, ws_id)
        r = db.get(Entity, (ws_id, rid))
        if not r or r.deleted:
            return run
        runs = (list((r.data or {}).get("runs") or []) + [run])[-20:]
        store.update_entity(db, ws, rid, set={"runs": runs, "last": now}, user_id=owner_id)
        if nudge:
            return run
        if status != "missed":
            title = f"{name}" if status == "ok" else f"{name} did not run"
            ib = store.inbox_item(db, ws, owner_id, title, text, helper=helper, kind="routine" if status == "ok" else "system", ref={"type": "routine", "id": rid})
            if blocks:
                store.update_entity(db, ws, ib.id, set={"blocks": blocks, "refs": refs})
            store.log_activity(db, ws, f"Ran the routine “{name}”" if status == "ok" else f"The routine “{name}” could not run", helper, owner_id)
        else:
            store.log_activity(db, ws, f"Skipped the routine “{name}” because it was due while Aiki was off", helper, owner_id)
    if status in ("ok", "failed") and notif.get("email") and not quiet and user_email:
        mailer.send_async(user_email, f"{name}: {'done' if status == 'ok' else 'needs attention'}", f"{text[:1500]}\n\nOpen Aiki: {mailer.link('/#/inbox')}")
    return run
