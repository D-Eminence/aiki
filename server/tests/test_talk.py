"""Team chat: channels, groups, one-to-one messages, unread counts and who can see what."""
import pytest
from sqlalchemy import select
from test_team import team, uid  # noqa: F401  (team is a fixture)

from aiki.db import session_scope
from aiki.models import Membership, RoomPost


def rooms(a):
    r = a.c.get(a.url("/talk"))
    assert r.status_code == 200, r.text
    return r.json()


def room(a, rid):
    return next((x for x in rooms(a)["rooms"] if x["id"] == rid), None)


def general(a):
    return next(x for x in rooms(a)["rooms"] if x["kind"] == "channel" and x["name"] == "general")


def say(a, rid, body, **kw):
    r = a.c.post(a.url(f"/talk/rooms/{rid}/posts"), json={"body": body, **kw})
    assert r.status_code == 200, r.text
    return r.json()["post"]


def posts(a, rid, **q):
    r = a.c.get(a.url(f"/talk/rooms/{rid}/posts"), params=q)
    assert r.status_code == 200, r.text
    return r.json()


def make(a, **body):
    r = a.c.post(a.url("/talk/rooms"), json=body)
    assert r.status_code == 200, r.text
    return r.json()["room"]


# ------------------------------------------------------------------ channels
def test_every_workspace_has_a_general_channel_everyone_can_use(team):
    amina, tunde = team["amina"], team["tunde"]
    g = general(amina)
    assert g["topic"] and general(tunde)["id"] == g["id"]
    assert len([x for x in rooms(amina)["rooms"] if x["kind"] == "channel"]) == 1   # asking twice does not make a second one
    say(amina, g["id"], "Good morning team")
    assert [p["body"] for p in posts(tunde, g["id"])["posts"] if p["kind"] == "text"] == ["Good morning team"]


