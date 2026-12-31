"""Applications waiting on the person show up on their to-do list, follow the application, and reach their phone."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from test_push import Device, _fresh_keys, sent, sign_up  # noqa: F401  (fixtures)
from test_team import team, uid  # noqa: F401  (team is a fixture)

from aiki.db import session_scope
from aiki.models import ApplyItem, Entity, utcnow
from aiki.services import apptodos, reminders, scheduler

LAGOS = timezone(timedelta(hours=1))


def day(n):
    return (datetime.now(LAGOS).date() + timedelta(days=n)).isoformat()


def add(who, status="needs_info", deadline=None, title="Seed Fund", **kw):
    with session_scope() as db:
        i = ApplyItem(workspace_id=who.wid, user_id=uid(who), url="https://grants.example.org/seed", title=title,
                      deadline=day(5) if deadline is None else deadline, status=status, **kw)
        db.add(i)
        db.flush()
        return i.id


def change(item_id, **kw):
    with session_scope() as db:
        item = db.get(ApplyItem, item_id)
        for k, v in kw.items():
            setattr(item, k, v)


def run():
    return apptodos.tick(force=True)


def todos(who):
    return who.pull()


def mine(who):
    with session_scope() as db:
        return [dict(e.data) for e in db.scalars(select(Entity).where(Entity.workspace_id == who.wid, Entity.kind == "todo",
                                                                      Entity.created_by == uid(who), Entity.deleted.is_(False)))]


def test_each_application_that_needs_the_person_becomes_one_to_do(me):
    add(me, "needs_info", questions=[{"q": "Revenue?", "fields": [], "why": ""}])
    add(me, "ready", title="Health Prize", deadline=day(20))
    add(me, "manual", title="Accelerator", deadline="", note="This is not a Google Form.")
    add(me, "working", title="Still drafting")
    add(me, "submitted", title="Already sent")
    add(me, "manual", title="Too late", deadline=day(-1))
    assert run() == 3
    assert run() == 0                                                   # not twice
    got = {t["title"]: t for t in mine(me)}
    assert set(got) == {"Answer 1 question: Seed Fund", "Check and submit: Health Prize", "Fill in: Accelerator"}
    first = got["Answer 1 question: Seed Fund"]
    assert first["due"] == day(5) and first["priority"] == "high" and first["assignee"] == {"type": "person", "id": uid(me)}
    assert got["Check and submit: Health Prize"]["priority"] == "medium"
    assert got["Fill in: Accelerator"]["due"] is None


def test_the_to_do_follows_the_application(me):
    item = add(me, "needs_info")
    run()
    change(item, status="ready", deadline=day(9))
    run()
    [t] = mine(me)
    assert t["title"] == "Check and submit: Seed Fund" and t["due"] == day(9) and t["status"] == "todo"
    assert me.c.patch(me.url(f"/applications/{item}"), json={"status": "submitted"}).status_code == 200
    [t] = mine(me)
    assert t["status"] == "done"                                        # at once, not at the next tick
    assert me.c.patch(me.url(f"/applications/{item}"), json={"status": "open"}).status_code == 200
    run()
    [t] = mine(me)
    assert t["status"] == "todo"
    assert me.c.delete(me.url(f"/applications/{item}")).status_code == 200
    [t] = mine(me)
    assert t["status"] == "cancelled"


def test_a_to_do_the_person_deleted_stays_deleted(me):
    add(me, "ready")
    run()
    [t] = mine(me)
    assert not me.push([{"k": "todo", "id": t["id"], "del": True}])["rejected"]
    run()
    assert mine(me) == []


def test_a_reply_that_asks_for_something_gets_its_own_to_do(me):
    add(me, "submitted", replies=[{"id": "m1", "kind": "interview", "summary": "Pick a slot.", "due": day(3)}])
    run()
    [t] = mine(me)
    assert t["title"] == "Interview: Seed Fund" and t["due"] == day(3) and "Pick a slot." in t["desc"]


def test_it_is_private_even_from_the_owner_and_costs_no_streak(team):
    t = team["tunde"]
    add(t, "ready", title="My scholarship")
    run()
    assert "My scholarship" in str(todos(t))
    assert "My scholarship" not in str(todos(team["amina"]))            # the owner sees all work, but not this
    [made] = mine(t)
    with session_scope() as db:
        row = db.get(Entity, (t.wid, made["id"]))
        assert row.next_run_at is None                                  # nothing for the penalty clock
    r = team["amina"].push([{"k": "todo", "id": made["id"], "set": {"title": "Hijacked"}}])
    assert r["rejected"]


def test_phone_is_told_when_something_needs_them_and_before_it_closes(team, sent, monkeypatch):
    t = team["tunde"]
    dev = Device("tunde")
    sign_up(t, dev)
    monkeypatch.setattr("aiki.services.push._quiet", lambda prefs, tz: False)
    add(t, "ready", title="Health Prize", deadline=day(3))
    run()
    note = [dev.open(m["body"]) for m in sent if m["endpoint"] == dev.endpoint]
    assert note[-1]["title"] == "An application needs you" and "Health Prize" in note[-1]["body"]
    sent.clear()
    d = datetime.now(LAGOS).date()
    morning = datetime(d.year, d.month, d.day, 8, 30, tzinfo=timezone.utc)
    reminders.run(morning, force=True)
    reminders.run(morning, force=True)
    due = [n for n in (dev.open(m["body"]) for m in sent) if n["title"] == "Application deadline"]
    assert len(due) == 1 and due[0]["body"].startswith("In 3 days: Check and submit: Health Prize")


def test_the_scheduler_does_it_by_itself(me):
    add(me, "ready")
    apptodos._last = 0.0
    assert scheduler.tick()["todos"] == 1
