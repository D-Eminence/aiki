"""Applications: one person's list of calls to apply for, their saved answers, and the daily search."""
from __future__ import annotations

import re
from datetime import date, datetime

from fastapi import APIRouter, Body, Depends, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import ratelimit, runtime
from ..db import get_db
from ..deps import Ctx, err, workspace_ctx
from ..models import ApplyFact, ApplyItem, ApplyPref, Membership, User, Workspace, utcnow
from ..security import encrypt, hash_token, random_token, safe_eq
from ..services import access, applications as svc
from ..services import agent, applyagent, applyforms, applymail, applyshare, apptodos, browseagent, cloudbrowser, google, mailbridge, plans, store, zoho

router = APIRouter(prefix="/api/w/{wid}/applications", tags=["applications"])


class NewIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    scope: str = "me"


class ItemIn(BaseModel):
    scope: str | None = None
    title: str | None = Field(None, max_length=200)
    deadline: str | None = Field(None, max_length=10)  # YYYY-MM-DD, or "" to clear it
    url: str | None = Field(None, max_length=2000)
    pasted: str | None = Field(None, max_length=20000)
    answers: dict[str, str | list[str]] | None = None
    status: str | None = None


class PageField(BaseModel):
    key: str = Field(pattern=r"^k\d{1,4}$")
    type: str = Field(max_length=20)
    title: str = Field(max_length=2000)
    help: str = Field("", max_length=4000)
    required: bool = False
    options: list[str] = Field(default_factory=list, max_length=300)


