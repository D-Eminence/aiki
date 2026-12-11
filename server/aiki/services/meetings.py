"""Inviting people to a meeting by email, and letting in people from outside the workspace.

Someone whose email belongs to a person in the workspace is added to the meeting and joins the way anyone in the workspace does, with
no PIN. Anyone else gets a link and a 6-digit PIN from the host. They type their name and the PIN, and get a pass for that one meeting:
no account, no way into anything else in the workspace.
"""
from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Call, CallInvite, CallPerson, Membership, User, Workspace, utcnow
from ..security import decrypt, encrypt, safe_eq, sign, unsign
from . import mailer, store, talk

MAX_INVITES = 30           # email addresses on one meeting
PASS_TTL = 12 * 3600       # how long a guest's pass works
EMAIL_RE = re.compile(r"^[^@\s,;<>()\[\]]+@[^@\s,;<>()\[\]]+\.[^@\s,;<>()\[\]]{2,}$")


def clean_emails(raw: list[str]) -> list[str]:
    """Lower-cased, without repeats. Raises ValueError("address") for the first one that is not an email address."""
    out: list[str] = []
    for r in raw or []:
        for piece in re.split(r"[,;\s]+", str(r or "")):
            e = piece.strip().strip("<>").lower()
            if not e:
                continue
            if len(e) > 254 or not EMAIL_RE.match(e):
                raise ValueError(e)
            if e not in out:
                out.append(e)
    return out


# ------------------------------------------------------------------ the PIN
def new_pin() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def pin_of(call: Call) -> str | None:
    return decrypt(call.pin_enc)


def ensure_pin(call: Call) -> str:
    pin = pin_of(call)
    if not pin:
        pin = new_pin()
        call.pin_enc = encrypt(pin)
    return pin


def new_pin_for(call: Call) -> str:
    pin = new_pin()
    call.pin_enc = encrypt(pin)
    return pin


def pin_ok(call: Call, typed: str) -> bool:
    pin = pin_of(call)
    return bool(pin) and safe_eq(pin, re.sub(r"\D", "", typed or ""))


# ------------------------------------------------------------------ a guest's pass
def new_guest_id() -> str:
    return "g_" + secrets.token_hex(8)


def make_pass(call: Call, guest_id: str, name: str) -> str:
    return sign({"g": guest_id, "c": call.id, "w": call.workspace_id, "n": name}, "meet")


def read_pass(token: str) -> dict | None:
    p = unsign(token or "", "meet", PASS_TTL)
    return p if p and all(isinstance(p.get(k), str) for k in ("g", "c", "w", "n")) else None


def guest_user(p: dict) -> User:
    """A stand-in for the guest (never saved): the call code only needs an id and a name."""
    return User(id=p["g"], name=p["n"], email="")


# ------------------------------------------------------------------ inviting
def role_in(db: Session, ws: Workspace, user_id: str) -> str | None:
    return db.scalar(select(Membership.role).where(Membership.workspace_id == ws.id, Membership.user_id == user_id))


def invites_of(db: Session, call: Call) -> list[dict]:
    rows = db.execute(select(CallInvite).where(CallInvite.call_id == call.id).order_by(CallInvite.created_at, CallInvite.email)).scalars().all()
    return [{"email": r.email, "kind": r.kind, "sent": int(r.sends or 0), "sentAt": int(r.sent_at.timestamp() * 1000) if r.sent_at else None} for r in rows]


def when_text(call: Call, tz: str) -> str:
    if call.status == "live":
        return "Happening now"
    if not call.scheduled_for:
        return "Starting now"
    try:
        z = ZoneInfo(tz or "Africa/Lagos")
    except Exception:  # noqa: BLE001
        z = ZoneInfo("Africa/Lagos")
    t = call.scheduled_for.astimezone(z)
    return t.strftime("%a %d %b %Y, %H:%M") + f" ({z.key})"


def invite(db: Session, ws: Workspace, host: User, call: Call, emails: list[str]) -> list[dict]:
    """Records the invitations and returns the emails to send (after the commit). Each email goes to a person in the workspace, with a link to
    the meeting in Aiki, or to an outsider, with a link to the guest page and the PIN."""
    jobs: list[dict] = []
    pin = ensure_pin(call)
    mine = (host.email or "").lower()
    now = utcnow()
    for em in emails:
        if em == mine:
            continue
        u = db.scalar(select(User).where(func.lower(User.email) == em))
        role = role_in(db, ws, u.id) if u else None
        member = bool(u and role and store.ROLE_RANK.get(role, 0) >= 1)
        row = db.get(CallInvite, (call.id, em))
        if row is None:
            row = CallInvite(call_id=call.id, email=em, sends=0)
            db.add(row)
        row.kind = "member" if member else "outside"
        row.user_id = u.id if member else None
        row.sent_at, row.sends = now, (row.sends or 0) + 1
        if member and db.get(CallPerson, (call.id, u.id)) is None:
            db.add(CallPerson(call_id=call.id, user_id=u.id, name=talk.display(u), invited=True, seconds=0, joins=0, sid="", state={}))
        jobs.append({"to": em, "member": member, "user_id": u.id if member else None, "name": (talk.display(u) if member else ""), "pin": None if member else pin})
    return jobs


def deliver(ws: Workspace, host: User, call: Call, jobs: list[dict]) -> None:
    """Sends the emails (and a push notification to people in the workspace). Call after the commit."""
    when = when_text(call, ws.tz)
    for j in jobs:
        mailer.meeting_invite(j["to"], talk.display(host), call.title, when, call.id, pin=j["pin"], member=j["member"], agenda=call.agenda, workspace=ws.name)
        if j["user_id"]:
            from . import push
            push.notify([j["user_id"]], f"{talk.display(host)} invited you to a meeting", f"{call.title or 'Meeting'} · {when}", f"/?app=1#/call/{call.id}", tag=f"meet-{call.id}")


def has_started(call: Call) -> bool:
    return call.status == "live"


def too_early(call: Call) -> bool:
    return call.status == "scheduled" and bool(call.scheduled_for) and call.scheduled_for > utcnow() + timedelta(days=366)


def visitor_view(d: dict) -> dict:
    """What a guest from outside sees of a meeting: its title, agenda, who is on it and the chat during the call. Not the workspace's chat,
    notes or recordings."""
    out = dict(d)
    out["call"] = {**d["call"], "roomId": None, "roomKind": None, "roomName": None}
    out["notes"], out["recordings"] = [], []
    out["admin"] = False
    return out
