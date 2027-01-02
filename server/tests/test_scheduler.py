import threading
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
import pytest

from helpers import set_plan
from test_agent import FakeClaude, text, tool  # noqa: F401
from aiki.db import session_scope
from aiki.models import Entity
from aiki.services import agent, mailer, scheduler, store

MS = 1000


@pytest.fixture
def claude(monkeypatch):
    from aiki.config import get_settings
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-ant-platform-key-000000")
    fc = FakeClaude()
    monkeypatch.setattr(agent, "http_client", lambda: httpx.Client(base_url="https://api.anthropic.com", transport=httpx.MockTransport(fc.handler)))
    return fc


def make(me, id="r_1", prompt="Give me a summary of my to-dos", **kw):
    d = {"name": "Morning summary", "prompt": prompt, "helper": "aiki", "freq": "daily", "time": "07:00", "tz": "Africa/Lagos", "on": True, "askFirst": True}
    d.update(kw)
    me.push([{"k": "routine", "id": id, "create": d}])


def make_due(wid, id="r_1", ago_ms=1000):
    with session_scope() as db:
        e = db.get(Entity, (wid, id))
        e.next_run_at = store.now_ms() - ago_ms


def inbox(me):
    return me.snap()["inbox"]


def test_compute_next_matches_the_web_app():
    lagos = ZoneInfo("Africa/Lagos")
    base = int(datetime(2026, 12, 1, 6, 30, tzinfo=lagos).timestamp() * 1000)  # Tuesday 06:30
    nx = lambda r: datetime.fromtimestamp(store.compute_next(r, base) / 1000, lagos)  # noqa: E731
    assert nx({"freq": "daily", "time": "07:00", "tz": "Africa/Lagos"}) == datetime(2026, 12, 1, 7, 0, tzinfo=lagos)
    assert nx({"freq": "daily", "time": "06:00", "tz": "Africa/Lagos"}) == datetime(2026, 12, 2, 6, 0, tzinfo=lagos)
    assert nx({"freq": "weekdays", "time": "09:00", "tz": "Africa/Lagos"}).day == 1
    sat = int(datetime(2026, 12, 5, 12, 0, tzinfo=lagos).timestamp() * 1000)
    assert datetime.fromtimestamp(store.compute_next({"freq": "weekdays", "time": "09:00", "tz": "Africa/Lagos"}, sat) / 1000, lagos) == datetime(2026, 12, 7, 9, 0, tzinfo=lagos)
    assert nx({"freq": "weekly", "days": [5], "time": "10:00", "tz": "Africa/Lagos"}) == datetime(2026, 12, 4, 10, 0, tzinfo=lagos)  # Friday
    assert nx({"freq": "hourly", "tz": "Africa/Lagos"}) == datetime(2026, 12, 1, 7, 0, tzinfo=lagos)
    # the routine's own time zone decides, not the server's
    assert datetime.fromtimestamp(store.compute_next({"freq": "daily", "time": "07:00", "tz": "America/New_York"}, base) / 1000, ZoneInfo("America/New_York")).hour == 7
    assert store.sched_text({"freq": "weekdays", "time": "07:05"}) == "Weekdays at 7:05 AM"


def test_due_routine_runs_without_anyone_online(me, claude):
    make(me)
    assert scheduler.claim_due() == []  # not due yet
    make_due(me.wid)
    claude.answers = [tool(("list_todos", {})), text("You have nothing open. Enjoy the day.")]
    due = scheduler.claim_due()
    assert [(w, r) for w, r, _ in due] == [(me.wid, "r_1")]
    assert scheduler.claim_due() == []  # claimed once only
    scheduler.run_routine(me.wid, "r_1")
    s = me.snap()
    rt = s["routines"][0]
    assert rt["next"] > store.now_ms() and rt["runs"][-1]["status"] == "ok" and "Enjoy the day" in rt["runs"][-1]["preview"]
    assert s["inbox"][0]["title"] == "Morning summary" and "Enjoy the day" in s["inbox"][0]["thread"][0]["text"] and s["inbox"][0]["unread"] is True
    assert s["inbox"][0]["ref"] == {"type": "routine", "id": "r_1"} and any("Ran the routine" in a["text"] for a in s["activity"])
    assert "automatic routine run" in claude.requests[0]["body"]["system"]
    assert s["usage"]["used"] == 1


