"""Assigned work: review before it is fully done, scores and streaks, penalties, attachments and policies."""
import io
import zipfile

import pytest
from helpers import set_plan, todo

from aiki.services import scoring, store

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40


def docx_bytes():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("word/document.xml", "<w:document/>")
    return b.getvalue()


@pytest.fixture
def team(me, signup):
    """Amina owns the workspace; Tunde is a member; Zainab is a second member."""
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


def give(team, id="t_job", to="tunde", due=None, **kw):
    """Amina gives a to-do to someone."""
    me = team["amina"]
    d = todo(id, "Count the stock", key="AK-100", assignee={"type": "person", "id": uid(team[to])}, due=due, **kw)
    r = me.push([{"k": "todo", "id": id, "create": d}])
    assert not r["rejected"], r
    return id


def get(a, id):
    return next(t for t in a.snap()["todos"] if t["id"] == id)


def review(a, id, **body):
    return a.c.post(a.url(f"/todos/{id}/review"), json=body)


def score(a, who="me"):
    return next((s for s in a.snap()["scores"] if s["id"] == who), None)


def set_rules(me, **rules):
    r = me.c.put(me.url("/rules"), json={"rules": rules})
    assert r.status_code == 200, r.text
    return r.json()["rules"]


# ------------------------------------------------------------------ editing without marking done
def test_assignee_can_edit_and_work_without_marking_done(team):
    give(team)
    tunde = team["tunde"]
    t = get(tunde, "t_job")
    assert t["assignedBy"]["id"] == uid(team["amina"])
    r = tunde.push([{"k": "todo", "id": "t_job", "set": {"title": "Count the stock in the store", "desc": "Aisle 3 first", "priority": "high", "status": "progress"},
                     "app": {"comments": [{"who": {"type": "person", "id": "me"}, "text": "Started", "at": 5}]}}])
    assert not r["rejected"]
    t = get(tunde, "t_job")
    assert t["title"].endswith("in the store") and t["status"] == "progress" and t["priority"] == "high" and len(t["comments"]) == 1


def test_assignee_cannot_mark_done_or_dodge_the_review(team):
    give(team)
    tunde = team["tunde"]
    r = tunde.push([{"k": "todo", "id": "t_job", "set": {"status": "done"}}])
    assert r["rejected"][0]["code"] == "review_needed"
    assert get(tunde, "t_job")["status"] == "todo"
    for change in ({"assignee": {"type": "person", "id": uid(team["zainab"])}}, {"assignee": None}, {"due": "2031-01-01"}, {"status": "cancelled"}):
        r = tunde.push([{"k": "todo", "id": "t_job", "set": change}])
        assert r["rejected"][0]["code"] == "forbidden", change
    assert tunde.push([{"k": "todo", "id": "t_job", "del": True}])["rejected"][0]["code"] == "forbidden"
    # the server fields cannot be written by hand
    tunde.push([{"k": "todo", "id": "t_job", "set": {"review": {"stars": 5}, "assignedBy": None, "penLate": True}}])
    t = get(tunde, "t_job")
    assert "review" not in t and t["assignedBy"]["id"] == uid(team["amina"])


def test_assigner_can_still_edit_and_reassign(team):
    give(team)
    amina = team["amina"]
    r = amina.push([{"k": "todo", "id": "t_job", "set": {"due": "2031-01-01", "title": "Count it all"}}])
    assert not r["rejected"]
    r = amina.push([{"k": "todo", "id": "t_job", "set": {"assignee": {"type": "person", "id": uid(team["zainab"])}}}])
    assert not r["rejected"]
    assert get(team["zainab"], "t_job")["assignedBy"]["id"] == uid(amina)


def test_your_own_and_unassigned_todos_need_no_review(team):
    tunde = team["tunde"]
    tunde.push([{"k": "todo", "id": "t_own", "create": todo("t_own", assignee={"type": "person", "id": "me"})},
                {"k": "todo", "id": "t_none", "create": todo("t_none", assignee=None)}])
    r = tunde.push([{"k": "todo", "id": "t_own", "set": {"status": "done"}}, {"k": "todo", "id": "t_none", "set": {"status": "done"}}])
    assert not r["rejected"]
    assert score(tunde)["points"] == 0 and score(tunde)["streak"] == 0


