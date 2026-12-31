"""How much AI each person may use in a calendar month, counted in tokens (what the AI service charges for).

Set on /admin: a person follows the allowance for everybody, or has their own number, or has no limit. Switching AI off
altogether is the "ai" switch in access.py. Only the server's own key is counted, and the people who run Aiki are never limited.

agent.call_claude asks here: before a job starts (a job already running is allowed to finish), and after every answer.
"""
from __future__ import annotations

import logging

from sqlalchemy import func, select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from ..db import is_postgres, session_scope
from ..models import AiUse, AppSetting, User, utcnow

log = logging.getLogger("aiki.allowance")

EVERYONE = "ai_allowance"  # the key in app_settings; absent = no limit
NO_LIMIT = -1              # User.ai_allowance: no limit, whatever everybody else has
LOWEST, HIGHEST = 1_000, 1_000_000_000_000


def month_start() -> str:
    return utcnow().strftime("%Y-%m-01")


def for_everyone(db: Session) -> int | None:
    row = db.get(AppSetting, EVERYONE)
    return row.value if row and isinstance(row.value, int) and row.value > 0 else None


def set_for_everyone(db: Session, value: int | None) -> int | None:
    row = db.get(AppSetting, EVERYONE)
    if value is None or value <= 0:
        if row is not None:
            db.delete(row)
        return None
    if row is None:
        db.add(AppSetting(key=EVERYONE, value=value))
    else:
        row.value = value
    return value


def limit_of(db: Session, user: User) -> int | None:
    """Tokens this person may use a month; None means no limit."""
    from . import access
    if access.is_admin(user) or user.ai_allowance == NO_LIMIT:
        return None
    return user.ai_allowance if user.ai_allowance else for_everyone(db)


def used(db: Session, user_ids: list[str]) -> dict[str, tuple[int, int]]:
    """(tokens, requests) this month, for those who have used any."""
    rows = db.execute(select(AiUse.user_id, func.sum(AiUse.tokens), func.sum(AiUse.requests))
                      .where(AiUse.user_id.in_(user_ids), AiUse.day >= month_start()).group_by(AiUse.user_id))
    return {u: (int(t or 0), int(r or 0)) for u, t, r in rows}


def spent(user_id: str) -> bool:
    """Has this person used up this month's allowance?"""
    with session_scope() as db:
        user = db.get(User, user_id)
        if user is None:
            return False
        limit = limit_of(db, user)
        return limit is not None and used(db, [user_id]).get(user_id, (0, 0))[0] >= limit


def record(user_id: str, usage: dict | None) -> None:
    """Adds what one answer cost, from the `usage` the AI service sends back."""
    tokens = sum(int((usage or {}).get(k) or 0) for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    try:
        with session_scope() as db:
            ins = (postgresql if is_postgres() else sqlite).insert(AiUse).values(user_id=user_id, day=utcnow().strftime("%Y-%m-%d"), tokens=tokens, requests=1)
            db.execute(ins.on_conflict_do_update(index_elements=["user_id", "day"],
                                                 set_={"tokens": AiUse.tokens + ins.excluded.tokens, "requests": AiUse.requests + 1}))
    except Exception:  # noqa: BLE001  (counting must never lose the answer that was just paid for)
        log.exception("could not count AI use")
