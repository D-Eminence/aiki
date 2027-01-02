"""The cloud browser: filling a website's own form on Cloudflare. The browser, Cloudflare and Claude are pretend here."""
import json
import time

import httpx
import pytest

from aiki.db import session_scope
from aiki.models import ApplyItem
from aiki.services import applications, browseagent, cloudbrowser

from test_applications import add, claude, listing, use, wait, web  # noqa: F401 - fixtures

CALL = "https://grants.example.org/health-prize"
ACCOUNT, TOKEN = "a" * 32, "t" * 40

PAGE = {"url": CALL, "title": "Apply", "text": "Application form", "frames": [], "captcha": False,
        "fields": [{"n": 1, "type": "text", "label": "Full name", "value": ""},
                   {"n": 2, "type": "password", "label": "Password", "secret": True, "value": ""},
                   {"n": 3, "type": "checkbox", "label": "I agree to the terms and conditions", "checked": False},
                   {"n": 4, "type": "textarea", "label": "Your solution", "value": "", "max_characters": 20}],
        "press": [{"n": 5, "text": "Submit application", "submits": True}, {"n": 6, "text": "Next"}]}


class Cloud:
    """Cloudflare's session service and the one tab of its browser."""

    def __init__(self):
        self.opened, self.closed, self.did, self.went = 0, [], [], []
        self.page, self.status = dict(PAGE), 200

    def http(self, request: httpx.Request):
        if request.method == "POST":
            if self.status != 200:
                return httpx.Response(self.status, json={})
            assert request.headers["authorization"] == f"Bearer {TOKEN}"
            self.opened += 1
            return httpx.Response(200, json={"sessionId": f"s{self.opened}"})
        self.closed.append(str(request.url).rsplit("/", 1)[1])
        return httpx.Response(200, json={})

    def socket(self, url, headers):
        cloud = self

        class Socket:
            def __init__(self):
                self.out = []

            def send(self, raw):
                m = json.loads(raw)
                self.out.append(json.dumps({"method": "Page.somethingElse"}))   # an event arrives in between
                self.out.append(json.dumps({"id": m["id"], "result": cloud.answer(m["method"], m["params"])}))

            def recv(self, timeout=None):
                return self.out.pop(0)

            def close(self):
                pass

        return Socket()

    def answer(self, method, params):
        if method == "Target.getTargets":
            return {"targetInfos": [{"type": "page", "targetId": "p1"}]}
        if method == "Target.attachToTarget":
            return {"sessionId": "cdp1"}
        if method == "Cloudflare.getLiveView":
            return {"devtoolsFrontendUrl": "https://live.browser.run/ui/view?x=1"}
        if method == "Page.navigate":
            self.went.append(params["url"])
            return {}
        js = params.get("expression", "")
        if js == browseagent.SNAPSHOT:
            return {"result": {"value": self.page}}
        for name, script in (("put", browseagent.PUT), ("press", browseagent.PRESS), ("attach", browseagent.ATTACH)):
            if js.startswith(script + "("):
                self.did.append((name, js[len(script):]))
                return {"result": {"value": True}}
        return {"result": {"value": 12}}


@pytest.fixture
def cloud(monkeypatch):
    c = Cloud()
    monkeypatch.setattr(cloudbrowser, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(c.http)))
    monkeypatch.setattr(cloudbrowser, "connect_socket", c.socket)
    monkeypatch.setattr(cloudbrowser.time, "sleep", lambda s: None)
    return c


@pytest.fixture
def steps(claude, monkeypatch):
    """What the pretend Claude does on the page, one entry per look."""
    plan = []
    real = claude.handler

    def handler(request):
        body = json.loads(request.content)
        if "act" in [t["name"] for t in body.get("tools", [])]:
            claude.requests.append(body)
            return httpx.Response(200, json=use("act", plan.pop(0) if plan else {"actions": [], "state": "filled", "say": "Done"}))
        return real(request)

    from aiki.services import agent
    monkeypatch.setattr(agent, "http_client", lambda: httpx.Client(base_url="https://api.anthropic.com", transport=httpx.MockTransport(handler)))
    return plan


def connect(a, **extra):
    return a.c.post(a.url("/applications/browser/connect"), json={"account": ACCOUNT, "token": TOKEN, **extra})


def ready_item(a, claude, **report):
    claude.report = {"fit": "yes", "rules": [], "ai_rule": "none_found", "needs": [],
                     "fields": [{"title": "Full name", "type": "short"}], **report}
    claude.fill = {"answers": [{"field_id": "q1", "value": "Ada Obi"}], "questions": []}
    add(a, CALL)
    return wait(a)["items"][0]


def browse(a, item_id):
    return a.c.post(a.url(f"/applications/{item_id}/browse"))


def done(a, state):
    return wait(a, lambda d: (d["items"][0].get("browse") or {}).get("state") == state)["items"][0]


def test_connecting_checks_the_account_and_keeps_the_token_secret(me, claude, web, cloud):
    cloud.status = 403
    r = connect(me)
    assert r.status_code == 400 and "refused that token" in r.text
    assert listing(me)["settings"]["browser"] is None
    cloud.status = 200
    assert connect(me).status_code == 200
    assert cloud.closed == ["s1"]   # the test browser does not stay open
    d = listing(me)
    assert d["settings"]["browser"] == {"hold": False}
    assert TOKEN not in json.dumps(d)
    assert me.c.delete(me.url("/applications/browser/connect")).status_code == 200
    assert listing(me)["settings"]["browser"] is None


