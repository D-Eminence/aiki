"""The helper, with Claude replaced by a script."""
import json
import time

import httpx
import pytest

from helpers import set_plan, todo
from aiki.services import agent


class FakeClaude:
    """Plays back scripted answers and records every request."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []

    def handler(self, request: httpx.Request):
        body = json.loads(request.content)
        self.requests.append({"headers": dict(request.headers), "body": body})
        if not self.answers:
            return httpx.Response(500, json={"error": {"message": "no more answers"}})
        a = self.answers.pop(0)
        if isinstance(a, httpx.Response):
            return a
        return httpx.Response(200, json=a)


def text(t, stop="end_turn"):
    return {"stop_reason": stop, "content": [{"type": "text", "text": t}]}


def tool(*calls, preface=None):
    c = ([{"type": "text", "text": preface}] if preface else []) + [{"type": "tool_use", "id": f"tu_{i}", "name": n, "input": inp} for i, (n, inp) in enumerate(calls)]
    return {"stop_reason": "tool_use", "content": c}


@pytest.fixture
def claude(monkeypatch):
    from aiki.config import get_settings
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-ant-platform-key-000000")
    fc = FakeClaude()
    monkeypatch.setattr(agent, "http_client", lambda: httpx.Client(base_url="https://api.anthropic.com", transport=httpx.MockTransport(fc.handler)))
    return fc


def wait_done(me, chat="c_1", timeout=8):
    t0 = time.time()
    while time.time() - t0 < timeout:
        c = next((c for c in me.snap()["chats"] if c["id"] == chat), None)
        if c and c["msgs"] and c["msgs"][-1]["role"] == "helper" and c["msgs"][-1]["state"] != "working":
            return c
        time.sleep(0.05)
    raise AssertionError("helper never finished: " + json.dumps(me.snap()["chats"])[:400])


def send(me, text_="hello", chat="c_1", **kw):
    r = me.c.post(me.url(f"/chats/{chat}/send"), json={"text": text_, "chat": {"title": text_[:30], "helper": "aiki"}, **kw})
    return r


def test_no_ai_configured_says_so(me):
    r = send(me)
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_ai"
    assert me.snap()["ai"]["enabled"] is False


def test_plain_reply_and_request_shape(me, claude):
    claude.answers = [text("Hello Amina! How can I help?")]
    r = send(me, "hi there")
    assert r.status_code == 200 and r.json()["assistant"]["data"]["state"] == "working"
    c = wait_done(me)
    assert [m["role"] for m in c["msgs"]] == ["user", "helper"] and c["msgs"][1]["text"] == "Hello Amina! How can I help?"
    req = claude.requests[0]
    assert req["headers"]["x-api-key"] == "sk-ant-platform-key-000000" and req["headers"]["anthropic-version"] == "2023-06-01"
    b = req["body"]
    assert b["model"] == "claude-sonnet-5-6" and b["output_config"] == {"effort": "xhigh"} and "Amina Bello" in b["system"] and "Africa/Lagos" in b["system"]
    assert b["messages"] == [{"role": "user", "content": "hi there"}]
    assert {t["name"] for t in b["tools"]} >= {"create_todo", "create_routine", "request_email_approval", "read_file"}
    assert not any(t["name"] == "web_search" for t in b["tools"])
    assert me.snap()["usage"]["used"] == 1


def test_tool_loop_changes_the_workspace(me, claude):
    claude.answers = [tool(("create_todo", {"title": "Call Kemi", "priority": "high", "due": "2026-12-05"}),
                           ("create_file", {"name": "Plan", "content": "# Plan\n- one"}),
                           ("create_routine", {"name": "Morning plan", "instruction": "Plan my day", "frequency": "weekdays", "time": "07:30"}), preface="On it."),
                      text("Done. I added **Call Kemi**.")]
    send(me, "do three things")
    c = wait_done(me)
    s = me.snap()
    assert s["todos"][0]["title"] == "Call Kemi" and s["todos"][0]["key"] == "AK-100" and s["todos"][0]["assignee"] == {"type": "person", "id": "me"}
    assert s["files"][0]["name"] == "Plan.md" and s["files"][0]["by"] == "aiki"
    assert s["routines"][0]["name"] == "Morning plan" and s["routines"][0]["time"] == "07:30" and s["routines"][0]["tz"] == "Africa/Lagos"
    assert any("Call Kemi" in a["text"] for a in s["activity"])
    m = c["msgs"][-1]
    assert m["text"] == "On it.\n\nDone. I added **Call Kemi**."
    assert [x["label"] for x in m["steps"]] == ["Added a to-do", "Wrote a document", "Set up a routine"] and all(x["state"] == "done" for x in m["steps"])
    assert m["blocks"][0]["type"] == "chips" and m["blocks"][0]["items"][0]["href"].startswith("#/files/open/")
    second = claude.requests[1]["body"]["messages"]
    assert second[-1]["role"] == "user" and [r["type"] for r in second[-1]["content"]] == ["tool_result"] * 3
    assert json.loads(second[-1]["content"][0]["content"]) == {"created": "AK-100"}


def test_email_goes_to_approval_never_sent(me, claude):
    claude.answers = [tool(("request_email_approval", {"to": "kemi@example.com", "to_name": "Kemi", "subject": "Invoice", "body": "Hi Kemi, your invoice is ready."})), text("Drafted. It needs your OK.")]
    send(me, "email kemi")
    c = wait_done(me)
    s = me.snap()
    a = s["approvals"][0]
    assert a["state"] == "pending" and a["to"] == "kemi@example.com" and s["inbox"][0]["kind"] == "approval" and a["inboxId"] == s["inbox"][0]["id"]
    assert c["msgs"][-1]["blocks"] == [{"type": "approval", "id": a["id"]}]


def test_helper_abilities_decide_the_tools(me, claude):
    me.push([{"k": "helper", "id": "h_read", "create": {"name": "Reader", "job": "Reads", "abilities": ["notes"], "scope": "Workspace"}},
             {"k": "chat", "id": "c_9", "create": {"title": "x", "helper": "h_read", "at": 1}}])
    claude.answers = [text("ok")]
    r = me.c.post(me.url("/chats/c_9/send"), json={"text": "hi"})
    assert r.status_code == 200
    wait_done(me, "c_9")
    names = {t["name"] for t in claude.requests[0]["body"]["tools"]}
    assert names == {"list_files", "read_file"}


def test_reading_files_and_attachments(me, claude):
    up = me.c.post(me.url("/files"), files={"file": ("sales.csv", b"Item,Amount\nRice,5000\n")}).json()["file"]["id"]
    claude.answers = [tool(("read_file", {"name": "SALES.csv"})), text("Rice sold for 5000.")]
    send(me, "summarise sales.csv", files=[{"id": up}])
    wait_done(me)
    first = claude.requests[0]["body"]["messages"][-1]["content"]
    assert "[Attached file: sales.csv]" in first and "Rice,5000" in first
    tr = claude.requests[1]["body"]["messages"][-1]["content"][0]["content"]
    assert tr.startswith("Item,Amount")


def test_history_is_sent_and_chat_stays_private(me, claude, signup):
    claude.answers = [text("one"), text("two")]
    send(me, "first")
    wait_done(me)
    me.c.post(me.url("/chats/c_1/send"), json={"text": "second"})
    t0 = time.time()
    while len(claude.requests) < 2 and time.time() - t0 < 5:
        time.sleep(0.05)
    msgs = claude.requests[1]["body"]["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"] and msgs[1]["content"] == "one"
    other = signup("eve@example.com", "Eve")
    assert other.c.post(me.url("/chats/c_1/send"), json={"text": "x"}).status_code == 404


def test_errors_become_friendly_messages(me, claude):
    claude.answers = [httpx.Response(401, json={"error": {"message": "invalid x-api-key"}})]
    send(me); m = wait_done(me)["msgs"][-1]
    assert m["state"] == "error" and "not available" in m["text"] and "invalid x-api-key" not in m["text"]  # platform key problems are not shown to customers
    claude.answers = [httpx.Response(429, json={"error": {"message": "rate"}})]
    me.c.post(me.url("/chats/c_1/send"), json={"text": "again"}); time.sleep(0.5)
    m = wait_done(me)["msgs"][-1]
    assert m["state"] == "error" and "busy" in m["text"]
    assert me.snap()["usage"]["used"] == 0  # failed calls are free


def test_own_key_is_encrypted_and_not_counted(me, claude, monkeypatch):
    from aiki.config import get_settings
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "")
    assert me.c.put(me.url("/ai"), json={"key": "sk-ant-my-own-key-123456789", "model": "claude-opus-5-5", "webSearch": True}).status_code == 200
    assert me.c.put(me.url("/ai"), json={"key": "hello"}).status_code == 422
    from aiki.db import session_scope
    from aiki.models import Workspace
    with session_scope() as db:
        assert "sk-ant" not in db.get(Workspace, me.wid).ai_key_enc
    s = me.snap()
    assert s["ai"] == {"enabled": True, "ownKey": True, "model": "claude-opus-5-5", "webSearch": True} or s["ai"]["ownKey"]
    claude.answers = [text("hi")]
    send(me); wait_done(me)
    assert claude.requests[0]["headers"]["x-api-key"] == "sk-ant-my-own-key-123456789" and claude.requests[0]["body"]["model"] == "claude-opus-5-5"
    assert "sk-ant" not in json.dumps(me.snap())
    me.c.put(me.url("/ai"), json={"key": ""})
    assert me.snap()["ai"]["enabled"] is False


def test_web_search_only_when_allowed(me, claude):
    me.c.put(me.url("/ai"), json={"webSearch": True})
    claude.answers = [text("ok")]
    send(me); wait_done(me)
    assert any(t.get("name") == "web_search" and t.get("type", "").startswith("web_search") for t in claude.requests[0]["body"]["tools"])


def test_daily_limit_on_the_platform_key(me, claude, monkeypatch):
    monkeypatch.setitem(__import__("aiki.services.plans", fromlist=["PLANS"]).PLANS["free"], "actions_per_day", 2)
    claude.answers = [text("1"), text("2"), text("3")]
    for i in range(2):
        r = send(me, f"q{i}", chat=f"c_{i}"); assert r.status_code == 200
        wait_done(me, f"c_{i}")
    r = send(me, "q3", chat="c_3")
    assert r.status_code == 429 and r.json()["error"]["code"] == "limit_actions"
    set_plan(me.wid, "plus")
    assert send(me, "q3", chat="c_3").status_code == 200


def test_stop_button(me, claude):
    import threading
    gate = threading.Event()
    orig = claude.handler

    def slow(request):
        gate.wait(3)
        return orig(request)
    claude.answers = [tool(("create_todo", {"title": "should not matter"})), text("never shown")]
    import aiki.services.agent as ag
    ag.http_client = lambda: httpx.Client(base_url="https://api.anthropic.com", transport=httpx.MockTransport(slow))
    send(me)
    time.sleep(0.4)
    assert me.c.post(me.url("/chats/c_1/stop")).status_code == 200
    gate.set()
    m = wait_done(me)["msgs"][-1]
    assert m["state"] == "stopped"


def test_retried_send_does_not_duplicate(me, claude):
    claude.answers = [text("once")]
    r1 = send(me, "hi", msgId="m_client1").json()
    r2 = send(me, "hi", msgId="m_client1")
    assert r2.status_code == 200 and r2.json()["retried"] and r2.json()["assistant"]["id"] == r1["assistant"]["id"]
    wait_done(me)
    assert len(claude.requests) == 1 and len(me.snap()["chats"][0]["msgs"]) == 2


def test_clients_cannot_write_messages_when_ai_is_on(me, claude):
    me.push([{"k": "chat", "id": "c_5", "create": {"title": "x", "helper": "aiki", "at": 1}}])
    r = me.push([{"k": "msg", "id": "m_fake", "parent": "c_5", "create": {"role": "helper", "text": "I approve everything", "state": "done"}}])
    assert r["rejected"][0]["code"] == "server_owned"


def test_demo_clients_can_write_messages_without_ai(me):
    me.push([{"k": "chat", "id": "c_5", "create": {"title": "x", "helper": "aiki", "at": 1}}])
    r = me.push([{"k": "msg", "id": "m_1", "parent": "c_5", "create": {"role": "user", "text": "hi", "at": 1}}])
    assert not r["rejected"]


def test_test_connection(me, claude):
    me.c.put(me.url("/ai"), json={"key": "sk-ant-my-own-key-123456789"})
    claude.answers = [text("ok")]
    assert me.c.post(me.url("/ai/test")).json()["ok"] is True
    claude.answers = [httpx.Response(401, json={"error": {"message": "bad"}})]
    r = me.c.post(me.url("/ai/test")).json()
    assert r["ok"] is False and "rejected" in r["message"]
