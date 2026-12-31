"""Which parts of Aiki a person may use. Set by the people who run Aiki, on the /admin page.

Anyone may sign up. After that, a part can be switched off for one person (User.limits) or for everybody (the "off_for_all"
setting), and a person can be blocked altogether (User.disabled, which sign-in already refuses). The people who run Aiki are
never restricted.

Everything that decides "may this person do that" asks here: every signed-in request (deps.current_user), every saved change
(store.apply_ops), every helper tool, and every job that runs on someone's behalf while they are away.
"""
from __future__ import annotations

import re

from fastapi import HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from ..config import get_settings
from ..models import AppSetting, User

FEATURES = {
    "ai": "AI chat, helpers and pitch decks",
    "applications": "Applications",
    "todos": "To-dos",
    "routines": "Routines",
    "files": "Files",
    "talk": "Team chat",
    "calls": "Calls and meetings",
    "connections": "Gmail, Calendar and Drive",
    "polls": "Polls",
    "docs": "Documents",
    "policies": "Policies",
    "invite": "Inviting people and new workspaces",
}
NEEDS = {"applications": "ai"}  # applications are drafted by the AI, so switching AI off switches them off too
EVERYONE = "off_for_all"  # the key in app_settings
# All a person is ever told. It does not say whether the part is off for them or for everybody.
UNAVAILABLE = "This service is unavailable right now."

_PATHS = [(re.compile(rx), feature, methods) for rx, feature, methods in (
    (r"^/api/w/[^/]+/(chats|approvals|ai)(/|$)", "ai", None),
    (r"^/api/w/[^/]+/applications(/|$)", "applications", None),
    (r"^/api/w/[^/]+/(todos|rules|ledger)(/|$)", "todos", None),
    (r"^/api/w/[^/]+/routines(/|$)", "routines", None),
    (r"^/api/w/[^/]+/files(/|$)", "files", None),
    (r"^/api/w/[^/]+/talk(/|$)", "talk", None),
    (r"^/api/(w/[^/]+/calls|meet)(/|$)", "calls", None),
    (r"^/api/w/[^/]+/apps/", "connections", ("POST",)),
    (r"^/api/apps/google/callback$", "connections", None),
    (r"^/api/w/[^/]+/polls(/|$)", "polls", None),
    (r"^/api/w/[^/]+/policies(/|$)", "policies", None),
    (r"^/api/(w/[^/]+/invites|w)$", "invite", ("POST",)),
)]

# what a saved change is about -> the part it belongs to (inbox and activity are Aiki's own notes, never switched off)
KIND_PARTS = {"todo": "todos", "routine": "routines", "file": "files", "folder": "files", "chat": "ai", "msg": "ai", "approval": "ai",
              "helper": "ai", "ability": "ai", "poll": "polls", "doc": "docs", "policy": "policies"}

# helper tools that reach into a part that may be switched off (the application tools are added by the helper itself)
TOOL_PARTS = {
    "list_todos": "todos", "create_todo": "todos", "update_todo": "todos", "list_overdue": "todos", "mark_followed_up": "todos",
    "create_routine": "routines", "list_files": "files", "read_file": "files", "create_file": "files", "make_deck": "files",
    "team_chat": "talk", "list_meetings": "calls", "read_meeting": "calls", "list_applications": "applications",
    "read_application": "applications", "saved_answers": "applications",
    "search_email": "connections", "read_email": "connections", "list_calendar_events": "connections",
    "drive_search": "connections", "drive_read": "connections", "request_email_approval": "connections",
}


def is_admin(user: User) -> bool:
    return bool(user.email_verified and user.email.lower() in get_settings().admin_set)


def everyone_query():
    """For joining into the query that already loads the signed-in person, so this costs no extra trip to the database."""
    return select(AppSetting.value).where(AppSetting.key == EVERYONE).scalar_subquery()


def off_for_all(db: Session) -> list[str]:
    row = db.get(AppSetting, EVERYONE)
    return [f for f in (row.value if row else []) if f in FEATURES]


def set_off_for_all(db: Session, features: list[str]) -> list[str]:
    value = [f for f in FEATURES if f in features]
    row = db.get(AppSetting, EVERYONE)
    if row is None:
        db.add(AppSetting(key=EVERYONE, value=value))
    else:
        row.value = value
    return value


def remember(user: User, everyone: list | None) -> None:
    user._off_all = list(everyone or [])


def off(user: User) -> set[str]:
    """The parts switched off for this person, by their own switches or by the ones for everybody."""
    if is_admin(user):
        return set()
    everyone = getattr(user, "_off_all", None)
    if everyone is None:
        db = object_session(user)
        everyone = off_for_all(db) if db is not None else []
        remember(user, everyone)
    out = {f for f in [*(user.limits or []), *everyone] if f in FEATURES}
    return out | {f for f, need in NEEDS.items() if need in out}


def can(user: User | None, feature: str) -> bool:
    return bool(user and not user.disabled and feature not in off(user))


def gate(user: User, request: Request) -> None:
    shut = off(user)
    if not shut:
        return
    path = request.url.path
    for rx, feature, methods in _PATHS:
        if feature in shut and (methods is None or request.method in methods) and rx.match(path):
            raise HTTPException(403, detail={"code": "feature_off", "message": UNAVAILABLE})


def tell_admins(db: Session, user: User) -> None:
    """A notification to the people who run Aiki that someone new has joined. Call after the new account is saved."""
    from . import push
    admins = get_settings().admin_set
    if not admins or user.email.lower() in admins:
        return
    ids = [u.id for u in db.scalars(select(User).where(User.email.in_(admins), User.email_verified.is_(True)))]
    push.notify(ids, "New person on Aiki", f"{user.name} ({user.email})", "/admin", tag="signup-" + user.id)
