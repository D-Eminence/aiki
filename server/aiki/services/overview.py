"""What the main helper can look up, so a person can ask it about anything in their workspace.

Everything here only reads, and each thing is read the way the screens read it: a person's own applications and saved
answers, the to-dos and files their role lets them see, the chats and meetings they are in. Keys, tokens and mail codes
are never part of an answer.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select

from ..config import get_settings
from ..models import ApplyFact, ApplyItem, Call, Membership, User, Workspace, utcnow
from . import applications as A
from . import calls, polls, scoring, store, talk

STAGE = {"submitted": "submitted", "ready": "drafted: check it and submit", "needs_info": "waiting for your answers",
         "manual": "saved: the form is not drafted, open it and fill it", "working": "being drafted", "queued": "waiting to be drafted",
         "error": "drafting failed", "skipped": "skipped"}
NOT_SENT = ("ready", "needs_info", "manual", "working", "queued", "error")
AREAS = ["inbox", "routines", "approvals", "polls", "policies", "documents", "groups", "members", "points", "activity", "reply_tracking"]


def _tz(user: User):
    try:
        return ZoneInfo(user.tz or "Africa/Lagos")
    except Exception:  # noqa: BLE001
        return timezone.utc


def _when(value, user: User, *, time: bool = True) -> str | None:
    """A moment (datetime or milliseconds) as the person reads it, in their own time zone."""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        value = datetime.fromtimestamp(value / 1000, timezone.utc)
    return value.astimezone(_tz(user)).strftime("%Y-%m-%d %H:%M" if time else "%Y-%m-%d")


def _today(user: User) -> date:
    return datetime.now(_tz(user)).date()


def _names(db, ws: Workspace, uid: str) -> dict[str, str]:
    out = {u.id: (u.name or u.email.split("@")[0]) for _, u in store.member_rows(db, ws)}
    if uid in out:
        out["me"] = out[uid] = "you"
    return out


def _who(ref, names: dict) -> str:
    if not isinstance(ref, dict):
        return "nobody"
    return names.get(ref.get("id"), "someone") if ref.get("type") == "person" else "a helper"


def _cut(value, n: int) -> str:
    s = str(value or "")
    return s if len(s) <= n else s[:n] + "…"


# --------------------------------------------------------------------------- applications
def _settings(db, ws: Workspace, uid: str) -> dict:
    return A.public_settings(A.prefs_row(db, ws.id, uid).data or {})


def _side(scope: str, settings: dict) -> str:
    return "you personally" if scope == "me" else (settings.get("orgName") or "your organisation")


def _items(db, ws: Workspace, uid: str) -> list[ApplyItem]:
    return list(db.scalars(select(ApplyItem).where(ApplyItem.workspace_id == ws.id, ApplyItem.user_id == uid)
                           .order_by(ApplyItem.created_at.desc(), ApplyItem.id).limit(A.MAX_ITEMS)))


def _app_row(item: ApplyItem, settings: dict, user: User) -> dict:
    status = "error" if A.stale(item) else item.status
    row = {"id": item.id, "title": item.title or item.url, "for": _side(item.scope, settings), "stage": STAGE.get(status, status),
           "deadline": item.deadline or None, "link": item.url or None, "added": _when(item.created_at, user, time=False)}
    if status == "submitted":
        row["submittedOn"] = _when(item.submitted_at, user, time=False)
    elif item.deadline and item.deadline < _today(user).isoformat():
        row["deadlinePassed"] = True
    if status == "needs_info" and item.questions:
        row["questionsForYou"] = len(item.questions)
    if item.replies:
        row["replies"] = [{k: r.get(k) for k in ("kind", "summary", "from", "date", "due") if r.get(k)} for r in item.replies[-3:]]
    return row


def applications(db, ws: Workspace, user: User, which: str = "all", since: str = "") -> dict:
    settings = _settings(db, ws, user.id)
    rows = []
    for item in _items(db, ws, user.id):
        status = "error" if A.stale(item) else item.status
        if (which == "submitted" and status != "submitted") or (which == "not_submitted" and status not in NOT_SENT) or (which == "skipped" and status != "skipped"):
            continue
        row = _app_row(item, settings, user)
        if since and (row.get("submittedOn") if which == "submitted" else row["added"]) < since:
            continue
        rows.append(row)
    if which == "not_submitted":
        rows.sort(key=lambda r: (bool(r.get("deadlinePassed")), r["deadline"] or "9999"))
    return {"count": len(rows), "applications": rows[:120],
            "note": "This is the person's Applications page. Something they sent outside Aiki and never added here is not on it."}


def application(db, ws: Workspace, user: User, item_id: str) -> dict:
    item = db.get(ApplyItem, str(item_id or ""))
    if not item or item.workspace_id != ws.id or item.user_id != user.id:
        return {"error": "No application with that id"}
    settings = _settings(db, ws, user.id)
    seen = A.view(item, settings)
    fields = []
    for f in seen["fields"][:80]:
        a = seen["answers"].get(f["id"]) or {}
        fields.append({"question": _cut(f.get("title"), 300), "answer": _cut(a.get("value") if not isinstance(a.get("value"), list) else ", ".join(a["value"]), 800) or None,
                       "required": bool(f.get("required"))})
    return {**_app_row(item, settings, user), "note": seen["note"] or None, "answers": fields,
            "askedOfYou": [q.get("q") for q in item.questions or []],
            "leftForYouOnTheForm": [f"{y['title']} ({y['why']})" for y in seen["yours"]]}


def saved_answers(db, ws: Workspace, user: User, query: str = "") -> dict:
    settings = _settings(db, ws, user.id)
    facts: list[ApplyFact] = A.facts_for(db, ws.id, user.id)
    words = [w for w in A.norm(query).split() if len(w) > 2]
    if words:
        facts = [f for f in facts if any(w in A.norm(f.question + " " + f.answer) for w in words)]
    out, used = [], 0
    for f in facts:
        used += len(f.question) + min(len(f.answer), 1200)
        if used > 40000:
            break
        out.append({"about": "both" if f.scope == "both" else _side(f.scope, settings), "question": f.question, "answer": _cut(f.answer, 1200)})
    return {"count": len(facts), "answers": out}


# --------------------------------------------------------------------------- to-dos, chats, meetings
def todo_rows(db, ws: Workspace, user: User, rank: int) -> list[dict]:
    return [e.data or {} for e in store.todos_for(db, ws.id, user.id, rank)]


def team_chat(db, ws: Workspace, user: User, room_id: str = "", limit: int = 30) -> dict:
    rooms = talk.visible_rooms(db, ws, user.id)
    seen = talk.rooms_out(db, ws, user, rooms)

    def title(r: dict) -> str:
        others = ", ".join(p["name"] for p in r["people"] if p["uid"] != user.id)
        return "#" + r["name"] if r["kind"] == "channel" else r["name"] or others or "a chat"

    if not room_id:
        return {"rooms": [{"id": r["id"], "name": title(r), "kind": r["kind"], "unread": r["unread"], "lastAt": _when(r["lastAt"], user),
                           "last": (f"{r['last']['name']}: {r['last']['body']}" if r["last"] else None)} for r in seen if not r["archived"]][:60]}
    room = talk.room_for(db, ws, user.id, str(room_id))
    if not room:
        return {"error": "No chat with that id"}
    from ..models import RoomPost
    rows = list(db.scalars(select(RoomPost).where(RoomPost.room_id == room.id, RoomPost.deleted_at.is_(None)).order_by(RoomPost.id.desc()).limit(limit)))[::-1]
    name = next((title(r) for r in seen if r["id"] == room.id), room.name)
    return {"room": name, "messages": [{"from": p.author_name or "Aiki", "at": _when(p.created_at, user), "text": _cut(p.body, 700)} for p in rows]}


def _calls_seen(db, ws: Workspace, uid: str, *where, order, limit: int) -> list[Call]:
    rooms, mine = calls.visible_ids(db, ws, uid)
    seen = or_(Call.room_id.in_(rooms), Call.created_by == uid, Call.id.in_(mine)) if rooms else or_(Call.created_by == uid, Call.id.in_(mine))
    rows = db.scalars(select(Call).where(Call.workspace_id == ws.id, seen, *where).order_by(order).limit(limit)).all()
    return [c for c in rows if calls.is_visible(db, ws, uid, c)]


def _call_row(c: Call, user: User) -> dict:
    return {"id": c.id, "title": c.title or "Call", "status": c.status, "when": _when(c.scheduled_for or c.started_at or c.created_at, user),
            "startedBy": c.created_by_name, "agenda": _cut(c.agenda, 300) or None}


def meetings(db, ws: Workspace, user: User) -> dict:
    if not get_settings().calls:
        return {"note": "Calls and meetings are switched off."}
    ahead = _calls_seen(db, ws, user.id, Call.status.in_(("live", "scheduled")), order=Call.scheduled_for, limit=30)
    past = _calls_seen(db, ws, user.id, Call.status.in_(("ended", "cancelled")), order=Call.created_at.desc(), limit=20)
    return {"comingUpOrLive": [_call_row(c, user) for c in ahead], "past": [_call_row(c, user) for c in past]}


def meeting(db, ws: Workspace, user: User, call_id: str) -> dict:
    call = calls.get_for(db, ws, user.id, str(call_id or "")) if get_settings().calls else None
    if not call:
        return {"error": "No meeting with that id"}
    d = calls.detail(db, call, user.id)
    return {**_call_row(call, user), "people": [p.get("name") for p in d["people"]],
            "notes": [{"by": n["name"], "text": _cut(n["body"], 800)} for n in d["notes"][-40:]],
            "inCallMessages": [{"by": m.get("name"), "text": _cut(m.get("body"), 300)} for m in d["messages"][-40:]],
            "recordings": len(d["recordings"])}


# --------------------------------------------------------------------------- everything else, one area at a time
def area(db, ws: Workspace, user: User, role: str, name: str) -> dict:
    uid, rank = user.id, store.ROLE_RANK[role]
    names = _names(db, ws, uid)
    mine = lambda kind: store.entities_for(db, ws.id, kind, uid, rank)  # noqa: E731
    if name == "inbox":
        rows = sorted(mine("inbox"), key=lambda e: -(e.data.get("at") or 0))[:40]
        return {"inbox": [{"title": e.data.get("title"), "unread": bool(e.data.get("unread")), "at": _when(e.data.get("at"), user),
                           "latest": _cut(((e.data.get("thread") or [{}])[-1]).get("text"), 500)} for e in rows]}
    if name == "routines":
        return {"routines": [{"name": e.data.get("name"), "does": _cut(e.data.get("prompt"), 300), "runs": store.sched_text(e.data),
                              "on": bool(e.data.get("on")), "lastRun": _when(e.data.get("last"), user), "lastError": e.data.get("lastError") or None}
                             for e in mine("routine")[:60]]}
    if name == "approvals":
        return {"emails": [{"to": e.data.get("to") or e.data.get("toName"), "subject": e.data.get("subject"), "state": e.data.get("state"),
                            "at": _when(e.data.get("at"), user)} for e in sorted(mine("approval"), key=lambda e: -(e.data.get("at") or 0))[:40]]}
    if name == "polls":
        results = polls.results_for(db, ws, uid, role)
        out = []
        for e in mine("poll")[-30:]:
            r = results.get(e.id) or {}
            labels = {o["id"]: o["text"] for o in e.data.get("options", [])}
            out.append({"question": e.data.get("title"), "open": r.get("open"), "closes": e.data.get("closes"), "votes": r.get("total", 0),
                        "youPicked": [labels.get(c) for c in r.get("mine", [])],
                        "results": {labels.get(k): v for k, v in r["counts"].items()} if r.get("counts") is not None else "hidden until you vote or it closes"})
        return {"polls": out}
    if name == "policies":
        acks = scoring.acks_for(db, ws, uid, role)
        out = []
        for e in mine("policy")[:60]:
            a = acks.get(e.id) or {}
            row = {"title": e.data.get("title"), "about": _cut(e.data.get("desc"), 300), "due": e.data.get("due"), "youAgreedOn": _when(a.get("mine"), user),
                   "appliesToYou": uid in scoring._applicable(db, ws, e)}
            if "missing" in a:
                row["notYetAgreed"] = [names.get(i, "someone") for i in a["missing"]]
            out.append(row)
        return {"policies": out}
    if name == "documents":
        files = {e.id: e.data.get("name") for e in mine("file")}
        return {"documents": [{"title": e.data.get("title"), "group": e.data.get("group") or None, "about": _cut(e.data.get("desc"), 300),
                               "file": files.get(e.data.get("fileId"))} for e in mine("doc")[:80]]}
    if name == "groups":
        return {"spaces": [{"name": e.data.get("name"), "about": _cut(e.data.get("desc"), 300),
                            "members": [names.get(m, "someone") for m in e.data.get("members", [])]} for e in mine("space")[:60]]}
    if name == "members":
        return {"members": [{"name": m["name"], "email": m["email"], "role": m["role"], "status": m["status"], "isYou": m["id"] == "me"}
                            for m in store.members_list(db, ws, uid)]}
    if name == "points":
        return {"yourRole": role,
                "scores": [{"who": names.get(s["id"], "someone"), "points": s["points"], "streak": s["streak"], "bestStreak": s["best"], "nairaRecorded": s["naira"]}
                           for s in scoring.scores_for(db, ws, uid, role)],
                "streaks": [{"who": names.get(s["id"], "someone"), "streak": s["streak"]} for s in scoring.board_for(db, ws, uid)["rows"]],
                "recent": [{"who": names.get(x["who"], "someone"), "what": x["label"], **{k: x[k] for k in ("title", "points", "naira") if x.get(k)}}
                           for x in scoring.ledger_for(db, ws, uid, role, limit=40)]}
    if name == "activity":
        rows = sorted(mine("activity"), key=lambda e: -(e.data.get("at") or 0))[:60]
        return {"activity": [{"at": _when(e.data.get("at"), user), "what": e.data.get("text")} for e in rows]}
    if name == "reply_tracking":
        s = _settings(db, ws, uid)
        return {"watchedInboxes": s["inboxes"], "zoho": s["zoho"], "lastChecked": s["mailCheckedAt"], "problem": s["mailProblem"] or None,
                "dailySearchForNewCalls": s["daily"], "lastSearch": s["lastFind"]}
    return {"error": "Choose one of: " + ", ".join(AREAS)}


# --------------------------------------------------------------------------- the whole picture
def overview(db, ws: Workspace, user: User, role: str) -> dict:
    uid, rank = user.id, store.ROLE_RANK[role]
    today = _today(user)
    monday = (today - timedelta(days=today.weekday())).isoformat()
    week_end = (today + timedelta(days=7)).isoformat()
    names = _names(db, ws, uid)

    open_todos = [d for d in todo_rows(db, ws, user, rank) if d.get("status") not in ("done", "cancelled")]
    yours = [d for d in open_todos if (d.get("assignee") or {}).get("id") == uid]
    due = lambda d: str(d.get("due") or "")  # noqa: E731
    brief = lambda d: {"key": d.get("key"), "title": d.get("title"), "status": d.get("status"), "priority": d.get("priority"),  # noqa: E731
                       "due": d.get("due"), "assignedTo": _who(d.get("assignee"), names)}
    soonest = lambda rows: sorted(rows, key=lambda d: due(d) or "9999")  # noqa: E731
    todos = {"yoursOpen": len(yours), "allOpenYouCanSee": len(open_todos),
             "overdue": sum(1 for d in open_todos if due(d) and due(d) < today.isoformat()),
             "yours": [brief(d) for d in soonest(yours)[:15]],
             "othersDueThisWeekOrLate": [brief(d) for d in soonest([d for d in open_todos if d not in yours and due(d) and due(d) <= week_end])[:10]]}

    settings = _settings(db, ws, uid)
    rows = [_app_row(i, settings, user) for i in _items(db, ws, uid)]
    sent = [r for r in rows if r["stage"] == "submitted"]
    waiting = sorted([r for r in rows if r["stage"] not in ("submitted", "skipped")], key=lambda r: (bool(r.get("deadlinePassed")), r["deadline"] or "9999"))
    slim = lambda r: {k: r[k] for k in ("id", "title", "for", "stage", "deadline", "deadlinePassed", "submittedOn", "questionsForYou") if r.get(k)}  # noqa: E731
    replies = sorted(({"title": r["title"], **x} for r in rows for x in r.get("replies", [])), key=lambda x: str(x.get("date") or ""), reverse=True)
    apps = {"submittedInTotal": len(sent), "submittedThisWeek": [slim(r) for r in sent if (r.get("submittedOn") or "") >= monday],
            "notYetSubmittedCount": len(waiting), "notYetSubmittedSoonestFirst": [slim(r) for r in waiting[:30]],
            "skipped": sum(1 for r in rows if r["stage"] == "skipped"), "latestReplies": replies[:6],
            "onlyWhatIsOnTheApplicationsPage": True}

    pending = [e.data for e in store.entities_for(db, ws.id, "approval", uid, rank) if e.data.get("state") == "pending"]
    unread = [e.data for e in store.entities_for(db, ws.id, "inbox", uid, rank) if e.data.get("unread")]
    chat = [r for r in team_chat(db, ws, user)["rooms"] if r["unread"]]
    ahead = []
    if get_settings().calls:
        soon = utcnow() + timedelta(days=14)
        ahead = [_call_row(c, user) for c in _calls_seen(db, ws, uid, or_(Call.status == "live", (Call.status == "scheduled") & (Call.scheduled_for <= soon)),
                                                          order=Call.scheduled_for, limit=10)]
    results = polls.results_for(db, ws, uid, role)
    to_vote = [e.data.get("title") for e in store.entities_for(db, ws.id, "poll", uid, rank)
               if (results.get(e.id) or {}).get("open") and not (results.get(e.id) or {}).get("mine")]
    acks = scoring.acks_for(db, ws, uid, role)
    to_agree = [e.data.get("title") for e in store.entities(db, ws.id, "policy")
                if not (acks.get(e.id) or {}).get("mine") and uid in scoring._applicable(db, ws, e)]
    routines = [{"name": e.data.get("name"), "runs": store.sched_text(e.data), "on": bool(e.data.get("on"))} for e in store.entities_for(db, ws.id, "routine", uid, rank)]

    return {"today": today.isoformat(), "weekStarted": monday, "todos": todos, "applications": apps,
            "emailsWaitingForYourOk": [{"to": d.get("toName") or d.get("to"), "subject": d.get("subject")} for d in pending[:10]],
            "unreadInbox": [d.get("title") for d in sorted(unread, key=lambda d: -(d.get("at") or 0))[:10]],
            "unreadTeamChat": chat[:8], "meetingsLiveOrInTheNext14Days": ahead, "pollsWaitingForYourVote": to_vote[:8],
            "policiesWaitingForYou": to_agree[:8], "routines": routines[:12],
            "counts": {"files": len(store.entities_for(db, ws.id, "file", uid, rank)), "documents": len(store.entities_for(db, ws.id, "doc", uid, rank)),
                       "savedAnswers": len(A.facts_for(db, ws.id, uid)),
                       "members": len(db.scalars(select(Membership.user_id).where(Membership.workspace_id == ws.id)).all())}}


# --------------------------------------------------------------------------- the helper's tools
def _schema(props: dict, req: tuple = ()) -> dict:
    return {"type": "object", "properties": props, "required": list(req)}


TOOLS = [
    {"name": "workspace_overview", "description": "The whole picture in one call: to-dos, applications (submitted this week, not yet submitted, replies), emails waiting for an OK, "
                                                  "unread inbox and team chat, meetings, polls, policies, routines and counts. Call this first for any question about what is on the person's "
                                                  "table, what is happening, what is pending or what to do next.", "input_schema": _schema({})},
    {"name": "list_applications", "description": "The person's applications (grants, programmes, competitions): stage, deadline, who it is for, when it was submitted, and replies.",
     "input_schema": _schema({"which": {"type": "string", "enum": ["all", "submitted", "not_submitted", "skipped"]},
                              "since": {"type": "string", "description": "YYYY-MM-DD. With submitted: sent on or after this day. Otherwise: added on or after it."}})},
    {"name": "read_application", "description": "One application by id: every question with the drafted answer, what is still asked of the person and what they must do on the form.",
     "input_schema": _schema({"id": {"type": "string"}}, ("id",))},
    {"name": "saved_answers", "description": "What the person has saved about themselves and their organisation for applications (background, numbers, contacts, links).",
     "input_schema": _schema({"query": {"type": "string", "description": "Optional words to narrow it down"}})},
    {"name": "team_chat", "description": "Team chat. With no room_id: the chats this person is in, with unread counts. With a room_id: its latest messages.",
     "input_schema": _schema({"room_id": {"type": "string"}, "limit": {"type": "integer"}})},
    {"name": "list_meetings", "description": "Calls and meetings this person can see: live, coming up and past.", "input_schema": _schema({})},
    {"name": "read_meeting", "description": "One meeting by id: who was there, the notes and the in-call messages.", "input_schema": _schema({"id": {"type": "string"}}, ("id",))},
    {"name": "look_up", "description": "Another part of the workspace.", "input_schema": _schema({"area": {"type": "string", "enum": AREAS}}, ("area",))},
]
NAMES = {t["name"] for t in TOOLS}
LABELS = {"workspace_overview": "Looked across your workspace", "list_applications": "Looked at your applications", "read_application": "Read an application",
          "saved_answers": "Checked your saved answers", "team_chat": "Read team chat", "list_meetings": "Looked at meetings", "read_meeting": "Read meeting notes",
          "look_up": "Looked in your workspace"}


def run(db, ws: Workspace, user: User, role: str, name: str, inp: dict) -> dict:
    if name == "workspace_overview":
        return overview(db, ws, user, role)
    if name == "list_applications":
        return applications(db, ws, user, str(inp.get("which") or "all"), str(inp.get("since") or "")[:10])
    if name == "read_application":
        return application(db, ws, user, inp.get("id"))
    if name == "saved_answers":
        return saved_answers(db, ws, user, str(inp.get("query") or ""))
    if name == "team_chat":
        try:
            limit = max(1, min(int(inp.get("limit") or 30), 80))
        except (TypeError, ValueError):
            limit = 30
        return team_chat(db, ws, user, str(inp.get("room_id") or ""), limit)
    if name == "list_meetings":
        return meetings(db, ws, user)
    if name == "read_meeting":
        return meeting(db, ws, user, inp.get("id"))
    return area(db, ws, user, role, str(inp.get("area") or ""))
