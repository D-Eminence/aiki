"""A penalty set on one to-do: equity or salary share, suspension, sack, removal, points off, a fixed amount.
It is recorded when the deadline is missed, never before, never twice, and only the person who gave the work can set it."""
import pytest
from helpers import set_plan, todo

from aiki.services import penalties, scoring


@pytest.fixture
def team(me, signup):
    """Amina owns the workspace and gives work to Tunde. Zainab is a second admin-to-be, added as a member."""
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


def give(team, id, penalty, due="2020-01-01", to="tunde"):
    me = team["amina"]
    d = todo(id, "Count the stock", key="AK-100", assignee={"type": "person", "id": uid(team[to])}, due=due, penalty=penalty)
    r = me.push([{"k": "todo", "id": id, "create": d}])
    assert not r["rejected"], r
    return id


def get(a, id):
    return next(t for t in a.snap()["todos"] if t["id"] == id)


def ledger(a, reason="todopen"):
    return [e for e in a.snap()["ledger"] if e["reason"] == reason]


def inbox_text(a):
    return " | ".join(i["title"] + " " + (i["thread"][0]["text"] if i["thread"] else "") for i in a.snap()["inbox"])


# ------------------------------------------------------------------ the words and the checks
def test_penalty_checks_and_words():
    assert penalties.clean(None) is None and penalties.clean({"kind": "none"}) is None and penalties.clean("") is None
    assert penalties.clean({"kind": "salary_pct", "value": "12.5"}) == {"kind": "salary_pct", "value": 12.5}
    assert penalties.clean({"kind": "sack"}) == {"kind": "sack"}
    assert penalties.clean({"kind": "suspension"}) == {"kind": "suspension"}
    assert penalties.clean({"kind": "suspension", "value": 7}) == {"kind": "suspension", "value": 7}
    for bad in ({"kind": "equity_pct"}, {"kind": "equity_pct", "value": 0}, {"kind": "equity_pct", "value": 101}, {"kind": "salary_pct", "value": "lots"},
                {"kind": "points", "value": 2.5}, {"kind": "points", "value": 0}, {"kind": "suspension", "value": 400}, {"kind": "fine", "value": 1},
                {"kind": "naira", "value": True}, "5%", {"kind": "points", "value": float("nan")}):
        with pytest.raises(ValueError):
            penalties.clean(bad)
    assert penalties.describe({"kind": "salary_pct", "value": 5.0}) == "5% of salary"
    assert penalties.describe({"kind": "equity_pct", "value": 2.5}) == "2.5% of equity"
    assert penalties.describe({"kind": "suspension", "value": 7}) == "Suspension for 7 days"
    assert penalties.describe({"kind": "suspension"}) == "Suspension (an admin decides how long)"
    assert penalties.describe({"kind": "naira", "value": 5000}) == "₦5,000"
    assert penalties.describe({"kind": "removal"}) == "Removal from the workspace"


# ------------------------------------------------------------------ setting it
def test_the_penalty_is_kept_with_the_to_do_and_a_bad_one_is_refused(team):
    amina = team["amina"]
    give(team, "t_a", {"kind": "equity_pct", "value": 2}, due="2099-01-01")
    assert get(amina, "t_a")["penalty"] == {"kind": "equity_pct", "value": 2}
    d = todo("t_bad", "Count", assignee={"type": "person", "id": uid(team["tunde"])}, penalty={"kind": "equity_pct", "value": 500})
    r = amina.push([{"k": "todo", "id": "t_bad", "create": d}])
    assert r["rejected"]


def test_a_penalty_on_your_own_work_is_dropped(team):
    tunde = team["tunde"]
    tunde.push([{"k": "todo", "id": "t_own", "create": todo("t_own", due="2099-01-01", penalty={"kind": "sack"})}])
    assert "penalty" not in get(tunde, "t_own")


def test_only_the_person_who_gave_the_work_or_an_admin_changes_the_penalty(team):
    amina, tunde = team["amina"], team["tunde"]
    give(team, "t_c", {"kind": "salary_pct", "value": 5}, due="2099-01-01")
    r = tunde.push([{"k": "todo", "id": "t_c", "set": {"penalty": {"kind": "none"}}}])
    assert r["rejected"] and get(tunde, "t_c")["penalty"] == {"kind": "salary_pct", "value": 5}
    r = tunde.push([{"k": "todo", "id": "t_c", "set": {"desc": "I started"}}])  # other edits by the assignee leave it alone
    assert not r["rejected"] and get(tunde, "t_c")["penalty"] == {"kind": "salary_pct", "value": 5}
    r = amina.push([{"k": "todo", "id": "t_c", "set": {"penalty": {"kind": "suspension", "value": 3}}}])
    assert not r["rejected"] and get(amina, "t_c")["penalty"] == {"kind": "suspension", "value": 3}
    r = amina.push([{"k": "todo", "id": "t_c", "set": {"penalty": {"kind": "none"}}}])
    assert not r["rejected"] and "penalty" not in get(amina, "t_c")


