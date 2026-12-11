"""Email invitations to a meeting: people in the workspace join as usual, anyone else needs the PIN the host sent."""
import re

import pytest
from conftest import make_client
from sqlalchemy import select
from test_team import team, uid  # noqa: F401  (team is a fixture)

from aiki.db import session_scope
from aiki.models import CallPerson
from aiki.services import mailer

OUT = "ngozi.visitor@example.net"


def start(a, **body):
    r = a.c.post(a.url("/calls"), json=body)
    assert r.status_code == 200, r.text
    return r.json()


def mail_to(addr):
    return [m for m in mailer.OUTBOX if m["to"] == addr and "invited you to join" not in m["text"]]   # not the workspace invitations


def pin_in(text):
    m = re.search(r"PIN: (\d{6})", text)
    return m.group(1) if m else None


@pytest.fixture
def meeting(team):
    """Amina sets up a meeting for later and invites Tunde (in the workspace) and Ngozi (outside it) by email."""
    amina = team["amina"]
    d = start(amina, kind="video", title="Quarterly review", agenda="Numbers and plans", emails=["Tunde@Example.com", OUT, "  " + OUT.upper() + " ", "amina@example.com"],
              scheduledFor=int((__import__("time").time() + 7200) * 1000))
    return team, d["call"]["id"], d


def enter(app, cid, name="Ngozi", pin="000000", expect=200):
    anon = make_client(app)
    r = anon.post(f"/api/meet/{cid}/enter", json={"name": name, "pin": pin})
    assert r.status_code == expect, r.text
    return anon, r.json() if expect == 200 else r.json()


def test_the_host_sees_who_was_invited_and_the_pin(meeting):
    team, cid, d = meeting
    assert sorted((i["email"], i["kind"]) for i in d["invites"]) == [(OUT, "outside"), ("tunde@example.com", "member")]   # repeats merged, the host's own address skipped
    assert re.fullmatch(r"\d{6}", d["pin"])
    again = team["amina"].c.get(team["amina"].url(f"/calls/{cid}")).json()
    assert again["pin"] == d["pin"] and len(again["invites"]) == 2
    # nobody else gets the PIN
    assert "pin" not in team["tunde"].c.get(team["tunde"].url(f"/calls/{cid}")).json()


def test_a_person_in_the_workspace_gets_a_link_and_no_pin_and_joins_directly(meeting):
    team, cid, d = meeting
    (m,) = mail_to("tunde@example.com")
    assert f"#/call/{cid}" in m["text"] and pin_in(m["text"]) is None and "Amina Bello invited you to Quarterly review" == m["subject"]
    tunde = team["tunde"]
    up = tunde.c.get(tunde.url("/calls")).json()["upcoming"]
    assert [x["id"] for x in up] == [cid]                         # it is on Tunde's list because he was invited
    assert tunde.c.post(tunde.url(f"/calls/{cid}/join"), json={"sid": "s1"}).status_code == 200   # no PIN anywhere in the way
    assert team["zainab"].c.get(team["zainab"].url(f"/calls/{cid}")).status_code == 404            # someone not invited still cannot see it


def test_an_outsider_gets_the_link_and_the_pin_from_the_host(meeting):
    team, cid, d = meeting
    (m,) = mail_to(OUT)
    assert f"#/meet/{cid}" in m["text"] and pin_in(m["text"]) == d["pin"] and "Amina Bello" in m["text"] and "no account needed" in m["text"].lower()
    assert d["pin"] in m["html"] and f"#/meet/{cid}" in m["html"]


def test_the_guest_page_says_which_meeting_without_giving_anything_away(meeting, app):
    team, cid, d = meeting
    info = make_client(app).get(f"/api/meet/{cid}").json()
    assert info["title"] == "Quarterly review" and info["byName"] == "Amina Bello" and info["status"] == "scheduled" and info["open"] is True
    assert set(info) == {"id", "title", "kind", "status", "scheduledFor", "byName", "open"}   # no agenda, people, workspace or PIN
    assert make_client(app).get("/api/meet/cl_doesnotexist").status_code == 404


