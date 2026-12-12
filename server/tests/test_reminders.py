"""Reminders that come from time passing: a morning summary, an afternoon nudge, meetings about to start and chat nobody has read.
Each goes out once, only to people who turned push on, and can be switched off."""
from datetime import datetime, timedelta, timezone

import pytest
from helpers import todo
from sqlalchemy import select
from test_push import Device, _fresh_keys, sent, sign_up  # noqa: F401  (fixtures)
from test_talk import general, say
from test_team import team, uid  # noqa: F401  (team is a fixture)

from aiki.db import session_scope
from aiki.models import PushSent, User
from aiki.services import push, reminders, scheduler

UTC = timezone.utc
MORNING = datetime(2026, 12, 14, 8, 30, tzinfo=UTC)      # 09:30 in Lagos (UTC+1), a Monday
AFTERNOON = datetime(2026, 12, 14, 14, 30, tzinfo=UTC)   # 15:30 in Lagos
TODAY, YESTERDAY, LATER = "2026-12-14", "2026-12-10", "2026-12-20"


def seen(sent, dev):
    return [dev.open(m["body"]) for m in sent if m["endpoint"] == dev.endpoint]


def give(team, id, to="tunde", due=None, title="Count the stock"):
    d = todo(id, title, key="AK-" + id[-3:], assignee={"type": "person", "id": uid(team[to])}, due=due)
    r = team["amina"].push([{"k": "todo", "id": id, "create": d}])
    assert not r["rejected"], r


def prefs(who, p):
    with session_scope() as db:
        db.get(User, uid(who)).prefs = p


@pytest.fixture
def tunde(team, sent):
    d = Device("tunde")
    sign_up(team["tunde"], d)
    return d


def test_the_morning_summary_lists_work_due_today_overdue_and_waiting_for_review(team, sent, tunde):
    a, t = team["amina"], team["tunde"]
    da = Device("amina"); sign_up(a, da)
    give(team, "t_today", due=TODAY, title="Count the till")
    give(team, "t_old", due=YESTERDAY)
    give(team, "t_later", due=LATER)
    give(team, "t_done", due=TODAY)
    assert not t.push([{"k": "todo", "id": "t_done", "set": {"status": "review"}}])["rejected"]    # handed in: Amina now has it to review
    sent.clear()
    out = reminders.run(MORNING, force=True)
    assert out["reminders"] == 2
    (n,) = seen(sent, tunde)
    assert n["title"] == "Good morning, Tunde" and n["body"] == "1 to-do due today · 1 overdue" and n["url"].endswith("#/today") and n["tag"] == "digest"
    (n,) = seen(sent, da)
    assert n["title"] == "Good morning, Amina" and n["body"] == "1 waiting for your review · 1 new in your Inbox"   # the hand-in also left an Inbox item


def test_a_reminder_is_sent_once(team, sent, tunde):
    give(team, "t_today", due=TODAY)
    sent.clear()
    assert reminders.run(MORNING, force=True)["reminders"] == 1
    assert reminders.run(MORNING + timedelta(minutes=5), force=True)["reminders"] == 0
    assert reminders.run(MORNING + timedelta(hours=1), force=True)["reminders"] == 0
    assert len(seen(sent, tunde)) == 1
    nextday = reminders.run(MORNING + timedelta(days=1), force=True)               # tomorrow the to-do is overdue: said again
    assert nextday["reminders"] == 1 and seen(sent, tunde)[-1]["body"] == "1 overdue"


def test_nothing_is_sent_when_there_is_nothing_to_say(team, sent, tunde):
    sent.clear()
    assert reminders.run(MORNING, force=True)["reminders"] == 0
    assert reminders.run(AFTERNOON, force=True)["reminders"] == 0
    assert sent == []


def test_the_summary_and_the_nudge_only_go_out_at_their_time_of_day(team, sent, tunde):
    give(team, "t_today", due=TODAY)
    sent.clear()
    assert reminders.run(datetime(2026, 12, 14, 5, 0, tzinfo=UTC), force=True)["reminders"] == 0     # 06:00 in Lagos
    assert reminders.run(datetime(2026, 12, 14, 12, 0, tzinfo=UTC), force=True)["reminders"] == 0    # 13:00
    assert reminders.run(datetime(2026, 12, 14, 21, 0, tzinfo=UTC), force=True)["reminders"] == 0    # 22:00
    assert sent == []
    assert reminders.run(AFTERNOON, force=True)["reminders"] == 1
    assert seen(sent, tunde)[0]["title"] == "Still on your list" and seen(sent, tunde)[0]["body"] == "1 to-do due today"