def test_creating_an_assigned_todo_as_done_is_not_allowed_to_skip_review(team):
    give(team, id="t_x", status="done")
    assert get(team["tunde"], "t_x")["status"] == "todo"


# ------------------------------------------------------------------ the review
def test_hand_in_review_and_streak(team):
    give(team)
    amina, tunde = team["amina"], team["tunde"]
    assert review(amina, "t_job", stars=5).status_code == 409  # not handed in yet
    assert not tunde.push([{"k": "todo", "id": "t_job", "set": {"status": "review"}}])["rejected"]
    t = get(tunde, "t_job")
    assert t["status"] == "review" and t["submittedAt"]
    # Amina was told
    assert any("review" in i["title"].lower() for i in amina.snap()["inbox"])
    # the person doing the work cannot review it, and neither can another member
    assert review(tunde, "t_job", stars=5).status_code == 403
    assert review(team["zainab"], "t_job", stars=5).status_code == 403
    assert review(amina, "t_job").status_code == 422  # needs a rating
    r = review(amina, "t_job", stars=4, comment="Neat work")
    assert r.status_code == 200, r.text
    t = r.json()["todo"]["data"]
    assert t["status"] == "done" and t["review"]["stars"] == 4 and t["review"]["by"] == "me" and t["review"]["comment"] == "Neat work"
    s = score(tunde)
    assert (s["points"], s["streak"], s["best"]) == (4, 1, 1)
    # a second review is not possible, and a fully-done to-do is closed
    assert review(amina, "t_job", stars=1, comment="x").status_code == 409
    assert tunde.push([{"k": "todo", "id": "t_job", "set": {"status": "todo"}}])["rejected"][0]["code"] == "forbidden"
    assert amina.push([{"k": "todo", "id": "t_job", "set": {"status": "todo"}}])["rejected"][0]["code"] == "forbidden"
    # both sides can see the record; a bystander cannot
    assert [e["reason"] for e in tunde.snap()["ledger"]] == ["on_time"]
    assert [e["reason"] for e in amina.snap()["ledger"]] == ["on_time"]
    assert team["zainab"].snap()["ledger"] == []
    # and a second good job takes the streak to 2
    give(team, id="t_two")
    team["tunde"].push([{"k": "todo", "id": "t_two", "set": {"status": "review"}}])
    review(amina, "t_two", stars=3)
    assert (score(tunde)["points"], score(tunde)["streak"]) == (7, 2)


def test_low_rating_needs_a_comment_and_ends_the_streak(team):
    amina, tunde = team["amina"], team["tunde"]
    give(team)
    tunde.push([{"k": "todo", "id": "t_job", "set": {"status": "review"}}])
    assert review(amina, "t_job", stars=2).status_code == 422
    assert review(amina, "t_job", stars=2, comment="Half the shelves were missed").status_code == 200
    s = score(tunde)
    assert (s["points"], s["streak"], s["naira"]) == (0, 0, 0)
    led = tunde.snap()["ledger"]
    assert [e["reason"] for e in led] == ["low"] and led[0]["kind"] == "miss"  # rules are off: the streak ends, no amount


def test_penalty_rules_apply_points_and_naira_on_both_sides(team):
    amina, tunde = team["amina"], team["tunde"]
    set_rules(amina, low={"on": True, "points": 3, "naira": 2000})
    give(team, id="t_a")
    tunde.push([{"k": "todo", "id": "t_a", "set": {"status": "review"}}])
    review(amina, "t_a", stars=5)
    assert (score(tunde)["points"], score(tunde)["streak"]) == (5, 1)
    give(team, id="t_b")
    tunde.push([{"k": "todo", "id": "t_b", "set": {"status": "review"}}])
    assert review(amina, "t_b", stars=1, comment="Not what I asked for").status_code == 200
    s = score(tunde)
    assert (s["points"], s["streak"], s["best"], s["naira"]) == (2, 0, 1, 2000)
    for who in (amina, tunde):
        pen = [e for e in who.snap()["ledger"] if e["kind"] == "penalty"][0]
        assert (pen["points"], pen["naira"], pen["reason"]) == (3, 2000, "low")
    assert any("₦2,000" in i["thread"][0]["text"] for i in tunde.snap()["inbox"])
    assert any("₦2,000" in i["thread"][0]["text"] for i in amina.snap()["inbox"])
    # an admin can waive it: points and naira come back, the streak does not
    ev = [e for e in amina.snap()["ledger"] if e["kind"] == "penalty"][0]
    assert tunde.c.post(tunde.url(f"/ledger/{ev['id']}/waive")).status_code == 403
    assert amina.c.post(amina.url(f"/ledger/{ev['id']}/waive")).status_code == 200
    s = score(tunde)
    assert (s["points"], s["streak"], s["naira"]) == (5, 0, 0)
    assert amina.c.post(amina.url(f"/ledger/{ev['id']}/waive")).status_code == 409


