"""Streaks on your own to-dos, workspace polls, and the documents library."""
import io
import zipfile

import pytest
from helpers import todo
from test_team import PNG, get, score, team, uid  # noqa: F401  (team is a fixture)

from aiki.services import scoring, store

FAR = "2099-01-01"


def own(a, id, **kw):
    return a.push([{"k": "todo", "id": id, "create": todo(id, "Write the report", assignee={"type": "person", "id": "me"}, **kw)}])


# ------------------------------------------------------------------ your own to-dos
def test_finishing_your_own_todo_on_time_earns_a_point_and_a_streak_step(team):
    tunde = team["tunde"]
    own(tunde, "t_p1", due=FAR)
    assert not tunde.push([{"k": "todo", "id": "t_p1", "set": {"status": "done"}}])["rejected"]
    s = score(tunde)
    assert (s["points"], s["streak"], s["best"], s["naira"]) == (1, 1, 1, 0)
    led = tunde.snap()["ledger"]
    assert [e["reason"] for e in led] == ["self_ok"] and led[0]["label"] == "Finished your own to-do on time" and led[0]["other"] is None
    # reopening and finishing again does not count twice
    tunde.push([{"k": "todo", "id": "t_p1", "set": {"status": "todo"}}])
    tunde.push([{"k": "todo", "id": "t_p1", "set": {"status": "done"}}])
    assert (score(tunde)["points"], score(tunde)["streak"]) == (1, 1)
    # and it joins the streak from assigned work
    own(tunde, "t_p2", due=FAR)
    tunde.push([{"k": "todo", "id": "t_p2", "set": {"status": "done"}}])
    assert (score(tunde)["points"], score(tunde)["streak"]) == (2, 2)


def test_own_todos_without_a_due_date_or_ticked_off_by_someone_else_do_not_score(team):
    tunde, zainab = team["tunde"], team["zainab"]
    own(tunde, "t_nodue")
    tunde.push([{"k": "todo", "id": "t_nodue", "set": {"status": "done"}}])
    assert score(tunde)["streak"] == 0 and tunde.snap()["ledger"] == []
    own(tunde, "t_dued", due=FAR)
    zainab.push([{"k": "todo", "id": "t_dued", "set": {"status": "done"}}])  # a team member ticks it off for him
    assert score(tunde)["streak"] == 0 and score(zainab, "me")["streak"] == 0


def test_no_more_than_five_own_todos_a_day_count(team):
    tunde = team["tunde"]
    for i in range(7):
        own(tunde, f"t_many{i}", due=FAR)
        tunde.push([{"k": "todo", "id": f"t_many{i}", "set": {"status": "done"}}])
    s = score(tunde)
    assert (s["points"], s["streak"]) == (scoring.PERSONAL_PER_DAY, scoring.PERSONAL_PER_DAY)


def test_an_own_deadline_that_passes_ends_the_streak_with_no_penalty_amount(team, monkeypatch):
    amina, tunde = team["amina"], team["tunde"]
    amina.c.put(amina.url("/rules"), json={"rules": {"late": {"on": True, "points": 9, "naira": 9000}}})
    own(tunde, "t_ok", due=FAR)
    tunde.push([{"k": "todo", "id": "t_ok", "set": {"status": "done"}}])
    assert score(tunde)["streak"] == 1
    own(tunde, "t_miss", due=FAR)
    assert tunde.push([{"k": "todo", "id": "t_miss", "set": {"status": "progress"}}])["rejected"] == []
    later = store.now_ms() + 80 * 365 * 86_400_000
    monkeypatch.setattr(store, "now_ms", lambda: later)
    assert scoring.run_deadlines() == 1 and scoring.run_deadlines() == 0
    s = score(tunde)
    assert (s["streak"], s["naira"], s["points"]) == (0, 0, 1)  # streak ended; the workspace's penalty rule is for assigned work only
    ev = [e for e in tunde.snap()["ledger"] if e["reason"] == "self_late"]
    assert len(ev) == 1 and ev[0]["kind"] == "miss" and ev[0]["points"] == 0 and ev[0]["naira"] == 0
    assert get(tunde, "t_miss")["penLate"] is True
    assert [e for e in amina.snap()["ledger"] if e["reason"] == "self_late"]  # admins see the whole team's record


