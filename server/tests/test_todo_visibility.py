"""Who sees which work: members only see to-dos that are theirs, given to everyone, or pinned by an admin."""
import json

import pytest
from helpers import set_plan, todo

from aiki.services import agent


@pytest.fixture
def team(me, signup):
    """Amina owns the workspace; Tunde and Zainab are members."""
    set_plan(me.wid, "business")
    out = {"amina": me}
    for email, name in (("tunde@example.com", "Tunde Ade"), ("zainab@example.com", "Zainab Musa")):
        a = signup(email, name)
        tok = me.c.post(me.url("/invites"), json={"email": email}).json()["link"].split("#/invite/")[1]
        assert a.c.post(f"/api/invites/{tok}/accept").status_code == 200
        a.wid = me.wid
        out[name.split()[0].lower()] = a
    return out


def uid(a):
    return a.user["id"]


def person(a):
    return {"type": "person", "id": uid(a)}


def ids(a):
    return sorted(t["id"] for t in a.snap()["todos"])


def give(team, id, to, **kw):
    kw.setdefault("assignee", person(team[to]) if to else None)
    r = team["amina"].push([{"k": "todo", "id": id, "create": todo(id, id.upper(), **kw)}])
    assert not r["rejected"], r
    return r


def test_a_member_only_gets_the_work_that_is_assigned_to_them(team):
    give(team, "t_for_tunde", "tunde")
    give(team, "t_for_zainab", "zainab")
    give(team, "t_amina", None, assignee={"type": "person", "id": "me"})
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    assert ids(amina) == ["t_amina", "t_for_tunde", "t_for_zainab"]  # an admin sees everything
    assert ids(tunde) == ["t_for_tunde"] and ids(zainab) == ["t_for_zainab"]
    pulled = sorted(u["id"] for u in tunde.pull(0)["upserts"] if u["k"] == "todo")
    assert pulled == ["t_for_tunde"]  # the same rule on the incremental path


def test_what_a_member_adds_or_assigns_stays_visible_to_them(team):
    tunde, zainab, amina = team["tunde"], team["zainab"], team["amina"]
    tunde.push([{"k": "todo", "id": "t_note", "create": todo("t_note", "Unassigned note", assignee=None)}])
    tunde.push([{"k": "todo", "id": "t_given", "create": todo("t_given", "Given to Zainab", assignee=person(zainab))}])
    assert ids(tunde) == ["t_given", "t_note"]  # added by them / assigned by them (they review it)
    assert ids(zainab) == ["t_given"] and ids(amina) == ["t_given", "t_note"]


def test_an_admin_can_give_work_to_everyone_and_everyone_can_work_on_it(team):
    give(team, "t_all", None, everyone=True)
    tunde, zainab = team["tunde"], team["zainab"]
    assert ids(tunde) == ids(zainab) == ["t_all"]
    snap = tunde.snap()["todos"][0]
    assert snap["everyone"] is True and snap["assignee"] is None
    assert not tunde.push([{"k": "todo", "id": "t_all", "set": {"status": "progress"}}])["rejected"]
    assert zainab.snap()["todos"][0]["status"] == "progress"


def test_a_pinned_to_do_can_be_read_by_all_but_only_changed_by_the_people_on_it(team):
    give(team, "t_pin", "zainab", pinned=True)
    tunde, zainab, amina = team["tunde"], team["zainab"], team["amina"]
    assert ids(tunde) == ["t_pin"]
    for ops in ([{"k": "todo", "id": "t_pin", "set": {"status": "progress"}}], [{"k": "todo", "id": "t_pin", "del": True}],
                [{"k": "todo", "id": "t_pin", "app": {"comments": [{"who": {"type": "person", "id": "me"}, "text": "hi", "at": 1}]}}]):
        assert tunde.push(ops)["rejected"][0]["code"] == "forbidden"
    assert not zainab.push([{"k": "todo", "id": "t_pin", "set": {"status": "progress"}}])["rejected"]
    assert not amina.push([{"k": "todo", "id": "t_pin", "set": {"priority": "high"}}])["rejected"]
    assert tunde.snap()["todos"][0]["status"] == "progress"