def test_a_penalty_never_takes_more_points_than_they_have_and_a_waiver_gives_back_only_that(team):
    amina, tunde = team["amina"], team["tunde"]
    set_rules(amina, low={"on": True, "points": 10, "naira": 500})
    give(team, id="t_a")
    tunde.push([{"k": "todo", "id": "t_a", "set": {"status": "review"}}])
    review(amina, "t_a", stars=4)
    assert score(tunde)["points"] == 4
    give(team, id="t_b")
    tunde.push([{"k": "todo", "id": "t_b", "set": {"status": "review"}}])
    review(amina, "t_b", stars=1, comment="Redo it")
    assert (score(tunde)["points"], score(tunde)["naira"]) == (0, 500)
    pen = [e for e in tunde.snap()["ledger"] if e["kind"] == "penalty"][0]
    assert pen["points"] == 4 and pen["naira"] == 500 and "only 4" in pen["note"]
    assert amina.c.post(amina.url(f"/ledger/{pen['id']}/waive")).status_code == 200
    assert (score(tunde)["points"], score(tunde)["naira"]) == (4, 0)  # exactly what was taken, not the rule's 10


def test_rework_sends_it_back(team):
    amina, tunde = team["amina"], team["tunde"]
    give(team)
    tunde.push([{"k": "todo", "id": "t_job", "set": {"status": "review"}}])
    assert review(amina, "t_job", decision="rework").status_code == 422
    r = review(amina, "t_job", decision="rework", comment="Add the cold room")
    assert r.status_code == 200
    t = get(tunde, "t_job")
    assert t["status"] == "progress" and "submittedAt" not in t and t["reworks"] == 1
    assert t["comments"][-1]["text"].startswith("Sent back: Add the cold room")
    assert tunde.snap()["ledger"] == []  # the rework rule is off, so nothing is recorded
    set_rules(amina, rework={"on": True, "points": 2, "naira": 0})
    tunde.push([{"k": "todo", "id": "t_job", "set": {"status": "review"}}])
    review(amina, "t_job", decision="rework", comment="Still missing")
    assert [e["reason"] for e in tunde.snap()["ledger"]] == ["rework"]