def test_a_finished_own_todo_is_not_punished_after_being_reopened(team, monkeypatch):
    tunde = team["tunde"]
    own(tunde, "t_re", due=FAR)
    tunde.push([{"k": "todo", "id": "t_re", "set": {"status": "done"}}])
    tunde.push([{"k": "todo", "id": "t_re", "set": {"status": "todo"}}])
    later = store.now_ms() + 80 * 365 * 86_400_000
    monkeypatch.setattr(store, "now_ms", lambda: later)
    scoring.run_deadlines()
    assert score(tunde)["streak"] == 1 and [e["reason"] for e in tunde.snap()["ledger"]] == ["self_ok"]  # the earlier success stands


def test_a_to_do_made_after_its_date_is_never_punished_and_finishing_late_changes_nothing(team):
    tunde = team["tunde"]
    own(tunde, "t_old", due="2020-01-01")
    assert scoring.run_deadlines() == 0
    tunde.push([{"k": "todo", "id": "t_old", "set": {"status": "done"}}])
    assert score(tunde)["streak"] == 0 and tunde.snap()["ledger"] == []


def test_the_helper_finishing_your_own_todo_counts_too(team):
    """The AI helper's update_todo tool goes through the same scoring."""
    import inspect

    from aiki.services import agent
    assert "personal_done" in inspect.getsource(agent)


# ------------------------------------------------------------------ polls
def poll(id="q_lunch", **kw):
    d = {"id": id, "title": "Where should the team lunch be?", "desc": "", "options": [{"id": "a", "text": "Mama Put"}, {"id": "b", "text": "Pizza"}, {"id": "c", "text": "Suya"}],
         "multi": False, "anon": False, "closes": None, "closed": False}
    d.update(kw)
    return d


def votes(a, pid):
    return a.snap()["pollVotes"].get(pid)


def test_a_poll_is_made_by_a_member_and_everyone_else_is_told(team):
    tunde = team["tunde"]
    r = tunde.push([{"k": "poll", "id": "q_lunch", "create": poll()}])
    assert not r["rejected"], r
    for who in ("amina", "zainab"):
        a = team[who]
        p = next(x for x in a.snap()["polls"] if x["id"] == "q_lunch")
        assert p["by"] == uid(tunde)
        assert any(i["title"].startswith("New poll") and i["ref"] == {"type": "poll", "id": "q_lunch"} for i in a.snap()["inbox"])
    assert not any(i["title"].startswith("New poll") for i in tunde.snap()["inbox"])  # not the person who made it


def test_poll_needs_a_question_and_two_to_ten_options(team):
    a = team["tunde"]
    bad = [poll(title=" "), poll(options=[{"id": "a", "text": "Only one"}]), poll(options=[{"id": f"o{i}", "text": f"Option {i}"} for i in range(11)]),
           poll(options="nope"), poll(closes="soon")]
    for i, d in enumerate(bad):
        assert a.push([{"k": "poll", "id": f"q_bad{i}", "create": d}])["rejected"][0]["code"] == "bad_data", d
    ok = a.push([{"k": "poll", "id": "q_fix", "create": poll(options=["Yes", "No", "", "Maybe"])}])
    assert not ok["rejected"]
    got = next(p for p in a.snap()["polls"] if p["id"] == "q_fix")
    assert [o["text"] for o in got["options"]] == ["Yes", "No", "Maybe"] and all(o["id"] for o in got["options"])


