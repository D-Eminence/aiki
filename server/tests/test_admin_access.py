"""The /admin people list and its switches: parts of Aiki off for one person or for everybody, and blocking. A switch must hold on the
server (requests, saved changes, helper tools, jobs that run while the person is away), not only in the menus."""
import pytest
from sqlalchemy import text

from aiki.config import get_settings
from aiki.db import engine, session_scope
from aiki.models import User
from aiki.services import access, agent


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