def test_the_summary_uses_each_persons_own_time_zone(team, sent, tunde):
    give(team, "t_today", due="2026-12-14")
    with session_scope() as db:
        db.get(User, uid(team["tunde"])).tz = "America/New_York"          # 03:30 there when it is 08:30 UTC
    sent.clear()
    assert reminders.run(MORNING, force=True)["reminders"] == 0
    assert reminders.run(MORNING + timedelta(hours=5), force=True)["reminders"] == 1   # 08:30 in New York


def test_the_morning_summary_counts_unread_chat_inbox_items_and_meetings(team, sent, tunde, monkeypatch):
    a, t = team["amina"], team["tunde"]
    say(a, general(a)["id"], "Stock count at noon")
    from aiki.models import Workspace
    from aiki.services import store
    with session_scope() as db:
        store.inbox_item(db, db.get(Workspace, a.wid), uid(t), "Report ready", "Your weekly report is ready")
    at = int((MORNING + timedelta(hours=2)).timestamp() * 1000)                      # 11:30 Lagos, "today"
    monkeypatch.setattr(reminders, "utcnow", lambda: MORNING)
    r = a.c.post(a.url("/calls"), json={"kind": "video", "title": "Weekly review", "people": [uid(t)], "scheduledFor": int((datetime.now(UTC) + timedelta(days=3)).timestamp() * 1000)})
    cid = r.json()["call"]["id"]
    from aiki.models import Call
    with session_scope() as db:
        db.get(Call, cid).scheduled_for = datetime.fromtimestamp(at / 1000, UTC)
    sent.clear()
    reminders.run(MORNING, force=True)
    (n,) = [x for x in seen(sent, tunde) if x["tag"] == "digest"]
    assert n["body"] == "1 unread message · 1 new in your Inbox · Weekly review at 11:30"


def test_meetings_get_a_heads_up_an_hour_before_and_ten_minutes_before(team, sent, tunde):
    a, t = team["amina"], team["tunde"]
    r = a.c.post(a.url("/calls"), json={"kind": "video", "title": "Quarterly review", "people": [uid(t)], "scheduledFor": int((datetime.now(UTC) + timedelta(hours=3)).timestamp() * 1000)})
    cid = r.json()["call"]["id"]
    from aiki.models import Call
    with session_scope() as db:
        start = db.get(Call, cid).scheduled_for
    sent.clear()
    assert reminders.run(start - timedelta(minutes=90), force=True)["reminders"] == 0
    assert reminders.run(start - timedelta(minutes=58), force=True)["reminders"] >= 1
    n = [x for x in seen(sent, tunde) if x["tag"] == f"meet-{cid}"]
    assert len(n) == 1 and n[0]["title"] == "Quarterly review is in an hour" and n[0]["url"].endswith(f"#/call/{cid}")
    assert reminders.run(start - timedelta(minutes=50), force=True)["reminders"] == 0              # not again
    reminders.run(start - timedelta(minutes=9), force=True)
    n = [x for x in seen(sent, tunde) if x["tag"] == f"meet-{cid}"]
    assert len(n) == 2 and n[1]["title"] == "Quarterly review starts in 9 minutes" and n[1]["urgency"] == "high"
    reminders.run(start - timedelta(minutes=5), force=True)
    assert len([x for x in seen(sent, tunde) if x["tag"] == f"meet-{cid}"]) == 2
    assert reminders.run(start + timedelta(minutes=1), force=True)["reminders"] == 0               # too late for a reminder


def test_a_meeting_made_at_short_notice_only_gets_the_ten_minute_reminder(team, sent, tunde):
    a, t = team["amina"], team["tunde"]
    r = a.c.post(a.url("/calls"), json={"kind": "audio", "title": "Quick sync", "people": [uid(t)], "scheduledFor": int((datetime.now(UTC) + timedelta(minutes=30)).timestamp() * 1000)})
    cid = r.json()["call"]["id"]
    from aiki.models import Call
    with session_scope() as db:
        start = db.get(Call, cid).scheduled_for
    sent.clear()
    assert reminders.run(start - timedelta(minutes=29), force=True)["reminders"] == 0
    reminders.run(start - timedelta(minutes=8), force=True)
    assert [x["title"] for x in seen(sent, tunde) if x["tag"] == f"meet-{cid}"] == ["Quick sync starts in 8 minutes"]


