"""Calls and meetings: who can see and join, the permanent record, dropped connections, notes and recordings."""
import json
import time
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from test_team import team, uid  # noqa: F401  (team is a fixture)

from aiki.config import get_settings
from aiki.db import session_scope
from aiki.models import Call, CallNote, CallPerson, CallRecording, CallSignal, Membership, RoomPost, utcnow


def dm(a, b):
    r = a.c.post(a.url("/talk/rooms"), json={"kind": "dm", "members": [uid(b)]})
    assert r.status_code == 200, r.text
    return r.json()["room"]["id"]


def general(a):
    return next(x for x in a.c.get(a.url("/talk")).json()["rooms"] if x["name"] == "general")["id"]


def start(a, **body):
    r = a.c.post(a.url("/calls"), json=body)
    assert r.status_code == 200, r.text
    return r.json()


def join(a, cid, sid="s1", expect=200):
    r = a.c.post(a.url(f"/calls/{cid}/join"), json={"sid": sid})
    assert r.status_code == expect, r.text
    return r.json()


def poll(a, cid, after=0):
    r = a.c.get(a.url(f"/calls/{cid}/poll"), params={"after": after})
    assert r.status_code == 200, r.text
    return r.json()


def detail(a, cid):
    r = a.c.get(a.url(f"/calls/{cid}"))
    assert r.status_code == 200, r.text
    return r.json()


def stale(cid, who, seconds=60):
    """Pretend this person's browser stopped answering `seconds` ago."""
    with session_scope() as db:
        p = db.get(CallPerson, (cid, uid(who)))
        p.last_seen_at = utcnow() - timedelta(seconds=seconds)


def call_lines(a, rid):
    r = a.c.get(a.url(f"/talk/rooms/{rid}/posts"))
    return [p for p in r.json()["posts"] if p["kind"] == "call"]


