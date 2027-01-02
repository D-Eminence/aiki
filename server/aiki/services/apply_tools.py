"""What the main helper can do with applications, so the person is only asked for what they alone know.

It adds calls, records what it read on their official pages, drafts them with the same engine as the Applications page,
and keeps the person's answers for next time. It never presses Submit anywhere, and "sent" is only ever what the person
says.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import func, select

from .. import runtime
from ..db import session_scope
from ..models import ApplyItem, User, Workspace, utcnow
from . import applications as A
from . import applyagent, applyforms, browseagent, store

TIME_TO_DRAFT = 170   # seconds an invocation must still have to draft while the person waits
DRAFTS_PER_TURN = 3
NOT_DRAFTED = "Added from chat. Not drafted yet."


def _schema(props: dict, req: tuple = ()) -> dict:
    return {"type": "object", "properties": props, "required": list(req)}


FOR = {"type": "string", "enum": ["me", "organisation"], "description": "The person themself, or their organisation"}
DAY = {"type": "string", "description": "YYYY-MM-DD, as the official page states it"}
TOOLS = [
    {"name": "add_applications", "description": "Put calls on the person's Applications page. A call already listed is not added twice.",
     "input_schema": _schema({"items": {"type": "array", "items": _schema({"link": {"type": "string"}, "title": {"type": "string"}, "for": FOR, "deadline": DAY}, ("link", "title", "for"))}}, ("items",))},
    {"name": "draft_application", "description": "Draft an application's answers from the person's saved answers, and get back what still has to be asked. With a link alone Aiki reads the call's "
                                                  "rules, checks the person may apply and reads any questions it can see. Pass `questions` only if you have the form's questions word for word "
                                                  "(with word limits). A Google Form is read automatically.",
     "input_schema": _schema({"id": {"type": "string"}, "questions": {"type": "string"}}, ("id",))},
    {"name": "update_application", "description": "Correct an application (title, official link, deadline, who it is for), or set its stage when the person says they sent it or want to skip it.",
     "input_schema": _schema({"id": {"type": "string"}, "title": {"type": "string"}, "link": {"type": "string"}, "deadline": DAY, "for": FOR,
                              "stage": {"type": "string", "enum": ["submitted", "skipped", "not_submitted"]}}, ("id",))},
    {"name": "save_answers", "description": "Keep what the person just told you about themself or their organisation, for this and every later application. "
                                             "Only their own words from this chat. With `id`, that application is drafted again with them.",
     "input_schema": _schema({"id": {"type": "string"}, "for": {"type": "string", "enum": ["me", "organisation", "both"]},
                              "answers": {"type": "array", "items": _schema({"question": {"type": "string"}, "answer": {"type": "string"}}, ("question", "answer"))}}, ("answers",))},
    {"name": "work_on_applications", "description": "Move every open application forward in the background: read the rules of calls not read yet, try again the ones that failed, "
                                                     "and make the pitch decks that are missing. Soonest deadline first. The person is told when something needs them.",
     "input_schema": _schema({})},
    {"name": "fill_application_online", "description": "Start filling one application on its website in the person's cloud browser. It never presses Submit or ticks a promise; "
                                                        "the person is told when to look. One at a time.",
     "input_schema": _schema({"id": {"type": "string"}}, ("id",))},
]
NAMES = {t["name"] for t in TOOLS}
LABELS = {"add_applications": "Added to Applications", "draft_application": "Drafted the application",
          "update_application": "Updated an application", "save_answers": "Saved your answers",
          "work_on_applications": "Set to work on the applications", "fill_application_online": "Started filling a form"}


def _day(value) -> str:
    try:
        return date.fromisoformat(str(value or "").strip()).isoformat()
    except ValueError:
        return ""


def _scope(value) -> str:
    return "me" if value == "me" else "org"


def _mine(db, wid: str, uid: str, item_id) -> ApplyItem | None:
    item = db.get(ApplyItem, str(item_id or ""), with_for_update=True)
    return item if item and item.workspace_id == wid and item.user_id == uid else None


def _add(wid: str, uid: str, items) -> dict:
    added, already, refused = [], [], []
    with session_scope() as db:
        mine = list(db.scalars(select(ApplyItem).where(ApplyItem.workspace_id == wid, ApplyItem.user_id == uid)))
        keys = {(i.scope, applyforms.same_call(i.url)): i for i in mine if i.url}
        total = db.scalar(select(func.count()).select_from(ApplyItem).where(ApplyItem.workspace_id == wid, ApplyItem.user_id == uid)) or 0
        for x in (items if isinstance(items, list) else [])[:15]:
            if not isinstance(x, dict):
                continue
            links = applyforms.links_in(str(x.get("link") or ""))
            title = str(x.get("title") or "").strip()[:200]
            if not links:
                refused.append(f"{title or 'One of them'}: no link")
                continue
            scope = _scope(x.get("for"))
            key = (scope, applyforms.same_call(links[0]))
            if key in keys:
                already.append({"id": keys[key].id, "title": keys[key].title or title})
                continue
            if total >= A.MAX_ITEMS:
                refused.append("The list is full")
                break
            item = ApplyItem(workspace_id=wid, user_id=uid, scope=scope, url=links[0], title=title, deadline=_day(x.get("deadline")),
                             status="manual", note=NOT_DRAFTED)
            db.add(item)
            db.flush()
            keys[key] = item
            total += 1
            added.append({"id": item.id, "title": title})
    return {"added": added, "alreadyListed": already, "notAdded": refused}


def _result(wid: str, uid: str, item_id: str) -> dict:
    with session_scope() as db:
        item = _mine(db, wid, uid, item_id)
        if not item:
            return {"error": "No application with that id"}
        settings = A.public_settings(A.prefs_row(db, wid, uid).data or {})
        seen = A.view(item, settings)
        return {"id": item.id, "title": item.title, "stage": seen["status"], "note": seen["note"] or None, "deadline": item.deadline or None,
                "questionsOnTheForm": len(seen["fields"]), "answered": len(seen["answers"]),
                "askThePerson": [q.get("q") for q in item.questions or []],
                "leftForThemOnTheForm": [f"{y['title'][:200]} ({y['why']})" for y in seen["yours"]]}


def _draft_now(wid: str, uid: str, item_id: str, ctx) -> dict:
    """The item is already marked for drafting. Do it while the person waits if there is time, or leave it for the next tick."""
    left = runtime.time_left()
    if ctx.drafts >= DRAFTS_PER_TURN or (left is not None and left < TIME_TO_DRAFT):
        with session_scope() as db:
            item = _mine(db, wid, uid, item_id)
            item.status, item.updated_at = "queued", utcnow()
        return {"id": item_id, "stage": "queued", "note": "It will be drafted in the next few minutes and show on the Applications page. Ask about it after that."}
    ctx.drafts += 1
    A.draft(item_id)
    return _result(wid, uid, item_id)


def _draft(wid: str, uid: str, inp: dict, ctx) -> dict:
    text = str(inp.get("questions") or "").strip()[:20000]
    with session_scope() as db:
        item = _mine(db, wid, uid, inp.get("id"))
        if not item:
            return {"error": "No application with that id"}
        if item.status in ("submitted", "skipped"):
            return {"error": f"That one is marked {item.status}"}
        if item.status == "working" and not A.stale(item):
            return {"error": "That one is being drafted already"}
        if text:   # the chat has read the page already: no second reading while the person waits
            item.form = {"source": "pasted", "about": text, "fields": [], "check": (item.form or {}).get("check") or {}}
        elif (item.form or {}).get("fields") or (item.form or {}).get("about"):
            pass
        elif item.url:
            item.form = {}   # Aiki reads the call itself: a Google Form directly, any other page through its rules and questions
        else:
            return {"error": "This one has no link. Pass the form's questions word for word in `questions`."}
        item.status, item.note, item.updated_at = "working", "", utcnow()
        item_id = item.id
    return _draft_now(wid, uid, item_id, ctx)


def _update(wid: str, uid: str, inp: dict, unattended: bool) -> dict:
    stage = inp.get("stage")
    if stage and unattended:
        return {"error": "Only the person can say what was sent or skipped"}
    with session_scope() as db:
        item = _mine(db, wid, uid, inp.get("id"))
        if not item:
            return {"error": "No application with that id"}
        if inp.get("title"):
            item.title = str(inp["title"]).strip()[:200]
        if inp.get("deadline") is not None:
            if inp["deadline"] and not _day(inp["deadline"]):
                return {"error": "Write the date as YYYY-MM-DD"}
            item.deadline = _day(inp["deadline"])
        links = applyforms.links_in(str(inp.get("link") or ""))
        if links and links[0] != item.url:
            if applyforms.is_google_form(item.url):   # another form: what was drafted for the old one does not fit
                item.form, item.answers, item.questions = {}, {}, []
                item.status, item.note = "manual", NOT_DRAFTED
            item.url = links[0]
        if inp.get("for") in ("me", "organisation") and _scope(inp["for"]) != item.scope:
            item.scope, item.answers, item.questions = _scope(inp["for"]), {}, []   # never send one side's answers for the other
            item.status, item.note = "manual", NOT_DRAFTED
        if stage == "submitted":
            item.status, item.submitted_at = "submitted", utcnow()
        elif stage == "skipped":
            item.status = "skipped"
        elif stage == "not_submitted" and item.status in ("submitted", "skipped"):
            item.submitted_at = None
            fields = (item.form or {}).get("fields") or []
            item.questions, item.status = A.settle(fields, item.answers or {}, item.questions or []) if fields else ([], "manual")
        item.updated_at = utcnow()
        return {"updated": item.id, "title": item.title, "stage": item.status, "deadline": item.deadline or None}


def _save(wid: str, uid: str, inp: dict, ctx) -> dict:
    if ctx.unattended:
        return {"error": "Answers are only saved from what the person tells you"}
    pairs = [(str(a.get("question") or "").strip(), str(a.get("answer") or "").strip()) for a in inp.get("answers") or [] if isinstance(a, dict)]
    pairs = [(q, a) for q, a in pairs[:25] if A.norm(q) and a]
    if not pairs:
        return {"error": "Nothing to save"}
    with session_scope() as db:
        item = _mine(db, wid, uid, inp["id"]) if inp.get("id") else None
        if inp.get("id") and not item:
            return {"error": "No application with that id"}
        given = inp.get("for")
        scope = "both" if given == "both" else _scope(given) if given else item.scope if item else "both"
        for q, a in pairs:
            A.save_fact(db, wid, uid, scope, q, a)
        redraft = item is not None and item.status in ("ready", "needs_info", "error") and bool((item.form or {}).get("fields") or (item.form or {}).get("about"))
        if redraft:
            item.status, item.note, item.updated_at = "working", "", utcnow()
        item_id = item.id if item else None
    out = {"saved": len(pairs)}
    if redraft:
        out["application"] = _draft_now(wid, uid, item_id, ctx)
    return out


def _work(wid: str, uid: str) -> dict:
    """Lines up what can be done without the person. The drafting itself happens after this run, one call at a time."""
    rules, decks_wanted = [], []
    with session_scope() as db:
        user = db.get(User, uid)
        today = A.today_for(user.tz).strftime("%Y-%m-%d")
        rows = db.scalars(select(ApplyItem).where(ApplyItem.workspace_id == wid, ApplyItem.user_id == uid,
                                                  ApplyItem.status.in_(("manual", "needs_info", "ready", "error"))).with_for_update()).all()
        for item in rows:
            form = item.form or {}
            if item.deadline and item.deadline < today:
                continue
            unread = item.url and not form.get("check") and not applyforms.is_google_form(item.url)
            if unread or item.status == "error":
                item.status, item.updated_at = "queued", utcnow()
                rules.append(item.title or item.url)
            elif applyagent.wants_deck(form.get("check") or {}) and not form.get("deck") and item.status in ("needs_info", "ready"):
                item.form = {**form, "deck": {"wanted": True}}
                decks_wanted.append(item.title or item.url)
    if rules or decks_wanted:
        runtime.background(A.POOL, A.work)
    return {"reading": rules[:30], "makingDecks": decks_wanted[:30], "note": "These finish by themselves in the next few minutes."}


def _fill(wid: str, uid: str, inp: dict) -> dict:
    with session_scope() as db:
        item = _mine(db, wid, uid, inp.get("id"))
        if not item:
            return {"error": "No application with that id"}
        refused = browseagent.claim(db, db.get(Workspace, wid), db.get(User, uid), item)
        if refused:
            return {"error": refused[1]}
        item_id, title = item.id, item.title
    runtime.background(A.POOL, browseagent.run, item_id)
    return {"started": title, "note": "The person is told when the page needs them or is filled. They press Submit."}


def run(name: str, inp: dict, ctx) -> dict:
    with session_scope() as db:
        ws, user = db.get(Workspace, ctx.ws_id), db.get(User, ctx.user_id)
        role = store.role_of(db, ws.id, user.id) if ws and user else None
    if store.ROLE_RANK.get(role or "", -1) < store.ROLE_RANK["member"]:
        return {"error": "You need to be a member of this workspace to do that"}
    wid, uid = ctx.ws_id, ctx.user_id
    if name == "add_applications":
        return _add(wid, uid, inp.get("items"))
    if name == "draft_application":
        return _draft(wid, uid, inp, ctx)
    if name == "update_application":
        return _update(wid, uid, inp, ctx.unattended)
    if name == "work_on_applications":
        return _work(wid, uid)
    if name == "fill_application_online":
        return _fill(wid, uid, inp)
    return _save(wid, uid, inp, ctx)