def test_a_wrong_pin_is_refused_and_the_right_one_gives_a_pass_for_that_meeting_only(meeting, app):
    team, cid, d = meeting
    wrong = "000000" if d["pin"] != "000000" else "111111"
    enter(app, cid, pin=wrong, expect=403)
    anon, got = enter(app, cid, "Ngozi Eze", d["pin"] + " ")                # spaces around it are fine
    assert got["name"] == "Ngozi Eze (guest)" and got["wid"] == team["amina"].wid and got["id"].startswith("g_")
    hdr = {"x-meet-pass": got["pass"]}
    wid = got["wid"]
    seen = anon.get(f"/api/w/{wid}/calls/{cid}", headers=hdr)
    assert seen.status_code == 200
    j = seen.json()
    assert j["notes"] == [] and j["recordings"] == [] and j["call"]["roomId"] is None and j["host"] is False and j["admin"] is False and "pin" not in j and "invites" not in j
    # the pass opens nothing else
    for path in (f"/api/w/{wid}/snapshot", f"/api/w/{wid}/talk", f"/api/w/{wid}/calls", "/api/auth/me"):
        assert anon.get(path, headers=hdr).status_code == 401, path
    assert anon.post(f"/api/w/{wid}/calls/{cid}/notes", json={"body": "hi"}, headers=hdr).status_code == 401
    assert anon.post(f"/api/w/{wid}/calls/{cid}/invite", json={"emails": ["x@y.zz"]}, headers=hdr).status_code == 401
    # and it is for this meeting only
    other = start(team["amina"], kind="audio", title="Another", emails=[OUT], scheduledFor=int((__import__("time").time() + 9000) * 1000))["call"]["id"]
    assert anon.get(f"/api/w/{wid}/calls/{other}", headers=hdr).status_code == 401
    assert anon.get(f"/api/w/{wid}/calls/{cid}", headers={"x-meet-pass": got["pass"][:-3] + "abc"}).status_code == 401


def test_a_guest_waits_until_the_host_starts_then_takes_part(meeting, app):
    team, cid, d = meeting
    anon, got = enter(app, cid, "Ngozi", d["pin"])
    hdr, wid = {"x-meet-pass": got["pass"]}, got["wid"]
    early = anon.post(f"/api/w/{wid}/calls/{cid}/join", json={"sid": "g1"}, headers=hdr)
    assert early.status_code == 409 and early.json()["error"]["code"] == "not_started"
    amina = team["amina"]
    assert amina.c.post(amina.url(f"/calls/{cid}/join"), json={"sid": "h1"}).status_code == 200         # the host opens the meeting
    j = anon.post(f"/api/w/{wid}/calls/{cid}/join", json={"sid": "g1"}, headers=hdr)
    assert j.status_code == 200, j.text
    body = j.json()
    assert [o["name"] for o in body["others"]] == ["Amina Bello"] and body["notes"] == [] and body["call"]["roomId"] is None
    p = anon.get(f"/api/w/{wid}/calls/{cid}/poll", headers=hdr).json()
    assert p["on"] is True
    assert anon.post(f"/api/w/{wid}/calls/{cid}/messages", json={"body": "Hello from outside"}, headers=hdr).status_code == 200
    assert anon.post(f"/api/w/{wid}/calls/{cid}/state", json={"mic": False, "cam": True}, headers=hdr).status_code == 200
    ap = amina.c.get(amina.url(f"/calls/{cid}/poll")).json()
    names = {x["name"]: x for x in ap["people"]}
    assert "Ngozi (guest)" in names and names["Ngozi (guest)"]["present"] and names["Ngozi (guest)"]["state"]["cam"] is True
    assert amina.c.get(amina.url(f"/calls/{cid}")).json()["messages"][-1]["body"] == "Hello from outside"
    # they cannot host: ending, cancelling, lowering hands and stopping shares are the host's
    assert anon.post(f"/api/w/{wid}/calls/{cid}/end", json={}, headers=hdr).status_code == 401
    assert anon.post(f"/api/w/{wid}/calls/{cid}/leave", json={}, headers=hdr).status_code == 200