def test_it_fills_what_it_may_and_leaves_the_rest(me, claude, web, cloud, steps):
    i = ready_item(me, claude)
    assert browse(me, i["id"]).status_code == 409   # no browser connected yet
    connect(me)
    steps.append({"state": "working", "say": "Filling", "missing": ["What year did you start?"], "actions": [
        {"do": "type", "n": 1, "value": "Ada Obi"}, {"do": "type", "n": 2, "value": "hunter2"}, {"do": "choose", "n": 3, "value": "on"},
        {"do": "type", "n": 4, "value": "A sentence far longer than the box allows"}, {"do": "press", "n": 5}]})
    assert browse(me, i["id"]).status_code == 200
    got = done(me, "filled")
    puts = [args for name, args in cloud.did if name == "put"]
    assert len(puts) == 1 and "Ada Obi" in puts[0]   # not the password, not the promise, not the answer over the limit
    assert not [1 for name, _ in cloud.did if name == "press"]   # and never Submit
    assert cloud.went == [CALL]
    assert got["browse"]["live"].startswith("https://live.browser.run/")
    assert got["browse"]["filled"] == 1
    assert got["status"] == "needs_info" and got["questions"][-1]["q"] == "What year did you start?"
    assert "s2" not in cloud.closed   # left open for the person
    me.c.patch(me.url(f"/applications/{i['id']}"), json={"status": "submitted"})
    wait(me, lambda d: d["items"][0].get("browse") is None)
    assert "s2" in cloud.closed


def test_a_captcha_or_sign_in_waits_for_the_person_then_carries_on(me, claude, web, cloud, steps):
    i = ready_item(me, claude)
    connect(me)
    cloud.page = {**PAGE, "captcha": True}
    browse(me, i["id"])
    got = done(me, "needs_you")
    assert "CAPTCHA" in got["browse"]["say"]
    assert not cloud.did
    cloud.page = dict(PAGE)
    steps.append({"state": "working", "say": "Next page", "actions": [{"do": "press", "n": 6}]})
    assert browse(me, i["id"]).status_code == 200
    done(me, "filled")
    assert [name for name, _ in cloud.did] == ["press"]
    assert cloud.opened == 2 and cloud.went == [CALL]   # the same browser, not a new one (the first was the connection test)
    assert me.c.delete(me.url(f"/applications/{i['id']}/browse")).status_code == 200
    assert listing(me)["items"][0]["browse"] is None


def test_a_run_short_of_time_is_carried_on_by_the_scheduler(me, claude, web, cloud, steps, monkeypatch):
    i = ready_item(me, claude)
    connect(me)
    monkeypatch.setattr(browseagent.runtime, "time_left", lambda: 10)
    browse(me, i["id"])
    wait(me, lambda d: d["items"][0]["browse"]["say"] == "Still filling it…")
    assert not cloud.did
    monkeypatch.setattr(browseagent.runtime, "time_left", lambda: None)
    time.sleep(0.2)
    applications.tick()
    done(me, "filled")


def test_rules_that_ban_tools_are_obeyed(me, claude, web, cloud, steps):
    connect(me)
    i = ready_item(me, claude, ai_rule="no_automation", ai_rule_words="No bots.")
    r = browse(me, i["id"])
    assert r.status_code == 409 and "fill it yourself" in r.text
    with session_scope() as db:
        item = db.get(ApplyItem, i["id"])
        item.form = {k: v for k, v in item.form.items() if k != "check"}
    assert "has not read" in browse(me, i["id"]).text


def test_a_failure_closes_the_browser_and_says_why(me, claude, web, cloud, steps):
    i = ready_item(me, claude)
    connect(me)
    cloud.status = 429
    browse(me, i["id"])
    got = done(me, "failed")
    assert "used up" in got["browse"]["say"]


def test_only_buttons_that_move_along_are_pressed():
    press = lambda text, has_form=True, **kw: browseagent.may_press({"text": text, **kw}, has_form)  # noqa: E731
    for text in ("Submit", "Submit application", "Send", "Finish", "Pay now", "I agree", "Accept all", "Sign up", "Continue with Google",
                 "Register", "Confirm", "Save and submit", "Delete", "Complete my application"):
        assert not press(text), text
    for text in ("Next", "Continue", "Save and continue", "Back", "Add another founder", "Reject all", "Start application"):
        assert press(text), text
    assert not press("Apply", submits=True)
    assert press("Apply now", has_form=False)
    assert not browseagent.may_fill({"type": "text", "label": "National ID number"})
    assert not browseagent.may_fill({"type": "radio", "label": "Yes", "question": "Do you agree to our terms?"})
    assert browseagent.may_fill({"type": "text", "label": "Company name"})


def test_a_helper_or_routine_can_set_it_all_going(me, claude, web, cloud, steps):
    from aiki.services import agent, apply_tools

    i = ready_item(me, claude)
    with session_scope() as db:
        item = db.get(ApplyItem, i["id"])
        wid, uid = item.workspace_id, item.user_id
    ctx = agent.Ctx(wid, uid, "aiki", unattended=True)
    assert "Connect your cloud browser" in apply_tools.run("fill_application_online", {"id": i["id"]}, ctx)["error"]
    connect(me)
    assert apply_tools.run("fill_application_online", {"id": i["id"]}, ctx)["started"]
    done(me, "filled")
    with session_scope() as db:
        item = db.get(ApplyItem, i["id"])
        item.form = {k: v for k, v in item.form.items() if k != "check"}
    assert apply_tools.run("work_on_applications", {}, ctx)["reading"]
    wait(me, lambda d: d["items"][0]["status"] not in ("queued", "working") and d["items"][0]["check"])
