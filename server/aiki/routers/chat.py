"""Talking to helpers, approving emails, running routines now."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import ratelimit
from ..db import get_db
from ..deps import Ctx, err, workspace_ctx
from ..models import Connection, Entity
from ..services import agent, google, plans, scheduler, store

router = APIRouter(prefix="/api/w/{wid}", tags=["chat"])
EMAIL_RE = re.compile(r"^[^@\s,;<>]{1,64}@[^@\s,;<>]{1,255}\.[^@\s,;<>.]{2,}$")


class SendIn(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    msgId: str | None = Field(default=None, max_length=48)
    files: list[dict] = Field(default_factory=list, max_length=5)
    chat: dict | None = None
    mode: str = "default"


def _out(e: Entity, uid: str):
    return store._entity_out(e, uid)


@router.post("/chats/{cid}/send")
def send(cid: str, body: SendIn, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    ratelimit.limit(request, "send", 60, 60, c.user.id)
    if not store.ID_RE.match(cid) or (body.msgId and not store.ID_RE.match(body.msgId)):
        raise err(422, "bad_id", "Bad id")
    if not plans.ai_available(c.ws):
        raise err(409, "no_ai", "AI is not set up for this workspace yet.")
    plans.check_actions(db, c.ws)
    chat = db.get(Entity, (c.ws.id, cid), with_for_update=True)
    if chat and (chat.kind != "chat" or chat.deleted or chat.owner_id != c.user.id):
        raise err(404, "not_found", "Chat not found.")
    spec = body.chat or {}
    if not chat:
        helper = str(spec.get("helper") or "aiki")
        h = db.get(Entity, (c.ws.id, helper))
        if not h or h.kind != "helper" or h.deleted:
            helper = "aiki"
        chat = store.create_entity(db, c.ws, "chat", {"title": str(spec.get("title") or body.text)[:80], "helper": helper, "at": store.now_ms()}, c.user.id, id=cid)
    uid_msg = body.msgId or store.new_id("m")
    prev = db.get(Entity, (c.ws.id, uid_msg))
    if prev:  # a retried request: hand back the answer that is already on its way
        reply = db.scalar(select(Entity).where(Entity.workspace_id == c.ws.id, Entity.parent_id == cid, Entity.kind == "msg",
                                               Entity.data["replyTo"].as_string() == uid_msg))
        if not reply or prev.owner_id != c.user.id:
            raise err(409, "exists", "That message was already sent.")
        db.rollback()
        return {"chatId": cid, "userMsg": _out(prev, c.user.id), "assistant": _out(reply, c.user.id), "retried": True}
    now = store.now_ms()
    files = []
    for f in body.files[:5]:
        row = db.get(Entity, (c.ws.id, str(f.get("id"))))
        if row and row.kind == "file" and not row.deleted and row.owner_id in (None, c.user.id):
            files.append({"id": row.id, "name": row.data.get("name")})
    um = store.create_entity(db, c.ws, "msg", {"role": "user", "text": body.text, "files": files, "at": now}, c.user.id, id=uid_msg, parent=cid, owner=chat.owner_id)
    am = store.create_entity(db, c.ws, "msg", {"role": "helper", "helper": chat.data.get("helper", "aiki"), "at": now + 1, "state": "working", "steps": [], "text": "", "blocks": [],
                                               "replyTo": uid_msg}, c.user.id, parent=cid, owner=chat.owner_id)
    store.update_entity(db, c.ws, cid, set={"at": now}, user_id=c.user.id)
    out = {"chatId": cid, "userMsg": _out(um, c.user.id), "assistant": _out(am, c.user.id)}
    wid, uid, aid = c.ws.id, c.user.id, am.id
    db.commit()
    agent.start_turn(wid, uid, cid, uid_msg, aid, files, body.mode if body.mode in ("brief", "detailed", "default") else "default")
    return out


@router.post("/chats/{cid}/stop")
def stop(cid: str, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    chat = db.get(Entity, (c.ws.id, cid))
    if not chat or chat.kind != "chat" or chat.owner_id != c.user.id:
        raise err(404, "not_found", "Chat not found.")
    for m in store.entities(db, c.ws.id, "msg", parent=cid):
        if (m.data or {}).get("state") == "working":
            store.update_entity(db, c.ws, m.id, set={"stopReq": True}, user_id=c.user.id)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ approvals
class SendEmailIn(BaseModel):
    to: str | None = None
    subject: str | None = None
    body: str | None = None


def _gmail_conn(db: Session, ws_id: str, uid: str) -> Connection | None:
    rows = list(db.scalars(select(Connection).where(Connection.workspace_id == ws_id, Connection.app_id == "gmail")))
    mine = [r for r in rows if r.user_id == uid]
    shared = [r for r in rows if r.scope == "workspace"]
    return (mine or shared or [None])[0]


@router.post("/approvals/{aid}/send")
def send_approved(aid: str, body: SendEmailIn, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    ratelimit.limit(request, "sendmail", 30, 3600, c.user.id)
    a = db.get(Entity, (c.ws.id, aid), with_for_update=True)
    if not a or a.kind != "approval" or a.deleted or a.owner_id != c.user.id:
        raise err(404, "not_found", "That email was not found.")
    d = dict(a.data or {})
    if d.get("state") != "pending":
        raise err(409, "not_pending", "That email was already handled.")
    for f in ("to", "subject", "body"):
        v = getattr(body, f)
        if v is not None:
            d[f] = v
    to = str(d.get("to") or "").strip()
    if not EMAIL_RE.match(to):
        raise err(422, "bad_recipient", "Add the email address of the person to send it to.")
    conn = _gmail_conn(db, c.ws.id, c.user.id)
    if not conn or conn.state != "on":
        raise err(409, "needs_gmail", "Connect Gmail to send this email.")
    try:
        google.gmail_send(db, conn, to, str(d.get("subject") or ""), str(d.get("body") or ""), c.user.name)
    except google.GoogleError as e:
        if e.reconnect:
            raise err(409, "needs_gmail", "Gmail needs you to connect again. Nothing was sent.") from e
        raise err(502, "send_failed", e.message) from e
    now = store.now_ms()
    d.update(state="sent", sentAt=now, sentTo=to)
    store.update_entity(db, c.ws, aid, set={k: d[k] for k in ("to", "subject", "body", "state", "sentAt", "sentTo")}, user_id=c.user.id)
    ib = d.get("inboxId") and db.get(Entity, (c.ws.id, d["inboxId"]))
    if ib and not ib.deleted:
        store.update_entity(db, c.ws, ib.id, set={"unread": False},
                            append={"thread": [{"who": {"type": "person", "id": c.user.id}, "at": now, "text": f"You approved this email. It was sent to {to} from {conn.account_email or 'your Gmail'}."}]}, user_id=c.user.id)
    store.log_activity(db, c.ws, f"Sent an approved email to {to}", d.get("helper") or "aiki", c.user.id)
    db.commit()
    return {"ok": True, "sentTo": to}


# ------------------------------------------------------------------ routines
@router.post("/routines/{rid}/run")
def run_now(rid: str, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    ratelimit.limit(request, "runnow", 20, 600, c.user.id)
    r = db.get(Entity, (c.ws.id, rid))
    if not r or r.kind != "routine" or r.deleted:
        raise err(404, "not_found", "Routine not found.")
    reminder = str((r.data or {}).get("prompt", "")).lower().startswith("remind me to")
    if not reminder:
        if not plans.ai_available(c.ws):
            raise err(409, "no_ai", "AI is not set up for this workspace yet.")
        plans.check_actions(db, c.ws)
    scheduler.run_async(c.ws.id, rid, manual=True, as_user=c.user.id)
    return {"started": True}