class PageIn(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    title: str = Field("", max_length=300)
    about: str = Field("", max_length=4000)
    scope: str = "me"
    fields: list[PageField] = Field(min_length=1, max_length=200)


class Reply(BaseModel):
    q: str = Field(min_length=1, max_length=600)
    answer: str = Field(max_length=8000)
    both: bool = False


class RepliesIn(BaseModel):
    replies: list[Reply] = Field(max_length=60)


class RewriteIn(BaseModel):
    field: str = Field(max_length=20)
    ask: str = Field(min_length=1, max_length=1000)
    now: str = Field("", max_length=8000)   # what is in the box, which may not be saved yet


class FactIn(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    answer: str = Field(min_length=1, max_length=8000)
    scope: str = "me"


class SettingsIn(BaseModel):
    orgName: str | None = Field(None, max_length=80)
    daily: bool | None = None
    emails: dict[str, str] | None = None
    mail: dict[str, str] | None = None  # which connected Gmail is watched for each side ("" = none)


class FindIn(BaseModel):
    scope: str = "me"


def _scope(s: str) -> str:
    if s not in svc.SCOPES:
        raise err(422, "bad_scope", "Choose who the application is for.")
    return s


def _settings(db: Session, c: Ctx) -> dict:
    return svc.public_settings(svc.prefs_row(db, c.ws.id, c.user.id).data)


def _item(db: Session, c: Ctx, item_id: str) -> ApplyItem:
    item = db.get(ApplyItem, item_id, with_for_update=True)
    if not item or item.workspace_id != c.ws.id or item.user_id != c.user.id:
        raise err(404, "not_found", "That application is not on your list.")
    return item


def _fact(f: ApplyFact) -> dict:
    return {"id": f.id, "scope": f.scope, "question": f.question, "answer": f.answer}


def _mine(c: Ctx):
    return select(ApplyItem).where(ApplyItem.workspace_id == c.ws.id, ApplyItem.user_id == c.user.id)


@router.get("")
def listing(c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    settings = _settings(db, c)
    choices = applymail.choices(db, c.user.id)
    items = db.scalars(_mine(c).order_by(ApplyItem.created_at.desc(), ApplyItem.id).limit(svc.MAX_ITEMS)).all()
    by_id = {x["id"]: x["email"] for x in choices}
    # the form opens in the account chosen for that side, or failing that in the Gmail watched for it
    fill_as = {s: settings["emails"][s] or by_id.get(settings["mail"][s], "") for s in svc.SCOPES}
    out = {"items": [svc.view(i, {**settings, "emails": fill_as}) for i in items],
           "facts": [_fact(f) for f in svc.facts_for(db, c.ws.id, c.user.id)], "settings": settings, "ai": plans.ai_available(c.ws),
           "gmail": {"canRead": google.reading_enabled(), "accounts": choices}}
    db.commit()
    return out


@router.post("")
def add(body: NewIn, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    ratelimit.limit(request, "apply_add", 40, 3600, c.user.id)
    scope = _scope(body.scope)
    links = applyforms.links_in(body.text)
    existing = db.scalars(_mine(c).where(ApplyItem.scope == scope)).all()
    keys = {applyforms.same_call(i.url): i for i in existing if i.url}
    total = db.scalar(select(func.count()).select_from(ApplyItem).where(ApplyItem.workspace_id == c.ws.id, ApplyItem.user_id == c.user.id)) or 0
    made: list[ApplyItem] = []
    already: list[str] = []
    # A long message with questions in it is one form pasted as text, even when it mentions links.
    looks_pasted = len(body.text) > 400 and body.text.count("?") >= 3 and not any(applyforms.is_google_form(u) for u in links)
    if looks_pasted or (not links and len(body.text.strip()) > 80):
        first = next((ln.strip() for ln in body.text.splitlines() if ln.strip()), "Application")
        made.append(ApplyItem(workspace_id=c.ws.id, user_id=c.user.id, scope=scope, url=links[0] if links else "", title=first[:120], status="working",
                              form={"source": "pasted", "about": body.text.strip(), "fields": []}))
    else:
        for url in links:
            key = applyforms.same_call(url)
            if key in keys:
                already.append(keys[key].title or url)
                continue
            item = ApplyItem(workspace_id=c.ws.id, user_id=c.user.id, scope=scope, url=url, title="", status="working")
            keys[key] = item
            made.append(item)
    if not made and not already:
        raise err(422, "no_link", "Paste a link to a form or call, or paste the questions themselves.")
    if total + len(made) > svc.MAX_ITEMS:
        raise err(409, "full", "Your list is full. Delete some old applications first.")
    for n, item in enumerate(made):   # one is drafted now, the rest wait their turn so each has time to finish
        item.status = "working" if n == 0 else "queued"
    db.add_all(made)
    db.flush()
    ids = [i.id for i in made]
    db.commit()
    if ids:
        svc.start_draft(ids[0])
    return {"added": ids, "already": already}


async def raw_body(request: Request) -> bytes:
    """What was shared, whether the phone sent the thing itself or wrapped it in a form."""
    too_big = err(413, "too_big", "That picture is too large. Share a screenshot instead.")
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > applyshare.MAX_BYTES:
        raise too_big
    data = b""
    if request.headers.get("content-type", "").startswith("multipart/form-data"):
        form = await request.form(max_files=2, max_fields=6)
        for _, v in form.multi_items():
            data = v.encode() if isinstance(v, str) else await v.read(applyshare.MAX_BYTES + 1)
            if data:
                break
    else:
        async for piece in request.stream():
            data += piece
            if len(data) > applyshare.MAX_BYTES:
                break
    if len(data) > applyshare.MAX_BYTES:
        raise too_big
    return data


@router.post("/share")
def share(request: Request, data: bytes = Depends(raw_body), c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """A screenshot or link added from the app."""
    ratelimit.limit(request, "apply_share", 60, 3600, c.user.id)
    try:
        return {"id": applyshare.accept(db, c.ws, c.user, data)}
    except ValueError as e:
        raise err(422, "cannot_read", str(e)) from e


@router.post("/share-key")
def make_share_key(request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """A key for the person's phone shortcut. It can only add to their own list. Making a new one turns the old one off."""
    ratelimit.limit(request, "apply_key", 10, 3600, c.user.id)
    key = f"aks.{c.ws.id}.{c.user.id}.{random_token(24)}"
    svc.set_pref(db, c.ws.id, c.user.id, shareKey=hash_token(key))
    db.commit()
    return {"key": key}


@router.delete("/share-key")
def drop_share_key(c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    svc.set_pref(db, c.ws.id, c.user.id, shareKey="")
    db.commit()
    return {"ok": True}


phone = APIRouter(tags=["applications"])


def _key_parts(request: Request, kind: str) -> tuple[str, str, str]:
    """(key, workspace id, user id) from a key of this kind, or three empty strings."""
    auth = request.headers.get("authorization", "").strip()
    key = auth[7:].strip() if auth.lower().startswith("bearer ") else auth
    parts = key.split(".")
    if len(parts) != 4 or parts[0] != kind or len(key) > 200:
        return "", "", ""
    return key, parts[1], parts[2]


def _still_in(db: Session, wid: str, uid: str) -> tuple[Workspace, User] | None:
    member = db.scalar(select(Membership).where(Membership.workspace_id == wid, Membership.user_id == uid))
    ws, user = db.get(Workspace, wid), db.get(User, uid)
    if not member or member.suspended_at or not ws or not user or not access.can(user, "applications") or store.ROLE_RANK.get(member.role) is None:
        return None
    return ws, user


def _key_owner(request: Request, db: Session) -> tuple[Workspace, User] | None:
    key, wid, uid = _key_parts(request, "aks")
    row = db.get(ApplyPref, (wid, uid)) if key else None
    if not row or not (row.data or {}).get("shareKey") or not safe_eq(row.data["shareKey"], hash_token(key)):
        return None
    return _still_in(db, wid, uid)


@phone.post("/api/share", response_class=PlainTextResponse)
def from_phone(request: Request, data: bytes = Depends(raw_body), db: Session = Depends(get_db)):
    """The phone shortcut. Answers in plain words, which the phone shows."""
    ratelimit.limit(request, "apply_phone", 60, 3600)
    owner = _key_owner(request, db)
    if not owner:
        return PlainTextResponse("Aiki did not accept this key. Make a new one under Applications, Share from phone.", status_code=401)
    try:
        applyshare.accept(db, *owner, data)
    except ValueError as e:
        return PlainTextResponse(str(e), status_code=422)
    return PlainTextResponse("Sent to Aiki. It is being read now.")


class InboxIn(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s<>]+@[^@\s<>]+$")


def _words(value: object, limit: int) -> str:
    """Text from a real inbox, made safe to keep: cut to size, with no NUL and no half of an emoji left by the cut."""
    return str(value or "")[:limit].replace("\x00", "").encode("utf-8", "replace").decode("utf-8")


def _emails(raw: object) -> list[dict]:
    """The emails a script handed in. One odd message is trimmed or left out; it never stops the others."""
    out = []
    for m in raw[:30] if isinstance(raw, list) else []:
        if isinstance(m, dict) and re.fullmatch(r"[A-Za-z0-9_-]{4,64}", str(m.get("id") or "")):
            out.append({"id": str(m["id"]), "from": _words(m.get("sender"), 300), "subject": _words(m.get("subject"), 500),
                        "date": _words(m.get("date"), 100), "text": _words(m.get("text"), 2500)})
    return out


@router.post("/inbox-script")
def inbox_script(request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """The reply-check script, with a one-time code, and the settings file that keeps it read-only."""
    ratelimit.limit(request, "apply_inbox", 20, 3600, c.user.id)
    script = mailbridge.new_code(db, c.ws.id, c.user.id)
    db.commit()
    return {"script": script, "manifest": mailbridge.MANIFEST}


@router.delete("/inboxes")
def drop_inboxes(c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    svc.set_pref(db, c.ws.id, c.user.id, inboxes=[], mailCode=None)
    db.commit()
    return {"ok": True}


class ZohoIn(BaseModel):
    region: str = Field("com", max_length=8)
    clientId: str = Field(pattern=r"^\s*1000\.[A-Za-z0-9]{10,120}\s*$")
    clientSecret: str = Field(pattern=r"^\s*[A-Za-z0-9]{20,200}\s*$")
    code: str = Field(pattern=r"^\s*1000\.[A-Za-z0-9.]{20,200}\s*$")


@router.post("/zoho")
def zoho_connect(body: ZohoIn, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """Connects a Zoho mailbox for reply tracking with the person's own read-only key, then looks at it straight away."""
    ratelimit.limit(request, "apply_zoho", 10, 3600, c.user.id)
    if body.region not in zoho.REGIONS:
        raise err(422, "bad_region", "Choose the Zoho website you sign in at.")
    try:
        box = zoho.connect(body.region, body.clientId.strip(), body.clientSecret.strip(), body.code.strip())
    except zoho.ZohoError as e:
        raise err(400, "zoho", str(e)) from e
    svc.set_pref(db, c.ws.id, c.user.id, zoho={**box, "checked": utcnow().isoformat()})
    db.commit()
    zoho.start_check(c.ws.id, c.user.id)
    return {"email": box["email"]}


@router.delete("/zoho")
def zoho_off(c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    box = (svc.prefs_row(db, c.ws.id, c.user.id).data or {}).get("zoho")
    svc.set_pref(db, c.ws.id, c.user.id, zoho=None)
    db.commit()
    if box:
        zoho.revoke(box)
    return {"ok": True}


@phone.post("/api/mail-in/connect")
def inbox_connect(body: InboxIn, request: Request, db: Session = Depends(get_db)):
    ratelimit.limit(request, "apply_connect", 20, 3600)
    code, wid, uid = _key_parts(request, "akc")
    key = mailbridge.connect(db, wid, uid, code, body.email.lower()) if code and _still_in(db, wid, uid) else None
    if not key:
        raise err(401, "bad_code", "That code has been used or is too old. Copy the script from Aiki again.")
    db.commit()
    return {"key": key}


@phone.post("/api/mail-in")
def mail_in(request: Request, body: dict = Body(), db: Session = Depends(get_db)):
    ratelimit.limit(request, "apply_mail_in", 120, 3600)
    key, wid, uid = _key_parts(request, "akm")
    if not key or not _still_in(db, wid, uid) or not mailbridge.seen(db, wid, uid, key):
        raise err(401, "bad_key", "Aiki did not accept this inbox. Connect it again from Applications, Reply tracking.")
    db.commit()
    mail = _emails(body.get("emails"))
    if mail:
        runtime.background(svc.POOL, applymail.take, wid, uid, mail)
    return {"ok": True}


@router.post("/page")
def from_page(body: PageIn, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """A website's own form, sent by the person's "Aiki Fill" bookmark."""
    ratelimit.limit(request, "apply_page", 60, 3600, c.user.id)
    scope = _scope(body.scope)
    form = applyforms.page_form(body.url, body.title, body.about, [f.model_dump() for f in body.fields])
    if not form:
        raise err(422, "no_form", "I found no questions I can use on that page.")
    key = applyforms.same_call(form["url"])
    listed = [i for i in db.scalars(_mine(c).with_for_update()).all()
              if i.url and i.status not in ("submitted", "skipped") and applyforms.same_call(i.url) == key]
    item = next((i for i in listed if i.scope == scope), listed[0] if listed else None)
    if item and item.status == "working" and not svc.stale(item):
        if item.scope == scope and applyforms.shape(item.form) == applyforms.shape(form):
            return {"id": item.id}
        raise err(409, "working", "This one is still being drafted. Try again in a minute.")
    if item and item.scope == scope and item.status in ("ready", "needs_info") and applyforms.shape(item.form) == applyforms.shape(form):
        item.form = form   # the same questions: keep the drafted answers, note where they are on the page now
        item.updated_at = utcnow()
        db.commit()
        return {"id": item.id}
    if not item:
        total = db.scalar(select(func.count()).select_from(ApplyItem).where(ApplyItem.workspace_id == c.ws.id, ApplyItem.user_id == c.user.id)) or 0
        if total >= svc.MAX_ITEMS:
            raise err(409, "full", "Your list is full. Delete some old applications first.")
        item = ApplyItem(workspace_id=c.ws.id, user_id=c.user.id, title="")
        db.add(item)
    item.scope, item.url, item.form, item.answers, item.questions = scope, form["url"], form, {}, []
    item.status, item.note, item.updated_at = "working", "", utcnow()
    db.flush()
    item_id = item.id
    db.commit()
    svc.start_draft(item_id)
    return {"id": item_id}


@router.patch("/{item_id}")
def change(item_id: str, body: ItemIn, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    item = _item(db, c, item_id)
    redraft = False
    if body.scope is not None and body.scope != item.scope:
        item.scope = _scope(body.scope)
        item.answers, item.questions = {}, []   # answers drafted for one side must not be sent for the other
        item.form = {k: v for k, v in (item.form or {}).items() if k not in ("check", "draftNotes", "anyway", "deck")}   # judged for the other side
        redraft = True
    if body.title is not None:
        item.title = body.title.strip()
    if body.deadline is not None:
        day = body.deadline.strip()
        if day:
            try:
                day = date.fromisoformat(day).isoformat()
            except ValueError as e:
                raise err(422, "bad_date", "Write the date as year-month-day, like 2027-01-31.") from e
        item.deadline = day
    if body.url is not None and body.url.strip() != item.url:
        links = applyforms.links_in(body.url)
        if not links:
            raise err(422, "no_link", "That is not a link.")
        item.url, item.form, item.answers, item.questions = links[0], {}, {}, []
        redraft = True
    if body.pasted is not None and body.pasted.strip():
        item.form, item.answers, item.questions = {"source": "pasted", "about": body.pasted.strip(), "fields": []}, {}, []
        redraft = True
    if body.answers and not redraft:
        fields = {f["id"]: f for f in (item.form or {}).get("fields") or []}
        answers = dict(item.answers or {})
        for fid, value in body.answers.items():
            f = fields.get(fid)
            if not f or f.get("type") == "file":
                continue
            if value in ("", []):
                answers.pop(fid, None)
                continue
            fitted = applyforms.fit_value(f, value)
            if fitted is None:
                raise err(422, "bad_answer", f"The form will not accept that for “{f['title'][:80]}”.")
            answers[fid] = {"value": fitted, "source": "you", "flags": []}
            if not applyforms.is_declaration(f):   # remembered for the next form; a promise made to one programme is not
                svc.save_fact(db, c.ws.id, c.user.id, item.scope, f["title"], ", ".join(fitted) if isinstance(fitted, list) else fitted)
        item.answers = answers
        item.questions, status = svc.settle(list(fields.values()), answers, item.questions or [])
        if item.status in ("ready", "needs_info", "error"):
            item.status = status
    if body.status is not None:
        if body.status == "submitted":
            item.status, item.submitted_at = "submitted", utcnow()
        elif body.status == "skipped":
            item.status = "skipped"
        elif body.status == "open" and item.status in ("submitted", "skipped"):
            item.submitted_at = None
            fields = (item.form or {}).get("fields") or []
            item.questions, item.status = svc.settle(fields, item.answers or {}, item.questions or []) if fields else ([], "manual")
        else:
            raise err(422, "bad_status", "That is not something you can set.")
    if redraft:
        ratelimit.limit(request, "apply_draft", 60, 3600, c.user.id)
        item.status, item.note, item.submitted_at = "working", "", None
    item.updated_at = utcnow()
    finished = item.status in ("submitted", "skipped")
    db.commit()
    apptodos.sync_and_tell(c.ws.id, c.user.id, tell=False)
    if finished:
        runtime.background(svc.POOL, browseagent.close, item_id)
    if redraft:
        svc.start_draft(item_id)
    return {"ok": True}


@router.post("/{item_id}/replies")
def replies(item_id: str, body: RepliesIn, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """The person answers what was asked. Everything is remembered; the draft is redone only if something needs writing."""
    item = _item(db, c, item_id)
    fields = {f["id"]: f for f in (item.form or {}).get("fields") or []}
    open_q = {svc.norm(q["q"]): q for q in item.questions or []}
    answers = dict(item.answers or {})
    ai = plans.ai_available(c.ws)
    needs_writing, done = False, set()
    for r in body.replies:
        q = open_q.get(svc.norm(r.q))
        text = r.answer.strip()
        if not q or not text:
            continue
        done.add(svc.norm(r.q))
        scope = "both" if r.both else item.scope
        svc.save_fact(db, c.ws.id, c.user.id, scope, q["q"], text)
        placed = 0
        for fid in q["fields"]:
            f = fields.get(fid)
            if not f:
                continue
            # their words go straight in when the question is the form's own, or when nothing can rewrite them
            if ai and svc.norm(f["title"]) != svc.norm(q["q"]) and f["type"] not in applyforms.PICK and f["type"] != "date":
                continue
            fitted = applyforms.fit_value(f, [x.strip() for x in re.split(r"[;\n]", text)] if f["type"] == "checkbox" else text)
            if fitted is not None:
                answers[fid] = {"value": fitted, "source": "you", "flags": []}
                svc.save_fact(db, c.ws.id, c.user.id, scope, f["title"], text)
                placed += 1
        needs_writing = needs_writing or placed < len(q["fields"]) or not q["fields"]
    if not done:
        raise err(422, "no_answer", "Type at least one answer.")
    item.answers = answers
    item.questions, status = svc.settle(list(fields.values()), answers, [q for q in item.questions or [] if svc.norm(q["q"]) not in done])
    if not fields and status == "ready":
        status = "manual"
    redraft = ai and needs_writing
    if redraft:
        ratelimit.limit(request, "apply_draft", 60, 3600, c.user.id)
    item.status = "working" if redraft else status
    item.updated_at = utcnow()
    db.commit()
    apptodos.sync_and_tell(c.ws.id, c.user.id, tell=False)
    if redraft:
        svc.start_draft(item_id)
    return {"ok": True, "redrafting": redraft}


@router.post("/{item_id}/redo")
def redo(item_id: str, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    ratelimit.limit(request, "apply_draft", 90, 3600, c.user.id)
    item = _item(db, c, item_id)
    if item.status in ("submitted", "skipped"):
        raise err(409, "done", "This one is already finished.")
    if item.status == "working" and not svc.stale(item):
        raise err(409, "working", "This one is still being drafted.")
    if item.status != "queued":   # one that was only waiting its turn carries on from where it is
        item.form = _again(item.form or {})
        item.note = ""
    item.status, item.updated_at = "working", utcnow()
    db.commit()
    svc.start_draft(item_id)
    return {"ok": True}


def _again(form: dict) -> dict:
    """The form as it should be for a fresh go: the call's rules are read again, and so are the questions where this server can read them."""
    source = form.get("source")
    if source == "pasted":
        return {**{k: v for k, v in form.items() if k != "check"}, "fields": []}
    if source in ("page", "draft"):   # read in the person's browser, or written for them: there is nothing here to read again
        return {k: v for k, v in form.items() if k != "check"}
    return {k: form[k] for k in ("draftNotes", "anyway", "deck") if k in form}


@router.post("/{item_id}/anyway")
def anyway(item_id: str, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """The person says a rule Aiki thought they fail does not stop them."""
    ratelimit.limit(request, "apply_draft", 90, 3600, c.user.id)
    item = _item(db, c, item_id)
    if item.status in ("submitted", "skipped") or (item.status == "working" and not svc.stale(item)):
        raise err(409, "working", "Try again in a minute.")
    item.form = {**(item.form or {}), "anyway": True}
    item.status, item.note, item.updated_at = "working", "", utcnow()
    db.commit()
    svc.start_draft(item_id)
    return {"ok": True}


class BrowserIn(BaseModel):
    account: str = Field(pattern=r"^\s*[0-9a-fA-F]{32}\s*$")
    token: str = Field(pattern=r"^\s*[A-Za-z0-9_\-]{30,200}\s*$")
    hold: bool = False   # keep a filled form open longer (worth it on Cloudflare's paid plan)


@router.post("/browser/connect")
def browser_connect(body: BrowserIn, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """Saves the person's own Cloudflare account for the cloud browser, after opening a browser once to see that it works."""
    ratelimit.limit(request, "apply_browser", 10, 3600, c.user.id)
    account, token = body.account.strip(), body.token.strip()
    try:
        sid = cloudbrowser.open_session(account, token)
    except cloudbrowser.BrowserError as e:
        raise err(400, "browser", e.friendly) from e
    cloudbrowser.close_session(account, token, sid)
    svc.set_pref(db, c.ws.id, c.user.id, browser={"account": account, "token": encrypt(token), "hold": body.hold})
    db.commit()
    return {"ok": True}


@router.delete("/browser/connect")
def browser_off(c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    svc.set_pref(db, c.ws.id, c.user.id, browser=None)
    db.commit()
    return {"ok": True}


@router.post("/{item_id}/browse")
def browse(item_id: str, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """Fills the website's own form in the cloud browser, or carries on where it stopped."""
    ratelimit.limit(request, "apply_browse", 30, 3600, c.user.id)
    item = _item(db, c, item_id)
    refused = browseagent.claim(db, c.ws, c.user, item)
    if refused:
        raise err(409, *refused)
    db.commit()
    runtime.background(svc.POOL, browseagent.run, item_id)
    return {"ok": True}


@router.delete("/{item_id}/browse")
def browse_stop(item_id: str, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    item = _item(db, c, item_id)
    db.commit()
    browseagent.close(item.id)
    return {"ok": True}


@router.post("/{item_id}/rewrite")
def rewrite(item_id: str, body: RewriteIn, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """"Change this": one answer, reworded the way the person asks. It is offered back and saved only if they take it."""
    ratelimit.limit(request, "apply_rewrite", 60, 3600, c.user.id)
    item = _item(db, c, item_id)
    form = item.form or {}
    f = next((f for f in form.get("fields") or [] if f["id"] == body.field), None)
    if not f or applyforms.is_declaration(f) or f.get("type") in ("file", "date", "time") or f.get("options"):
        raise err(422, "not_writable", "That one is for you to fill in.")
    key = agent.key_for(c.ws)
    if not key:
        raise err(409, "no_ai", "The AI helper is not turned on.")
    plans.check_actions(db, c.ws)
    plans.bump_usage(db, c.ws, 1)
    own, model, user_id = plans.has_own_key(c.ws), agent.model_for(c.ws), c.user.id
    facts = svc.facts_for(db, c.ws.id, user_id, item.scope)
    org = svc.public_settings(svc.prefs_row(db, c.ws.id, user_id).data)["orgName"] or "their organisation"
    who = org if item.scope == "org" else c.user.name or "the applicant"
    form, answers = {**form, "title": item.title}, dict(item.answers or {})
    db.commit()   # the AI takes a while: nothing is held open meanwhile
    try:
        return svc.rewrite_answer(key, own, model, who, form, f, body.now.strip(), body.ask.strip(), answers, facts, user_id)
    except agent.AgentError as e:
        raise err(502, "ai_failed", e.friendly) from e


@router.post("/check-all/run")
def check_all(body: FindIn, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """Lines up every open call whose rules have not been read yet; the soonest deadline goes first."""
    ratelimit.limit(request, "apply_check_all", 6, 3600, c.user.id)
    scope = _scope(body.scope)
    if not plans.ai_available(c.ws):
        raise err(409, "no_ai", "The AI helper is not turned on.")
    today = svc.today_for(c.user.tz).strftime("%Y-%m-%d")
    n = 0
    for item in db.scalars(_mine(c).where(ApplyItem.scope == scope, ApplyItem.status.in_(("manual", "needs_info", "ready", "error"))).with_for_update()).all():
        form = item.form or {}
        if not item.url or form.get("check") or applyforms.is_google_form(item.url) or (item.deadline and item.deadline < today):
            continue
        item.status, item.updated_at = "queued", utcnow()
        n += 1
    db.commit()
    if n:
        runtime.background(svc.POOL, svc.work)
    return {"queued": n}


@router.post("/{item_id}/deck")
def deck(item_id: str, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """Makes the pitch deck fitted to this one call."""
    ratelimit.limit(request, "apply_deck", 20, 3600, c.user.id)
    item = _item(db, c, item_id)
    if not plans.ai_available(c.ws):
        raise err(409, "no_ai", "The AI helper is not turned on.")
    making = ((item.form or {}).get("deck") or {}).get("making")
    if making and utcnow() - datetime.fromisoformat(making) < svc.STALE:
        raise err(409, "working", "The deck is being made already.")
    item.form = {**(item.form or {}), "deck": {"making": utcnow().isoformat()}}
    db.commit()
    runtime.background(svc.POOL, applyagent.make_deck, item_id)
    return {"ok": True}


class DraftIn(BaseModel):
    scope: str = "me"
    url: str = Field(default="", max_length=2000)
    title: str = Field(min_length=1, max_length=200)
    deadline: str = Field(default="", max_length=10)
    note: str = Field(default="", max_length=1500)
    fields: list[dict] = Field(default_factory=list, max_length=80)   # [{title, value}]
    questions: list[str] = Field(default_factory=list, max_length=20)


class ImportIn(BaseModel):
    items: list[DraftIn] = Field(max_length=40)


@router.post("/import/drafts")
def import_drafts(body: ImportIn, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """Brings in applications written somewhere else. They are marked as written to expected questions until the real form is read,
    and never overwrite questions that were read from a real form."""
    ratelimit.limit(request, "apply_import", 10, 3600, c.user.id)
    have = db.scalars(_mine(c).with_for_update()).all()
    added = filled = kept = 0
    for d in body.items:
        scope, title = _scope(d.scope), d.title.strip()[:200]
        url = d.url.strip()
        url = url if url.startswith(("https://", "http://")) else ""
        item = next((x for x in have if x.scope == scope and ((url and x.url and applyforms.same_call(x.url) == applyforms.same_call(url)) or svc.norm(x.title) == svc.norm(title))), None)
        old = (item.form or {}) if item else {}
        if item and (item.status in ("submitted", "skipped", "working") or (old.get("fields") and old.get("source") not in (None, "draft", "web"))):
            kept += 1
            continue
        fields, answers = [], {}
        for i, f in enumerate(d.fields):
            name, value = str(f.get("title") or "").strip()[:500], str(f.get("value") or "").strip()[:8000]
            if not name:
                continue
            fid = f"d{i + 1}"
            fields.append({"id": fid, "key": fid, "entry": "", "title": name, "help": "", "type": "long" if len(value) > 90 else "short", "required": False, "options": []})
            if value:
                answers[fid] = {"value": value, "source": "draft", "flags": []}
        questions = [{"q": q.strip()[:600], "fields": [], "why": "Still open in the draft"} for q in d.questions if q.strip()]
        if not item:
            if len(have) >= svc.MAX_ITEMS:
                break
            item = ApplyItem(workspace_id=c.ws.id, user_id=c.user.id, scope=scope, url=url, title=title, deadline="", status="manual")
            db.add(item)
            have = [*have, item]
            added += 1
        else:
            filled += 1
        item.url = item.url or url
        item.deadline = item.deadline or (d.deadline if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d.deadline) else "")
        if fields:
            notes = "\n".join(f"{f['title']}: {answers[f['id']]['value']}" for f in fields if f["id"] in answers)[:20000]
            item.form = {**{k: old[k] for k in ("check", "deck", "anyway") if k in old}, "source": "draft", "title": title, "fields": fields, "draftNotes": notes}
            item.answers, item.questions = answers, questions
            item.status = "needs_info" if questions else "ready"
            item.note = d.note.strip() or "Written to the questions we expect, not the real form."
        elif d.note.strip():
            item.note = d.note.strip()
        item.updated_at = utcnow()
    db.commit()
    return {"added": added, "filled": filled, "kept": kept}


@router.delete("/{item_id}")
def remove(item_id: str, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    db.delete(_item(db, c, item_id))
    db.commit()
    apptodos.sync_and_tell(c.ws.id, c.user.id, tell=False)
    return {"ok": True}


@router.post("/find/run")
def find(body: FindIn, request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    ratelimit.limit(request, "apply_find", 6, 3600, c.user.id)
    scope = _scope(body.scope)
    if not plans.ai_available(c.ws):
        raise err(409, "no_ai", "Searching needs the AI helper, which is not turned on.")
    if _settings(db, c)["finding"]:
        raise err(409, "working", "I am already searching.")
    if not svc.facts_for(db, c.ws.id, c.user.id, scope):
        raise err(409, "no_facts", "Save a few facts first, so I know what to look for.")
    plans.check_actions(db, c.ws)
    svc.set_pref(db, c.ws.id, c.user.id, findingSince=utcnow().isoformat())
    db.commit()
    svc.start_find(c.ws.id, c.user.id, [scope])
    return {"ok": True}


@router.post("/facts/save")
def fact_save(body: FactIn, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    if body.scope not in (*svc.SCOPES, "both"):
        raise err(422, "bad_scope", "Choose who this fact is about.")
    svc.save_fact(db, c.ws.id, c.user.id, body.scope, body.question, body.answer)
    db.commit()
    return {"ok": True}


@router.delete("/facts/{fact_id}")
def fact_delete(fact_id: str, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    db.execute(delete(ApplyFact).where(ApplyFact.id == fact_id, ApplyFact.workspace_id == c.ws.id, ApplyFact.user_id == c.user.id))
    db.commit()
    return {"ok": True}


@router.post("/mail/check")
def mail_check(request: Request, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    ratelimit.limit(request, "apply_mail", 12, 3600, c.user.id)
    if not google.reading_enabled():
        raise err(409, "no_read", "Reading replies is not switched on for this server.")
    if not plans.ai_available(c.ws):
        raise err(409, "no_ai", "Matching replies needs the AI helper, which is not turned on.")
    if not any(_settings(db, c)["mail"].values()):
        raise err(409, "no_mail", "Choose which Gmail to watch first.")
    db.commit()
    applymail.start_check(c.ws.id, c.user.id)
    return {"ok": True}


@router.put("/settings/save")
def settings_save(body: SettingsIn, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    change: dict = {}
    if body.orgName is not None:
        change["orgName"] = body.orgName.strip()
    if body.daily is not None:
        change["daily"] = body.daily
    if body.emails is not None:
        emails = {s: (body.emails.get(s) or "").strip()[:254] for s in svc.SCOPES}
        if any(e and not re.fullmatch(r"[^@\s&#?]+@[^@\s&#?]+\.[^@\s&#?]+", e) for e in emails.values()):
            raise err(422, "bad_email", "Check the email address.")
        change["emails"] = emails
    if body.mail is not None:
        mine = {x["id"] for x in applymail.choices(db, c.user.id)}
        mail = {s: body.mail.get(s) or "" for s in svc.SCOPES}
        if any(v and v not in mine for v in mail.values()):
            raise err(422, "bad_mail", "Choose one of your own connected Gmail accounts.")
        change["mail"], change["mailProblem"] = mail, ""
    svc.set_pref(db, c.ws.id, c.user.id, **change)
    db.commit()
    return {"ok": True}
