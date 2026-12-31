"""The /admin people list and its switches: parts of Aiki off for one person or for everybody, and blocking. A switch must hold on the
server (requests, saved changes, helper tools, jobs that run while the person is away), not only in the menus."""
import re

import pytest
from sqlalchemy import text

from aiki.config import get_settings
from aiki.db import engine, session_scope
from aiki.models import User
from aiki.services import access, agent, mailer


@pytest.fixture
def boss(monkeypatch, signup):
    monkeypatch.setattr(get_settings(), "admin_emails", "boss@example.com")
    b = signup("boss@example.com", name="Big Boss")
    with engine().begin() as c:
        c.execute(text("update users set email_verified=true where email='boss@example.com'"))
    return b


def set_off(boss, who, *features):
    r = boss.c.patch(f"/api/admin/people/{who.user['id']}", json={"off": list(features)})
    assert r.status_code == 200, r.text
    return r.json()["person"]


def code(r):
    return (r.status_code, r.json()["error"]["code"])


def todo_op(i="todo_one"):
    return {"k": "todo", "id": i, "create": {"title": "Call the clinic", "status": "todo"}}


def test_only_the_admin_sees_people_and_newest_come_first(boss, signup):
    amina = signup("amina@gmail.com", name="Amina Bello")
    signup("tunde@gmail.com", name="Tunde_100%")
    assert amina.c.get("/api/admin/people").status_code == 404
    assert amina.c.patch(f"/api/admin/people/{boss.user['id']}", json={"blocked": True}).status_code == 404
    assert amina.c.put("/api/admin/everyone", json={"off": ["ai"]}).status_code == 404
    d = boss.c.get("/api/admin/people").json()
    assert [p["email"] for p in d["people"]] == ["tunde@gmail.com", "amina@gmail.com", "boss@example.com"] and d["total"] == 3
    assert [f["id"] for f in d["features"]] == list(access.FEATURES)
    for q, want in [("amina@", ["amina@gmail.com"]), ("BELLO", ["amina@gmail.com"]), ("100%", ["tunde@gmail.com"]), ("_", ["tunde@gmail.com"]), ("nobody", [])]:
        assert [p["email"] for p in boss.c.get("/api/admin/people", params={"q": q}).json()["people"]] == want, q


def test_a_part_switched_off_for_one_person_is_refused_and_can_be_switched_back(boss, signup):
    amina, tunde = signup("amina@gmail.com"), signup("tunde@gmail.com")
    assert set_off(boss, amina, "todos", "files", "talk", "nonsense")["off"] == ["todos", "files", "talk"]
    assert amina.push([todo_op()])["rejected"][0]["code"] == "feature_off"
    assert tunde.push([todo_op()])["rejected"] == []
    assert code(amina.c.get(amina.url("/talk"))) == (403, "feature_off")
    assert amina.c.get(amina.url("/talk")).json()["error"]["message"] == "This service is unavailable right now."
    assert tunde.c.get(tunde.url("/talk")).status_code == 200
    me = amina.c.get("/api/auth/me").json()["user"]
    assert me["off"] == ["files", "talk", "todos"] and me["admin"] is False
    assert amina.push([{"k": "routine", "id": "routine_one", "create": {"name": "Morning", "prompt": "Remind me to stretch", "freq": "daily", "time": "08:00"}}])["rejected"] == []
    set_off(boss, amina)
    assert amina.push([todo_op()])["rejected"] == [] and amina.c.get(amina.url("/talk")).status_code == 200


def test_switching_ai_off_takes_applications_with_it(boss, signup):
    amina = signup("amina@gmail.com")
    set_off(boss, amina, "ai")
    assert code(amina.c.get(amina.url("/applications"))) == (403, "feature_off")
    assert code(amina.c.post(amina.url("/chats/c1/send"), json={"text": "hi"})) == (403, "feature_off")
    assert amina.c.get("/api/auth/me").json()["user"]["off"] == ["ai", "applications"]


def test_switches_for_everybody_leave_the_admin_alone(boss, signup):
    amina = signup("amina@gmail.com")
    assert boss.c.put("/api/admin/everyone", json={"off": ["routines", "todos", "x"]}).json()["offForAll"] == ["todos", "routines"]
    late = signup("late@gmail.com")   # someone who joins afterwards is covered too
    assert late.user["off"] == ["routines", "todos"]
    assert amina.push([todo_op()])["rejected"][0]["code"] == "feature_off"
    assert code(amina.c.post(amina.url("/routines/r1/run"), json={})) == (403, "feature_off")
    assert boss.push([todo_op("todo_nine")])["rejected"] == [] and boss.c.get("/api/auth/me").json()["user"]["off"] == []
    boss.c.put("/api/admin/everyone", json={"off": []})
    assert amina.push([todo_op()])["rejected"] == []


def test_helper_tools_and_background_work_obey_the_switches(boss, signup):
    amina = signup("amina@gmail.com")
    set_off(boss, amina, "todos", "files", "applications")
    ctx = agent.Ctx(amina.wid, amina.user["id"], "aiki", unattended=True)
    for name in ("create_todo", "list_files", "make_deck", "list_applications", "add_applications"):
        assert access.UNAVAILABLE in agent.exec_tool(name, {}, ctx), name
    with session_scope() as db:
        u = db.get(User, amina.user["id"])
        assert not access.can(u, "applications") and not access.can(u, "todos") and access.can(u, "ai")


