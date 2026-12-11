"""Uploading, reading and editing files."""
from __future__ import annotations

import math
import secrets

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import ratelimit
from ..config import get_settings
from ..db import get_db
from ..deps import Ctx, err, workspace_ctx
from ..models import Entity, StoredFile, UploadChunk, utcnow
from ..security import sign, unsign
from ..services import files as F
from ..services import plans, store

router = APIRouter(prefix="/api/w/{wid}/files", tags=["files"])


def _file(db: Session, c: Ctx, fid: str) -> Entity:
    e = db.get(Entity, (c.ws.id, fid))
    if not e or e.kind != "file" or e.deleted or not (e.owner_id is None or e.owner_id == c.user.id):
        raise err(404, "not_found", "File not found.")
    if c.rank < 2 and (e.data or {}).get("todo"):  # a file on somebody else's to-do is as private as the to-do
        t = db.get(Entity, (c.ws.id, e.data["todo"]))
        if t and not store.todo_visible(t.data or {}, t.created_by, c.user.id, c.rank):
            raise err(404, "not_found", "File not found.")
    return e


def _out(e: Entity, uid: str) -> dict:
    return store._entity_out(e, uid)


def _link(db: Session, c: Ctx, todo: str | None, policy, doc=None) -> dict | None:
    """A file for a to-do can come from the person who made it, whoever it is assigned to, whoever assigned it, and admins.
    A file for a policy comes from an admin."""
    if todo:
        t = db.get(Entity, (c.ws.id, todo))
        if not t or t.kind != "todo" or t.deleted:
            raise err(404, "not_found", "That to-do was not found.")
        d = t.data or {}
        if c.rank < 2 and c.user.id not in {t.created_by, store.person_id(d.get("assignee")), store.person_id(d.get("assignedBy"))}:
            raise err(403, "forbidden", "Only the people on this to-do can attach files to it.")
        return {"todo": todo}
    if policy and str(policy).lower() not in ("0", "false", ""):
        c.need("admin")
        return {"policy": True}
    if doc and str(doc).lower() not in ("0", "false", ""):
        c.need("member")
        return {"doc": True}
    return None


