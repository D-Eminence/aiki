"""The main helper does the application work itself and asks the person only what they alone know."""
import json

import httpx

from helpers import set_plan
from test_agent import claude, send, text, tool, wait_done  # noqa: F401
from aiki.db import session_scope
from aiki.models import Workspace
from aiki.services import agent, apply_tools


def filled(answers=(), questions=(), fields=(), **kw):
    return {"stop_reason": "tool_use", "content": [{"type": "tool_use", "id": "tu_fill", "name": "fill_application",
                                                    "input": {"fields": list(fields), "answers": list(answers), "questions": list(questions), **kw}}]}


FIELDS = [{"id": "q1", "title": "What does your company do?", "type": "long"}, {"id": "q2", "title": "How many users do you have?", "type": "short", "required": True}]


def _say(me, claude, *answers, chat="c_1", words="do it"):
    claude.answers = list(answers)
    assert send(me, words, chat=chat).status_code == 200
    return wait_done(me, chat)["msgs"][-1]


def _results(claude, n=-1):
    return [json.loads(r["content"]) for r in claude.requests[n]["body"]["messages"][-1]["content"] if r["type"] == "tool_result"]


def _items(me):
    return me.c.get(me.url("/applications")).json()["items"]


def test_add_then_draft_then_answer_from_chat(me, claude):
    set_plan(me.wid, "business")
    _say(me, claude, tool(("add_applications", {"items": [{"link": "https://example.org/call", "title": "Big Award", "for": "organisation", "deadline": "2099-01-04"},
                                                           {"link": "https://example.org/call?utm_source=x", "title": "Again", "for": "organisation"},
                                                           {"link": "no link here", "title": "Bad", "for": "me"}]})), text("Added."))
    got = _results(claude)[0]
    assert [a["title"] for a in got["added"]] == ["Big Award"] and len(got["alreadyListed"]) == 1 and len(got["notAdded"]) == 1
    item = _items(me)[0]
    assert item["status"] == "manual" and item["deadline"] == "2099-01-04" and item["scope"] == "org"

    reply = _say(me, claude, tool(("draft_application", {"id": item["id"], "questions": "Q: What does your company do?\nQ: How many users do you have?"})),
                 filled(fields=FIELDS, answers=[{"field_id": "q1", "value": "We keep health records."}], questions=[{"question": "How many users do you have?", "field_ids": ["q2"]}]),
                 text("1. How many users do you have?"), words="draft it")
    out = _results(claude)[0]
    assert out["askThePerson"] == ["How many users do you have?"] and out["answered"] == 1 and out["stage"] == "needs_info"
    assert [s["label"] for s in reply["steps"]] == ["Drafted the application"]
    assert _items(me)[0]["status"] == "needs_info"

    _say(me, claude, tool(("save_answers", {"id": item["id"], "answers": [{"question": "How many users do you have?", "answer": "1200"}]})),
         filled(fields=FIELDS, answers=[{"field_id": "q1", "value": "We keep health records."}, {"field_id": "q2", "value": "1200"}]), text("Ready."), words="1200")
    out = _results(claude)[0]
    assert out["saved"] == 1 and out["application"]["stage"] == "ready" and out["application"]["askThePerson"] == []
    assert any(f["answer"] == "1200" and f["scope"] == "org" for f in me.c.get(me.url("/applications")).json()["facts"])


def test_it_needs_the_page_and_only_the_person_says_what_was_sent(me, claude):
    _say(me, claude, tool(("add_applications", {"items": [{"link": "https://example.org/call", "title": "A", "for": "me"}]})), text("ok"))
    i = _items(me)[0]["id"]
    _say(me, claude, tool(("draft_application", {"id": i})), text("ok"), chat="c_2")
    assert _results(claude)[0]["stage"] in ("manual", "error", "needs_info"), "with only a link, Aiki reads the call itself"
    _say(me, claude, tool(("update_application", {"id": i, "stage": "submitted", "link": "https://example.org/apply"})), text("ok"), chat="c_3")
    it = _items(me)[0]
    assert it["status"] == "submitted" and it["url"] == "https://example.org/apply"
    _say(me, claude, tool(("draft_application", {"id": i, "questions": "Name?"})), text("ok"), chat="c_4")
    assert "submitted" in _results(claude)[0]["error"]

    ctx = agent.Ctx(me.wid, me.user["id"], unattended=True)
    assert "error" in apply_tools.run("update_application", {"id": i, "stage": "not_submitted"}, ctx)
    assert "error" in apply_tools.run("save_answers", {"answers": [{"question": "Name", "answer": "X"}]}, ctx)


def test_someone_elses_application_is_out_of_reach(me, signup, claude):
    set_plan(me.wid, "business")
    _say(me, claude, tool(("add_applications", {"items": [{"link": "https://example.org/call", "title": "Mine", "for": "me"}]})), text("ok"))
    i = _items(me)[0]["id"]
    other = signup("tayo@example.com", "Tayo")
    tok = me.c.post(me.url("/invites"), json={"email": "tayo@example.com"}).json()["link"].split("#/invite/")[1]
    assert other.c.post(f"/api/invites/{tok}/accept").status_code == 200
    ctx = agent.Ctx(me.wid, other.user["id"])
    for name, inp in (("draft_application", {"id": i, "questions": "Q?"}), ("update_application", {"id": i, "stage": "skipped"}),
                      ("save_answers", {"id": i, "answers": [{"question": "Name", "answer": "X"}]})):
        assert apply_tools.run(name, inp, ctx) == {"error": "No application with that id"}
    assert _items(me)[0]["status"] == "manual"


def _web_on(me):
    with session_scope() as db:
        ws = db.get(Workspace, me.wid)
        ws.settings = {**(ws.settings or {}), "webSearch": True}


def test_web_search_and_page_reading_when_allowed(me, claude):
    _web_on(me)
    cited = {"stop_reason": "end_turn", "content": [
        {"type": "server_tool_use", "id": "s1", "name": "web_fetch", "input": {"url": "https://example.org"}},
        {"type": "web_fetch_tool_result", "tool_use_id": "s1", "content": {"type": "web_fetch_result", "url": "https://example.org"}},
        {"type": "text", "text": "It closes on "}, {"type": "text", "text": "4 January", "citations": []}, {"type": "text", "text": "."}]}
    reply = _say(me, claude, cited)
    assert reply["text"] == "It closes on 4 January."
    assert [s["label"] for s in reply["steps"]] == ["Read a web page"]
    b = claude.requests[0]["body"]
    assert {t["name"] for t in b["tools"]} >= {"web_search", "web_fetch", "draft_application"}
    assert "Find the official page yourself" in b["system"]


def test_refused_web_tools_do_not_break_the_chat(me, claude):
    _web_on(me)
    refused = httpx.Response(400, json={"error": {"message": "Web search is not enabled for this organization."}})
    reply = _say(me, claude, refused, text("Here without the web."))
    assert reply["state"] == "done" and reply["text"] == "Here without the web."
    assert not any(t["name"] in ("web_search", "web_fetch") for t in claude.requests[1]["body"]["tools"])


def test_web_stays_off_until_allowed(me, claude):
    _say(me, claude, text("ok"))
    b = claude.requests[0]["body"]
    assert not any(t["name"] in ("web_search", "web_fetch") for t in b["tools"]) and "Web search is off" in b["system"]