def test_only_an_admin_can_pin_or_give_work_to_everyone(team):
    tunde, zainab = team["tunde"], team["zainab"]
    for extra in ({"everyone": True}, {"pinned": True}):
        r = tunde.push([{"k": "todo", "id": "t_x", "create": todo("t_x", **extra)}])
        assert r["rejected"][0]["code"] == "forbidden", extra
    assert ids(tunde) == []
    tunde.push([{"k": "todo", "id": "t_mine", "create": todo("t_mine")}])
    for extra in ({"everyone": True}, {"pinned": True}):
        assert tunde.push([{"k": "todo", "id": "t_mine", "set": extra}])["rejected"][0]["code"] == "forbidden"
    assert "pinned" not in tunde.snap()["todos"][0] and ids(zainab) == []
    # switching it off again, as an admin, takes it off everybody's screen
    give(team, "t_pin", "zainab", pinned=True)
    assert ids(tunde) == ["t_mine", "t_pin"]
    assert not team["amina"].push([{"k": "todo", "id": "t_pin", "set": {"pinned": False}}])["rejected"]
    assert ids(tunde) == ["t_mine"]


def test_work_for_everyone_has_no_single_assignee(team):
    give(team, "t_a", "tunde")
    team["amina"].push([{"k": "todo", "id": "t_a", "set": {"everyone": True}}])
    t = team["zainab"].snap()["todos"][0]
    assert t["everyone"] is True and t["assignee"] is None and "assignedBy" not in t


def test_a_member_cannot_reach_work_they_cannot_see_by_guessing_its_id(team):
    give(team, "t_zainab", "zainab")
    tunde = team["tunde"]
    for op in ({"set": {"status": "done"}}, {"del": True}, {"create": todo("t_zainab", "Mine now")}):
        r = tunde.push([{"k": "todo", "id": "t_zainab", **op}])
        assert r["rejected"] and r["rejected"][0]["code"] in ("not_found", "forbidden"), op
        assert r["rejected"][0]["current"] is None  # nothing about it leaks back in the error
    assert team["zainab"].snap()["todos"][0]["status"] == "todo" and team["zainab"].snap()["todos"][0]["title"] == "T_ZAINAB"


def test_a_to_do_that_is_taken_off_someone_disappears_from_their_screen(team):
    give(team, "t_move", "tunde")
    tunde, zainab, amina = team["tunde"], team["zainab"], team["amina"]
    cursor = tunde.snap()["cursor"]
    assert ids(tunde) == ["t_move"] and ids(zainab) == []
    assert not amina.push([{"k": "todo", "id": "t_move", "set": {"assignee": person(zainab)}}])["rejected"]
    pulled = tunde.pull(cursor)
    assert {"k": "todo", "id": "t_move", "parent": None} in pulled["deletes"] and not [u for u in pulled["upserts"] if u["k"] == "todo"]
    assert ids(tunde) == [] and ids(zainab) == ["t_move"]


def test_files_on_someone_elses_to_do_and_the_activity_that_names_it_stay_private(team):
    give(team, "t_zainab", "zainab")
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    r = zainab.c.post(zainab.url("/files"), files={"file": ("plan.csv", b"a,b\n1,2\n", "text/csv")}, data={"todo": "t_zainab"})
    assert r.status_code == 200, r.text
    fid = r.json()["file"]["id"]
    zainab.push([{"k": "activity", "id": "l_z", "create": {"at": 1, "text": "You added “Pay the supplier”", "helper": "me"}}])
    amina.push([{"k": "activity", "id": "l_a", "create": {"at": 2, "text": "You published a policy", "helper": "me"}}])
    assert [f["id"] for f in zainab.snap()["files"]] == [fid] and [f["id"] for f in amina.snap()["files"]] == [fid]
    assert tunde.snap()["files"] == [] and tunde.c.get(tunde.url(f"/files/{fid}/content")).status_code == 404
    assert zainab.c.get(zainab.url(f"/files/{fid}/content")).status_code == 200
    texts = lambda a: sorted(x["text"] for x in a.snap()["activity"])
    assert texts(tunde) == [] and len(texts(zainab)) == 1 and len(texts(amina)) == 2


def test_the_helpers_only_know_the_work_their_person_may_see(team):
    give(team, "t_zainab", "zainab", key="AK-201")
    give(team, "t_tunde", "tunde", key="AK-202")
    give(team, "t_pin", "zainab", key="AK-203", pinned=True)
    ws = team["amina"].wid
    run = lambda a, name, inp=None: json.loads(agent._exec(name, inp or {}, agent.Ctx(ws_id=ws, user_id=uid(a))))
    assert sorted(t["key"] for t in run(team["tunde"], "list_todos")) == ["AK-202", "AK-203"]
    assert sorted(t["key"] for t in run(team["amina"], "list_todos")) == ["AK-201", "AK-202", "AK-203"]
    assert run(team["tunde"], "update_todo", {"key": "AK-201", "status": "progress"}) == {"error": "No to-do with that key"}
    assert "pinned" in run(team["tunde"], "update_todo", {"key": "AK-203", "status": "progress"})["error"]
    assert "noted" in run(team["zainab"], "mark_followed_up", {"key": "AK-203"})
