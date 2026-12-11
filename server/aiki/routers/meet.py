"""The guest door of a meeting: someone from outside the workspace opens the link from their invitation, types their name and the PIN the host sent,
and gets a pass that works for that one meeting. No account, no access to anything else."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import ratelimit
from ..config import get_settings
from ..db import get_db
from ..deps import err
from ..models import Call, CallPerson
from ..services import calls, meetings

router = APIRouter(prefix="/api/meet", tags=["meet"])


def _open_call(db: Session, cid: str) -> Call:
    call = db.get(Call, cid) if re.fullmatch(r"[a-z0-9_]{3,32}", cid or "") else None
    if not get_settings().calls or not call:
        raise err(404, "not_found", "This meeting was not found. Check the link in your invitation.")
    return call


@router.get("/{cid}")
def info(cid: str, request: Request, db: Session = Depends(get_db)):
    """Just enough for the guest page to say which meeting this is."""
    ratelimit.limit(request, "meet_info", 90, 60)
    call = _open_call(db, cid)
    return {"id": call.id, "title": call.title, "kind": call.kind, "status": call.status, "scheduledFor": calls.ms(call.scheduled_for), "byName": call.created_by_name,
            "open": call.status in ("scheduled", "live") and bool(call.pin_enc)}


class EnterIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    pin: str = Field(min_length=1, max_length=16)


@router.post("/{cid}/enter")
def enter(cid: str, body: EnterIn, request: Request, db: Session = Depends(get_db)):
    ratelimit.limit(request, "meet_enter", 10, 600, cid)                     # one device cannot try PINs quickly
    if not ratelimit.hit(f"meet_enter_call|{cid}", 40, 3600):                # nor can many devices together: a 6-digit PIN has a million possibilities
        raise err(429, "rate_limited", "Too many wrong PINs for this meeting. Ask the host for a new one, then try again later.")
    call = _open_call(db, cid)
    if call.status in ("ended", "cancelled"):
        raise err(409, "call_over", "This meeting has ended." if call.status == "ended" else "This meeting was cancelled.")
    if not meetings.pin_ok(call, body.pin):
        raise err(403, "bad_pin", "That PIN is not right. Ask the host to send it again.")
    name = re.sub(r"\s+", " ", body.name).strip()[:60] or "Guest"
    gid = meetings.new_guest_id()
    label = f"{name} (guest)"
    db.add(CallPerson(call_id=call.id, user_id=gid, name=label, invited=False, seconds=0, joins=0, sid="", state={}))
    db.commit()
    return {"pass": meetings.make_pass(call, gid, label), "wid": call.workspace_id, "id": gid, "name": label, "cid": call.id}
