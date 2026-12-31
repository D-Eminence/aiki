"""Your data: export everything, or delete your account."""
from __future__ import annotations

import json
import zipfile
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import ratelimit
from ..config import get_settings
from ..db import get_db
from ..deps import current_user, err
from ..models import AiUse, ApplyFact, ApplyItem, ApplyPref, AuthSession, Connection, Entity, Membership, StoredFile, UseDay, User, Workspace
from ..security import verify_password
from ..services import google, store
from ..services.storage import get_storage
from .auth import clear_cookies, need_fresh_session
from .workspaces import purge_workspace

router = APIRouter(prefix="/api/account", tags=["account"])


class _Sink:
    """Write-only file object for zipfile: collects bytes so a generator can stream them out as they are produced.
    It cannot seek, so zipfile writes sizes after each file (data descriptors) and never goes back."""

    def __init__(self):
        self.buf = bytearray()
        self.pos = 0

    def write(self, b):
        self.buf += b
        self.pos += len(b)
        return len(b)

    def tell(self):
        return self.pos

    def seek(self, *a):
        raise OSError("not seekable")

    def flush(self):
        pass

    def take(self) -> bytes:
        out = bytes(self.buf)
        self.buf.clear()
        return out


def _export_plan(db: Session, u: User) -> tuple[bytes, list[list[tuple[str, str]]]]:
    """Everything in the export: the data as JSON, and the files split into parts (each a list of (path in zip,
    storage key)). A part holds at most EXPORT_PART_MB of files, so on Vercel each download fits in one invocation."""
    out: dict = {"exportedAt": datetime.now(timezone.utc).isoformat(), "user": {"name": u.name, "email": u.email, "tz": u.tz, "lang": u.lang, "prefs": u.prefs},
                 "workspaces": []}
    files: list[tuple[str, str, int]] = []
    rows = db.execute(select(Membership, Workspace).join(Workspace, Workspace.id == Membership.workspace_id).where(Membership.user_id == u.id)
                      .order_by(Workspace.id)).all()
    for m, ws in rows:
        snap = store.snapshot(db, ws, u, m.role)
        for k in ("apps", "members"):
            snap.pop(k, None)
        items = db.scalars(select(ApplyItem).where(ApplyItem.workspace_id == ws.id, ApplyItem.user_id == u.id).order_by(ApplyItem.created_at)).all()
        facts = db.scalars(select(ApplyFact).where(ApplyFact.workspace_id == ws.id, ApplyFact.user_id == u.id).order_by(ApplyFact.updated_at)).all()
        if items or facts:
            snap["applications"] = {
                "items": [{"for": i.scope, "title": i.title, "url": i.url, "deadline": i.deadline, "status": i.status, "note": i.note, "form": i.form,
                           "answers": i.answers, "replies": i.replies, "createdAt": i.created_at, "submittedAt": i.submitted_at} for i in items],
                "savedAnswers": [{"for": f.scope, "question": f.question, "answer": f.answer} for f in facts]}
        out["workspaces"].append(snap)
        for e in db.scalars(select(Entity).where(Entity.workspace_id == ws.id, Entity.kind == "file", Entity.deleted.is_(False)).order_by(Entity.id)):
            if e.owner_id not in (None, u.id):
                continue
            sf = db.get(StoredFile, (ws.id, e.id))
            if sf:
                files.append((f"files/{ws.id}/{e.id}-{(e.data or {}).get('name', 'file')}", sf.storage_key, sf.size or 0))
    cap = (get_settings().export_part_mb or 0) * 1024 * 1024
    parts: list[list[tuple[str, str]]] = [[]]
    used = 0
    for name, key, size in files:
        if cap and parts[-1] and used + size > cap:
            parts.append([])
            used = 0
        parts[-1].append((name, key))
        used += size
    return json.dumps(out, indent=2, default=str).encode(), parts