# ------------------------------------------------------------------ starting and joining
def test_a_call_from_a_chat_goes_live_for_the_people_in_that_chat_only(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    rid = dm(amina, tunde)
    out = start(amina, roomId=rid, kind="video")
    cid = out["call"]["id"]
    assert out["call"]["status"] == "live" and out["call"]["now"] == 1 and out["ice"] and out["others"] == []
    assert [p["name"] for p in out["people"] if p["present"]] == ["Amina Bello"]
    # the chat says so
    assert [p["body"] for p in call_lines(tunde, rid)] == ["started a video call"]
    # Tunde is told in his sync data, Zainab (not in the chat) is not
    live = tunde.snap()["calls"]["live"]
    assert [x["id"] for x in live] == [cid] and live[0]["n"] == 1 and live[0]["on"] is False
    assert zainab.snap()["calls"]["live"] == []
    assert zainab.c.get(zainab.url(f"/calls/{cid}")).status_code == 404
    assert zainab.c.post(zainab.url(f"/calls/{cid}/join"), json={"sid": "z"}).status_code == 404
    # Tunde joins and meets Amina
    j = join(tunde, cid, "t1")
    assert [o["uid"] for o in j["others"]] == [uid(amina)] and j["call"]["now"] == 2 and j["call"]["mostPeople"] == 2


def test_asking_to_start_a_call_where_one_is_going_joins_that_one(team):
    amina, tunde = team["amina"], team["tunde"]
    rid = dm(amina, tunde)
    first = start(amina, roomId=rid)["call"]["id"]
    again = start(tunde, roomId=rid)
    assert again["existing"] is True and again["call"]["id"] == first
    assert len(call_lines(amina, rid)) == 1


def test_a_channel_call_is_open_to_every_member_but_a_guest_cannot_take_part(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    g = general(amina)
    cid = start(amina, roomId=g, kind="audio", title="Stand-up")["call"]["id"]
    assert tunde.snap()["calls"]["live"][0]["title"] == "Stand-up"
    join(tunde, cid)
    with session_scope() as db:
        db.get(Membership, (amina.wid, uid(zainab))).role = "guest"
    assert zainab.c.post(zainab.url(f"/calls/{cid}/join"), json={"sid": "z"}).status_code == 403
    assert zainab.c.post(zainab.url("/calls"), json={"roomId": g}).status_code == 403


def test_the_call_has_a_limit_on_how_many_can_be_on_it(team, monkeypatch):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    monkeypatch.setattr(get_settings(), "call_max_people", 2)
    cid = start(amina, roomId=general(amina))["call"]["id"]
    join(tunde, cid)
    r = join(zainab, cid, expect=409)
    assert r["error"]["code"] == "call_full"
    leave = tunde.c.post(tunde.url(f"/calls/{cid}/leave"))
    assert leave.status_code == 200
    join(zainab, cid)


def test_an_archived_channel_cannot_start_a_call_and_outsiders_cannot_call_a_workspace_member_they_cannot_dm(team, signup):
    amina = team["amina"]
    ch = amina.c.post(amina.url("/talk/rooms"), json={"kind": "channel", "name": "ops"}).json()["room"]["id"]
    assert amina.c.delete(amina.url(f"/talk/rooms/{ch}")).status_code == 200
    r = amina.c.post(amina.url("/calls"), json={"roomId": ch})
    assert r.status_code == 409 and r.json()["error"]["code"] == "archived"
    r = amina.c.post(amina.url("/calls"), json={"people": ["u_nobody"]})
    assert r.status_code == 422


# ------------------------------------------------------------------ the record
def test_every_call_leaves_a_record_with_who_when_and_for_how_long(team):
    amina, tunde = team["amina"], team["tunde"]
    rid = dm(amina, tunde)
    cid = start(amina, roomId=rid, title="Stock count")["call"]["id"]
    join(tunde, cid)
    with session_scope() as db:   # make the visits last: Amina 10 minutes, Tunde 4
        now = utcnow()
        a, t = db.get(CallPerson, (cid, uid(amina))), db.get(CallPerson, (cid, uid(tunde)))
        a.joined_at = a.first_joined_at = now - timedelta(minutes=10)
        t.joined_at = t.first_joined_at = now - timedelta(minutes=4)
        db.get(Call, cid).started_at = now - timedelta(minutes=10)
    assert tunde.c.post(tunde.url(f"/calls/{cid}/leave")).status_code == 200
    assert amina.c.post(amina.url(f"/calls/{cid}/leave")).status_code == 200
    d = detail(amina, cid)
    assert d["call"]["status"] == "ended" and d["call"]["endedBy"] == "everyone left" and d["call"]["mostPeople"] == 2
    secs = {p["name"]: p["seconds"] for p in d["people"]}
    assert 235 <= secs["Tunde Ade"] <= 250 and 595 <= secs["Amina Bello"] <= 610
    # the chat has the end line, with the length
    lines = [p["body"] for p in call_lines(tunde, rid)]
    assert lines[0] == "started a video call" and lines[-1].startswith("Video call ended after 10 min with 2 people")
    # and it is in the history for both of them, not for someone outside the chat
    for a in (amina, tunde):
        h = a.c.get(a.url("/calls")).json()
        assert [c["id"] for c in h["calls"]] == [cid] and sorted(p["name"] for p in h["calls"][0]["people"]) == ["Amina Bello", "Tunde Ade"]
    assert team["zainab"].c.get(team["zainab"].url("/calls")).json()["calls"] == []


def test_nobody_can_delete_or_rewrite_a_call(team):
    amina, tunde = team["amina"], team["tunde"]
    cid = start(amina, roomId=dm(amina, tunde))["call"]["id"]
    amina.c.post(amina.url(f"/calls/{cid}/leave"))
    for method in ("delete", "patch", "put"):
        r = getattr(amina.c, method)(amina.url(f"/calls/{cid}"), **({} if method == "delete" else {"json": {}}))
        assert r.status_code == 405, (method, r.status_code)
    nid = amina.c.post(amina.url(f"/calls/{cid}/notes"), json={"body": "Agreed the count is Friday"}).json()["note"]["id"]
    for method in ("delete", "patch", "put"):
        r = getattr(amina.c, method)(amina.url(f"/calls/{cid}/notes/{nid}"), **({} if method == "delete" else {"json": {}}))
        assert r.status_code in (404, 405)
    # the chat lines about the call cannot be deleted either
    rid = detail(amina, cid)["call"]["roomId"]
    pid = call_lines(amina, rid)[0]["id"]
    assert amina.c.delete(amina.url(f"/talk/posts/{pid}")).status_code in (403, 409, 422)


def test_a_dropped_connection_is_recorded_as_leaving_when_they_were_last_heard_from(team):
    amina, tunde = team["amina"], team["tunde"]
    cid = start(amina, roomId=dm(amina, tunde))["call"]["id"]
    join(tunde, cid)
    stale(cid, amina, 60)
    p = poll(tunde, cid)
    by = {x["name"]: x for x in p["people"]}
    assert by["Amina Bello"]["present"] is False and by["Amina Bello"]["leftAt"] and by["Tunde Ade"]["present"] is True
    assert p["status"] == "live"
    # and when the last one goes quiet the call ends by itself
    stale(cid, tunde, 60)
    d = detail(amina, cid)
    assert d["call"]["status"] == "ended" and d["call"]["endedBy"] == "everyone left"
    # someone who dropped can come back in; the call is still the same record
    cid2 = start(amina, roomId=dm(amina, tunde))["call"]["id"]
    join(tunde, cid2)
    stale(cid2, amina, 60)
    join(amina, cid2, "again")
    me = next(p for p in detail(amina, cid2)["people"] if p["uid"] == uid(amina))
    assert me["joins"] == 2 and me["present"] is True and me["seconds"] >= 0


def test_the_person_who_started_it_or_an_admin_can_end_it_for_everyone(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    cid = start(tunde, roomId=general(amina))["call"]["id"]
    join(zainab, cid)
    assert zainab.c.post(zainab.url(f"/calls/{cid}/end")).status_code == 403
    assert amina.c.post(amina.url(f"/calls/{cid}/end")).status_code == 200      # a workspace admin
    d = detail(zainab, cid)
    assert d["call"]["status"] == "ended" and d["call"]["endedBy"] == "Amina Bello" and not any(p["present"] for p in d["people"])
    assert poll(zainab, cid)["on"] is False
    assert zainab.c.post(zainab.url(f"/calls/{cid}/join"), json={"sid": "x"}).status_code == 409


# ------------------------------------------------------------------ passing messages to connect
def test_messages_to_connect_reach_only_the_person_they_are_for_and_only_while_both_are_on(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    cid = start(amina, roomId=general(amina))["call"]["id"]
    join(tunde, cid, "t")
    join(zainab, cid, "z")
    send = lambda a, to, kind="offer", payload="{}": a.c.post(a.url(f"/calls/{cid}/signal"), json={"to": uid(to), "kind": kind, "payload": payload})  # noqa: E731
    assert send(tunde, amina, "offer", json.dumps({"sdp": "x"})).status_code == 200
    assert send(tunde, zainab, "ice").status_code == 200
    got = poll(amina, cid)["signals"]
    assert [(s["from"], s["kind"]) for s in got] == [(uid(tunde), "offer")] and json.loads(got[0]["payload"]) == {"sdp": "x"}
    assert poll(amina, cid, after=got[-1]["id"])["signals"] == []      # asking again after the last one gives nothing new
    assert [s["kind"] for s in poll(zainab, cid)["signals"]] == ["ice"]
    assert poll(tunde, cid)["signals"] == []
    # to someone who has left
    tunde.c.post(tunde.url(f"/calls/{cid}/leave"))
    assert send(amina, tunde).status_code == 409
    assert send(tunde, amina).status_code == 409
    # a message that is too long is refused
    assert send(amina, zainab, payload="x" * 20001).status_code == 422


def test_messages_are_wiped_when_the_call_ends_and_when_someone_rejoins(team):
    amina, tunde = team["amina"], team["tunde"]
    cid = start(amina, roomId=dm(amina, tunde))["call"]["id"]
    join(tunde, cid, "a")
    tunde.c.post(tunde.url(f"/calls/{cid}/signal"), json={"to": uid(amina), "kind": "offer", "payload": "{}"})
    join(tunde, cid, "b")      # a reload: the old attempt's messages must not be handed on
    assert poll(amina, cid)["signals"] == []
    tunde.c.post(tunde.url(f"/calls/{cid}/signal"), json={"to": uid(amina), "kind": "offer", "payload": "{}"})
    amina.c.post(amina.url(f"/calls/{cid}/end"))
    with session_scope() as db:
        assert db.scalar(select(CallSignal.id).where(CallSignal.call_id == cid)) is None


def test_mic_and_camera_state_shows_on_everyones_screen(team):
    amina, tunde = team["amina"], team["tunde"]
    cid = start(amina, roomId=dm(amina, tunde), kind="video")["call"]["id"]
    join(tunde, cid)
    assert tunde.c.post(tunde.url(f"/calls/{cid}/state"), json={"mic": False, "cam": True}).status_code == 200
    by = {p["name"]: p for p in poll(amina, cid)["people"]}
    assert by["Tunde Ade"]["state"] == {"mic": False, "cam": True, "hand": False} and by["Amina Bello"]["state"]["cam"] is True


def test_connection_details_include_a_relay_only_when_one_is_set(team, monkeypatch):
    amina, tunde = team["amina"], team["tunde"]
    rid = dm(amina, tunde)
    out = start(amina, roomId=rid)
    assert all("username" not in s for s in out["ice"]) and out["options"]["relay"] is False
    amina.c.post(amina.url(f"/calls/{out['call']['id']}/end"))
    s = get_settings()
    monkeypatch.setattr(s, "call_turn_urls", "turn:relay.example.com:3478")
    monkeypatch.setattr(s, "call_turn_secret", "shared-secret")
    out = start(amina, roomId=rid)
    relay = [x for x in out["ice"] if "username" in x][0]
    assert relay["urls"] == ["turn:relay.example.com:3478"] and relay["username"].endswith(f":{uid(amina)}") and relay["credential"]
    assert "shared-secret" not in json.dumps(out) and out["options"]["relay"] is True


# ------------------------------------------------------------------ notes
def test_notes_are_added_one_at_a_time_with_who_and_when_and_only_people_who_can_see_the_call(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    cid = start(amina, roomId=dm(amina, tunde))["call"]["id"]
    n = amina.c.post(amina.url(f"/calls/{cid}/notes"), json={"body": "  Decision: order 40 crates  "}).json()["note"]
    assert n["body"] == "Decision: order 40 crates" and n["name"] == "Amina Bello" and n["at"]
    assert tunde.c.post(tunde.url(f"/calls/{cid}/notes"), json={"body": "I will confirm with the supplier"}).status_code == 200
    assert [x["name"] for x in detail(tunde, cid)["notes"]] == ["Amina Bello", "Tunde Ade"]
    assert zainab.c.post(zainab.url(f"/calls/{cid}/notes"), json={"body": "hello"}).status_code == 404
    assert amina.c.post(amina.url(f"/calls/{cid}/notes"), json={"body": "   "}).status_code in (422,)
    amina.c.post(amina.url(f"/calls/{cid}/leave"))
    assert tunde.c.post(tunde.url(f"/calls/{cid}/notes"), json={"body": "After the call: sent the order"}).status_code == 200   # follow-ups are fine


# ------------------------------------------------------------------ meetings
def test_a_meeting_with_chosen_people_is_seen_only_by_them_and_starts_when_someone_joins(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    when = int((utcnow() + timedelta(hours=3)).timestamp() * 1000)
    out = start(amina, people=[uid(tunde)], title="Weekly review", agenda="Targets, stock", scheduledFor=when, kind="video")
    cid = out["call"]["id"]
    assert out["call"]["status"] == "scheduled" and out["call"]["scheduledFor"] == pytest.approx(when, abs=1000) and "ice" not in out
    assert [c["id"] for c in tunde.c.get(tunde.url("/calls")).json()["upcoming"]] == [cid]
    assert zainab.c.get(zainab.url("/calls")).json()["upcoming"] == [] and zainab.c.get(zainab.url(f"/calls/{cid}")).status_code == 404
    assert tunde.snap()["calls"]["soon"] == []                     # three hours away is not "about to start"
    j = join(tunde, cid, "t")
    assert j["call"]["status"] == "live" and j["call"]["startedAt"]
    assert [p["name"] for p in j["people"] if p["present"]] == ["Tunde Ade"]


def test_a_meeting_about_to_start_shows_up_in_sync_data_for_the_invited_people(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    when = int((utcnow() + timedelta(minutes=10)).timestamp() * 1000)
    cid = start(amina, people=[uid(tunde)], title="Quick sync", scheduledFor=when)["call"]["id"]
    assert [x["id"] for x in tunde.snap()["calls"]["soon"]] == [cid] and zainab.snap()["calls"]["soon"] == []


def test_meetings_in_the_next_day_are_listed_for_the_home_countdown_but_only_the_next_fifteen_minutes_count_as_soon(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    ms = lambda **kw: int((utcnow() + timedelta(**kw)).timestamp() * 1000)
    near = start(amina, people=[uid(tunde)], title="Stand-up", scheduledFor=ms(minutes=10))["call"]["id"]
    later = start(amina, people=[uid(tunde)], title="Stock count", scheduledFor=ms(hours=5))["call"]["id"]
    start(amina, people=[uid(tunde)], title="Next week", scheduledFor=ms(days=3))
    calls = tunde.snap()["calls"]
    assert [x["id"] for x in calls["upcoming"]] == [near, later]                  # soonest first, nothing beyond 24 hours
    assert [x["id"] for x in calls["soon"]] == [near]                             # the floating banner is unchanged
    assert calls["upcoming"][1]["title"] == "Stock count" and calls["upcoming"][1]["at"] > calls["upcoming"][0]["at"]
    assert zainab.snap()["calls"]["upcoming"] == []                               # not invited, not shown


def test_a_meeting_in_a_chat_leaves_a_line_there_and_can_be_cancelled_by_who_set_it_up(team):
    amina, tunde = team["amina"], team["tunde"]
    rid = dm(amina, tunde)
    when = int((utcnow() + timedelta(days=1)).timestamp() * 1000)
    cid = start(tunde, roomId=rid, title="Contract talk", scheduledFor=when)["call"]["id"]
    assert [p["body"] for p in call_lines(amina, rid)] == ["scheduled a meeting: Contract talk"]
    other = team["zainab"]
    assert other.c.post(other.url(f"/calls/{cid}/cancel")).status_code == 404
    with session_scope() as db:
        db.get(Membership, (amina.wid, uid(amina))).role = "member"       # not an admin now, and not the host either
    assert amina.c.post(amina.url(f"/calls/{cid}/cancel")).status_code == 403
    assert tunde.c.post(tunde.url(f"/calls/{cid}/cancel")).status_code == 200
    d = detail(amina, cid)
    assert d["call"]["status"] == "cancelled" and d["notes"][-1]["body"] == "Cancelled the meeting."
    assert join(amina, cid, expect=409)["error"]["code"] == "call_over"
    assert tunde.c.get(tunde.url("/calls")).json()["upcoming"] == []        # gone from "coming up" but kept in history
    assert [c["id"] for c in tunde.c.get(tunde.url("/calls")).json()["calls"]] == [cid]


def test_a_meeting_time_that_has_already_come_means_start_now_and_a_meeting_needs_people(team):
    amina, tunde = team["amina"], team["tunde"]
    out = start(amina, people=[uid(tunde)], scheduledFor=int((utcnow() - timedelta(minutes=5)).timestamp() * 1000))
    assert out["call"]["status"] == "live" and out["call"]["title"] == ""
    assert amina.c.post(amina.url("/calls"), json={"title": "Empty"}).status_code == 422
    assert amina.c.post(amina.url("/calls"), json={"people": [uid(tunde)], "scheduledFor": int((utcnow() + timedelta(days=500)).timestamp() * 1000)}).status_code == 422


# ------------------------------------------------------------------ recordings
def rec_start(a, cid, expect=200):
    r = a.c.post(a.url(f"/calls/{cid}/recordings"), json={"mime": "video/webm;codecs=vp9,opus"})
    assert r.status_code == expect, r.text
    return r.json()


def rec_put(a, cid, rid, n, data, expect=200):
    r = a.c.put(a.url(f"/calls/{cid}/recordings/{rid}/{n}"), content=data)
    assert r.status_code == expect, r.text
    return r.json()


def test_a_recording_is_announced_to_everyone_logged_kept_and_only_admins_can_delete_it(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    cid = start(tunde, roomId=general(amina))["call"]["id"]
    join(zainab, cid)
    assert poll(zainab, cid)["recording"] is None
    rid = rec_start(tunde, cid)["recording"]["id"]
    # everyone on the call is told; a second recording cannot start
    banner = poll(zainab, cid)["recording"]
    assert banner["byName"] == "Tunde Ade" and banner["id"] == rid
    assert rec_start(zainab, cid, expect=409)["error"]["code"] == "already_recording"
    assert [n["body"] for n in detail(zainab, cid)["notes"]] == ["Started recording this call. Everyone on the call was shown a recording notice."]
    # only the person recording can add to it; pieces go in order
    assert rec_put(zainab, cid, rid, 0, b"zzz", expect=403)["error"]["code"] == "not_yours"
    rec_put(tunde, cid, rid, 0, b"AAAA")
    assert rec_put(tunde, cid, rid, 2, b"CC", expect=409)["error"]["code"] == "out_of_order"
    rec_put(tunde, cid, rid, 1, b"BBB")
    assert rec_put(tunde, cid, rid, 1, b"BBB")["parts"] == 2                      # a retried piece is not added twice
    assert rec_put(tunde, cid, rid, 2, b"", expect=422)["error"]["code"] == "empty"
    r = tunde.c.post(tunde.url(f"/calls/{cid}/recordings/{rid}/stop"), json={"seconds": 95})
    out = r.json()["recording"]
    assert out["running"] is False and out["size"] == 7 and out["parts"] == 2 and out["seconds"] == 95
    assert poll(zainab, cid)["recording"] is None
    # anyone who can see the call can watch it
    f = zainab.c.get(zainab.url(f"/calls/{cid}/recordings/{rid}/file"))
    assert f.status_code == 200 and f.content == b"AAAABBB" and f.headers["content-type"].startswith("video/webm")
    assert "attachment" in zainab.c.get(zainab.url(f"/calls/{cid}/recordings/{rid}/file?download=1")).headers["content-disposition"]
    # a member cannot delete it, an admin can, and the record keeps who did
    assert zainab.c.delete(zainab.url(f"/calls/{cid}/recordings/{rid}")).status_code == 403
    assert tunde.c.delete(tunde.url(f"/calls/{cid}/recordings/{rid}")).status_code == 403
    assert amina.c.delete(amina.url(f"/calls/{cid}/recordings/{rid}")).status_code == 200
    assert zainab.c.get(zainab.url(f"/calls/{cid}/recordings/{rid}/file")).status_code == 404
    d = detail(zainab, cid)
    assert d["recordings"][0]["deleted"] is True and d["recordings"][0]["deletedBy"] == "Amina Bello"
    assert d["notes"][-1]["body"].startswith("Deleted a recording")
    assert d["call"]["status"] == "live"        # the record of the call is untouched


def test_a_recording_stops_when_the_person_recording_leaves_or_the_call_ends(team):
    amina, tunde = team["amina"], team["tunde"]
    cid = start(amina, roomId=dm(amina, tunde))["call"]["id"]
    join(tunde, cid)
    rid = rec_start(amina, cid)["recording"]["id"]
    rec_put(amina, cid, rid, 0, b"1234")
    amina.c.post(amina.url(f"/calls/{cid}/leave"))
    d = detail(tunde, cid)
    assert d["recordings"][0]["running"] is False and d["call"]["recording"] is None
    assert "stopped" in d["notes"][-1]["body"]
    # a recording nobody stopped still gets closed when the call ends
    cid2 = start(amina, roomId=general(amina))["call"]["id"]
    rid2 = rec_start(amina, cid2)["recording"]["id"]
    amina.c.post(amina.url(f"/calls/{cid2}/end"))
    assert detail(amina, cid2)["recordings"][0]["running"] is False and rid2


def test_recording_can_be_switched_off_and_has_a_size_limit_and_needs_you_on_the_call(team, monkeypatch):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    cid = start(amina, roomId=general(amina))["call"]["id"]
    assert rec_start(zainab, cid, expect=409)["error"]["code"] == "not_on_call"           # watching the list is not being on the call
    s = get_settings()
    monkeypatch.setattr(s, "call_recordings", False)
    assert rec_start(amina, cid, expect=403)["error"]["code"] == "recording_off"
    monkeypatch.setattr(s, "call_recordings", True)
    monkeypatch.setattr(s, "call_recording_max_mb", 1)
    rid = rec_start(amina, cid)["recording"]["id"]
    rec_put(amina, cid, rid, 0, b"x" * 700_000)
    assert rec_put(amina, cid, rid, 1, b"x" * 700_000, expect=413)["error"]["code"] == "recording_full"
    assert rec_put(amina, cid, rid, 1, b"x" * 3_600_000, expect=413)["error"]["code"] in ("piece_too_big", "recording_full")
    out = amina.c.post(amina.url(f"/calls/{cid}/recordings/{rid}/stop"), json={}).json()["recording"]
    assert out["size"] == 700_000 and out["parts"] == 1                                    # what arrived is kept


def test_a_running_recording_cannot_be_deleted_and_a_stranger_cannot_fetch_one(team):
    amina, tunde = team["amina"], team["tunde"]
    cid = start(tunde, roomId=dm(tunde, amina))["call"]["id"]
    rid = rec_start(tunde, cid)["recording"]["id"]
    rec_put(tunde, cid, rid, 0, b"data")
    r = amina.c.delete(amina.url(f"/calls/{cid}/recordings/{rid}"))
    assert r.status_code == 409 and r.json()["error"]["code"] == "still_recording"
    zainab = team["zainab"]
    assert zainab.c.get(zainab.url(f"/calls/{cid}/recordings/{rid}/file")).status_code == 404
    assert zainab.c.delete(zainab.url(f"/calls/{cid}/recordings/{rid}")).status_code == 403


# ------------------------------------------------------------------ switched off, and other workspaces
def test_calls_can_be_switched_off(team, monkeypatch):
    amina, tunde = team["amina"], team["tunde"]
    monkeypatch.setattr(get_settings(), "calls", False)
    assert amina.c.post(amina.url("/calls"), json={"roomId": dm(amina, tunde)}).status_code == 404
    assert amina.c.get(amina.url("/calls")).status_code == 404
    assert amina.snap()["calls"] == {"live": [], "soon": [], "upcoming": []}


def test_another_workspace_cannot_see_or_join_a_call(team, signup):
    amina, tunde = team["amina"], team["tunde"]
    cid = start(amina, roomId=general(amina))["call"]["id"]
    stranger = signup("outsider@example.com", "Ola Stranger")
    assert stranger.c.get(f"/api/w/{amina.wid}/calls/{cid}").status_code in (403, 404)
    assert stranger.c.get(stranger.url(f"/calls/{cid}")).status_code == 404
    assert stranger.snap()["calls"]["live"] == []


# ------------------------------------------------------------------ big calls, raised hands, reactions, chat in the call
def fill(cid, n):
    """Put n more people on the call (only their place on it matters for the limit)."""
    with session_scope() as db:
        now = utcnow()
        for i in range(n):
            db.add(CallPerson(call_id=cid, user_id=f"u_fake{i}", name=f"Guest {i}", invited=False, first_joined_at=now, joined_at=now, last_seen_at=now,
                              seconds=0, joins=1, sid=f"f{i}", state={"mic": True, "cam": False, "hand": False}))


def test_a_call_takes_at_least_ten_people_and_refuses_past_the_limit(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    assert get_settings().call_max_people >= 10
    cid = start(amina, roomId=general(amina))["call"]["id"]
    fill(cid, 10)                                    # 11 on the call with Amina
    j = join(tunde, cid)                              # the 12th
    assert j["call"]["now"] == 12 and len(j["others"]) == 11 and j["call"]["mostPeople"] == 12
    r = join(zainab, cid, expect=409)
    assert r["error"]["code"] == "call_full" and "12" in r["error"]["message"]


def test_raised_hands_keep_their_order_and_the_host_can_lower_one(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    cid = start(amina, roomId=general(amina))["call"]["id"]
    join(tunde, cid, "t"); join(zainab, cid, "z")
    st = lambda a, **kw: a.c.post(a.url(f"/calls/{cid}/state"), json={"mic": True, "cam": False, **kw})  # noqa: E731
    assert st(zainab, hand=True).status_code == 200
    time.sleep(0.01)
    assert st(tunde, hand=True).status_code == 200
    hands = lambda: sorted(((p["state"]["handAt"], p["name"]) for p in poll(amina, cid)["people"] if p["state"].get("hand")))  # noqa: E731
    first = hands()
    assert [n for _, n in first] == ["Zainab Musa", "Tunde Ade"]
    st(zainab, hand=True, mic=False)                  # a second tap on the same raised hand does not send her to the back
    assert hands()[0] == first[0]
    assert zainab.c.post(zainab.url(f"/calls/{cid}/lower-hand"), json={"uid": uid(tunde)}).status_code == 403
    assert amina.c.post(amina.url(f"/calls/{cid}/lower-hand"), json={"uid": uid(tunde)}).status_code == 200
    assert [n for _, n in hands()] == ["Zainab Musa"]
    st(zainab, hand=False)
    assert hands() == []


def test_reactions_reach_the_others_once_and_only_the_offered_emoji_work(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    cid = start(amina, roomId=general(amina))["call"]["id"]
    j = join(tunde, cid)
    assert "👍" in j["reactions"] and j["rmax"] == 0
    send = lambda a, e: a.c.post(a.url(f"/calls/{cid}/react"), json={"emoji": e})  # noqa: E731
    assert send(tunde, "👏").status_code == 200 and send(tunde, "🎉").status_code == 200
    assert send(tunde, "💩").status_code == 422 and send(tunde, "<b>x</b>").status_code == 422
    got = poll(amina, cid, 0)
    # the poll's reaction cursor is its own parameter
    r = amina.c.get(amina.url(f"/calls/{cid}/poll"), params={"after": 0, "rafter": 0}).json()
    assert [(x["by"], x["emoji"]) for x in r["reacts"]] == [(uid(tunde), "👏"), (uid(tunde), "🎉")]
    last = r["reacts"][-1]["id"]
    assert amina.c.get(amina.url(f"/calls/{cid}/poll"), params={"rafter": last}).json()["reacts"] == []
    assert join(zainab, cid, "z")["rmax"] == last          # someone arriving later does not get old reactions replayed
    zainab.c.post(zainab.url(f"/calls/{cid}/leave"))
    assert send(zainab, "👍").status_code == 409            # not on the call
    amina.c.post(amina.url(f"/calls/{cid}/end"))
    with session_scope() as db:
        from aiki.models import CallReaction
        assert db.scalar(select(CallReaction.id).where(CallReaction.call_id == cid)) is None
    assert got["on"] is True


def test_chat_during_a_call_is_live_idempotent_private_to_the_call_and_kept_forever(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    cid = start(amina, roomId=dm(amina, tunde))["call"]["id"]
    join(tunde, cid)
    say = lambda a, body, **kw: a.c.post(a.url(f"/calls/{cid}/messages"), json={"body": body, **kw})  # noqa: E731
    m1 = say(amina, "  Can everyone see the slides?  ", cid="c1").json()["message"]
    assert m1["body"] == "Can everyone see the slides?" and m1["name"] == "Amina Bello" and m1["at"]
    assert say(amina, "Can everyone see the slides?", cid="c1").json()["message"]["id"] == m1["id"]     # a retry is not a second message
    say(tunde, "Yes, clear")
    p = poll(tunde, cid)
    assert [m["body"] for m in p["msgs"]] == ["Can everyone see the slides?", "Yes, clear"]
    r = tunde.c.get(tunde.url(f"/calls/{cid}/poll"), params={"mafter": m1["id"]}).json()
    assert [m["body"] for m in r["msgs"]] == ["Yes, clear"]
    # someone who joins late gets the conversation so far
    assert [m["body"] for m in detail(amina, cid)["messages"]] == ["Can everyone see the slides?", "Yes, clear"]
    # rules
    assert say(amina, "x" * 1001).status_code == 422 and say(amina, "   ").status_code in (422,)
    assert zainab.c.post(zainab.url(f"/calls/{cid}/messages"), json={"body": "hi"}).status_code == 404      # not in this chat
    amina.c.post(amina.url(f"/calls/{cid}/leave"))
    assert say(amina, "late").status_code == 409                                                            # off the call
    tunde.c.post(tunde.url(f"/calls/{cid}/leave"))
    assert say(tunde, "after the call").status_code == 409                                                  # the call is over
    for method in ("delete", "patch", "put"):
        r = getattr(amina.c, method)(amina.url(f"/calls/{cid}/messages/{m1['id']}"), **({} if method == "delete" else {"json": {}}))
        assert r.status_code in (404, 405)
    d = detail(tunde, cid)
    assert [m["body"] for m in d["messages"]] == ["Can everyone see the slides?", "Yes, clear"] and d["call"]["status"] == "ended"


# ------------------------------------------------------------------ screen sharing, and the calendar file
def sharing(a, cid, on, **kw):
    return a.c.post(a.url(f"/calls/{cid}/state"), json={"mic": True, "cam": False, "share": on, **kw})


def notes_of(a, cid):
    return [n["body"] for n in detail(a, cid)["notes"]]


def test_one_person_shares_a_screen_at_a_time_and_the_record_says_who_and_for_how_long(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    cid = start(amina, roomId=general(amina))["call"]["id"]
    join(tunde, cid, "t"); join(zainab, cid, "z")
    assert sharing(tunde, cid, True).status_code == 200
    who = lambda: [p["name"] for p in poll(amina, cid)["people"] if p["state"].get("share")]  # noqa: E731
    assert who() == ["Tunde Ade"]
    assert any("Tunde Ade started sharing their screen" in n for n in notes_of(amina, cid))
    busy = sharing(zainab, cid, True)
    assert busy.status_code == 409 and busy.json()["error"]["code"] == "share_busy" and "Tunde Ade is already sharing" in busy.json()["error"]["message"]
    assert who() == ["Tunde Ade"]
    # ordinary mic / camera / hand changes do not stop a share, and asking again to share is harmless
    assert tunde.c.post(tunde.url(f"/calls/{cid}/state"), json={"mic": False, "cam": True, "hand": True}).status_code == 200
    assert sharing(tunde, cid, True).status_code == 200 and who() == ["Tunde Ade"]
    assert sum("started sharing" in n for n in notes_of(amina, cid)) == 1
    with session_scope() as db:   # it has been going for 3 minutes
        p = db.get(CallPerson, (cid, uid(tunde)))
        p.state = {**p.state, "shareAt": p.state["shareAt"] - 180_000}
    assert sharing(tunde, cid, False).status_code == 200 and who() == []
    assert any("Tunde Ade stopped sharing their screen after 3 min" in n for n in notes_of(amina, cid))
    assert sharing(zainab, cid, True).status_code == 200 and who() == ["Zainab Musa"]


def test_the_host_can_stop_someone_elses_share_and_others_cannot(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    cid = start(amina, roomId=general(amina))["call"]["id"]
    join(tunde, cid, "t"); join(zainab, cid, "z")
    sharing(tunde, cid, True)
    stop = lambda a: a.c.post(a.url(f"/calls/{cid}/stop-share"), json={"uid": uid(tunde)})  # noqa: E731
    assert stop(zainab).status_code == 403 and stop(tunde).status_code == 403   # not the host, not even the sharer: they stop it themselves
    assert [p["name"] for p in poll(zainab, cid)["people"] if p["state"].get("share")] == ["Tunde Ade"]
    assert stop(amina).status_code == 200
    assert [p for p in poll(zainab, cid)["people"] if p["state"].get("share")] == []
    assert any("Tunde Ade stopped sharing their screen" in n and "by Amina Bello" in n for n in notes_of(amina, cid))
    assert stop(amina).status_code == 200   # nothing to stop: harmless


def test_leaving_or_dropping_off_ends_the_share_and_coming_back_does_not_bring_it_back(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    cid = start(amina, roomId=general(amina))["call"]["id"]
    join(tunde, cid, "t"); join(zainab, cid, "z")
    sharing(tunde, cid, True)
    assert tunde.c.post(tunde.url(f"/calls/{cid}/leave")).status_code == 200
    assert [p for p in poll(amina, cid)["people"] if p["state"].get("share")] == []
    assert any("Tunde Ade stopped sharing their screen" in n and "when they left" in n for n in notes_of(amina, cid))
    assert sharing(zainab, cid, True).status_code == 200   # the screen is free again straight away
    stale(cid, zainab)                                      # her browser dies mid-share
    poll(amina, cid)
    assert any("Zainab Musa stopped sharing their screen" in n for n in notes_of(amina, cid))
    join(tunde, cid, "t2")
    assert [p for p in poll(amina, cid)["people"] if p["state"].get("share")] == []
    me = join(tunde, cid, "t3")   # joining a call where someone shares: they are told at once
    sharing(amina, cid, True)
    assert any((p["state"] or {}).get("share") for p in join(zainab, cid, "z2")["others"])


def test_sharing_needs_you_on_a_running_call_and_the_end_of_the_call_ends_it(team):
    amina, tunde = team["amina"], team["tunde"]
    cid = start(amina, roomId=dm(amina, tunde))["call"]["id"]
    assert sharing(tunde, cid, True).status_code == 200   # not on the call: nothing happens
    assert [p for p in poll(amina, cid)["people"] if p["state"].get("share")] == []
    join(tunde, cid, "t")
    sharing(tunde, cid, True)
    assert amina.c.post(amina.url(f"/calls/{cid}/end")).status_code == 200
    d = detail(amina, cid)
    assert d["call"]["status"] == "ended" and any("Tunde Ade stopped sharing their screen" in n["body"] for n in d["notes"])
    assert sharing(tunde, cid, True).status_code in (200, 404, 409)


def test_a_meeting_has_a_calendar_file_only_people_who_can_see_it_can_download(team, monkeypatch):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    monkeypatch.setattr(get_settings(), "base_url", "https://aiki.example.com")
    when_ms = int((utcnow() + timedelta(days=2)).timestamp() * 1000) // 60000 * 60000
    r = amina.c.post(amina.url("/calls"), json={"title": "Weekly sync, with; commas", "agenda": "1. Stock\n2. Rota", "people": [uid(tunde)], "scheduledFor": when_ms})
    assert r.status_code == 200, r.text
    cid = r.json()["call"]["id"]
    f = amina.c.get(amina.url(f"/calls/{cid}/calendar.ics"))
    assert f.status_code == 200 and f.headers["content-type"].startswith("text/calendar") and "attachment" in f.headers["content-disposition"]
    t = f.text
    assert t.startswith("BEGIN:VCALENDAR\r\n") and t.endswith("END:VCALENDAR\r\n") and "BEGIN:VEVENT" in t and f"UID:{cid}@aiki" in t
    assert "SUMMARY:Weekly sync\\, with\\; commas" in t and "STATUS:CONFIRMED" in t
    start_at = datetime.fromtimestamp(when_ms / 1000, timezone.utc)
    assert "DTSTART:" + start_at.strftime("%Y%m%dT%H%M%SZ") in t and "DTEND:" + (start_at + timedelta(minutes=30)).strftime("%Y%m%dT%H%M%SZ") in t
    unfolded = t.replace("\r\n ", "")
    assert f"https://aiki.example.com/?app=1#/call/{cid}" in unfolded and "1. Stock\\n2. Rota" in unfolded
    assert all(len(line.encode()) <= 75 for line in t.split("\r\n"))
    assert tunde.c.get(tunde.url(f"/calls/{cid}/calendar.ics")).status_code == 200
    assert zainab.c.get(zainab.url(f"/calls/{cid}/calendar.ics")).status_code == 404   # not invited, not visible
    assert amina.c.post(amina.url(f"/calls/{cid}/cancel")).status_code == 200
    assert "STATUS:CANCELLED" in amina.c.get(amina.url(f"/calls/{cid}/calendar.ics")).text


# ------------------------------------------------------------------ a locked phone stays on the call
def test_someone_who_steps_away_stays_on_the_call_and_comes_back_without_a_new_join(team):
    amina, tunde = team["amina"], team["tunde"]
    cid = start(amina, people=[uid(tunde)])["call"]["id"]
    join(amina, cid, "a1"); join(tunde, cid, "t1")
    # an ordinary silent person is gone after half a minute...
    stale(cid, tunde, 60)
    assert not next(p for p in poll(amina, cid)["people"] if p["uid"] == uid(tunde))["present"]
    join(tunde, cid, "t2")
    # ...but one whose phone said it was stepping away is still there, shown as away
    assert tunde.c.post(tunde.url(f"/calls/{cid}/away")).status_code == 200
    stale(cid, tunde, 300)
    p = next(p for p in poll(amina, cid)["people"] if p["uid"] == uid(tunde))
    assert p["present"] and p["state"].get("away")
    assert poll(amina, cid)["status"] == "live"
    # coming back: the next poll clears "away" and they carry on, with no new join
    time.sleep(3.2)                                     # a poll sent just before the page went away may arrive late and is ignored for 3 seconds
    r = poll(tunde, cid)
    assert r["on"] is True
    p = next(p for p in poll(amina, cid)["people"] if p["uid"] == uid(tunde))
    assert p["present"] and not p["state"].get("away")


def test_away_runs_out_after_half_an_hour_when_nobody_is_connected_to_them(team):
    amina, tunde = team["amina"], team["tunde"]
    cid = start(amina, people=[uid(tunde)])["call"]["id"]
    join(amina, cid, "a1"); join(tunde, cid, "t1")
    tunde.c.post(tunde.url(f"/calls/{cid}/away"))
    stale(cid, tunde, 1700)
    assert next(p for p in poll(amina, cid)["people"] if p["uid"] == uid(tunde))["present"]   # still inside the half hour
    stale(cid, tunde, 2000)
    assert not next(p for p in poll(amina, cid)["people"] if p["uid"] == uid(tunde))["present"]


def test_a_page_in_the_background_that_keeps_polling_stays_marked_away(team):
    amina, tunde = team["amina"], team["tunde"]
    cid = start(amina, people=[uid(tunde)])["call"]["id"]
    join(amina, cid, "a1"); join(tunde, cid, "t1")
    r = tunde.c.get(tunde.url(f"/calls/{cid}/poll"), params={"away": 1})
    assert r.status_code == 200
    time.sleep(3.2)
    tunde.c.get(tunde.url(f"/calls/{cid}/poll"), params={"away": 1})
    p = next(p for p in poll(amina, cid)["people"] if p["uid"] == uid(tunde))
    assert p["state"].get("away")


def test_a_call_with_only_an_away_person_left_does_not_end(team):
    amina, tunde = team["amina"], team["tunde"]
    cid = start(amina, people=[uid(tunde)])["call"]["id"]
    join(amina, cid, "a1"); join(tunde, cid, "t1")
    amina.c.post(amina.url(f"/calls/{cid}/away"))
    stale(cid, amina, 400)
    assert poll(tunde, cid)["status"] == "live"


def test_leaving_on_purpose_is_immediate_even_when_away(team):
    amina, tunde = team["amina"], team["tunde"]
    cid = start(amina, people=[uid(tunde)])["call"]["id"]
    join(amina, cid, "a1"); join(tunde, cid, "t1")
    tunde.c.post(tunde.url(f"/calls/{cid}/away"))
    assert tunde.c.post(tunde.url(f"/calls/{cid}/leave")).status_code == 200
    assert not next(p for p in poll(amina, cid)["people"] if p["uid"] == uid(tunde))["present"]


def test_someone_others_are_still_connected_to_stays_on_the_call_however_long_their_page_is_silent(team):
    amina, tunde = team["amina"], team["tunde"]
    cid = start(amina, people=[uid(tunde)])["call"]["id"]
    join(amina, cid, "a1"); join(tunde, cid, "t1")
    tunde.c.post(tunde.url(f"/calls/{cid}/away"))
    for age in (900, 3000, 7200):
        # Tunde's locked phone says nothing for this long, but Amina's browser reports that sound still flows between them
        stale(cid, tunde, age)
        r = amina.c.get(amina.url(f"/calls/{cid}/poll"), params={"link": uid(tunde)})
        p = next(p for p in r.json()["people"] if p["uid"] == uid(tunde))
        assert p["present"] and p["state"].get("away"), age
    # without anyone vouching, the same silence does run out
    stale(cid, tunde, 7200)
    p = next(p for p in poll(amina, cid)["people"] if p["uid"] == uid(tunde))
    assert not p["present"]


def test_vouching_never_brings_back_someone_who_left_or_was_removed_and_cannot_be_faked_for_strangers(team):
    amina, tunde = team["amina"], team["tunde"]
    cid = start(amina, people=[uid(tunde)])["call"]["id"]
    join(amina, cid, "a1"); join(tunde, cid, "t1")
    assert tunde.c.post(tunde.url(f"/calls/{cid}/leave")).status_code == 200
    stale(cid, tunde, 60)
    r = amina.c.get(amina.url(f"/calls/{cid}/poll"), params={"link": f"{uid(tunde)},u_nobody,{uid(amina)}"})
    p = next(p for p in r.json()["people"] if p["uid"] == uid(tunde))
    assert not p["present"]                                   # leaving is final
    assert r.json()["status"] == "live"


def test_vouching_is_throttled_so_a_busy_call_does_not_write_on_every_poll(team):
    amina, tunde = team["amina"], team["tunde"]
    cid = start(amina, people=[uid(tunde)])["call"]["id"]
    join(amina, cid, "a1"); join(tunde, cid, "t1")
    from aiki.models import CallPerson
    with session_scope() as db:
        before = db.get(CallPerson, (cid, uid(tunde))).last_seen_at
    for _ in range(3):
        amina.c.get(amina.url(f"/calls/{cid}/poll"), params={"link": uid(tunde)})
    with session_scope() as db:
        assert db.get(CallPerson, (cid, uid(tunde))).last_seen_at == before   # fresh enough: nothing was written


# ------------------------------------------------------------------ Cloudflare relay logins
CF_ANSWER = {"iceServers": [{"urls": ["stun:stun.cloudflare.com:3478"]},
                            {"urls": ["turn:turn.cloudflare.com:3478?transport=udp", "turns:turn.cloudflare.com:443?transport=tcp"], "username": "cf-user", "credential": "cf-pass"}]}


class _Resp:
    def __init__(self, data, code=201): self.data, self.code = data, code
    def raise_for_status(self):
        if self.code >= 400: raise RuntimeError("bad status")
    def json(self): return self.data


def test_cloudflare_relay_logins_are_fetched_by_the_server_cached_and_never_leak_the_secret(team, monkeypatch):
    from aiki.services import calls as svc
    amina, tunde = team["amina"], team["tunde"]
    s = get_settings()
    monkeypatch.setattr(s, "call_cloudflare_turn_key_id", "key123")
    monkeypatch.setattr(s, "call_cloudflare_turn_secret", "cf-secret-token")
    monkeypatch.setitem(svc._CF, "servers", None); monkeypatch.setitem(svc._CF, "at", 0.0); monkeypatch.setitem(svc._CF, "retry", 0.0)
    seen = []
    def fake_post(url, headers=None, json=None, timeout=None):
        seen.append((url, headers, json)); return _Resp(CF_ANSWER)
    monkeypatch.setattr(svc.httpx, "post", fake_post)
    rid = dm(amina, tunde)
    out = start(amina, roomId=rid)
    relay = [x for x in out["ice"] if x.get("username")][0]
    assert relay["username"] == "cf-user" and relay["credential"] == "cf-pass" and "turn:turn.cloudflare.com:3478?transport=udp" in relay["urls"]
    assert out["options"]["relay"] is True and "cf-secret-token" not in json.dumps(out) and "key123" not in json.dumps(out)
    assert seen[0][0].endswith("/v1/turn/keys/key123/credentials/generate-ice-servers") and seen[0][1]["Authorization"] == "Bearer cf-secret-token" and seen[0][2] == {"ttl": 86400}
    # one login serves everyone for hours: starting another call does not ask Cloudflare again
    amina.c.post(amina.url(f"/calls/{out['call']['id']}/end"))
    start(amina, roomId=rid)
    assert len(seen) == 1


def test_when_cloudflare_cannot_be_reached_the_other_relay_is_used_and_it_is_not_hammered(team, monkeypatch):
    from aiki.services import calls as svc
    amina, tunde = team["amina"], team["tunde"]
    s = get_settings()
    monkeypatch.setattr(s, "call_cloudflare_turn_key_id", "key123")
    monkeypatch.setattr(s, "call_cloudflare_turn_secret", "cf-secret-token")
    monkeypatch.setattr(s, "call_turn_urls", "turn:relay.example.com:3478")
    monkeypatch.setattr(s, "call_turn_username", "u"); monkeypatch.setattr(s, "call_turn_credential", "p")
    monkeypatch.setitem(svc._CF, "servers", None); monkeypatch.setitem(svc._CF, "at", 0.0); monkeypatch.setitem(svc._CF, "retry", 0.0)
    n = []
    def down(*a, **k):
        n.append(1); raise svc.httpx.ConnectError("no route")
    monkeypatch.setattr(svc.httpx, "post", down)
    rid = dm(amina, tunde)
    out = start(amina, roomId=rid)
    relay = [x for x in out["ice"] if x.get("username")][0]
    assert relay["urls"] == ["turn:relay.example.com:3478"] and relay["username"] == "u"
    amina.c.post(amina.url(f"/calls/{out['call']['id']}/end"))
    start(amina, roomId=rid)
    assert len(n) == 1                                   # it waits a minute before trying again
    # an answer with no login in it counts as a failure too
    monkeypatch.setitem(svc._CF, "retry", 0.0)
    monkeypatch.setattr(svc.httpx, "post", lambda *a, **k: _Resp({"iceServers": [{"urls": ["stun:stun.cloudflare.com:3478"]}]}))
    assert svc.cloudflare_ice() == []


def test_cloudflare_alone_counts_as_a_relay_on_the_privacy_page(client, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "call_cloudflare_turn_key_id", "key123")
    monkeypatch.setattr(s, "call_cloudflare_turn_secret", "cf-secret-token")
    assert "relay server is needed" in client.get("/privacy").text
