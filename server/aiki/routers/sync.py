"""Sync: push changes, pull changes, and a live event stream."""
from __future__ import annotations

import asyncio
import json
from collections import Counter

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import ratelimit, runtime
from ..db import get_db, session_scope
from ..deps import Ctx, current_user, err, workspace_ctx
from ..models import Membership, Workspace
from ..services import access, bus, files, store, usage
from ..services import push as webpush

router = APIRouter(prefix="/api/w/{wid}", tags=["sync"])


class PushIn(BaseModel):
    ops: list[dict]


@router.post("/sync/push")
def push(body: PushIn, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    ratelimit.limit(request, "push", 600, 60, c.user.id)
    if len(body.ops) > 200:
        raise err(413, "too_many", "Too many changes in one request.")
    res = store.apply_ops(db, c.ws, c.user, c.role, body.ops)
    for part, n in Counter(access.KIND_PARTS.get(o.get("k")) for o in res["applied"]).items():
        if part in usage.SYNCED:
            usage.seen(c.user.id, part, n)
    purge = res.pop("purge", [])
    notices = res.pop("notices", [])
    cursor = c.ws.change_seq
    db.commit()
    for n in notices:   # people who were just given work hear about it even with Aiki closed
        if not store.not_paused(db, c.ws.id, [n["to"]]):
            continue
        webpush.notify([n["to"]], n["title"], n["body"], n["url"], tag=n.get("tag"), urgent=True, kind="work")
    if purge:
        from ..services.storage import get_storage
        for k in purge:
            try:
                get_storage().delete(k)
            except Exception:  # noqa: BLE001
                pass
    res["cursor"] = cursor
    return res


@router.get("/sync/pull")
def pull(cursor: int = 0, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    return store.pull(db, c.ws, c.user, c.role, max(0, cursor))


@router.get("/events")
async def events(wid: str, request: Request):
    # Authenticate with a short database session so the stream does not hold a connection open.
    with session_scope() as db:
        user = current_user(request, db)
        ws = db.get(Workspace, wid)
        m = db.get(Membership, (wid, user.id)) if ws else None
        if not ws or not m:
            raise err(404, "not_found", "Workspace not found.")
        if m.suspended_at:
            raise err(403, "suspended", "An admin has paused your access to this workspace.")
        seq = ws.change_seq
    q = bus.watch(wid, seq)
    loop = asyncio.get_running_loop()
    life = 600.0  # reconnect now and then so a revoked session cannot linger
    left = runtime.time_left()
    if left is not None:  # on Vercel: end cleanly before the invocation is stopped; the browser reconnects by itself
        life = max(5.0, min(life, left - 15))
    deadline = loop.time() + life

    async def gen():
        try:
            yield "retry: 3000\n\n"
            yield f"data: {json.dumps({'t': 'hello'})}\n\n"
            while loop.time() < deadline:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.wait_for(q.get(), timeout=max(0.5, min(15, deadline - loop.time())))
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
                    continue
                yield f"data: {json.dumps(item)}\n\n"
            yield f"data: {json.dumps({'t': 'bye'})}\n\n"
        finally:
            bus.unsubscribe(wid, q)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no", "Connection": "keep-alive"})
