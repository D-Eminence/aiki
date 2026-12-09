"""FREE_FOR_ALL: the Free plan has no limits. Paid plans keep theirs. Turning the switch off brings the old limits back."""
import pytest

from helpers import set_plan
from aiki.config import get_settings
from aiki.db import session_scope
from aiki.models import Workspace
from aiki.services import plans


@pytest.fixture
def open_free(monkeypatch):
    monkeypatch.setattr(get_settings(), "free_for_all", True)


def up(acct, name, data):
    return acct.c.post(acct.url("/files"), files={"file": (name, data, "text/plain")})


def test_config_and_billing_say_so(me, client, open_free):
    assert client.get("/api/config").json()["freeForAll"] is True
    b = me.c.get(me.url("/billing")).json()
    assert b["freeForAll"] is True and b["plan"] == "free" and b["price"] == 0
    assert all(v is None for v in b["limits"].values())
    assert b["plans"]["free"]["limit"] is None and "Unlimited helper actions" in b["plans"]["free"]["perks"]
    assert me.c.get(me.url("/snapshot")).json()["usage"]["limit"] is None


def test_off_means_the_old_limits(me, client):
    assert client.get("/api/config").json()["freeForAll"] is False
    b = me.c.get(me.url("/billing")).json()
    assert b["freeForAll"] is False and b["limits"]["actions_per_day"] == 20 and b["limits"]["members"] == 1


def test_helper_actions_are_not_capped(me, open_free):
    with session_scope() as db:
        ws = db.get(Workspace, me.wid)
        plans.bump_usage(db, ws, 5000)
    with session_scope() as db:
        ws = db.get(Workspace, me.wid)
        assert plans.used_today(db, ws) == 5000
        plans.check_actions(db, ws)  # does not raise


def test_helper_actions_are_capped_when_off(me):
    with session_scope() as db:
        ws = db.get(Workspace, me.wid)
        plans.bump_usage(db, ws, 20)
    with session_scope() as db:
        ws = db.get(Workspace, me.wid)
        with pytest.raises(Exception) as e:
            plans.check_actions(db, ws)
        assert getattr(e.value, "status_code", None) == 429


def test_routines_people_and_files_are_not_capped(me, signup, open_free, monkeypatch):
    ops = [{"k": "routine", "id": f"r_{i}", "create": {"name": f"R{i}", "prompt": "x", "freq": "daily", "time": "09:00"}} for i in range(1, 8)]
    assert not me.push(ops)["rejected"]
    assert len(me.snap()["routines"]) == 7
    for i in range(4):  # a free workspace may invite several people
        assert me.c.post(me.url("/invites"), json={"email": f"p{i}@example.com"}).status_code == 200
    monkeypatch.setattr(get_settings(), "max_upload_mb", 25)
    assert up(me, "a.txt", b"x" * 700_000).status_code == 200
    assert up(me, "b.txt", b"x" * 700_000).status_code == 200


def test_paid_plans_keep_their_limits(me, open_free):
    set_plan(me.wid, "plus")
    b = me.c.get(me.url("/billing")).json()
    assert b["plan"] == "plus" and b["limits"]["actions_per_day"] == 200 and b["limits"]["members"] == 3