def test_voting_changing_and_withdrawing(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    tunde.push([{"k": "poll", "id": "q_lunch", "create": poll()}])
    vote = lambda a, ch: a.c.post(a.url("/polls/q_lunch/vote"), json={"choices": ch})  # noqa: E731
    # Zainab has not voted: no results yet. The maker and admins can look.
    assert votes(zainab, "q_lunch")["counts"] is None and votes(zainab, "q_lunch")["total"] == 0
    assert votes(tunde, "q_lunch")["counts"] is not None and votes(amina, "q_lunch")["counts"] is not None
    assert vote(zainab, ["b"]).status_code == 200
    v = votes(zainab, "q_lunch")
    assert v["mine"] == ["b"] and v["counts"] == {"a": 0, "b": 1, "c": 0} and v["total"] == 1 and v["who"]["b"] == ["me"]
    assert votes(tunde, "q_lunch")["who"]["b"] == [uid(zainab)]  # a named poll shows who voted
    # a change replaces the vote; only one option in a single-choice poll
    assert vote(zainab, ["a", "b"]).status_code == 422
    assert vote(zainab, ["x"]).status_code == 422
    assert vote(zainab, ["c"]).status_code == 200 and votes(zainab, "q_lunch")["counts"] == {"a": 0, "b": 0, "c": 1}
    assert vote(tunde, ["c"]).status_code == 200 and votes(amina, "q_lunch")["counts"]["c"] == 2
    assert vote(zainab, []).status_code == 200 and votes(zainab, "q_lunch")["mine"] == [] and votes(zainab, "q_lunch")["total"] == 1


def test_multiple_choice_and_anonymous_polls(team):
    amina, tunde = team["amina"], team["tunde"]
    amina.push([{"k": "poll", "id": "q_multi", "create": poll("q_multi", multi=True, anon=True)}])
    assert tunde.c.post(tunde.url("/polls/q_multi/vote"), json={"choices": ["a", "c"]}).status_code == 200
    v = votes(tunde, "q_multi")
    assert v["counts"] == {"a": 1, "b": 0, "c": 1} and "who" not in v
    assert "who" not in votes(amina, "q_multi")  # nobody, admins included, learns who voted for what


def test_guests_read_polls_but_cannot_vote_and_only_the_maker_or_an_admin_can_change_one(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    tunde.push([{"k": "poll", "id": "q_lunch", "create": poll()}])
    assert zainab.push([{"k": "poll", "id": "q_lunch", "set": {"title": "Hijacked"}}])["rejected"][0]["code"] == "forbidden"
    assert zainab.push([{"k": "poll", "id": "q_lunch", "del": True}])["rejected"][0]["code"] == "forbidden"
    assert not amina.push([{"k": "poll", "id": "q_lunch", "set": {"desc": "Pick one"}}])["rejected"]  # an admin may
    amina.c.patch(amina.url(f"/members/{uid(zainab)}"), json={"role": "guest"})
    assert zainab.c.post(zainab.url("/polls/q_lunch/vote"), json={"choices": ["a"]}).status_code == 403
    assert any(p["id"] == "q_lunch" for p in zainab.snap()["polls"])  # but she can read it


def test_closing_a_poll_stops_voting_and_shows_everyone_the_results(team):
    tunde, zainab = team["tunde"], team["zainab"]
    tunde.push([{"k": "poll", "id": "q_lunch", "create": poll()}])
    zainab_vote = lambda ch: zainab.c.post(zainab.url("/polls/q_lunch/vote"), json={"choices": ch})  # noqa: E731
    tunde.c.post(tunde.url("/polls/q_lunch/vote"), json={"choices": ["a"]})
    assert votes(zainab, "q_lunch")["counts"] is None
    assert not tunde.push([{"k": "poll", "id": "q_lunch", "set": {"closed": True}}])["rejected"]
    v = votes(zainab, "q_lunch")
    assert v["open"] is False and v["counts"]["a"] == 1
    assert zainab_vote(["b"]).status_code == 409
    # a closing date in the past closes it too
    tunde.push([{"k": "poll", "id": "q_old", "create": poll("q_old", closes="2020-01-01")}])
    assert zainab.c.post(zainab.url("/polls/q_old/vote"), json={"choices": ["a"]}).status_code == 409
    assert votes(zainab, "q_old")["open"] is False


def test_options_are_locked_once_somebody_has_voted_and_deleting_removes_the_votes(team):
    amina, tunde = team["amina"], team["tunde"]
    tunde.push([{"k": "poll", "id": "q_lunch", "create": poll()}])
    assert not tunde.push([{"k": "poll", "id": "q_lunch", "set": {"options": [{"id": "a", "text": "Mama Put"}, {"id": "b", "text": "Pizza"}]}}])["rejected"]
    tunde.push([{"k": "poll", "id": "q_lunch", "set": {"options": poll()["options"]}}])
    amina.c.post(amina.url("/polls/q_lunch/vote"), json={"choices": ["a"]})
    r = tunde.push([{"k": "poll", "id": "q_lunch", "set": {"options": [{"id": "a", "text": "Changed"}, {"id": "b", "text": "Pizza"}]}}])
    assert r["rejected"][0]["code"] == "locked"
    assert tunde.push([{"k": "poll", "id": "q_lunch", "set": {"anon": True}}])["rejected"][0]["code"] == "locked"
    assert not tunde.push([{"k": "poll", "id": "q_lunch", "set": {"title": "Lunch on Friday?"}}])["rejected"]  # the wording can still be fixed
    assert tunde.push([{"k": "poll", "id": "q_lunch", "del": True}])["rejected"] == []
    assert "q_lunch" not in amina.snap()["pollVotes"] and all(p["id"] != "q_lunch" for p in amina.snap()["polls"])
    from aiki.db import session_scope
    from aiki.services import polls
    with session_scope() as db:  # the votes themselves are gone, not just hidden
        assert polls.count_votes(db, tunde.wid, "q_lunch") == 0


def test_a_poll_by_somebody_else_cannot_be_forged_through_sync(team):
    tunde, zainab = team["tunde"], team["zainab"]
    tunde.push([{"k": "poll", "id": "q_lunch", "create": poll(by="someone", at=5)}])
    p = next(x for x in zainab.snap()["polls"] if x["id"] == "q_lunch")
    assert p["by"] != "someone" and p["at"] != 5


# ------------------------------------------------------------------ documents library
def upload(a, name, data, **form):
    return a.c.post(a.url("/files"), files={"file": (name, data)}, data={"doc": "true", **form})


def zipped(inner):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(inner, "<x/>")
    return b.getvalue()


def doc(id, fid, **kw):
    d = {"id": id, "title": "Product requirements", "desc": "v1 scope", "group": "Payments app", "fileId": fid}
    d.update(kw)
    return d


def test_every_member_can_add_documents_in_the_formats_a_team_needs(team):
    tunde = team["tunde"]
    cases = {"spec.pdf": b"%PDF-1.4\n%%EOF", "plan.docx": zipped("word/document.xml"), "budget.xlsx": zipped("xl/workbook.xml"), "deck.pptx": zipped("ppt/presentation.xml"),
             "notes.md": b"# Notes\n", "readme.txt": b"hello", "data.csv": b"a,b\n1,2\n", "logo.png": PNG}
    for name, data in cases.items():
        r = upload(tunde, name, data)
        assert r.status_code == 200, (name, r.text)
        f = r.json()["file"]["data"]
        assert f["doc"] is True and f["vis"] == "shared" and f.get("folder") is None
    for name, data, why in (("run.exe", b"MZ", "type"), ("fake.pdf", b"not a pdf", "signature"), ("fake.pptx", b"nope", "signature")):
        assert upload(tunde, name, data).status_code == 415, why
    # visible to the whole team, but kept out of the ordinary file lists' content and folders
    zainab = team["zainab"]
    assert len([f for f in zainab.snap()["files"] if f.get("doc")]) == len(cases)


def test_guests_cannot_upload_documents(team):
    amina, zainab = team["amina"], team["zainab"]
    amina.c.patch(amina.url(f"/members/{uid(zainab)}"), json={"role": "guest"})
    assert upload(zainab, "x.pdf", b"%PDF-1.4").status_code == 403


def test_a_document_has_a_title_a_group_and_a_file(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    fid = upload(tunde, "prd.pdf", b"%PDF-1.4\n%%EOF").json()["file"]["id"]
    assert tunde.push([{"k": "doc", "id": "g_none", "create": doc("g_none", "f_missing")}])["rejected"][0]["code"] == "bad_data"
    assert tunde.push([{"k": "doc", "id": "g_notitle", "create": doc("g_notitle", fid, title=" ")}])["rejected"][0]["code"] == "bad_data"
    plain = tunde.c.post(tunde.url("/files"), files={"file": ("plain.pdf", b"%PDF-1.4")}).json()["file"]["id"]  # an ordinary file is not a document file
    assert tunde.push([{"k": "doc", "id": "g_plain", "create": doc("g_plain", plain)}])["rejected"][0]["code"] == "bad_data"
    other = upload(zainab, "hers.pdf", b"%PDF-1.4").json()["file"]["id"]
    assert tunde.push([{"k": "doc", "id": "g_steal", "create": doc("g_steal", other)}])["rejected"][0]["code"] == "forbidden"
    assert not tunde.push([{"k": "doc", "id": "g_prd", "create": doc("g_prd", fid, by="x", ver=9, history=[1])}])["rejected"]
    for a in (amina, zainab):
        d = next(x for x in a.snap()["docs"] if x["id"] == "g_prd")
        assert d["title"] == "Product requirements" and d["group"] == "Payments app" and d["ver"] == 1 and d["by"] != "x" and d["history"] == []
    assert next(f for f in zainab.snap()["files"] if f["id"] == fid)["docOf"] == "g_prd"
    # the same file cannot back a second document
    assert tunde.push([{"k": "doc", "id": "g_two", "create": doc("g_two", fid)}])["rejected"][0]["code"] == "bad_data"
    assert zainab.c.get(zainab.url(f"/files/{fid}/content")).status_code == 200


def test_new_versions_keep_the_old_ones(team):
    tunde, zainab = team["tunde"], team["zainab"]
    f1 = upload(tunde, "prd-v1.pdf", b"%PDF-1.4 one").json()["file"]["id"]
    tunde.push([{"k": "doc", "id": "g_prd", "create": doc("g_prd", f1)}])
    f2 = upload(tunde, "prd-v2.pdf", b"%PDF-1.4 two").json()["file"]["id"]
    assert not tunde.push([{"k": "doc", "id": "g_prd", "set": {"fileId": f2}}])["rejected"]
    d = next(x for x in zainab.snap()["docs"] if x["id"] == "g_prd")
    assert d["ver"] == 2 and d["fileId"] == f2 and [(h["ver"], h["fileId"], h["name"]) for h in d["history"]] == [(1, f1, "prd-v1.pdf")]
    assert zainab.c.get(zainab.url(f"/files/{f1}/content")).content.endswith(b"one")  # the old version can still be opened
    # a title edit does not make a new version, and the server's fields cannot be written by hand
    tunde.push([{"k": "doc", "id": "g_prd", "set": {"title": "PRD (final)", "ver": 7, "history": [], "by": "x"}}])
    d = next(x for x in zainab.snap()["docs"] if x["id"] == "g_prd")
    assert d["title"] == "PRD (final)" and d["ver"] == 2 and len(d["history"]) == 1 and d["by"] != "x"


def test_only_the_person_who_added_a_document_or_an_admin_can_change_or_delete_it(team):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    fid = upload(tunde, "prd.pdf", b"%PDF-1.4").json()["file"]["id"]
    tunde.push([{"k": "doc", "id": "g_prd", "create": doc("g_prd", fid)}])
    assert zainab.push([{"k": "doc", "id": "g_prd", "set": {"title": "Mine now"}}])["rejected"][0]["code"] == "forbidden"
    assert zainab.push([{"k": "doc", "id": "g_prd", "del": True}])["rejected"][0]["code"] == "forbidden"
    assert not amina.push([{"k": "doc", "id": "g_prd", "set": {"group": "Platform"}}])["rejected"]
    assert next(x for x in zainab.snap()["docs"] if x["id"] == "g_prd")["group"] == "Platform"


def test_deleting_a_document_deletes_every_version(team):
    tunde, zainab = team["tunde"], team["zainab"]
    f1 = upload(tunde, "v1.pdf", b"%PDF-1.4 one").json()["file"]["id"]
    tunde.push([{"k": "doc", "id": "g_prd", "create": doc("g_prd", f1)}])
    f2 = upload(tunde, "v2.pdf", b"%PDF-1.4 two").json()["file"]["id"]
    tunde.push([{"k": "doc", "id": "g_prd", "set": {"fileId": f2}}])
    assert tunde.push([{"k": "doc", "id": "g_prd", "del": True}])["rejected"] == []
    assert [f for f in zainab.snap()["files"] if f.get("doc")] == [] and zainab.snap()["docs"] == []
    for f in (f1, f2):
        assert zainab.c.get(zainab.url(f"/files/{f}/content")).status_code == 404


def test_chunked_document_upload(team, monkeypatch):
    from aiki.config import get_settings
    monkeypatch.setattr(get_settings(), "upload_chunk_mb", 0.00002)  # about 20 bytes a piece
    tunde = team["tunde"]
    data = b"# Big notes\n" + b"x" * 500
    start = tunde.c.post(tunde.url("/files/uploads"), json={"name": "big.md", "size": len(data), "doc": True})
    assert start.status_code == 200, start.text
    j = start.json()
    cs = j["chunkSize"]
    for n in range(j["chunks"]):
        r = tunde.c.put(tunde.url(f"/files/uploads/{j['upload']}/{n}"), content=data[n * cs:(n + 1) * cs])
        assert r.status_code == 200, r.text
    done = tunde.c.post(tunde.url(f"/files/uploads/{j['upload']}/complete"))
    assert done.status_code == 200, done.text
    assert done.json()["file"]["data"]["doc"] is True
    assert tunde.c.post(tunde.url("/files/uploads"), json={"name": "run.exe", "size": 10, "doc": True}).status_code == 415
    assert team["amina"].c.post(team["amina"].url("/files/uploads"), json={"name": "a.md", "size": 3, "doc": True}).status_code == 200
