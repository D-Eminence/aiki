"""Applications that are waiting on the person become to-dos of theirs, so the deadline counts down where they already look
and the reminders reach their phone.

One to-do per application (and one per reply that asks for something by a date). It follows the application: its wording changes
with what is needed, it is ticked off once the application is marked submitted, and cancelled when the application is skipped,
removed or past its date. A to-do the person deleted is not made again. They are private to the person, even from admins, and
missing one never costs a streak.
"""
from __future__ import annotations

import logging
import time
from datetime import date
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from sqlalchemy import select

from ..db import session_scope
from ..models import ApplyItem, Entity, Membership, User, Workspace, utcnow
from . import push, store

log = logging.getLogger("aiki.apptodos")

NEEDS_YOU = {"needs_info", "ready", "manual", "error"}
OPEN = ("todo", "progress", "blocked", "review")
ASKS = {"action_needed": "Action needed", "interview": "Interview", "shortlisted": "Shortlisted", "accepted": "Accepted"}
MIN_GAP = 30.0
_last = 0.0


def today_of(user: User) -> str:
    try:
        zone = ZoneInfo(user.tz or "Africa/Lagos")
    except Exception:  # noqa: BLE001
        zone = ZoneInfo("Africa/Lagos")
    return utcnow().astimezone(zone).date().isoformat()


def days_between(today: str, due: str) -> int | None:
    try:
        return (date.fromisoformat(due) - date.fromisoformat(today)).days
    except ValueError:
        return None


def _name(item: ApplyItem) -> str:
    return item.title or (urlsplit(item.url).hostname or "").removeprefix("www.") or "an application"


def wanted(item: ApplyItem, today: str) -> list[dict]:
    """What should be on the list for this application."""
    out = []
    name = _name(item)
    due = item.deadline or ""
    if item.status in NEEDS_YOU and not (due and due < today):
        n = len(item.questions or [])
        title, desc = {
            "needs_info": (f"Answer {n} question{'s' if n != 1 else ''}: {name}" if n else f"Answer the questions: {name}",
                           "Aiki needs your answers before this form can be finished."),
            "ready": (f"Check and submit: {name}", "The answers are drafted. Check them, put them on the form and press Submit."),
            "manual": (f"Fill in: {name}", item.note or "Aiki could not fill this one for you."),
            "error": (f"Try again: {name}", item.note or "Drafting did not finish."),
        }[item.status]
        out.append({"key": item.id, "stage": item.status, "title": title, "desc": desc, "due": due})
    if item.status == "submitted":
        for r in item.replies or []:
            when = str(r.get("due") or "")
            if r.get("kind") in ASKS and when and when >= today:
                out.append({"key": f"{item.id}:{r.get('id')}"[:120], "stage": "reply", "title": f"{ASKS[r['kind']]}: {name}",
                            "desc": str(r.get("summary") or ""), "due": when})
                break
    for w in out:
        w["title"] = w["title"][:140]
        w["desc"] = (w["desc"] + (f"\n{item.url}" if item.url else "") + "\nOpen Applications to carry on.")[:4000]
    return out


def _priority(today: str, due: str) -> str:
    left = days_between(today, due) if due else None
    return "high" if left is not None and left <= 7 else "medium"


def sync(ws_id: str, user_id: str) -> list[str]:
    """Brings one person's application to-dos up to date. Returns the titles of the ones newly added."""
    made: list[str] = []
    with session_scope() as db:
        ws, user = db.get(Workspace, ws_id), db.get(User, user_id)
        member = db.scalar(select(Membership.user_id).where(Membership.workspace_id == ws_id, Membership.user_id == user_id, Membership.suspended_at.is_(None)))
        if not ws or not user or user.disabled or not member:
            return made
        today = today_of(user)
        # the lock keeps two passes (the scheduler and a tap) from each adding the same to-do
        items = db.scalars(select(ApplyItem).where(ApplyItem.workspace_id == ws_id, ApplyItem.user_id == user_id)
                           .order_by(ApplyItem.deadline, ApplyItem.id).with_for_update()).all()
        rows = db.scalars(select(Entity).where(Entity.workspace_id == ws_id, Entity.kind == "todo", Entity.created_by == user_id,
                                               Entity.data["application"].as_string().is_not(None))).all()
        have: dict[str, list[Entity]] = {}
        for e in rows:
            have.setdefault(str(e.data.get("application")), []).append(e)
        by_id = {i.id: i for i in items}
        keep: set[str] = set()
        now = store.now_ms()
        for item in items:
            for w in wanted(item, today):
                keep.add(w["key"])
                found = have.get(w["key"])
                if not found:
                    store.create_entity(db, ws, "todo", {
                        "title": w["title"], "desc": w["desc"], "status": "todo", "priority": _priority(today, w["due"]),
                        "assignee": {"type": "person", "id": user_id}, "due": w["due"] or None, "space": None, "comments": [], "log": [],
                        "created": now, "updated": now, "application": w["key"], "appStage": w["stage"], "appDue": w["due"]}, user_id)
                    made.append(w["title"])
                    continue
                e = next((x for x in found if not x.deleted), None)
                if not e:
                    continue          # they took it off their list: leave it off
                d, change, unset = e.data, {}, []
                if d.get("appStage") != w["stage"]:
                    change.update(title=w["title"], desc=w["desc"], appStage=w["stage"])
                    if d.get("status") in ("done", "cancelled"):
                        change["status"] = "todo"
                        unset.append("doneAt")
                if d.get("appDue") != w["due"]:
                    change.update(due=w["due"] or None, appDue=w["due"])
                if d.get("priority") == "medium" and _priority(today, w["due"]) == "high":
                    change["priority"] = "high"
                if change:
                    store.update_entity(db, ws, e.id, set={**change, "updated": now}, unset=unset, user_id=user_id, force=True)
        for key, found in have.items():
            if key in keep:
                continue
            item = by_id.get(key.split(":")[0])
            for e in found:
                if e.deleted or e.data.get("status") not in OPEN:
                    continue
                if item and ":" in key:
                    continue          # a reply's date has passed: it stays until they deal with it
                if item and item.status == "submitted":
                    store.update_entity(db, ws, e.id, set={"status": "done", "doneAt": now, "updated": now, "appStage": "closed"}, user_id=user_id, force=True)
                elif not item or item.status == "skipped" or (item.deadline and item.deadline < today):
                    store.update_entity(db, ws, e.id, set={"status": "cancelled", "updated": now, "appStage": "closed"}, user_id=user_id, force=True)
    return made


def sync_and_tell(ws_id: str, user_id: str, tell: bool = True) -> int:
    """`sync`, with one notification when something new is waiting. Never raises: it must not break what caused it."""
    try:
        made = sync(ws_id, user_id)
    except Exception:  # noqa: BLE001
        log.exception("application to-dos failed")
        return 0
    if made and tell:
        title = "An application needs you" if len(made) == 1 else f"{len(made)} applications need you"
        more = f" (+{len(made) - 1} more on your list)" if len(made) > 1 else ""
        push.notify([user_id], title, made[0] + more, "/?app=1#/todos", tag="applications-todo")
    return len(made)


def tick(*, force: bool = False) -> int:
    """Called by the scheduler: catches everything that changed in the background (drafting, searches, replies)."""
    global _last
    t = time.monotonic()
    if not force and t - _last < MIN_GAP:
        return 0
    _last = t
    with session_scope() as db:
        pairs = db.execute(select(ApplyItem.workspace_id, ApplyItem.user_id).distinct().limit(500)).all()
    return sum(sync_and_tell(ws_id, user_id) for ws_id, user_id in pairs)