def test_block_signs_the_person_out_at_once_and_unblock_lets_them_back(boss, signup):
    amina = signup("amina@gmail.com")
    assert boss.c.patch(f"/api/admin/people/{amina.user['id']}", json={"blocked": True}).json()["person"]["blocked"] is True
    assert amina.c.get("/api/auth/me").status_code == 401 and amina.c.post("/api/auth/refresh").status_code == 401
    creds = {"email": "amina@gmail.com", "password": "correct-horse-9"}
    assert amina.c.post("/api/auth/login", json=creds).status_code == 401
    boss.c.patch(f"/api/admin/people/{amina.user['id']}", json={"blocked": False})
    assert amina.c.post("/api/auth/login", json=creds).status_code == 200


def test_an_admin_cannot_be_restricted(boss):
    r = boss.c.patch(f"/api/admin/people/{boss.user['id']}", json={"blocked": True, "off": ["ai"]})
    assert r.status_code == 400 and boss.c.get("/api/auth/me").status_code == 200
    assert boss.c.patch("/api/admin/people/u_nobody", json={"blocked": True}).status_code == 404


def test_todos_keep_working_with_ai_and_applications_off(boss, signup):
    amina = signup("amina@example.com", "Amina Bello")
    set_off(boss, amina, "ai", "applications")
    assert amina.c.get("/api/auth/me").json()["user"]["off"] == ["ai", "applications"]
    r = amina.push([todo_op("t_keep_1")])
    assert [a["id"] for a in r["applied"]] == ["t_keep_1"] and not r["rejected"]


def test_the_admin_sign_in_gets_a_reset_link_back_to_admin(boss, signup, client):
    signup("amina@example.com", "Amina Bello")
    mailer.OUTBOX.clear()
    for email in ("boss@example.com", "amina@example.com"):
        assert client.post("/api/auth/forgot", json={"email": email, "admin": True}).status_code == 200
    links = {m["to"]: m["text"] for m in mailer.OUTBOX}
    assert "/admin#reset/" in links["boss@example.com"]
    assert "/#/reset/" in links["amina@example.com"] and "/admin" not in links["amina@example.com"]   # only admins are led to /admin
    tok = re.search(r"#reset/([\w-]+)", links["boss@example.com"]).group(1)
    assert client.post("/api/auth/reset", json={"token": tok, "password": "a brand new pass 4417"}).status_code == 200
    assert client.post("/api/auth/login", json={"email": "boss@example.com", "password": "a brand new pass 4417"}).status_code == 200
    assert client.get("/api/admin/overview").status_code == 200


def test_the_overview_counts_who_was_active_what_was_done_speed_and_uptime(boss, signup, client, monkeypatch):
    monkeypatch.setattr(get_settings(), "cron_secret", "s3cret")
    amina = signup("amina@example.com", "Amina Bello")
    amina.push([todo_op("t_count_1"), todo_op("t_count_2")])
    assert client.post("/api/auth/login", json={"email": "amina@example.com", "password": "correct-horse-9"}).status_code == 200
    assert client.post("/api/internal/tick", headers={"Authorization": "Bearer s3cret"}).status_code == 200
    d = boss.c.get("/api/admin/overview").json()
    a = d["activity"]
    assert a["now"] >= 2 and a["today"] >= 2 and a["month"] >= 2
    assert [(x["id"], x["actions"], x["people"]) for x in a["most"]["7"]] == [("todos", 2, 1)]
    for period, n in (("day", 14), ("week", 8), ("month", 12)):
        last = a["series"][period][-1]
        assert len(a["series"][period]) == n and last["joined"] == 2 and last["active"] >= 2 and last["signedIn"] == 1, (period, last)
    assert d["api"]["windows"]["1"]["requests"] >= 3 and d["api"]["windows"]["1"]["p95"] >= d["api"]["windows"]["1"]["p50"]
    assert any(r["route"] == "POST /api/auth/login" for r in d["api"]["routes"])
    assert d["uptime"]["windows"]["1"] == 100.0 and d["uptime"]["days"][-1]["pct"] == 100.0
    # asking twice does not count anything twice
    again = boss.c.get("/api/admin/overview").json()
    assert again["activity"]["most"]["7"] == a["most"]["7"]


def test_uptime_shows_the_gaps(boss):
    from datetime import timedelta
    from aiki.db import session_scope
    from aiki.models import UptimeSlot, utcnow
    from aiki.services import usage
    now = utcnow()
    with session_scope() as db:   # up for one of every two five-minute periods over the last hour
        for i in range(2, 13, 2):
            db.add(UptimeSlot(slot=usage.slot_of(now - timedelta(minutes=5 * i))))
    assert 45 <= boss.c.get("/api/admin/overview").json()["uptime"]["windows"]["1"] <= 55


def test_the_admin_can_delete_an_account_for_good(boss, signup):
    amina = signup("amina@example.com", "Amina Bello")
    other = signup("musa@example.com", "Musa Ali")
    assert other.c.delete(f"/api/admin/people/{amina.user['id']}").status_code == 404
    assert boss.c.delete(f"/api/admin/people/{boss.user['id']}").status_code == 400
    assert boss.c.delete(f"/api/admin/people/{amina.user['id']}").status_code == 200
    assert [p["email"] for p in boss.c.get("/api/admin/people").json()["people"]] == ["musa@example.com", "boss@example.com"]
    assert amina.c.get("/api/auth/me").status_code == 401
    assert signup("amina@example.com", "Amina Bello").user["id"] != amina.user["id"]   # the address is free again