def _zip_stream(data_json: bytes | None, files: list[tuple[str, str]]):
    sink = _Sink()
    with zipfile.ZipFile(sink, "w", zipfile.ZIP_DEFLATED) as z:
        for name, key in files:
            try:
                blob = get_storage().get(key)
            except Exception:  # noqa: BLE001  (a missing object should not spoil the whole export)
                continue
            z.writestr(name, blob)
            yield sink.take()
        if data_json is not None:
            z.writestr("aiki-data.json", data_json)
    yield sink.take()


@router.get("/export/info")
def export_info(request: Request, u: User = Depends(current_user), db: Session = Depends(get_db)):
    ratelimit.limit(request, "exportinfo", 30, 3600, u.id)
    _, parts = _export_plan(db, u)
    return {"parts": len(parts)}


@router.get("/export")
def export(request: Request, part: int = 1, u: User = Depends(current_user), db: Session = Depends(get_db)):
    ratelimit.limit(request, "export", 5, 3600, f"{u.id}|{part}")  # 5 an hour for each part
    data_json, parts = _export_plan(db, u)
    if not 1 <= part <= len(parts):
        raise err(404, "not_found", "That part of the export does not exist.")
    name = "aiki-export.zip" if len(parts) == 1 else f"aiki-export-part-{part}-of-{len(parts)}.zip"
    # The data itself rides in part 1; the files are spread over all parts.
    return StreamingResponse(_zip_stream(data_json if part == 1 else None, parts[part - 1]), media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


class DeleteIn(BaseModel):
    password: str = ""  # not needed for an account that has no password (made with Google); it types DELETE instead
    confirm: str = ""


@router.post("/delete")
def delete_account(body: DeleteIn, request: Request, response_: None = None, u: User = Depends(current_user), db: Session = Depends(get_db)):
    ratelimit.limit(request, "delacct", 5, 3600, u.id)
    if u.has_password:
        if not verify_password(body.password, u.password_hash):
            raise err(403, "bad_password", "That password is not right.")
    else:
        if body.confirm != "DELETE":
            raise err(422, "confirm", "Type DELETE to confirm.")
        need_fresh_session(request, db, "delete your account")
    erase(db, u)
    from fastapi.responses import JSONResponse
    r = JSONResponse({"ok": True})
    clear_cookies(r)
    return r


def erase(db: Session, u: User) -> None:
    """Delete a person for good: their own workspaces, their private items elsewhere, their connections and sessions. Commits."""
    for ws in db.scalars(select(Workspace).where(Workspace.owner_id == u.id)).all():
        purge_workspace(db, ws)
    db.flush()
    # in workspaces they only belong to: remove their private items, then their seat
    for m in db.scalars(select(Membership).where(Membership.user_id == u.id)).all():
        keys = []
        for e in db.scalars(select(Entity).where(Entity.workspace_id == m.workspace_id, Entity.owner_id == u.id)).all():
            if e.kind == "file":
                sf = db.get(StoredFile, (m.workspace_id, e.id))
                if sf:
                    keys.append(sf.storage_key)
                    db.delete(sf)
        for k in keys:
            try:
                get_storage().delete(k)
            except Exception:  # noqa: BLE001
                pass
        db.execute(delete(Entity).where(Entity.workspace_id == m.workspace_id, Entity.owner_id == u.id))
        db.delete(m)
        store.next_change(db, m.workspace_id)
    for conn in db.scalars(select(Connection).where(Connection.user_id == u.id)).all():
        google.revoke(conn)  # end Aiki's access with Google too, not only our copy of the token
    db.execute(delete(Connection).where(Connection.user_id == u.id))
    for table in (ApplyItem, ApplyFact, ApplyPref):
        db.execute(delete(table).where(table.user_id == u.id))
    db.execute(delete(AuthSession).where(AuthSession.user_id == u.id))
    db.execute(delete(UseDay).where(UseDay.user_id == u.id))
    db.execute(delete(AiUse).where(AiUse.user_id == u.id))
    db.delete(u)
    db.commit()