def test_a_new_pin_stops_the_old_one_and_a_removed_guest_stays_out(meeting, app):
    team, cid, d = meeting
    amina = team["amina"]
    anon, got = enter(app, cid, "Ngozi", d["pin"])
    hdr, wid = {"x-meet-pass": got["pass"]}, got["wid"]
    amina.c.post(amina.url(f"/calls/{cid}/join"), json={"sid": "h1"})
    assert anon.post(f"/api/w/{wid}/calls/{cid}/join", json={"sid": "g1"}, headers=hdr).status_code == 200
    new = amina.c.post(amina.url(f"/calls/{cid}/pin")).json()["pin"]
    assert new != d["pin"] and re.fullmatch(r"\d{6}", new)
    enter(app, cid, "Late", d["pin"], expect=403)
    enter(app, cid, "Late", new)
    assert team["tunde"].c.post(team["tunde"].url(f"/calls/{cid}/pin")).status_code in (403, 404)    # only the host changes it
    assert amina.c.post(amina.url(f"/calls/{cid}/remove"), json={"uid": got["id"]}).status_code == 200
    gone = anon.post(f"/api/w/{wid}/calls/{cid}/join", json={"sid": "g2"}, headers=hdr)
    assert gone.status_code == 403 and gone.json()["error"]["code"] == "removed"
    assert amina.c.post(amina.url(f"/calls/{cid}/remove"), json={"uid": uid(team["tunde"])}).status_code == 404   # only guests are removed this way


def test_pin_guessing_is_slowed_down(meeting, app):
    team, cid, d = meeting
    wrong = "000000" if d["pin"] != "000000" else "111111"
    codes = [make_client(app).post(f"/api/meet/{cid}/enter", json={"name": "x", "pin": wrong}).status_code for _ in range(12)]
    assert codes[:10] == [403] * 10 and codes[10] == 429          # ten tries from one place, then it stops, even for the right PIN
    assert make_client(app).post(f"/api/meet/{cid}/enter", json={"name": "x", "pin": d["pin"]}).status_code == 429


def test_a_meeting_nobody_invited_outside_has_no_pin_and_an_ended_one_is_closed(team, app):
    amina, tunde = team["amina"], team["tunde"]
    d = start(amina, kind="video", title="Team only", people=[uid(tunde)])
    cid = d["call"]["id"]
    assert "pin" not in d
    assert make_client(app).post(f"/api/meet/{cid}/enter", json={"name": "x", "pin": "123456"}).status_code == 403
    cid2 = start(amina, kind="video", title="Open", emails=[OUT])["call"]["id"]
    pin = amina.c.get(amina.url(f"/calls/{cid2}")).json()["pin"]
    amina.c.post(amina.url(f"/calls/{cid2}/end"), json={})
    r = make_client(app).post(f"/api/meet/{cid2}/enter", json={"name": "x", "pin": pin})
    assert r.status_code == 409 and r.json()["error"]["code"] == "call_over"


def test_only_the_host_can_invite_more_and_bad_addresses_are_refused(meeting):
    team, cid, d = meeting
    tunde, amina = team["tunde"], team["amina"]
    assert tunde.c.post(tunde.url(f"/calls/{cid}/invite"), json={"emails": ["a@b.co"]}).status_code == 403
    r = amina.c.post(amina.url(f"/calls/{cid}/invite"), json={"emails": ["fine@example.org", "not an address"]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "bad_email" and "not" in r.json()["error"]["message"]
    before = len(mailer.OUTBOX)
    ok = amina.c.post(amina.url(f"/calls/{cid}/invite"), json={"emails": ["zainab@example.com, fine@example.org"]})   # a comma-separated paste works
    assert ok.status_code == 200 and ok.json()["sent"] == 2 and len(mailer.OUTBOX) == before + 2
    kinds = {i["email"]: i["kind"] for i in ok.json()["invites"]}
    assert kinds["zainab@example.com"] == "member" and kinds["fine@example.org"] == "outside"
    r = amina.c.post(amina.url(f"/calls/{cid}/invite"), json={"emails": [f"p{i}@example.org" for i in range(30)]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "too_many_invites"


def test_someone_in_another_workspace_or_a_workspace_guest_is_an_outsider(team, signup, app):
    amina = team["amina"]
    other = signup("elsewhere@example.com", "Els Where")            # has an Aiki account, but in her own workspace
    d = start(amina, kind="video", title="Mixed", emails=["elsewhere@example.com"])
    assert d["invites"][0]["kind"] == "outside"
    (m,) = mail_to("elsewhere@example.com")
    assert pin_in(m["text"]) == d["pin"]
    with session_scope() as db:                                      # and she was not added to the meeting as a member
        assert db.scalar(select(CallPerson).where(CallPerson.call_id == d["call"]["id"], CallPerson.user_id == other.user["id"])) is None


def test_the_email_is_a_proper_invitation(meeting):
    team, cid, d = meeting
    m = mail_to(OUT)[0]
    assert "Quarterly review" in m["subject"] and "Numbers and plans" in m["text"] and "Africa/Lagos" in m["text"]
    assert "Join from any browser" in m["text"]
