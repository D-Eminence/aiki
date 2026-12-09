"""Plans, limits and usage. Edit PLANS to change prices and limits."""
from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Entity, Invitation, Membership, StoredFile, UsageDay, Workspace, utcnow

# price is in naira per month. limits: None = unlimited.
PLANS: dict[str, dict] = {
    "free": {"name": "Free", "price": 0, "actions_per_day": 20, "routines": 3, "members": 1, "apps": 1, "storage_mb": 100,
             "perks": ["20 helper actions a day", "3 routines", "1 connected app", "Just you", "100 MB of files"]},
    "plus": {"name": "Plus", "price": 5000, "actions_per_day": 200, "routines": None, "members": 3, "apps": None, "storage_mb": 2048,
             "perks": ["200 helper actions a day", "Unlimited routines", "All apps", "Up to 3 people", "2 GB of files"]},
    "business": {"name": "Business", "price": 25000, "actions_per_day": 1000, "routines": None, "members": 25, "apps": None, "storage_mb": 20480,
                 "perks": ["1,000 helper actions a day", "Unlimited routines and apps", "Up to 25 people", "20 GB of files"]},
}
PAID = ("plus", "business")
# What "Free" means while FREE_FOR_ALL is on: nothing is limited. (The platform's Claude key pays for it, so keep an eye on spend.)
FREE_FOR_ALL_PLAN: dict = {"name": "Free", "price": 0, "actions_per_day": None, "routines": None, "members": None, "apps": None, "storage_mb": None,
                           "perks": ["Unlimited helper actions", "Unlimited routines", "All apps", "Unlimited people", "Unlimited files"]}


def free_for_all() -> bool:
    return bool(get_settings().free_for_all)


def plan_of(ws: Workspace) -> dict:
    p = PLANS.get(ws.plan, PLANS["free"])
    return FREE_FOR_ALL_PLAN if p is PLANS["free"] and free_for_all() else p


def today_key(ws: Workspace) -> str:
    try:
        return datetime.now(ZoneInfo(ws.tz)).strftime("%Y-%m-%d")
    except Exception:  # noqa: BLE001
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def used_today(db: Session, ws: Workspace) -> int:
    row = db.get(UsageDay, (ws.id, today_key(ws)))
    return row.used if row else 0


def has_own_key(ws: Workspace) -> bool:
    """The workspace has its own Claude key AND the server lets workspaces use one (ALLOW_OWN_API_KEY)."""
    return bool(ws.ai_key_enc) and get_settings().allow_own_key


def uses_platform_key(ws: Workspace) -> bool:
    return not has_own_key(ws)


def ai_available(ws: Workspace) -> bool:
    return has_own_key(ws) or bool(get_settings().anthropic_api_key)


def check_actions(db: Session, ws: Workspace):
    """Raise 429 when the daily helper-action limit of the plan is used up (platform key only)."""
    if not uses_platform_key(ws):
        return
    lim = plan_of(ws)["actions_per_day"]
    if lim is not None and used_today(db, ws) >= lim:
        raise HTTPException(429, detail={"code": "limit_actions", "message":
                            f"You have used all {lim} helper actions for today on the {plan_of(ws)['name']} plan. They reset tomorrow, or you can upgrade.",
                            "limit": lim})


def bump_usage(db: Session, ws: Workspace, n: int = 1):
    key = today_key(ws)
    row = db.get(UsageDay, (ws.id, key), with_for_update=True)
    if not row:
        row = UsageDay(workspace_id=ws.id, day=key, used=0)
        db.add(row)
        db.flush()
    row.used += n


def storage_used(db: Session, ws_id: str) -> int:
    return int(db.scalar(select(func.coalesce(func.sum(StoredFile.size), 0)).where(StoredFile.workspace_id == ws_id)) or 0)


def check_storage(db: Session, ws: Workspace, add_bytes: int):
    lim = plan_of(ws)["storage_mb"]
    if lim is not None and storage_used(db, ws.id) + add_bytes > lim * 1024 * 1024:
        raise HTTPException(413, detail={"code": "limit_storage", "message": f"Your {plan_of(ws)['name']} plan has {lim} MB of file space and it is full. Delete files or upgrade."})


def count_routines(db: Session, ws_id: str) -> int:
    return int(db.scalar(select(func.count()).select_from(Entity).where(Entity.workspace_id == ws_id, Entity.kind == "routine", Entity.deleted.is_(False))) or 0)


def check_routines(db: Session, ws: Workspace):
    lim = plan_of(ws)["routines"]
    if lim is not None and count_routines(db, ws.id) >= lim:
        raise HTTPException(402, detail={"code": "limit_routines", "message": f"The {plan_of(ws)['name']} plan allows {lim} routines. Upgrade for unlimited routines."})


def count_seats(db: Session, ws_id: str) -> int:
    members = int(db.scalar(select(func.count()).select_from(Membership).where(Membership.workspace_id == ws_id)) or 0)
    pending = int(db.scalar(select(func.count()).select_from(Invitation).where(
        Invitation.workspace_id == ws_id, Invitation.accepted_at.is_(None), Invitation.revoked_at.is_(None), Invitation.expires_at > utcnow())) or 0)
    return members + pending


def check_seats(db: Session, ws: Workspace):
    lim = plan_of(ws)["members"]
    if lim is not None and count_seats(db, ws.id) >= lim:
        raise HTTPException(402, detail={"code": "limit_members", "message": f"The {plan_of(ws)['name']} plan allows {lim} {'person' if lim == 1 else 'people'}. Upgrade to add more."})


def public_plans() -> dict:
    s = get_settings()
    out = {}
    for pid, p in PLANS.items():
        if pid == "free" and free_for_all():
            p = FREE_FOR_ALL_PLAN
        out[pid] = {"name": p["name"], "price": p["price"], "limit": p["actions_per_day"], "perks": p["perks"],
                    "purchasable": pid == "free" or bool(s.paystack_enabled and (s.paystack_plan_plus if pid == "plus" else s.paystack_plan_business))}
    return out


def check_apps(db: Session, ws: Workspace, app_id: str):
    from ..models import Connection
    lim = plan_of(ws)["apps"]
    if lim is None:
        return
    have = {a for (a,) in db.execute(select(Connection.app_id).where(Connection.workspace_id == ws.id)).all()}
    if app_id not in have and len(have) >= lim:
        raise HTTPException(402, detail={"code": "limit_apps", "message": f"The {plan_of(ws)['name']} plan connects {lim} app. Upgrade to connect more."})