@router.post("")
async def upload(request: Request, file: UploadFile = File(...), folder: str | None = Form(None), vis: str = Form("private"),
                 id: str | None = Form(None), todo: str | None = Form(None), policy: str | None = Form(None), doc: str | None = Form(None),
                 c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    ratelimit.limit(request, "upload", 120, 600, c.user.id)
    link = _link(db, c, todo, policy, doc)
    cap = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(cap + 1)
    e = F.create_file(db, c.ws, c.user, file.filename or "file", data, folder=folder, vis=vis, id=id, link=link)
    db.commit()
    return {"file": _out(e, c.user.id)}


# ------------------------------------------------------------------ uploads in pieces
# Vercel refuses request bodies over 4.5 MB. Bigger files are sent in pieces (UPLOAD_CHUNK_MB, 4 MB on Vercel): start an
# upload, send each piece, then complete it. The pieces wait in the database and are joined on completion, then go
# through exactly the same checks and storage as a one-request upload. The upload's details travel in a signed token,
# so no piece can be attached to another person's or workspace's upload.
UPLOAD_SALT = "upload"
UPLOAD_TTL = 24 * 3600


class StartIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    size: int = Field(ge=0)
    folder: str | None = None
    vis: str = "private"
    id: str | None = Field(default=None, max_length=48)
    replace: str | None = Field(default=None, max_length=48)  # save new contents into this existing text file
    todo: str | None = Field(default=None, max_length=48)  # attach to this to-do
    policy: bool = False  # publish as a workspace policy (admins)
    doc: bool = False  # add to the workspace documents library


def _chunk_bytes() -> int:
    mb = get_settings().upload_chunk_mb or 0
    return int(mb * 1024 * 1024) if mb > 0 else 0


def _upload(c: Ctx, token: str) -> dict:
    u = unsign(token, UPLOAD_SALT, UPLOAD_TTL)
    if not u or u.get("w") != c.ws.id or u.get("u") != c.user.id:
        raise err(404, "not_found", "That upload has expired. Try again.")
    return u


def _editable_text(db: Session, c: Ctx, fid: str) -> Entity:
    e = _file(db, c, fid)
    if not F.is_text((e.data or {}).get("name", "")):
        raise err(415, "not_text", "Only text files can be edited here.")
    if e.owner_id is None and e.created_by != c.user.id and c.rank < 1:
        raise err(403, "forbidden", "You cannot edit that file.")
    return e


@router.post("/uploads")
def start_upload(body: StartIn, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    ratelimit.limit(request, "upload", 120, 600, c.user.id)
    s = get_settings()
    if body.size > s.max_upload_mb * 1024 * 1024:
        raise err(413, "too_big", f"Files can be up to {s.max_upload_mb} MB.")
    if body.id and not store.ID_RE.match(body.id):
        raise err(422, "bad_id", "Bad id")
    if body.replace:
        e = _editable_text(db, c, body.replace)
        sf = db.get(StoredFile, (c.ws.id, e.id))
        plans.check_storage(db, c.ws, max(0, body.size - (sf.size if sf else 0)))
    else:
        plans.check_storage(db, c.ws, body.size)  # checked again on completion; this fails early, before any upload
    if body.todo or body.policy or body.doc:
        _link(db, c, body.todo, body.policy, body.doc)
        if F.ext(body.name) not in (F.LIBRARY_EXT if body.doc else F.ATTACH_EXT):
            raise err(415, "bad_type", "That kind of file cannot be added here.")
    size = _chunk_bytes() or max(1, body.size)
    n = max(1, math.ceil(body.size / size))
    tok = sign({"w": c.ws.id, "u": c.user.id, "k": "up_" + secrets.token_hex(16), "name": body.name, "size": body.size, "n": n, "cs": size,
                "folder": body.folder, "vis": body.vis, "id": body.id, "replace": body.replace, "todo": body.todo, "policy": body.policy, "doc": body.doc}, UPLOAD_SALT)
    return {"upload": tok, "chunkSize": size, "chunks": n}


@router.put("/uploads/{token}/{n}")
async def put_chunk(token: str, n: int, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    u = _upload(c, token)
    if not 0 <= n < u["n"]:
        raise err(422, "bad_chunk", "Bad piece number.")
    want = u["cs"] if n < u["n"] - 1 else u["size"] - u["cs"] * (u["n"] - 1)
    data = bytearray()
    async for part in request.stream():
        data += part
        if len(data) > want:
            break
    if len(data) != want:
        raise err(422, "bad_chunk", "That piece arrived damaged. Try the upload again.")

    def save():  # off the event loop: a 4 MB write should not stall other requests on this instance
        db.merge(UploadChunk(upload_id=u["k"], n=n, data=bytes(data), created_at=utcnow()))
        db.commit()
    await run_in_threadpool(save)
    return {"ok": True}


@router.post("/uploads/{token}/complete")
def complete_upload(token: str, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    u = _upload(c, token)
    rows = db.execute(select(UploadChunk.n, UploadChunk.data).where(UploadChunk.upload_id == u["k"]).order_by(UploadChunk.n)).all()
    if not rows and u.get("id") and not u.get("replace"):  # a retry after a reply that got lost: it is already done
        done = db.get(Entity, (c.ws.id, u["id"]))
        if done and done.kind == "file" and not done.deleted and done.created_by == c.user.id:
            return {"file": _out(done, c.user.id)}
    if [r.n for r in rows] != list(range(u["n"])):
        raise err(409, "incomplete", "Some of the file is missing. Try the upload again.")
    data = b"".join(r.data for r in rows)
    if len(data) != u["size"]:
        raise err(409, "incomplete", "Some of the file is missing. Try the upload again.")
    db.execute(delete(UploadChunk).where(UploadChunk.upload_id == u["k"]))
    if u.get("replace"):
        e = _editable_text(db, c, u["replace"])
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as ex:
            raise err(415, "not_text", "That is not plain text.") from ex
        e = F.write_text(db, c.ws, e, c.user, text)
    else:
        e = F.create_file(db, c.ws, c.user, u["name"] or "file", data, folder=u.get("folder"), vis=u.get("vis") or "private", id=u.get("id"),
                          link=_link(db, c, u.get("todo"), u.get("policy"), u.get("doc")))
    db.commit()
    return {"file": _out(e, c.user.id)}


class DocIn(BaseModel):
    id: str | None = Field(default=None, max_length=48)
    name: str = Field(max_length=120)
    text: str = ""
    folder: str | None = None
    vis: str = "private"


@router.post("/doc")
def new_doc(body: DocIn, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    if body.id and not store.ID_RE.match(body.id):
        raise err(422, "bad_id", "Bad id")
    e = F.create_file(db, c.ws, c.user, body.name, body.text.encode("utf-8"), folder=body.folder, vis=body.vis, id=body.id)
    db.commit()
    return {"file": _out(e, c.user.id)}


@router.get("/{fid}/content")
def content(fid: str, download: int = 0, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    e = _file(db, c, fid)
    got = F.read_bytes(db, c.ws.id, fid)
    if not got:
        raise err(404, "not_found", "File content is missing.")
    data, sf = got
    name = (e.data or {}).get("name") or "file"
    mime = F.guess_mime(name)
    headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=0, must-revalidate"}
    inline = not download and mime in F.INLINE_OK or (not download and F.is_text(name))
    if F.is_text(name):
        mime = "text/plain; charset=utf-8" if mime in ("text/plain", "application/json") else mime + "; charset=utf-8"
    elif mime not in F.INLINE_OK:
        mime = "application/octet-stream"
    if mime != "application/pdf":
        headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
    q = name.replace('"', "").replace("\r", "").replace("\n", "")
    from urllib.parse import quote
    headers["Content-Disposition"] = f"{'inline' if inline else 'attachment'}; filename=\"{q.encode('ascii', 'ignore').decode() or 'file'}\"; filename*=UTF-8''{quote(name)}"
    return Response(content=data, media_type=mime, headers=headers)


class TextIn(BaseModel):
    text: str


@router.put("/{fid}/text")
def save_text(fid: str, body: TextIn, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("member")
    e = _editable_text(db, c, fid)
    e = F.write_text(db, c.ws, e, c.user, body.text)
    db.commit()
    return {"file": _out(e, c.user.id)}
