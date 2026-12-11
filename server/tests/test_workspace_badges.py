"""The number beside each workspace name: what is waiting for the person there, counted before they open it."""
import pytest
from helpers import set_plan, todo

from aiki.db import session_scope
from aiki.models import Workspace
from aiki.services import store


@pytest.fixture
def pair(me, signup):
    """Amina owns the workspace; Tunde is a member of it and owns a second workspace of his own."""
    set_plan(me.wid, "business")
    tunde = signup("tunde@example.com", "Tunde Ade")
    tok = me.c.post(me.url("/invites"), json={"email": "tunde@example.com"}).json()["link"].split("#/invite/")[1]
    assert tunde.c.post(f"/api/invites/{tok}/accept").status_code == 200
    tunde.wid = me.wid
    return me, tunde


def tell(wid, user_id, n, read=0):
    with session_scope() as db:
        ws = db.get(Workspace, wid)
        for i in range(n + read):
            e = store.inbox_item(db, ws, user_id, f"Note {i}", "hello")
            if i >= n:
                store.update_entity(db, ws, e.id, set={"unread": False}, user_id=user_id)


def test_each_workspace_gets_its_own_count_of_unread_inbox_and_team_chat(pair):
    amina, tunde = pair
    second = tunde.c.post("/api/w", json={"name": "Tunde's shop"}).json()["id"]
    badges = lambda: {k: v for k, v in tunde.c.get("/api/workspace-badges").json()["counts"].items() if k in (amina.wid, second)}
    assert len(tunde.c.get("/api/workspace-badges").json()["counts"]) == 3   # his own first workspace too
    assert badges() == {amina.wid: 0, second: 0}
    tell(second, tunde.user["id"], 3, read=2)      # five items, three unread
    tell(amina.wid, tunde.user["id"], 1)
    r = amina.c.post(amina.url("/talk/rooms"), json={"kind": "dm", "members": [tunde.user["id"]]})
    assert r.status_code == 200, r.text
    rid = r.json()["room"]["id"]
    for i in range(2):
        assert amina.c.post(amina.url(f"/talk/rooms/{rid}/posts"), json={"body": f"hello {i}"}).status_code == 200
    assert badges() == {amina.wid: 1 + 2, second: 3}   # the inbox item and two chat messages, and only the unread inbox items
    assert tunde.c.post(tunde.url(f"/talk/rooms/{rid}/read"), json={}).status_code == 200   # no upTo = everything up to the latest
    assert badges()[amina.wid] == 1


def test_the_counts_are_only_about_the_person_asking(pair):
    amina, tunde = pair
    tell(amina.wid, amina.user["id"], 4)
    assert amina.c.get("/api/workspace-badges").json()["counts"] == {amina.wid: 4}
    assert tunde.c.get("/api/workspace-badges").json()["counts"][amina.wid] == 0


def push_todo(who, id, **kw):
    r = who.push([{"k": "todo", "id": id, "create": todo(id, id.upper(), **kw)}])
    assert not r["rejected"], r


def test_open_work_given_to_you_or_to_everyone_counts_but_your_own_and_finished_work_do_not(pair):
    amina, tunde = pair
    mine = {"type": "person", "id": tunde.user["id"]}
    badge = lambda: tunde.c.get("/api/workspace-badges").json()["counts"][amina.wid]
    assert badge() == 0
    push_todo(amina, "t_given", assignee=mine)                          # Amina gave it to Tunde: waiting on him
    assert badge() == 1
    push_todo(tunde, "t_own", assignee=mine)                            # his own to-do is not news to him
    assert badge() == 1
    push_todo(amina, "t_all", assignee=None, everyone=True)             # work for everyone
    assert badge() == 2
    push_todo(amina, "t_other", assignee={"type": "person", "id": amina.user["id"]})   # someone else's
    assert badge() == 2
    r = tunde.push([{"k": "todo", "id": "t_given", "set": {"status": "review"}}])    # handed in: now it waits on Amina
    assert not r["rejected"], r
    assert badge() == 1
    # Amina has the all-hands to-do and the Inbox note that Tunde handed work in; her own to-do is not counted
    assert [i["unread"] for i in amina.snap()["inbox"]] == [True]
    assert amina.c.get("/api/workspace-badges").json()["counts"][amina.wid] == 2
