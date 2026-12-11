"""Connected apps. Google (Gmail, Calendar, Drive) is live; the rest of the catalogue is not built yet."""
from __future__ import annotations

import base64
import hashlib
import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import Ctx, current_user, err, workspace_ctx
from ..models import Connection, DrivePick, User, Workspace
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
    # Reconnecting a connection that was made with a broader permission (gmail.readonly or drive.readonly, which Aiki no longer
    # asks for): end the old permission with Google now, before the person agrees to the narrower one.
    mine = db.scalar(select(Connection).where(Connection.workspace_id == c.ws.id, Connection.user_id == c.user.id, Connection.app_id == app_id))
    if mine and google.holds_broader(mine):
        google.drop_broader(db, mine)
        store.log_activity(db, c.ws, f"Ended the old, broader Google permission for {app_id} so it can be connected again with the narrower one", "aiki", c.user.id)
        store.next_change(db, c.ws.id)
        db.commit()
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
        db.execute(delete(DrivePick).where(DrivePick.connection_id == r.id))
        db.delete(r)
    store.next_change(db, c.ws.id)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- Google Drive: the files a person picks
# Drive can work in "picked" mode: Aiki asks Google only for the drive.file permission, which covers just the files the person
# chooses in Google's own file picker. The picker runs on its own small page (/drive-picker) with its own, looser
# Content-Security-Policy, so the main app keeps its strict one. That page gets a short-lived token that cannot reach anything
# but picked files, shows the picker, and sends the chosen ids to the server, which checks each one with Google.
class PickedIn(BaseModel):
    ids: list[str] = Field(default_factory=list, max_length=google.PICK_BATCH)


def _my_drive(db: Session, c: Ctx) -> Connection:
    """The caller's own Drive connection. The picker shows the Google account behind the connection, so nobody else may open it,
    not even for a workspace-wide connection."""
    c.need("member")
    conn = db.scalar(select(Connection).where(Connection.workspace_id == c.ws.id, Connection.user_id == c.user.id, Connection.app_id == "gdrive"))
    if not conn:
        raise err(404, "not_found", "Connect Google Drive first. Only the person who connected it can choose its files.")
    if conn.state != "on":
        raise err(409, "reconnect", "Google needs you to connect Drive again.")
    if google.drive_access(conn) != "picked":
        raise err(400, "not_picker", "This Drive connection does not use the file picker. Disconnect it and connect it again.")
    return conn


def _google_err(e: google.GoogleError):
    return err(409 if e.reconnect else 400, "reconnect" if e.reconnect else "google", e.message)