def test_late_runs_are_recorded_as_missed(me, claude):
    make(me)
    make_due(me.wid, ago_ms=3 * 3600 * 1000)
    scheduler.tick()
    import time; time.sleep(0.5)
    rt = me.snap()["routines"][0]
    assert rt["runs"][-1]["status"] == "missed" and not claude.requests and me.snap()["inbox"] == [] and rt["next"] > store.now_ms()


def test_reminders_need_no_ai(me):
    make(me, id="r_2", prompt="Remind me to count the till", name="Reminder: count the till")
    scheduler.run_routine(me.wid, "r_2")
    ib = inbox(me)[0]
    assert ib["thread"][0]["text"] == "Reminder: count the till" and me.snap()["routines"][0]["runs"][-1]["status"] == "ok"


def test_no_ai_fails_politely(me):
    make(me)
    scheduler.run_routine(me.wid, "r_1")
    rt = me.snap()["routines"][0]
    assert rt["runs"][-1]["status"] == "failed" and "not set up" in inbox(me)[0]["thread"][0]["text"] and inbox(me)[0]["title"].endswith("did not run")


def test_agent_failure_and_limit_are_reported(me, claude, monkeypatch):
    make(me)
    claude.answers = [httpx.Response(429, json={"error": {"message": "slow down"}})]
    scheduler.run_routine(me.wid, "r_1")
    assert me.snap()["routines"][0]["runs"][-1]["status"] == "failed" and "busy" in inbox(me)[0]["thread"][0]["text"]
    monkeypatch.setitem(__import__("aiki.services.plans", fromlist=["PLANS"]).PLANS["free"], "actions_per_day", 0)
    scheduler.run_routine(me.wid, "r_1")
    assert "limit" in inbox(me)[0]["thread"][0]["text"]
    claude.answers = [text("manual runs from the button still count but are allowed")]


def test_run_now_button(me, claude):
    make(me)
    claude.answers = [text("Ran by hand.")]
    assert me.c.post(me.url("/routines/r_1/run")).json() == {"started": True}
    import time
    for _ in range(100):
        if me.snap()["inbox"]:
            break
        time.sleep(0.05)
    assert "Ran by hand." in me.snap()["inbox"][0]["thread"][0]["text"] and me.snap()["routines"][0]["runs"][-1]["manual"] is True
    assert me.c.post(me.url("/routines/r_nope/run")).status_code == 404


def test_paused_routines_never_run(me, claude):
    make(me, on=False)
    make_due(me.wid)  # force a stale time even though it is paused
    with session_scope() as db:
        db.get(Entity, (me.wid, "r_1")).next_run_at = None
    assert scheduler.claim_due() == []


