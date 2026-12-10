"""File logic shared by the API and the helper tools."""
from __future__ import annotations

import hashlib
import io
import mimetypes
import re

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Entity, StoredFile, User, Workspace, new_id
from . import plans, store
from .storage import get_storage, safe_name

TEXT_EXT = {"txt", "md", "csv", "tsv", "json", "log"}
SHEET_EXT = {"csv", "tsv", "xlsx", "xls"}
IMAGE_EXT = {"png", "jpg", "jpeg", "gif", "webp", "svg"}
DOC_EXT = {"txt", "md", "doc", "docx", "rtf", "json", "log"}
INLINE_OK = {"image/png", "image/jpeg", "image/gif", "image/webp", "image/svg+xml", "application/pdf"}
MAX_TEXT_EDIT = 1_500_000
# What can be attached to a to-do or published as a workspace policy: pictures, PDF, CSV, Excel and Word.
ATTACH_EXT = {"png", "jpg", "jpeg", "gif", "webp", "pdf", "csv", "xls", "xlsx", "doc", "docx"}
ATTACH_ACCEPT = ",".join("." + e for e in sorted(ATTACH_EXT))
# The workspace documents library also takes plain text, Markdown and PowerPoint, for product and project documentation.
LIBRARY_EXT = ATTACH_EXT | {"txt", "md", "ppt", "pptx"}
LIBRARY_ACCEPT = ",".join("." + e for e in sorted(LIBRARY_EXT))


def ext(name: str) -> str:
    return (name.rsplit(".", 1)[-1] if "." in name else "").lower()


def kind_of(name: str) -> str:
    e = ext(name)
    return "sheet" if e in SHEET_EXT else "image" if e in IMAGE_EXT else "pdf" if e == "pdf" else "doc" if e in DOC_EXT else "other"


def is_text(name: str) -> bool:
    return ext(name) in TEXT_EXT


def guess_mime(name: str) -> str:
    e = ext(name)
    if e in TEXT_EXT:
        return {"csv": "text/csv", "tsv": "text/tab-separated-values", "json": "application/json"}.get(e, "text/plain")
    return mimetypes.guess_type("x." + e)[0] or "application/octet-stream"


def sniff_ok(name: str, data: bytes) -> bool:
    """Reject files whose bytes do not match an image or PDF extension."""
    e = ext(name)
    head = data[:16]
    if e == "png":
        return head.startswith(b"\x89PNG")
    if e in ("jpg", "jpeg"):
        return head.startswith(b"\xff\xd8")
    if e == "gif":
        return head[:4] == b"GIF8"
    if e == "webp":
        return head[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if e == "pdf":
        return b"%PDF" in data[:1024]
    return True


def sniff_strict(name: str, data: bytes) -> bool:
    """Like sniff_ok, and also checks Word and Excel files, which are zip files (.docx, .xlsx) or old OLE files (.doc, .xls)."""
    e = ext(name)
    if e in ("docx", "xlsx", "pptx"):
        return data[:4] == b"PK\x03\x04"
    if e in ("doc", "xls", "ppt"):
        return data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    return sniff_ok(name, data)


def create_file(db: Session, ws: Workspace, user: User, name: str, data: bytes, *, folder: str | None = None,
                vis: str = "private", id: str | None = None, by: str | None = None, link: dict | None = None) -> Entity:
    """`link` ties the file to a to-do ({"todo": id}), a policy ({"policy": True}) or a library document ({"doc": True}). Those files are shared with the
    workspace, live outside folders, and only the kinds in ATTACH_EXT are accepted."""
    s = get_settings()
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, detail={"code": "too_big", "message": f"Files can be up to {s.max_upload_mb} MB."})
    name = safe_name(name)
    if link:
        if link.get("doc"):
            if ext(name) not in LIBRARY_EXT:
                raise HTTPException(415, detail={"code": "bad_type", "message": "You can add pictures, PDF, CSV, Excel, Word, PowerPoint, text and Markdown files here."})
        elif ext(name) not in ATTACH_EXT:
            raise HTTPException(415, detail={"code": "bad_type", "message": "You can attach pictures, PDF, CSV, Excel and Word files here."})
        folder, vis = None, "shared"
    if not (sniff_strict(name, data) if link else sniff_ok(name, data)):
        raise HTTPException(415, detail={"code": "bad_type", "message": f"“{name}” does not look like a real {ext(name).upper()} file."})
    plans.check_storage(db, ws, len(data))
    if folder:
        f = db.get(Entity, (ws.id, folder))
        if not f or f.kind != "folder" or f.deleted:
            folder = None
    fid = id or new_id("f")
    if db.get(Entity, (ws.id, fid)):
        raise HTTPException(409, detail={"code": "exists", "message": "A file with that id already exists."})
    key = f"{ws.id}/{fid}"
    get_storage().put(key, data)
    now = store.now_ms()
    d = {"name": name, "kind": kind_of(name), "folder": folder, "vis": "shared" if vis != "private" else "private", "size": len(data),
         "mime": guess_mime(name), "blob": True, "by": by or user.id, "at": now, "edited": now}
    if link:
        d.update(link)
    e = store.create_entity(db, ws, "file", d, user.id, id=fid)
    db.add(StoredFile(workspace_id=ws.id, file_id=fid, storage_key=key, size=len(data), mime=d["mime"],
                      sha256=hashlib.sha256(data).hexdigest(), uploaded_by=user.id))
    db.flush()
    return e


def read_bytes(db: Session, ws_id: str, fid: str) -> tuple[bytes, StoredFile] | None:
    sf = db.get(StoredFile, (ws_id, fid))
    if not sf:
        return None
    return get_storage().get(sf.storage_key), sf


def write_text(db: Session, ws: Workspace, e: Entity, user: User, text: str) -> Entity:
    raw = text.encode("utf-8")
    if len(raw) > MAX_TEXT_EDIT:
        raise HTTPException(413, detail={"code": "too_big", "message": "That document is too long to edit here."})
    sf = db.get(StoredFile, (ws.id, e.id))
    if not sf:
        raise HTTPException(404, detail={"code": "not_found", "message": "File not found."})
    plans.check_storage(db, ws, max(0, len(raw) - sf.size))
    get_storage().put(sf.storage_key, raw)
    sf.size = len(raw)
    sf.sha256 = hashlib.sha256(raw).hexdigest()
    return store.update_entity(db, ws, e.id, set={"size": len(raw), "edited": store.now_ms()}, user_id=user.id)  # type: ignore[return-value]


def extract_text(name: str, data: bytes, limit: int = 60_000) -> str | None:
    """Text the helper can read: plain text, CSV, JSON and PDF. None for anything else."""
    e = ext(name)
    if e in TEXT_EXT:
        return data.decode("utf-8-sig", errors="replace")[:limit]
    if e == "pdf":
        try:
            from pypdf import PdfReader
            r = PdfReader(io.BytesIO(data))
            out, n = [], 0
            for pg in r.pages[:40]:
                t = pg.extract_text() or ""
                out.append(t)
                n += len(t)
                if n > limit:
                    break
            txt = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
            return txt[:limit] or None
        except Exception:  # noqa: BLE001
            return None
    return None
