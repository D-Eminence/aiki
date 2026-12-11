"""Open groups: any member can start one, and anyone in the workspace can find it under Groups and add themselves."""
from sqlalchemy import select
from test_team import team, uid  # noqa: F401  (team is a fixture)
from test_talk import make, posts, room, rooms, say

from aiki.db import session_scope
from aiki.models import Membership


def browse(a):
    r = a.c.get(a.url("/talk/rooms/browse"))
    assert r.status_code == 200, r.text
    return r.json()["groups"]


def join(a, rid):
    return a.c.post(a.url(f"/talk/rooms/{rid}/join"))


def test_a_plain_member_starts_an_open_group_alone_and_others_find_and_join_it(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    g = make(tunde, kind="group", name="Rota swaps", topic="Trade shifts here", open=True)  # a member, not an admin, and nobody else added
    assert g["open"] is True and g["kind"] == "group" and [p["uid"] for p in g["people"]] == [uid(tunde)]
    # it shows for the others only under Groups, not in their list, and they cannot read it yet
    assert room(zainab, g["id"]) is None
    found = [x for x in browse(zainab) if x["id"] == g["id"]]
    assert found and found[0]["name"] == "Rota swaps" and found[0]["topic"] == "Trade shifts here" and found[0]["people"] == 1 and found[0]["by"] == "Tunde Ade"
    assert zainab.c.get(zainab.url(f"/talk/rooms/{g['id']}/posts")).status_code == 404
    # the person who made it does not see their own group among the ones to join
    assert all(x["id"] != g["id"] for x in browse(tunde))
    r = join(zainab, g["id"])
    assert r.status_code == 200 and r.json()["joined"] is True and len(r.json()["room"]["people"]) == 2
    assert all(x["id"] != g["id"] for x in browse(zainab))
    say(tunde, g["id"], "Who can swap Saturday?")
    assert "Who can swap Saturday?" in [p["body"] for p in posts(zainab, g["id"])["posts"]]
    lines = [p["body"] for p in posts(amina, g["id"])["posts"]] if room(amina, g["id"]) else []
    assert lines == []  # admins do not read a group they are not in


def test_joining_twice_is_harmless_and_leaving_lets_you_join_again(team):
    tunde, zainab = team["tunde"], team["zainab"]
    g = make(tunde, kind="group", name="Lunch", open=True)
    assert join(zainab, g["id"]).json()["joined"] is True
    again = join(zainab, g["id"])
    assert again.status_code == 200 and again.json()["joined"] is False
    assert len(room(zainab, g["id"])["people"]) == 2
    assert zainab.c.delete(zainab.url(f"/talk/rooms/{g['id']}/members/{uid(zainab)}")).status_code == 200
    assert any(x["id"] == g["id"] for x in browse(zainab))
    assert join(zainab, g["id"]).json()["joined"] is True


def test_the_starter_can_add_people_and_everyone_gets_the_line(team):
    tunde, zainab = team["tunde"], team["zainab"]
    g = make(tunde, kind="group", name="Deliveries", open=True, members=[uid(zainab)])
    assert sorted(p["uid"] for p in room(zainab, g["id"])["people"]) == sorted([uid(tunde), uid(zainab)])
    bodies = [p["body"] for p in posts(zainab, g["id"])["posts"]]
    assert any("started this group with Zainab" in b and "find it under Groups" in b for b in bodies)


def test_private_groups_stay_hidden_and_cannot_be_joined(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    g = make(tunde, kind="group", name="Secret plans", members=[uid(amina)])
    assert g["open"] is False
    assert all(x["id"] != g["id"] for x in browse(zainab))
    r = join(zainab, g["id"])
    assert r.status_code == 404  # looks like a group that is not there
    assert room(zainab, g["id"]) is None


def test_an_open_group_needs_a_name_and_names_are_unique_among_open_groups(team):
    tunde, zainab = team["tunde"], team["zainab"]
    assert tunde.c.post(tunde.url("/talk/rooms"), json={"kind": "group", "open": True, "name": "  "}).status_code == 422
    make(tunde, kind="group", name="Sales", open=True)
    r = zainab.c.post(zainab.url("/talk/rooms"), json={"kind": "group", "open": True, "name": "sales"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "name_taken"
    # a private group may share a name with it
    assert zainab.c.post(zainab.url("/talk/rooms"), json={"kind": "group", "name": "sales", "members": [uid(tunde)]}).status_code == 200


def test_guests_cannot_start_browse_or_join_open_groups(team):
    tunde, zainab = team["tunde"], team["zainab"]
    g = make(tunde, kind="group", name="Team lunch", open=True)
    with session_scope() as db:
        db.get(Membership, (tunde.wid, uid(zainab))).role = "guest"
    assert zainab.c.get(zainab.url("/talk/rooms/browse")).status_code == 403
    assert join(zainab, g["id"]).status_code == 403
    assert zainab.c.post(zainab.url("/talk/rooms"), json={"kind": "group", "open": True, "name": "Mine"}).status_code == 403


def test_someone_in_another_workspace_cannot_find_or_join(team, signup):
    tunde = team["tunde"]
    g = make(tunde, kind="group", name="Rota", open=True)
    out = signup("elsewhere@example.com", "Else Where")
    assert out.c.get(f"/api/w/{tunde.wid}/talk/rooms/browse").status_code == 404
    assert out.c.post(f"/api/w/{tunde.wid}/talk/rooms/{g['id']}/join").status_code == 404
    # and a group id from one workspace cannot be joined through another workspace you belong to
    assert out.c.post(out.url(f"/talk/rooms/{g['id']}/join")).status_code == 404


def test_the_starter_or_an_admin_can_open_and_close_a_group_but_others_cannot(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    g = make(tunde, kind="group", name="Planning", members=[uid(zainab)])
    url = lambda a: a.url(f"/talk/rooms/{g['id']}")  # noqa: E731
    assert zainab.c.patch(url(zainab), json={"open": True}).status_code == 403   # a member of it, but not who started it
    assert tunde.c.patch(url(tunde), json={"open": True}).status_code == 200
    assert any(x["id"] == g["id"] for x in browse(amina))
    assert any("opened this group" in p["body"] for p in posts(tunde, g["id"])["posts"])
    assert amina.c.post(amina.url(f"/talk/rooms/{g['id']}/join")).status_code == 200
    assert amina.c.patch(url(amina), json={"open": False}).status_code == 200      # an admin may close it again
    assert all(x["id"] != g["id"] for x in browse(zainab))
    assert join(zainab, g["id"]).status_code == 404   # closed again: nobody new can join, even to re-join
    # closing it keeps the people who are in it, and stops anyone else joining
    out = [x for x in rooms(tunde)["rooms"] if x["id"] == g["id"]][0]
    assert out["open"] is False and len(out["people"]) == 3


def test_a_full_group_cannot_be_joined(team):
    from aiki.services import talk
    tunde, zainab = team["tunde"], team["zainab"]
    g = make(tunde, kind="group", name="Everyone", open=True)
    old = talk.MAX_GROUP
    talk.MAX_GROUP = 1
    try:
        r = join(zainab, g["id"])
    finally:
        talk.MAX_GROUP = old
    assert r.status_code == 422 and r.json()["error"]["code"] == "too_many"
