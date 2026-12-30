"""The main helper can answer about anything in the workspace, and only what its person may see."""
import json
from datetime import datetime, timedelta, timezone

from helpers import set_plan, todo
from test_agent import claude, send, text, tool, wait_done  # noqa: F401
from aiki.db import session_scope
from aiki.models import ApplyItem, ApplyPref
from aiki.services import agent, overview


def _ask(me, claude, *calls, chat="c_1"):
    claude.answers = [tool(*calls), text("Here you are.")]
    assert send(me, "what is on my table", chat=chat).status_code == 200
    wait_done(me, chat)
    results = claude.requests[-1]["body"]["messages"][-1]["content"]
    return [json.loads(r["content"]) for r in results]


def _app(me, **kw):
    d = {"workspace_id": me.wid, "user_id": me.user["id"], "scope": "org", "url": "https://example.org/a", "title": "A call", "status": "ready",
         "form": {"fields": []}, "answers": {}, "questions": []}
    d.update(kw)
    with session_scope() as db:
        item = ApplyItem(**d)
        db.add(item)
        db.flush()
        return item.id


def test_applications_are_part_of_what_is_on_the_table(me, claude):
    now = datetime.now(timezone.utc)
    _app(me, title="Sent today", status="submitted", submitted_at=now,
         replies=[{"id": "m1", "kind": "shortlisted", "summary": "You are through to the next round", "from": "a@b.org", "date": "2026-12-30"}])
    _app(me, title="Sent long ago", status="submitted", submitted_at=now - timedelta(days=60))
    later = _app(me, title="Due later", deadline="2099-03-01")
    _app(me, title="Due first", status="needs_info", deadline="2099-01-01", questions=[{"q": "How many users?"}])
    _app(me, title="Gone", status="skipped")
    with session_scope() as db:
        db.add(ApplyPref(workspace_id=me.wid, user_id=me.user["id"], data={"orgName": "Obi Health", "shareKey": "SECRET-HASH",
                                                                   "zoho": {"email": "a@obi.ng", "refresh": "SECRET-TOKEN"}}))
    assert me.c.post(me.url("/applications/facts/save"), json={"question": "What does your company do?", "answer": "Health records", "scope": "org"}).status_code == 200

    seen, one, facts, tracking = _ask(me, claude, ("workspace_overview", {}), ("read_application", {"id": later}),
                                      ("saved_answers", {"query": "company"}), ("look_up", {"area": "reply_tracking"}))
    a = seen["applications"]
    assert [r["title"] for r in a["submittedThisWeek"]] == ["Sent today"] and a["submittedInTotal"] == 2 and a["skipped"] == 1
    assert [r["title"] for r in a["notYetSubmittedSoonestFirst"]] == ["Due first", "Due later"]
    assert a["notYetSubmittedSoonestFirst"][0]["for"] == "Obi Health" and a["notYetSubmittedSoonestFirst"][0]["questionsForYou"] == 1
    assert a["latestReplies"][0]["summary"] == "You are through to the next round"
    assert one["title"] == "Due later" and one["stage"] == "drafted: check it and submit"
    assert facts["answers"][0]["answer"] == "Health records"
    assert tracking["zoho"]["email"] == "a@obi.ng"
    body = json.dumps([r["body"] for r in claude.requests])
    assert "SECRET" not in body                      # keys and tokens never reach the model
    b = claude.requests[0]["body"]
    assert "whole workspace" in b["system"] and {t["name"] for t in b["tools"]} >= overview.NAMES
    steps = me.snap()["chats"][0]["msgs"][-1]["steps"]
    assert steps[0]["label"] == "Looked across your workspace" and all(s["state"] == "done" for s in steps)


def test_every_part_can_be_read_on_a_new_workspace(me, claude):
    me.push([{"k": "todo", "id": "t_one", "create": todo(due="2000-01-01")}])
    calls = [("look_up", {"area": x}) for x in overview.AREAS] + [("workspace_overview", {}), ("team_chat", {}), ("list_meetings", {}),
                                                                 ("list_applications", {"which": "not_submitted"}), ("read_application", {"id": "nope"}),
                                                                 ("read_meeting", {"id": "nope"}), ("team_chat", {"room_id": "nope"})]
    out = []
    for n in range(0, len(calls), 7):
        out += _ask(me, claude, *calls[n:n + 7], chat=f"c_{n}")
    areas = out[:len(overview.AREAS)]
    assert not any("error" in r for r in areas)
    seen = out[len(overview.AREAS)]
    assert seen["todos"]["overdue"] == 1 and seen["todos"]["yours"][0]["assignedTo"] == "you"
    assert [r.get("error") for r in out[-3:]] == ["No application with that id", "No meeting with that id", "No chat with that id"]


def test_it_reads_only_what_this_person_may(me, signup, claude):
    set_plan(me.wid, "business")
    other = signup("tayo@example.com", "Tayo")
    tok = me.c.post(me.url("/invites"), json={"email": "tayo@example.com"}).json()["link"].split("#/invite/")[1]
    assert other.c.post(f"/api/invites/{tok}/accept").status_code == 200
    # the owner's private things
    mine = _app(me, title="OWNER ONLY CALL")
    assert me.c.post(me.url("/applications/facts/save"), json={"question": "Date of birth", "answer": "OWNER ONLY FACT", "scope": "me"}).status_code == 200
    me.push([{"k": "todo", "id": "t_own", "create": todo("t_own", "OWNER ONLY TODO")}])
    room = me.c.post(me.url("/talk/rooms"), json={"kind": "group", "name": "OWNER ONLY ROOM", "open": True}).json()["room"]["id"]

    other.wid = me.wid
    seen, apps, one, facts, chat, todos = _ask(other, claude, ("workspace_overview", {}), ("list_applications", {}), ("read_application", {"id": mine}),
                                               ("saved_answers", {}), ("team_chat", {"room_id": room}), ("list_todos", {}))
    assert apps["count"] == 0 and one == {"error": "No application with that id"} and facts["count"] == 0 and todos == []
    assert chat == {"error": "No chat with that id"}
    assert "OWNER ONLY" not in json.dumps([seen, apps, one, facts, chat, todos])


def test_a_helper_made_for_one_job_keeps_to_it(me, claude):
    ws_helper = {"id": "h_writer", "name": "Writer", "abilities": ["write_doc"]}
    with session_scope() as db:
        from aiki.models import Workspace
        names = {t["name"] for t in agent.tool_defs(ws_helper, db.get(Workspace, me.wid), set())}
    assert not names & overview.NAMES


def test_a_deadline_can_be_set_and_cleared(me):
    item = _app(me, status="manual")
    url = me.url(f"/applications/{item}")
    assert me.c.patch(url, json={"deadline": "2099-01-31"}).status_code == 200
    assert me.c.get(me.url("/applications")).json()["items"][0]["deadline"] == "2099-01-31"
    assert me.c.patch(url, json={"deadline": "31/01/2099"}).status_code == 422
    assert me.c.patch(url, json={"deadline": ""}).status_code == 200
    assert me.c.get(me.url("/applications")).json()["items"][0]["deadline"] == ""