def test_admin_can_review_when_the_assigner_has_left(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    # Zainab (a member) gives Tunde the work, then leaves
    zainab.push([{"k": "todo", "id": "t_z", "create": todo("t_z", assignee={"type": "person", "id": uid(tunde)})}])
    tunde.push([{"k": "todo", "id": "t_z", "set": {"status": "review"}}])
    assert review(amina, "t_z", stars=5).status_code == 403  # the owner is not the assigner while Zainab is still here
    assert zainab.c.delete(zainab.url(f"/members/{uid(zainab)}")).status_code == 200
    assert review(amina, "t_z", stars=5).status_code == 200


# ------------------------------------------------------------------ deadlines
def test_missed_deadline_is_recorded_once_for_both_sides(team):
    amina, tunde = team["amina"], team["tunde"]
    set_rules(amina, late={"on": True, "points": 4, "naira": 1500})
    give(team, id="t_a")
    tunde.push([{"k": "todo", "id": "t_a", "set": {"status": "review"}}])
    review(amina, "t_a", stars=5)  # a streak of 1 first
    give(team, id="t_late", due="2020-01-01")
    assert scoring.run_deadlines() == 1
    assert scoring.run_deadlines() == 0
    s = score(tunde)
    assert (s["points"], s["streak"], s["best"], s["naira"]) == (1, 0, 1, 1500)
    assert get(tunde, "t_late")["penLate"] is True
    for who in (amina, tunde):
        e = [x for x in who.snap()["ledger"] if x["reason"] == "late"]
        assert len(e) == 1 and e[0]["points"] == 4 and e[0]["naira"] == 1500 and e[0]["ref"]["id"] == "t_late"
    # handing it in late does not earn anything, and is not penalised twice
    tunde.push([{"k": "todo", "id": "t_late", "set": {"status": "review"}}])
    review(amina, "t_late", stars=5)
    s = score(tunde)
    assert (s["points"], s["streak"]) == (1, 0)
    assert len([x for x in tunde.snap()["ledger"] if x["reason"] == "late"]) == 1


def test_handed_in_before_the_deadline_is_not_penalised(team):
    amina, tunde = team["amina"], team["tunde"]
    give(team, id="t_ok", due="2020-01-01")
    tunde.push([{"k": "todo", "id": "t_ok", "set": {"status": "review"}}])  # handing in stops the clock for the scheduler...
    assert scoring.run_deadlines() == 0
    # ...but the review still sees that it was handed in after the day ended
    review(amina, "t_ok", stars=5)
    assert [e["reason"] for e in tunde.snap()["ledger"]] == ["late"]


def test_deadline_not_reached_does_nothing_and_unassigned_never_late(team):
    tunde = team["tunde"]
    give(team, id="t_future", due="2099-01-01")
    tunde.push([{"k": "todo", "id": "t_own", "create": todo("t_own", due="2020-01-01", assignee={"type": "person", "id": "me"})}])
    assert scoring.run_deadlines() == 0
    assert tunde.snap()["ledger"] == []


def test_moving_the_deadline_clears_the_clock(team):
    amina, tunde = team["amina"], team["tunde"]
    give(team, id="t_m", due="2020-01-01")
    amina.push([{"k": "todo", "id": "t_m", "set": {"due": "2099-01-01"}}])
    assert scoring.run_deadlines() == 0


def test_tick_runs_deadlines(team):
    give(team, id="t_late", due="2020-01-01")
    from aiki.services import scheduler
    assert scheduler.tick()["deadlines"] == 1


# ------------------------------------------------------------------ rules
def test_rules_are_for_admins_and_checked(team):
    amina, tunde = team["amina"], team["tunde"]
    assert tunde.c.put(tunde.url("/rules"), json={"rules": {"late": {"on": True, "points": 5, "naira": 0}}}).status_code == 403
    assert amina.c.put(amina.url("/rules"), json={"rules": {"late": {"on": True, "points": -1, "naira": 0}}}).status_code == 422
    assert amina.c.put(amina.url("/rules"), json={"rules": {"late": {"on": True, "points": 5, "naira": "lots"}}}).status_code == 422
    assert amina.c.put(amina.url("/rules"), json={"rules": {"goodStars": 9}}).status_code == 422
    r = set_rules(amina, late={"on": True, "points": 7, "naira": 500}, goodStars=4)
    assert r["late"] == {"on": True, "points": 7, "naira": 500} and r["goodStars"] == 4 and r["low"]["on"] is False
    # everyone can read the rules that apply to them
    assert tunde.snap()["rules"]["late"]["naira"] == 500
    # with "done well" at 4 stars, 3 stars counts as not done well
    give(team)
    tunde.push([{"k": "todo", "id": "t_job", "set": {"status": "review"}}])
    assert review(amina, "t_job", stars=3).status_code == 422  # needs a comment
    review(amina, "t_job", stars=3, comment="Okay but late in the day")
    assert [e["reason"] for e in tunde.snap()["ledger"]] == ["low"]


def test_scores_are_private_to_each_person_but_admins_see_all(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    give(team)
    tunde.push([{"k": "todo", "id": "t_job", "set": {"status": "review"}}])
    review(amina, "t_job", stars=5)
    assert [s["id"] for s in tunde.snap()["scores"]] == ["me"]
    assert [s["id"] for s in zainab.snap()["scores"]] == ["me"] and score(zainab)["points"] == 0
    ids = {s["id"] for s in amina.snap()["scores"]}
    assert ids == {"me", uid(tunde), uid(zainab)}
    assert next(s for s in amina.snap()["scores"] if s["id"] == uid(tunde))["points"] == 5


# ------------------------------------------------------------------ attachments
def attach(a, todo_id, name="photo.png", data=PNG, **form):
    return a.c.post(a.url("/files"), files={"file": (name, data)}, data={"todo": todo_id, **form})


def test_both_sides_attach_every_allowed_kind_and_see_each_others_files(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    give(team)
    cases = [("a.png", PNG), ("b.pdf", b"%PDF-1.4 test"), ("c.csv", b"a,b\n1,2\n"), ("d.xlsx", docx_bytes()), ("e.docx", docx_bytes()),
             ("f.xls", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"0" * 20), ("g.doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"0" * 20), ("h.jpg", b"\xff\xd8\xff" + b"0" * 20)]
    for i, (name, data) in enumerate(cases):
        who = amina if i % 2 else tunde
        r = attach(who, "t_job", name, data)
        assert r.status_code == 200, (name, r.text)
        f = r.json()["file"]["data"]
        assert f["todo"] == "t_job" and f["vis"] == "shared" and f["folder"] is None
    for who in (amina, tunde):
        files = [f for f in who.snap()["files"] if f.get("todo") == "t_job"]
        assert len(files) == len(cases)
    assert [f for f in zainab.snap()["files"] if f.get("todo") == "t_job"] == []  # not on this to-do, so its files are not hers either
    fid = next(f["id"] for f in tunde.snap()["files"] if f["name"] == "c.csv")
    assert amina.c.get(amina.url(f"/files/{fid}/content")).text.startswith("a,b")
    assert zainab.c.get(zainab.url(f"/files/{fid}/content")).status_code == 404


def test_attachment_checks(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    give(team)
    assert attach(tunde, "t_job", "run.exe", b"MZ").status_code == 415
    assert attach(tunde, "t_job", "notes.txt", b"hello").status_code == 415
    assert attach(tunde, "t_job", "fake.docx", b"this is not a word file").status_code == 415
    assert attach(tunde, "t_job", "fake.png", b"nope").status_code == 415
    assert attach(zainab, "t_job").status_code == 403  # not on this to-do
    assert attach(tunde, "t_missing").status_code == 404
    assert attach(amina, "t_job", vis="private").json()["file"]["data"]["vis"] == "shared"  # always shared with the to-do's people


def test_attachments_cannot_be_forged_through_sync_and_go_with_the_todo(team):
    amina, tunde = team["amina"], team["tunde"]
    give(team)
    fid = attach(tunde, "t_job").json()["file"]["id"]
    # linking an ordinary file to a to-do by hand does not work
    plain = tunde.c.post(tunde.url("/files"), files={"file": ("p.png", PNG)}).json()["file"]["id"]
    tunde.push([{"k": "file", "id": plain, "set": {"todo": "t_job"}}])
    assert "todo" not in next(f for f in tunde.snap()["files"] if f["id"] == plain)
    # the other person cannot delete my attachment unless they are an admin; Amina is the owner so she can
    assert tunde.push([{"k": "file", "id": fid, "set": {"name": "mine.png"}}])["applied"]
    amina.push([{"k": "todo", "id": "t_job", "del": True}])
    assert [f for f in amina.snap()["files"] if f.get("todo")] == []
    assert tunde.c.get(tunde.url(f"/files/{fid}/content")).status_code == 404


def test_big_attachment_in_pieces(team, monkeypatch):
    from aiki.config import get_settings
    monkeypatch.setattr(get_settings(), "upload_chunk_mb", 0.00002)  # about 20 bytes a piece
    tunde = team["tunde"]
    give(team)
    data = b"%PDF-1.4 " + b"x" * 100
    r = tunde.c.post(tunde.url("/files/uploads"), json={"name": "big.pdf", "size": len(data), "todo": "t_job"})
    assert r.status_code == 200, r.text
    j = r.json()
    cs = j["chunkSize"]
    for n in range(j["chunks"]):
        assert tunde.c.put(tunde.url(f"/files/uploads/{j['upload']}/{n}"), content=data[n * cs:(n + 1) * cs]).status_code == 200
    done = tunde.c.post(tunde.url(f"/files/uploads/{j['upload']}/complete"))
    assert done.status_code == 200 and done.json()["file"]["data"]["todo"] == "t_job"
    assert tunde.c.post(tunde.url("/files/uploads"), json={"name": "big.exe", "size": 5, "todo": "t_job"}).status_code == 415
    assert team["zainab"].c.post(team["zainab"].url("/files/uploads"), json={"name": "x.pdf", "size": 5, "todo": "t_job"}).status_code == 403


# ------------------------------------------------------------------ policies
def publish(me, title="Staff conduct policy", due=None, **kw):
    r = me.c.post(me.url("/files"), files={"file": ("policy.pdf", b"%PDF-1.4 policy")}, data={"policy": "1"})
    assert r.status_code == 200, r.text
    fid = r.json()["file"]["id"]
    d = {"title": title, "desc": "Read it all", "fileId": fid, "due": due}
    d.update(kw)
    r = me.push([{"k": "policy", "id": "p_one", "create": d}])
    assert not r["rejected"], r
    return "p_one", fid


def test_only_admins_publish_policies(team):
    tunde = team["tunde"]
    assert attach(tunde, "x", "p.pdf", b"%PDF").status_code == 404
    assert tunde.c.post(tunde.url("/files"), files={"file": ("p.pdf", b"%PDF-1.4")}, data={"policy": "1"}).status_code == 403
    r = tunde.push([{"k": "policy", "id": "p_x", "create": {"title": "Mine"}}])
    assert r["rejected"][0]["code"] == "forbidden"
    amina = team["amina"]
    assert amina.push([{"k": "policy", "id": "p_bad", "create": {"title": "  "}}])["rejected"][0]["code"] == "bad_data"
    assert amina.push([{"k": "policy", "id": "p_bad", "create": {"title": "X", "fileId": "f_nope"}}])["rejected"][0]["code"] == "bad_data"
    assert amina.push([{"k": "policy", "id": "p_bad", "create": {"title": "X", "due": "tomorrow"}}])["rejected"][0]["code"] == "bad_data"


def test_policy_is_seen_by_everyone_and_agreement_earns_a_streak_step(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    pid, fid = publish(amina, due="2099-01-01")
    for who in (tunde, zainab):
        p = who.snap()["policies"][0]
        assert p["title"] == "Staff conduct policy" and p["ver"] == 1 and p["by"] != "me"
        assert who.c.get(who.url(f"/files/{fid}/content")).status_code == 200
        assert who.snap()["policyAcks"][pid]["mine"] is None and "agreed" not in who.snap()["policyAcks"][pid]
    assert tunde.c.post(tunde.url(f"/policies/{pid}/agree")).json() == {"ok": True, "late": False}
    assert tunde.c.post(tunde.url(f"/policies/{pid}/agree")).json()["already"] is True
    assert (score(tunde)["points"], score(tunde)["streak"]) == (1, 1)
    assert tunde.snap()["policyAcks"][pid]["mine"]
    a = amina.snap()["policyAcks"][pid]
    assert [x["id"] for x in a["agreed"]] == [uid(tunde)] and a["missing"] == [uid(zainab)]  # the publisher is not asked
    # the publisher does not need to agree to their own policy
    assert amina.c.post(amina.url(f"/policies/{pid}/agree")).status_code == 403


def test_policy_deadline_penalises_the_people_who_have_not_agreed(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    set_rules(amina, policy={"on": True, "points": 5, "naira": 3000})
    # Tunde has a streak going
    give(team)
    tunde.push([{"k": "todo", "id": "t_job", "set": {"status": "review"}}])
    review(amina, "t_job", stars=5)
    pid, _ = publish(amina, due="2099-01-01")
    tunde.c.post(tunde.url(f"/policies/{pid}/agree"))
    amina.push([{"k": "policy", "id": pid, "set": {"due": "2020-01-01"}}])
    assert scoring.run_deadlines() == 1 and scoring.run_deadlines() == 0
    assert [e["reason"] for e in zainab.snap()["ledger"]] == ["policy"]
    assert score(zainab)["naira"] == 3000
    assert score(tunde)["streak"] == 2  # agreed in time: not touched
    assert any(e["reason"] == "policy" and e["who"] == uid(zainab) for e in amina.snap()["ledger"])
    # agreeing after the deadline earns nothing
    assert zainab.c.post(zainab.url(f"/policies/{pid}/agree")).json()["late"] is True
    assert (score(zainab)["points"], score(zainab)["streak"]) == (0, 0)
    assert len([e for e in zainab.snap()["ledger"] if e["reason"] == "policy"]) == 1


def test_renewing_a_policy_asks_everyone_again(team):
    amina, tunde = team["amina"], team["tunde"]
    pid, _ = publish(amina)
    tunde.c.post(tunde.url(f"/policies/{pid}/agree"))
    assert tunde.c.post(tunde.url(f"/policies/{pid}/renew"), json={}).status_code == 403
    r = amina.c.post(amina.url(f"/policies/{pid}/renew"), json={"due": "2099-02-02"})
    assert r.status_code == 200 and r.json()["ver"] == 2
    assert tunde.snap()["policyAcks"][pid]["mine"] is None and tunde.snap()["policies"][0]["due"] == "2099-02-02"
    assert any("agree to the updated policy" in i["title"].lower() for i in tunde.snap()["inbox"])
    assert tunde.c.post(tunde.url(f"/policies/{pid}/agree")).json()["late"] is False
    assert score(tunde)["points"] == 2  # a point for each version


def test_deleting_a_policy_removes_its_agreements(team):
    amina, tunde = team["amina"], team["tunde"]
    pid, _ = publish(amina)
    tunde.c.post(tunde.url(f"/policies/{pid}/agree"))
    amina.push([{"k": "policy", "id": pid, "del": True}])
    assert amina.snap()["policies"] == [] and amina.snap()["policyAcks"] == {}
    assert tunde.c.post(tunde.url(f"/policies/{pid}/agree")).status_code == 404


# ------------------------------------------------------------------ the helper cannot skip the review either
def test_check_todo_change_is_the_single_gate():
    old = {"assignee": {"type": "person", "id": "u2"}, "assignedBy": {"type": "person", "id": "u1"}, "status": "progress", "due": "2030-01-01"}
    with pytest.raises(store.OpError) as e:
        store.check_todo_change(old, {"status": "done"}, "u2", 1)
    assert e.value.code == "review_needed"
    with pytest.raises(store.OpError):
        store.check_todo_change(old, {"due": "2031-01-01"}, "u2", 1)
    extra, sub = store.check_todo_change(old, {"status": "review"}, "u2", 1)
    assert sub and extra["submittedAt"] and extra["firstSubmitted"]
    extra, sub = store.check_todo_change(old, {"due": "2031-01-01"}, "u1", 1)  # the assigner may
    assert not sub
    assert store.needs_review(old) and not store.needs_review({"assignee": {"type": "person", "id": "u1"}, "assignedBy": {"type": "person", "id": "u1"}})
    assert not store.needs_review({"assignee": {"type": "helper", "id": "aiki"}})


def test_the_leaderboard_shows_every_members_streak_and_tier_but_no_points_or_penalties(team):
    from aiki.db import session_scope
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    with session_scope() as db:
        for who, streak, best, pts, nai in ((tunde, 31, 40, 12, 3000), (zainab, 7, 9, 2, 500), (amina, 0, 3, 0, 0)):
            st = scoring._stat(db, amina.wid, uid(who))
            st.streak, st.best, st.points, st.naira = streak, best, pts, nai
    for viewer in (amina, tunde, zainab):
        board = viewer.snap()["board"]
        assert [t["id"] for t in board["tiers"]] == ["diamond", "gold", "silver", "bronze", "copper"] and [t["min"] for t in board["tiers"]] == [30, 15, 7, 3, 1]
        mine = {r["id"]: r for r in board["rows"]}
        assert set(mine) == {"me", *(uid(x) for x in (amina, tunde, zainab) if x is not viewer)}
        assert {k for r in board["rows"] for k in r} == {"id", "streak", "best", "tier"}  # never points or money
        by = {("me" if x is viewer else uid(x)): x for x in (amina, tunde, zainab)}
        assert mine["me" if viewer is tunde else uid(tunde)]["tier"] == "diamond" and mine["me" if viewer is zainab else uid(zainab)]["tier"] == "silver"
        assert mine["me" if viewer is amina else uid(amina)]["tier"] is None
    assert [s["id"] for s in tunde.snap()["scores"]] == ["me"]  # the private numbers stay private
    assert {r["tier"] for r in [{"tier": scoring.tier_of(n)} for n in (0, 1, 2, 3, 6, 7, 14, 15, 29, 30, 500)]} == {None, "copper", "bronze", "silver", "gold", "diamond"}