def test_handing_the_work_back_to_yourself_removes_the_penalty(team):
    amina = team["amina"]
    give(team, "t_d", {"kind": "sack"}, due="2099-01-01")
    amina.push([{"k": "todo", "id": "t_d", "set": {"assignee": {"type": "person", "id": "me"}}}])
    assert "penalty" not in get(amina, "t_d")


# ------------------------------------------------------------------ applying it
def test_nothing_is_recorded_before_the_deadline(team):
    give(team, "t_f", {"kind": "equity_pct", "value": 2}, due="2099-01-01")
    assert scoring.run_deadlines() == 0
    assert ledger(team["tunde"]) == []


@pytest.mark.parametrize("pen,words", [
    ({"kind": "equity_pct", "value": 2}, "2% of equity"),
    ({"kind": "salary_pct", "value": 10}, "10% of salary"),
    ({"kind": "suspension", "value": 7}, "Suspension for 7 days"),
    ({"kind": "sack"}, "Sack"),
    ({"kind": "removal"}, "Removal from the workspace"),
])
def test_a_missed_deadline_records_the_penalty_once_and_tells_everyone(team, pen, words):
    amina, tunde, zainab = team["amina"], team["tunde"], team["zainab"]
    amina.c.patch(amina.url(f"/members/{uid(zainab)}"), json={"role": "admin"})  # a second admin
    give(team, "t_g", pen)
    assert scoring.run_deadlines() == 1
    assert scoring.run_deadlines() == 0
    rows = ledger(tunde)
    assert len(rows) == 1 and rows[0]["kind"] == "penalty" and words in rows[0]["note"]
    assert (rows[0]["points"], rows[0]["naira"]) == (0, 0)  # nothing is taken or moved for these
    assert len(ledger(tunde, "late")) == 1  # and the streak still ends, as for any missed deadline
    assert words in inbox_text(tunde) and "decide" in inbox_text(tunde)
    assert words in inbox_text(amina)
    assert words in inbox_text(zainab)  # the admins are told, because only a person can carry it out
    # handing it in late afterwards does not record it again
    tunde.push([{"k": "todo", "id": "t_g", "set": {"status": "review"}}])
    amina.c.post(amina.url("/todos/t_g/review"), json={"stars": 5})
    assert len(ledger(tunde)) == 1


def test_points_and_a_fixed_amount_really_come_off_and_are_recorded(team):
    amina, tunde = team["amina"], team["tunde"]
    give(team, "t_ok", None, due="2099-01-01")
    tunde.push([{"k": "todo", "id": "t_ok", "set": {"status": "review"}}])
    amina.c.post(amina.url("/todos/t_ok/review"), json={"stars": 5})   # 5 points and a streak of 1
    give(team, "t_p", {"kind": "points", "value": 3})
    give(team, "t_n", {"kind": "naira", "value": 5000})
    assert scoring.run_deadlines() == 2
    s = next(x for x in tunde.snap()["scores"] if x["id"] == "me")
    assert s["points"] == 2 and s["naira"] == 5000 and s["streak"] == 0
    kinds = {e["points"] or e["naira"] for e in ledger(tunde)}
    assert kinds == {3, 5000}


def test_money_and_points_penalties_do_not_ask_the_admins_to_act(team):
    amina, zainab = team["amina"], team["zainab"]
    amina.c.patch(amina.url(f"/members/{uid(zainab)}"), json={"role": "admin"})
    give(team, "t_m", {"kind": "naira", "value": 1000})
    scoring.run_deadlines()
    assert "Penalty to carry out" not in inbox_text(zainab)


def test_an_admin_can_waive_it(team):
    amina, tunde = team["amina"], team["tunde"]
    give(team, "t_w", {"kind": "removal"})
    scoring.run_deadlines()
    ev = ledger(tunde)[0]
    assert amina.c.post(amina.url(f"/ledger/{ev['id']}/waive")).status_code == 200
    assert ledger(tunde)[0]["waived"] is True


def test_no_penalty_set_means_nothing_extra_is_recorded(team):
    give(team, "t_none", None)
    scoring.run_deadlines()
    assert ledger(team["tunde"]) == [] and len(ledger(team["tunde"], "late")) == 1
