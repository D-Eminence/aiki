"""Endpoints for the platform, not for people.

/api/internal/tick does one round of the scheduler: claims routines that are due and runs them, expires lapsed plans,
and tidies up. A normal server process does this by itself every few seconds. On Vercel nothing runs between requests,
so call this on a schedule: Supabase Cron (deploy/supabase/cron.sql, every 30 seconds) or Vercel Cron (Pro plans).
"""
from __future__ import annotations

import hmac

from fastapi import APIRouter, Request

from ..config import get_settings
from ..deps import err
from ..services import scheduler, usage

router = APIRouter(prefix="/api/internal", tags=["internal"])


def _authorised(request: Request) -> bool:
    secret = get_settings().cron_secret
    if not secret:
        return False
    got = request.headers.get("authorization", "")
    return hmac.compare_digest(got.encode(), f"Bearer {secret}".encode())


@router.api_route("/tick", methods=["GET", "POST"])
def tick(request: Request):
    if not _authorised(request):
        raise err(401, "unauthorised", "Not allowed.")
    usage.beat()   # the server and its database answered: these five minutes were up
    out = scheduler.tick()
    out.update(scheduler.housekeeping())
    return {"ok": True, **out}