def test_only_admins_make_channels_and_names_are_unique(team):
    amina, tunde = team["amina"], team["tunde"]
    r = tunde.c.post(tunde.url("/talk/rooms"), json={"kind": "channel", "name": "sales"})
    assert r.status_code == 403
    sales = make(amina, kind="channel", name="#Sales", topic="Targets and leads")
    assert sales["name"] == "Sales" and sales["topic"] == "Targets and leads"
    r = amina.c.post(amina.url("/talk/rooms"), json={"kind": "channel", "name": "sales"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "name_taken"
    assert amina.c.post(amina.url("/talk/rooms"), json={"kind": "channel", "name": "  "}).status_code == 422
    assert room(tunde, sales["id"])["name"] == "Sales"   # everyone sees channels


def test_archived_channels_stay_readable_but_nobody_can_post(team):
    amina, tunde = team["amina"], team["tunde"]
    ch = make(amina, kind="channel", name="launch")
    say(tunde, ch["id"], "We ship Friday")
    assert tunde.c.delete(tunde.url(f"/talk/rooms/{ch['id']}")).status_code == 403
    assert amina.c.delete(amina.url(f"/talk/rooms/{ch['id']}")).json()["room"]["archived"] is True
    r = tunde.c.post(tunde.url(f"/talk/rooms/{ch['id']}/posts"), json={"body": "more"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "archived"
    assert "We ship Friday" in [p["body"] for p in posts(tunde, ch["id"])["posts"]]
    # the name can be used again
    assert make(amina, kind="channel", name="launch")["archived"] is False


def test_channel_rename_and_topic_are_for_admins(team):
    amina, tunde = team["amina"], team["tunde"]
    ch = make(amina, kind="channel", name="ops")
    assert tunde.c.patch(tunde.url(f"/talk/rooms/{ch['id']}"), json={"topic": "x"}).status_code == 403
    r = amina.c.patch(amina.url(f"/talk/rooms/{ch['id']}"), json={"name": "operations", "topic": "Daily running"})
    assert r.json()["room"]["name"] == "operations"
    lines = [p["body"] for p in posts(tunde, ch["id"])["posts"] if p["kind"] == "system"]
    assert any("renamed this channel to operations" in x for x in lines) and any("changed the topic" in x for x in lines)


# ------------------------------------------------------------------ one to one
def test_a_one_to_one_chat_is_private_and_opening_it_twice_gives_the_same_chat(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    d1 = make(amina, kind="dm", members=[uid(tunde)])
    again = amina.c.post(amina.url("/talk/rooms"), json={"kind": "dm", "members": [uid(tunde)]}).json()
    assert again["created"] is False and again["room"]["id"] == d1["id"]
    # Tunde starting it from his side lands in the same chat
    back = tunde.c.post(tunde.url("/talk/rooms"), json={"kind": "dm", "members": [uid(amina)]}).json()
    assert back["created"] is False and back["room"]["id"] == d1["id"]
    say(amina, d1["id"], "Can you cover Saturday?")
    assert room(tunde, d1["id"])["unread"] == 1
    # Zainab cannot see it, read it, post in it or learn it exists. Not even the owner-level admin of the workspace could.
    assert room(zainab, d1["id"]) is None
    assert zainab.c.get(zainab.url(f"/talk/rooms/{d1['id']}/posts")).status_code == 404
    assert zainab.c.post(zainab.url(f"/talk/rooms/{d1['id']}/posts"), json={"body": "hi"}).status_code == 404
    assert zainab.c.post(zainab.url(f"/talk/rooms/{d1['id']}/read"), json={}).status_code == 404
    assert zainab.c.post(zainab.url(f"/talk/rooms/{d1['id']}/members"), json={"members": [uid(zainab)]}).status_code == 404


def test_you_cannot_message_yourself_a_stranger_or_a_guest(team, signup):
    amina = team["amina"]
    assert amina.c.post(amina.url("/talk/rooms"), json={"kind": "dm", "members": [uid(amina)]}).status_code == 422
    outsider = signup("outsider@example.com", "Out Sider")
    assert amina.c.post(amina.url("/talk/rooms"), json={"kind": "dm", "members": [uid(outsider)]}).status_code == 422
    with session_scope() as db:
        m = db.get(Membership, (amina.wid, uid(team["zainab"])))
        m.role = "guest"
    r = amina.c.post(amina.url("/talk/rooms"), json={"kind": "dm", "members": [uid(team["zainab"])]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "bad_people"


# ------------------------------------------------------------------ groups
def test_groups_are_for_the_people_in_them_and_changes_leave_a_line(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    g = make(tunde, kind="group", name="Store team", members=[uid(amina)])
    assert {p["uid"] for p in g["people"]} == {uid(tunde), uid(amina)}
    assert room(zainab, g["id"]) is None
    # any member can add someone
    r = amina.c.post(amina.url(f"/talk/rooms/{g['id']}/members"), json={"members": [uid(zainab)]})
    assert {p["uid"] for p in r.json()["room"]["people"]} == {uid(tunde), uid(amina), uid(zainab)}
    assert room(zainab, g["id"]) is not None
    # adding someone who is already in does nothing and adds no line
    n = len(posts(amina, g["id"])["posts"])
    amina.c.post(amina.url(f"/talk/rooms/{g['id']}/members"), json={"members": [uid(zainab)]})
    assert len(posts(amina, g["id"])["posts"]) == n
    # only the starter or an admin removes others; anyone can leave
    assert zainab.c.delete(zainab.url(f"/talk/rooms/{g['id']}/members/{uid(tunde)}")).status_code == 403
    assert tunde.c.delete(tunde.url(f"/talk/rooms/{g['id']}/members/{uid(zainab)}")).status_code == 200
    assert room(zainab, g["id"]) is None
    assert amina.c.delete(amina.url(f"/talk/rooms/{g['id']}/members/{uid(amina)}")).status_code == 200
    assert room(amina, g["id"]) is None
    lines = [p["body"] for p in posts(tunde, g["id"])["posts"] if p["kind"] == "system"]
    assert any("started this group" in x for x in lines) and any("removed Zainab" in x for x in lines) and any("left the group" in x for x in lines)


def test_a_group_needs_other_people_and_has_a_limit(team):
    amina = team["amina"]
    assert amina.c.post(amina.url("/talk/rooms"), json={"kind": "group", "name": "Solo", "members": []}).status_code == 422
    assert amina.c.post(amina.url("/talk/rooms"), json={"kind": "group", "name": "Solo", "members": [uid(amina)]}).status_code == 422
    assert amina.c.post(amina.url("/talk/rooms"), json={"kind": "dm", "members": [uid(team["tunde"]), uid(team["zainab"])]}).status_code == 422
    g = make(amina, kind="group", members=[uid(team["tunde"])])
    assert g["name"] == ""   # a group may have no name: the screen shows who is in it
    # groups cannot be archived and one-to-one chats have no name
    assert amina.c.delete(amina.url(f"/talk/rooms/{g['id']}")).status_code == 409
    d = make(amina, kind="dm", members=[uid(team["zainab"])])
    assert amina.c.patch(amina.url(f"/talk/rooms/{d['id']}"), json={"name": "x"}).status_code == 409


def test_guests_can_read_channels_but_not_write_or_start_anything(team):
    amina, zainab = team["amina"], team["zainab"]
    g = general(amina)
    say(amina, g["id"], "Welcome")
    with session_scope() as db:
        db.get(Membership, (amina.wid, uid(zainab))).role = "guest"
    assert "Welcome" in [p["body"] for p in posts(zainab, g["id"])["posts"]]
    assert zainab.c.post(zainab.url(f"/talk/rooms/{g['id']}/posts"), json={"body": "hi"}).status_code == 403
    assert zainab.c.post(zainab.url("/talk/rooms"), json={"kind": "group", "members": [uid(amina)]}).status_code == 403


def test_someone_outside_the_workspace_sees_nothing(team, signup):
    amina = team["amina"]
    g = general(amina)
    out = signup("out2@example.com", "Out Two")
    assert out.c.get(f"/api/w/{amina.wid}/talk").status_code == 404
    assert out.c.get(f"/api/w/{amina.wid}/talk/rooms/{g['id']}/posts").status_code == 404
    # and a room id from one workspace is not reachable through another workspace you do belong to
    assert out.c.get(out.url(f"/talk/rooms/{g['id']}/posts")).status_code == 404


# ------------------------------------------------------------------ posts
def test_posting_editing_deleting_and_the_rules_about_who_may(team):
    amina, tunde = team["amina"], team["tunde"]
    ch = make(amina, kind="channel", name="chat")
    p = say(tunde, ch["id"], "  hello there  ")
    assert p["body"] == "hello there" and p["by"] == uid(tunde) and p["name"] == "Tunde Ade" and p["edited"] is None
    r = tunde.c.patch(tunde.url(f"/talk/posts/{p['id']}"), json={"body": "hello, everyone"})
    assert r.json()["post"]["body"] == "hello, everyone" and r.json()["post"]["edited"]
    assert amina.c.patch(amina.url(f"/talk/posts/{p['id']}"), json={"body": "hijack"}).status_code == 403   # even an admin cannot edit words
    assert team["zainab"].c.delete(team["zainab"].url(f"/talk/posts/{p['id']}")).status_code == 403          # another member cannot delete
    assert amina.c.delete(amina.url(f"/talk/posts/{p['id']}")).status_code == 200                           # an admin can in a channel
    gone = next(x for x in posts(tunde, ch["id"])["posts"] if x["id"] == p["id"])
    assert gone["deleted"] is True and gone["body"] == ""
    assert tunde.c.patch(tunde.url(f"/talk/posts/{p['id']}"), json={"body": "x"}).status_code == 409
    # blank, over-long, and the quiet lines
    assert tunde.c.post(tunde.url(f"/talk/rooms/{ch['id']}/posts"), json={"body": "   "}).status_code == 422
    assert tunde.c.post(tunde.url(f"/talk/rooms/{ch['id']}/posts"), json={"body": "x" * 4001}).status_code == 422
    sysline = next(x for x in posts(tunde, ch["id"])["posts"] if x["kind"] == "system")
    assert tunde.c.delete(tunde.url(f"/talk/posts/{sysline['id']}")).status_code == 403


def test_admins_cannot_delete_inside_private_groups_or_one_to_one_chats(team):
    amina, tunde = team["amina"], team["tunde"]
    zainab = team["zainab"]
    g = make(tunde, kind="group", name="Secret", members=[uid(zainab)])
    p = say(tunde, g["id"], "between us")
    r = amina.c.delete(amina.url(f"/talk/posts/{p['id']}"))
    assert r.status_code == 404   # she cannot even tell it exists
    assert zainab.c.delete(zainab.url(f"/talk/posts/{p['id']}")).status_code == 403   # a member of the group, but not the author
    assert tunde.c.delete(tunde.url(f"/talk/posts/{p['id']}")).status_code == 200


def test_a_retried_send_is_not_posted_twice(team):
    amina = team["amina"]
    g = general(amina)
    a = say(amina, g["id"], "Once only", cid="c-1")
    b = say(amina, g["id"], "Once only", cid="c-1")
    assert a["id"] == b["id"]
    assert [p["body"] for p in posts(amina, g["id"])["posts"]].count("Once only") == 1
    c = say(amina, g["id"], "Twice", cid="c-2")
    assert c["id"] != a["id"]


def test_history_pages_and_changes_since_a_moment(team):
    amina, tunde = team["amina"], team["tunde"]
    ch = make(amina, kind="channel", name="long")
    ids = [say(amina, ch["id"], f"m{i}")["id"] for i in range(7)]
    first = posts(tunde, ch["id"], limit=3)
    assert [p["body"] for p in first["posts"]] == ["m4", "m5", "m6"] and first["more"] is True
    older = posts(tunde, ch["id"], limit=3, before=first["posts"][0]["id"])
    assert [p["body"] for p in older["posts"]] == ["m1", "m2", "m3"] and older["more"] is True
    oldest = posts(tunde, ch["id"], limit=10, before=older["posts"][0]["id"])
    assert [p["body"] for p in oldest["posts"]][-1] == "m0" and oldest["more"] is False
    # "since" returns what was added, edited or deleted after that moment
    t0 = first["now"]
    import time
    time.sleep(0.05)
    new = say(amina, ch["id"], "fresh")
    amina.c.patch(amina.url(f"/talk/posts/{ids[6]}"), json={"body": "m6 edited"})
    upd = posts(tunde, ch["id"], since=t0)
    assert sorted(p["body"] for p in upd["posts"]) == ["fresh", "m6 edited"]
    assert posts(tunde, ch["id"], since=upd["now"] + 1000)["posts"] == []


# ------------------------------------------------------------------ unread and the stamp
def test_unread_counts_follow_each_person_across_rooms(team):
    amina, tunde = team["amina"], team["tunde"]
    ch = make(amina, kind="channel", name="news")
    say(amina, ch["id"], "one")
    say(amina, ch["id"], "two")
    assert room(tunde, ch["id"])["unread"] == 2 and room(amina, ch["id"])["unread"] == 0   # your own posts are never unread
    assert tunde.snap()["talk"]["unread"] >= 2
    assert tunde.c.post(tunde.url(f"/talk/rooms/{ch['id']}/read"), json={}).status_code == 200
    assert room(tunde, ch["id"])["unread"] == 0
    say(amina, ch["id"], "three")
    assert room(tunde, ch["id"])["unread"] == 1
    # reading only up to a post leaves the later ones unread, and reading never moves backwards
    p = say(amina, ch["id"], "four")
    tunde.c.post(tunde.url(f"/talk/rooms/{ch['id']}/read"), json={"upTo": p["id"] - 1})
    assert room(tunde, ch["id"])["unread"] == 1
    tunde.c.post(tunde.url(f"/talk/rooms/{ch['id']}/read"), json={"upTo": 1})
    assert room(tunde, ch["id"])["unread"] == 1
    # posting yourself marks everything before it as read
    say(tunde, ch["id"], "reply")
    assert room(tunde, ch["id"])["unread"] == 0


def test_older_posts_do_not_count_as_unread_for_someone_who_joined_later(team, signup):
    amina = team["amina"]
    g = general(amina)
    say(amina, g["id"], "before you came")
    late = signup("late@example.com", "Late Comer")
    tok = amina.c.post(amina.url("/invites"), json={"email": "late@example.com"}).json()["link"].split("#/invite/")[1]
    assert late.c.post(f"/api/invites/{tok}/accept").status_code == 200
    late.wid = amina.wid
    assert general(late)["unread"] == 0
    say(amina, g["id"], "after you came")
    assert general(late)["unread"] == 1
    # system lines such as "added" never count
    g2 = make(amina, kind="group", name="Pair", members=[uid(late)])
    assert room(late, g2["id"])["unread"] == 0


def test_the_stamp_moves_when_anything_in_your_rooms_changes_and_not_for_others(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    ch = make(amina, kind="channel", name="stamp")
    s0 = tunde.snap()["talk"]["stamp"]
    import time
    time.sleep(0.02)
    p = say(amina, ch["id"], "ping")
    s1 = tunde.snap()["talk"]["stamp"]
    assert s1 > s0
    time.sleep(0.02)
    tunde.c.patch(tunde.url(f"/talk/posts/{p['id']}"), json={"body": "x"})   # not his post: refused, so no change
    assert tunde.snap()["talk"]["stamp"] == s1
    amina.c.patch(amina.url(f"/talk/posts/{p['id']}"), json={"body": "ping 2"})
    assert tunde.snap()["talk"]["stamp"] > s1
    # a private group of two other people does not move Zainab's stamp
    z0, zu0 = zainab.snap()["talk"]["stamp"], zainab.snap()["talk"]["unread"]
    time.sleep(0.02)
    g = make(amina, kind="group", name="A and T", members=[uid(tunde)])
    say(amina, g["id"], "secret")
    assert zainab.snap()["talk"]["stamp"] == z0 and zainab.snap()["talk"]["unread"] == zu0


def test_a_post_nudges_the_live_stream(team):
    """Everyone's open event stream is told to pull, through the same change counter as the rest of the workspace."""
    amina, tunde = team["amina"], team["tunde"]
    c0 = amina.snap()["cursor"]
    say(tunde, general(amina)["id"], "ping")
    assert amina.pull(c0)["cursor"] > c0


def test_removing_someone_from_the_workspace_closes_their_chats_but_keeps_what_they_wrote(team):
    amina, tunde = team["amina"], team["tunde"]
    g = general(amina)
    say(tunde, g["id"], "I was here")
    with session_scope() as db:
        db.delete(db.get(Membership, (amina.wid, uid(tunde))))
    assert tunde.c.get(tunde.url("/talk")).status_code == 404
    p = next(x for x in posts(amina, g["id"])["posts"] if x["body"] == "I was here")
    assert p["name"] == "Tunde Ade"
    with session_scope() as db:
        assert db.scalar(select(RoomPost).where(RoomPost.body == "I was here")) is not None


def test_posting_is_rate_limited(team):
    amina = team["amina"]
    g = general(amina)
    codes = [amina.c.post(amina.url(f"/talk/rooms/{g['id']}/posts"), json={"body": f"spam {i}"}).status_code for i in range(125)]
    assert codes.count(200) == 120 and 429 in codes
