"""Connected apps. Google (Gmail, Calendar, Drive) is live; the rest of the catalogue is not built yet."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import Ctx, current_user, err, workspace_ctx
from ..models import Connection, User, Workspace
from ..services import google, plans, store

log = logging.getLogger("aiki.apps")
router = APIRouter(tags=["apps"])


class ConnectIn(BaseModel):
    scope: str = "personal"


@router.post("/api/w/{wid}/apps/{app_id}/connect")
def connect(app_id: str, body: ConnectIn, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    if app_id not in google.live_apps():
        raise err(400, "coming_soon", "That app is not available yet.")
    if not get_settings().google_enabled:
        raise err(501, "not_configured", "Google is not set up on this server yet. The person running Aiki needs to add Google credentials.")
    scope = "workspace" if body.scope == "workspace" else "personal"
    if scope == "workspace":
        c.need("admin")
    plans.check_apps(db, c.ws, app_id)
    return {"url": google.auth_url(c.ws.id, c.user.id, app_id, scope)}


@router.get("/api/apps/google/callback")
def callback(request: Request, code: str = "", state: str = "", error: str = "", u: User = Depends(current_user), db: Session = Depends(get_db)):
    st = google.read_state(state)
    back = "/#/apps"
    if not st or st.get("u") != u.id:
        return RedirectResponse(back + "?error=state", status_code=303)
    ws_id, app_id, scope = st["w"], st["a"], st["s"]
    role = store.role_of(db, ws_id, u.id)
    if not role or app_id not in google.live_apps():
        return RedirectResponse(back + "?error=access", status_code=303)
    if error or not code:
        return RedirectResponse(f"{back}?error=denied&app={app_id}", status_code=303)
    try:
        tok = google.exchange_code(code)
        want = set(google.app_scopes(app_id))
        if not want <= set((tok.get("scope") or "").split()):
            return RedirectResponse(f"{back}?error=scopes&app={app_id}", status_code=303)  # the person unticked a permission
        ws = db.get(Workspace, ws_id)
        plans.check_apps(db, ws, app_id)
        google.save_connection(db, ws_id, u.id, app_id, scope, tok)
        store.log_activity(db, ws, f"Connected {app_id}", "aiki", u.id)
        db.commit()
    except google.GoogleError:
        db.rollback()
        return RedirectResponse(f"{back}?error=google&app={app_id}", status_code=303)
    except Exception as e:  # noqa: BLE001
        db.rollback()
        log.warning("callback failed: %s", e)
        return RedirectResponse(f"{back}?error=limit&app={app_id}", status_code=303)
    return RedirectResponse(f"{back}?connected={app_id}", status_code=303)


@router.delete("/api/w/{wid}/apps/{app_id}")
def disconnect(app_id: str, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    rows = list(db.scalars(select(Connection).where(Connection.workspace_id == c.ws.id, Connection.app_id == app_id)))
    mine = [r for r in rows if r.user_id == c.user.id]
    shared = [r for r in rows if r.scope == "workspace" and r.user_id != c.user.id]
    todo = mine or (shared if c.rank >= 2 else [])
    if not todo:
        raise err(404, "not_found", "That app is not connected.")
    for r in todo:
        google.revoke(r)
        db.delete(r)
    store.next_change(db, c.ws.id)
    db.commit()
    return {"ok": True}