def test_unread_chat_is_remembered_after_ten_minutes_once_an_hour(team, sent, tunde):
    a, t = team["amina"], team["tunde"]
    gid = general(a)["id"]
    say(a, gid, "Who can cover Saturday?")
    now = datetime.now(UTC)
    sent.clear()
    assert reminders.run(now + timedelta(minutes=5), force=True)["reminders"] == 0                    # too soon: they may be reading it
    base = (now + timedelta(minutes=15)).replace(minute=1, second=0, microsecond=0) + timedelta(hours=1)   # early in an hour, so the steps below stay inside it...
    while not 10 <= base.hour < 13:                                                                     # ...and between the summary hours and the afternoon nudge (11:00-14:00 in Lagos), within a day of the message
        base += timedelta(hours=1)
    assert reminders.run(base, force=True)["reminders"] == 1
    (n,) = seen(sent, tunde)
    assert n["title"] == "1 unread message" and n["body"] == "In #general" and n["tag"] == "chat-unread" and n["url"].endswith(f"#/talk/{gid}")
    assert reminders.run(base + timedelta(minutes=20), force=True)["reminders"] == 0                  # same message: not again
    say(a, gid, "Anyone?")
    assert reminders.run(base + timedelta(minutes=40), force=True)["reminders"] == 0                  # new message, but a reminder went out this hour...
    out = reminders.run(base + timedelta(hours=1), force=True)                                        # ...so it waits for the next hour
    assert out["reminders"] == 1 and seen(sent, tunde)[-1]["title"] == "2 unread messages"


def test_chat_that_was_read_or_written_by_the_person_is_not_reminded(team, sent, tunde):
    a, t = team["amina"], team["tunde"]
    gid = general(a)["id"]
    say(a, gid, "Read me")
    assert t.c.post(t.url(f"/talk/rooms/{gid}/read"), json={}).status_code in (200, 204)
    say(t, gid, "Reading my own message is not unread")
    sent.clear()
    assert reminders.run(datetime.now(UTC) + timedelta(minutes=30), force=True)["reminders"] == 0
    assert sent == []


def test_private_chats_name_the_other_person(team, sent, tunde):
    a, t = team["amina"], team["tunde"]
    rid = a.c.post(a.url("/talk/rooms"), json={"kind": "dm", "members": [uid(t)]}).json()["room"]["id"]
    say(a, rid, "Got a minute?")
    sent.clear()
    reminders.run(datetime.now(UTC) + timedelta(minutes=15), force=True)
    (n,) = seen(sent, tunde)
    assert n["body"] == "In Amina Bello" and n["url"].endswith(f"#/talk/{rid}")


def test_each_kind_of_reminder_can_be_switched_off(team, sent, tunde):
    a, t = team["amina"], team["tunde"]
    give(team, "t_today", due=TODAY)
    say(a, general(a)["id"], "Hello team")
    now = datetime.now(UTC)
    prefs(t, {"notif": {"push": True, "remindDigest": False}})
    sent.clear()
    reminders.run(MORNING, force=True)
    assert sent == []                                                  # no morning summary
    reminders.run(AFTERNOON, force=True)
    assert [x["title"] for x in seen(sent, tunde)] == ["Still on your list"]
    prefs(t, {"notif": {"push": True, "remindChat": False}})
    sent.clear()
    reminders.run(now + timedelta(minutes=30), force=True)
    assert sent == []
    prefs(t, {"notif": {"push": True, "remind": False}})
    give(team, "t_two", due=TODAY)
    sent.clear()                                                       # (being given work is told at once; this is about reminders)
    reminders.run(MORNING + timedelta(days=7), force=True)
    reminders.run(now + timedelta(hours=9), force=True)
    assert sent == []                                                  # all reminders off
    prefs(t, {"notif": {"push": False}})
    reminders.run(MORNING + timedelta(days=8), force=True)
    assert sent == []                                                  # push off: nothing at all


def test_people_without_a_device_are_not_looked_at(team, sent):
    give(team, "t_today", due=TODAY)
    assert reminders.run(MORNING, force=True) == {"sent": 0}
    with session_scope() as db:
        assert db.scalars(select(PushSent)).all() == []


def test_quiet_hours_still_apply(team, sent, tunde, monkeypatch):
    give(team, "t_today", due=TODAY)
    prefs(team["tunde"], {"notif": {"push": True, "quiet": True}})
    sent.clear()

    class Clock:
        @classmethod
        def now(cls, tz=None):
            return type("T", (), {"hour": 23})()
    monkeypatch.setattr(push, "datetime", Clock)
    reminders.run(MORNING, force=True)
    assert sent == []


def test_the_scheduler_runs_the_reminders_and_keeps_its_records_tidy(team, sent, tunde):
    out = scheduler.tick()
    assert "reminders" in out
    with session_scope() as db:
        db.add(PushSent(user_id=uid(team["tunde"]), key="digest:2026-01-01", at=datetime.now(UTC) - timedelta(days=5)))
        db.add(PushSent(user_id=uid(team["tunde"]), key="digest:2026-12-13", at=datetime.now(UTC) - timedelta(days=1)))
    reminders.run(force=True)
    with session_scope() as db:
        keys = {r.key for r in db.scalars(select(PushSent))}
    assert "digest:2026-01-01" not in keys and "digest:2026-12-13" in keys


def test_the_pass_is_limited_to_once_a_minute_in_one_process(team, sent, tunde):
    reminders._last = 0.0
    assert reminders.run().get("skipped") is None
    assert reminders.run() == {"skipped": True}