@router.post("/api/w/{wid}/apps/gdrive/picker")
def picker_config(c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    s = get_settings()
    conn = _my_drive(db, c)
    if not s.google_picker_ready:
        raise err(501, "not_configured", "The Google file picker is not set up on this server yet.")
    try:
        tok = google.picker_token(db, conn)
    except google.GoogleError as e:
        raise _google_err(e)
    db.commit()
    return {"token": tok, "apiKey": s.google_picker_key.strip(), "appId": s.google_app_id, "mimeTypes": google.PICK_MIMES,
            "limit": google.PICK_LIMIT}


@router.post("/api/w/{wid}/apps/gdrive/files")
def pick_files(body: PickedIn, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    conn = _my_drive(db, c)
    try:
        rows = google.pick_files(db, conn, body.ids)
    except google.GoogleError as e:
        db.rollback()
        raise _google_err(e)
    store.log_activity(db, c.ws, f"Chose {len(rows)} Google Drive file{'s' if len(rows) != 1 else ''} for helpers to read", "aiki", c.user.id)
    store.next_change(db, c.ws.id)
    db.commit()
    return {"files": [{"id": r.file_id, "name": r.name, "mime": r.mime} for r in rows]}


@router.delete("/api/w/{wid}/apps/gdrive/files/{fid}")
def unpick_file(fid: str, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    conn = _my_drive(db, c)
    row = db.get(DrivePick, (conn.id, fid))
    if not row:
        raise err(404, "not_found", "That file is not on the list.")
    db.delete(row)
    store.next_change(db, c.ws.id)
    db.commit()
    return {"ok": True}


PICKER_SCRIPT = r"""
(function () {
  var w = new URLSearchParams(location.search).get('w') || '';
  var card = document.getElementById('card'), text = document.getElementById('text'), close = document.getElementById('close');
  var shown = false, finished = false;
  function tell(m) { m.aiki = 'drive-picker'; try { parent.postMessage(m, location.origin); } catch (e) {} }
  function say(t) { card.hidden = false; text.textContent = t; }
  function fail(t) { finished = true; say(t); close.hidden = false; }
  close.addEventListener('click', function () { tell({ closed: true }); });
  function api(path, body) {
    return fetch('/api/w/' + encodeURIComponent(w) + path, { method: 'POST', credentials: 'same-origin',
      headers: { 'X-Requested-With': 'aiki-web', 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) {
        if (!r.ok) throw new Error((j.error && j.error.message) || 'Something went wrong. Try again.');
        return j; }); });
  }
  function show(cfg) {
    var P = google.picker;
    var view = new P.DocsView(P.ViewId.DOCS).setIncludeFolders(false).setSelectFolderEnabled(false).setMode(P.DocsViewMode.LIST).setMimeTypes(cfg.mimeTypes.join(','));
    var picker = new P.PickerBuilder().addView(view).enableFeature(P.Feature.MULTISELECT_ENABLED).setTitle('Choose files for your helpers to read')
      .setOAuthToken(cfg.token).setDeveloperKey(cfg.apiKey).setAppId(cfg.appId).setCallback(function (d) {
        var action = d[P.Response.ACTION];
        if (action === P.Action.PICKED) {
          var ids = (d[P.Response.DOCUMENTS] || []).map(function (x) { return x[P.Document.ID]; });
          say('Adding your files…');
          api('/apps/gdrive/files', { ids: ids }).then(function (j) { finished = true; tell({ done: true, count: (j.files || []).length }); })
            .catch(function (e) { fail(e.message); });
        } else if (action === P.Action.CANCEL) { finished = true; tell({ cancelled: true }); }
      }).build();
    shown = true; card.hidden = true; picker.setVisible(true);
  }
  tell({ ready: true });
  say('Opening Google Drive…');
  setTimeout(function () { if (!shown && !finished) fail("Google's file picker is taking too long to open. Check your connection, and that nothing is blocking apis.google.com or docs.google.com, then try again."); }, 25000);
  api('/apps/gdrive/picker').then(function (cfg) {
    var s = document.createElement('script'); s.src = 'https://apis.google.com/js/api.js'; s.async = true;
    s.onload = function () { gapi.load('picker', { callback: function () { show(cfg); }, onerror: function () { fail("Google's file picker could not load. Try again."); } }); };
    s.onerror = function () { fail("Google's file picker could not load. A content blocker or firewall may be stopping apis.google.com."); };
    document.head.appendChild(s);
  }).catch(function (e) { fail(e.message); });
})();
"""
PICKER_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Choose Drive files</title>
<style>html,body{margin:0;height:100%;background:transparent;font:16px/1.5 system-ui,sans-serif;color:#1d1b2e}
#card{position:fixed;left:50%;top:50%;transform:translate(-50%,-50%);width:min(360px,calc(100vw - 32px));box-sizing:border-box;background:#fff;border-radius:16px;padding:24px;text-align:center;box-shadow:0 8px 32px rgba(0,0,0,.25)}
#text{margin:0 0 16px}#close{font:inherit;min-height:44px;padding:0 20px;border:0;border-radius:12px;background:#3340A3;color:#fff;cursor:pointer}[hidden]{display:none!important}</style></head>
<body><div id="card" role="status" hidden><p id="text"></p><button type="button" id="close" hidden>Close</button></div>
<script>__SCRIPT__</script></body></html>"""
_PICKER_HASH = "'sha256-" + base64.b64encode(hashlib.sha256(PICKER_SCRIPT.encode()).digest()).decode() + "'"
# The hosts below are the ones Google documents for its file picker (api.js, the picker frame on docs.google.com).
PICKER_CSP = ("default-src 'none'; script-src " + _PICKER_HASH + " https://apis.google.com https://www.gstatic.com; style-src 'unsafe-inline' https://www.gstatic.com; "
              "frame-src https://docs.google.com https://drive.google.com https://apis.google.com https://content.googleapis.com https://accounts.google.com; "
              "connect-src 'self' https://apis.google.com https://content.googleapis.com https://www.googleapis.com; img-src data: https://*.gstatic.com https://*.googleusercontent.com; "
              "base-uri 'none'; form-action 'none'; frame-ancestors 'self'")


@router.get("/drive-picker", response_class=HTMLResponse)
def drive_picker_page(w: str = ""):
    """Shown inside a full-screen frame by the app. No secrets in it: every call it makes needs the signed-in cookie."""
    return HTMLResponse(PICKER_HTML.replace("__SCRIPT__", PICKER_SCRIPT), headers={
        "Content-Security-Policy": PICKER_CSP, "Cache-Control": "no-store",
        # Google checks the website an API key is used from, so send the site's address (not the full path) to Google.
        "Referrer-Policy": "strict-origin-when-cross-origin"})