def test_two_schedulers_never_run_the_same_routine(me):
    set_plan(me.wid, "plus")
    for i in range(12):
        make(me, id=f"r_{i + 10}")
        make_due(me.wid, f"r_{i + 10}")
    got, lock = [], threading.Lock()

    def worker():
        r = scheduler.claim_due(limit=6)
        with lock:
            got.extend(x[1] for x in r)

    ts = [threading.Thread(target=worker) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(got) == 12 and len(set(got)) == 12  # every routine claimed exactly once across four competing workers
    assert scheduler.claim_due(limit=50) == []


def test_email_notification_and_quiet_hours(me, claude):
    me.c.patch("/api/auth/me", json={"prefs": {"notif": {"email": True, "quiet": False}}})
    make(me)
    claude.answers = [text("Result one")]
    scheduler.run_routine(me.wid, "r_1")
    import time; time.sleep(0.3)
    assert mailer.OUTBOX and mailer.OUTBOX[-1]["to"] == "amina@example.com" and "Result one" in mailer.OUTBOX[-1]["text"]
    mailer.OUTBOX.clear()
    me.c.patch("/api/auth/me", json={"prefs": {"notif": {"email": True, "quiet": True}}, "tz": "UTC"})
    from aiki.services import scheduler as sc
    import unittest.mock as um
    with um.patch.object(sc, "datetime") as dt:
        dt.now.return_value = datetime(2026, 12, 1, 23, 0)
        claude.answers = [text("Result two")]
        scheduler.run_routine(me.wid, "r_1")
    time.sleep(0.3)
    assert not mailer.OUTBOX  # quiet hours: inbox only


def test_recover_stuck_messages(me):
    me.push([{"k": "chat", "id": "c_1", "create": {"title": "x", "helper": "aiki", "at": 1}},
             {"k": "msg", "id": "m_1", "parent": "c_1", "create": {"role": "helper", "state": "working", "at": 1, "steps": [{"label": "Thinking", "state": "run"}]}}])
    scheduler.recover_stuck()
    m = me.snap()["chats"][0]["msgs"][0]
    assert m["state"] == "error" and "interrupted" in m["text"] and m["steps"][0]["state"] == "fail"


def test_owner_left_falls_back_to_workspace_owner(me, signup, claude):
    set_plan(me.wid, "plus")
    eve = signup("eve@example.com", "Eve")
    tok = me.c.post(me.url("/invites"), json={"email": "eve@example.com"}).json()["link"].split("#/invite/")[1]
    eve.c.post(f"/api/invites/{tok}/accept")
    eve.c.post(me.url("/sync/push"), json={"ops": [{"k": "routine", "id": "r_e", "create": {"name": "Eve's", "prompt": "Remind me to stretch", "freq": "daily"}}]})
    me.c.delete(me.url(f"/members/{eve.user['id']}"))
    scheduler.run_routine(me.wid, "r_e")
    assert "stretch" in me.snap()["inbox"][0]["thread"][0]["text"]  # delivered to the owner, not lost


def test_prayer_times_match_a_published_ilorin_timetable():
    lagos = ZoneInfo("Africa/Lagos")
    table = {2: ("05:35", "12:46", "16:06", "18:35", "19:48"), 31: ("05:44", "12:55", "16:16", "18:48", "19:58")}
    for day, times in table.items():
        start = int(datetime(2027, 1, day, 0, 0, tzinfo=lagos).timestamp() * 1000)
        for p, want in zip(store.PRAYERS, times):
            got = datetime.fromtimestamp(store.compute_next({"freq": "daily", "tz": "Africa/Lagos", "solar": {"p": p, "lat": 8.4966, "lon": 4.5421}}, start) / 1000, lagos)
            want_min = int(want[:2]) * 60 + int(want[3:])
            assert got.day == day and abs(got.hour * 60 + got.minute - want_min) <= 2, (day, p, got, want)


def test_a_prayer_routine_follows_the_sun_until_a_time_is_typed(me):
    make(me, solar={"p": "maghrib", "lat": 8.4966, "lon": 4.5421, "after": 5}, prompt="Remind me to pray", time="00:01")
    rt = me.snap()["routines"][0]
    assert rt["solar"]["p"] == "maghrib" and rt["time"][:2] == "18"   # shows when it will really ring
    me.push([{"k": "routine", "id": "r_1", "set": {"time": "17:00"}}])
    rt = me.snap()["routines"][0]
    assert "solar" not in rt and rt["time"] == "17:00"


def test_a_nudge_goes_to_the_phone_and_not_to_the_inbox(me, monkeypatch):
    from aiki.services import push as pushes
    sent = []
    monkeypatch.setattr(pushes, "notify", lambda ids, title, body="", url="", **kw: sent.append((title, body, kw.get("ttl"))) or 1)
    make(me, prompt="Remind me to drink water, then start", name="Wake up", nudge=True)
    make_due(me.wid)
    scheduler.claim_due()
    scheduler.run_routine(me.wid, "r_1")
    s = me.snap()
    assert sent == [("Wake up", "Drink water, then start", 3600)]
    assert s["inbox"] == [] and s["routines"][0]["runs"][-1]["status"] == "ok"
    scheduler.run_routine(me.wid, "r_1", missed=True)   # a missed nudge is simply gone
    assert me.snap()["inbox"] == [] and len(sent) == 1
