from conftest import make_client
from helpers import set_plan, todo


def test_new_workspace_snapshot(me):
    s = me.snap()
    assert [h["id"] for h in s["helpers"]] == ["aiki"] and s["role"] == "owner"
    assert s["todos"] == [] and s["chats"] == [] and s["usage"]["used"] == 0 and s["cursor"] >= 1
    assert s["members"][0]["id"] == "me" and s["members"][0]["role"] == "Owner"


def test_push_create_pull_and_snapshot_order(me):
    cur = me.snap()["cursor"]
    r = me.push([{"k": "todo", "id": "t_a", "create": todo("t_a", "First", key="AK-100")},
                 {"k": "todo", "id": "t_b", "create": todo("t_b", "Second", key="AK-101")}])
    assert len(r["applied"]) == 2 and not r["rejected"]
    p = me.pull(cur)
    assert {u["id"] for u in p["upserts"]} == {"t_a", "t_b"} and p["cursor"] == r["cursor"]
    # newest first, like the web app's list
    assert [t["title"] for t in me.snap()["todos"]] == ["Second", "First"]
    assert me.pull(p["cursor"])["upserts"] == []


def test_todo_keys_never_collide(me, signup):
    me.push([{"k": "todo", "id": "t_a", "create": todo("t_a", key="AK-100")}])
    r = me.push([{"k": "todo", "id": "t_b", "create": todo("t_b", key="AK-100")}])
    patch = r["patches"][0]
    assert patch["id"] == "t_b" and patch["set"]["key"] == "AK-101"
    keys = sorted(t["key"] for t in me.snap()["todos"])
    assert keys == ["AK-100", "AK-101"]
    r = me.push([{"k": "todo", "id": "t_c", "create": todo("t_c", key="not-a-key")}])
    assert r["patches"][0]["set"]["key"] == "AK-102"


def test_create_is_idempotent_and_set_merges_fields(me):
    op = {"k": "todo", "id": "t_a", "create": todo("t_a", "Original")}
    me.push([op])
    me.push([{"k": "todo", "id": "t_a", "set": {"status": "progress"}}])
    me.push([op])  # a retried push after a dropped response must not undo the edit
    t = me.snap()["todos"][0]
    assert t["status"] == "progress" and t["title"] == "Original"
    assert len(me.snap()["todos"]) == 1


def test_append_is_idempotent(me):
    me.push([{"k": "todo", "id": "t_a", "create": todo("t_a")}])
    c = {"who": {"type": "person", "id": "me"}, "text": "On it", "at": 5}
    me.push([{"k": "todo", "id": "t_a", "app": {"comments": [c]}}])
    me.push([{"k": "todo", "id": "t_a", "app": {"comments": [c]}}])
    assert len(me.snap()["todos"][0]["comments"]) == 1


def test_delete_and_tombstones(me):
    me.push([{"k": "todo", "id": "t_a", "create": todo("t_a")}])
    cur = me.snap()["cursor"]
    me.push([{"k": "todo", "id": "t_a", "del": True}])
    p = me.pull(cur)
    assert p["deletes"] == [{"k": "todo", "id": "t_a", "parent": None}]
    assert me.snap()["todos"] == []
    r = me.push([{"k": "todo", "id": "t_a", "set": {"title": "ghost"}}])
    assert r["rejected"][0]["code"] == "gone"


def test_unknown_or_bad_ops_are_rejected_not_fatal(me):
    r = me.push([{"k": "nope", "id": "x_1", "create": {}}, {"k": "todo", "id": "bad id!", "create": {}},
                 {"k": "todo", "id": "t_missing", "set": {"title": "x"}}, {"k": "todo", "id": "t_ok", "create": todo("t_ok")}])
    assert [x["code"] for x in r["rejected"]] == ["bad_op", "bad_op", "not_found"]
    assert r["applied"] == [{"k": "todo", "id": "t_ok"}]


def test_person_ids_are_translated_per_viewer(me, signup):
    from helpers import set_plan
    set_plan(me.wid, "plus")
    other = signup("tunde@example.com", "Tunde")
    inv = me.c.post(me.url("/invites"), json={"email": "tunde@example.com", "role": "member"}).json()
    tok = inv["link"].split("#/invite/")[1]
    assert other.c.post(f"/api/invites/{tok}/accept").status_code == 200
    me.push([{"k": "todo", "id": "t_a", "create": todo("t_a", assignee={"type": "person", "id": "me"}, pinned=True)}])  # pinned: the member can read it too
    mine = me.snap()["todos"][0]["assignee"]["id"]
    from aiki.db import session_scope
    from aiki.models import Entity
    with session_scope() as db:
        stored = db.get(Entity, (me.wid, "t_a")).data["assignee"]["id"]
    theirs = other.c.get(me.url("/snapshot")).json()["todos"][0]["assignee"]["id"]
    assert mine == "me" and stored == me.user["id"] and theirs == me.user["id"]
    ms = other.c.get(me.url("/snapshot")).json()["members"]
    assert {m["id"] for m in ms} == {"me", me.user["id"]}
    # a space's member list is translated the same way, so "me" never means two people
    me.push([{"k": "space", "id": "s_team", "create": {"name": "Team", "members": ["me", other.user["id"]]}}])
    assert me.snap()["spaces"][0]["members"] == ["me", other.user["id"]]
    assert other.c.get(me.url("/snapshot")).json()["spaces"][0]["members"] == [me.user["id"], "me"]


def test_other_people_cannot_touch_my_workspace(me, signup):
    other = signup("eve@example.com", "Eve")
    me.push([{"k": "todo", "id": "t_a", "create": todo("t_a")}])
    for method, path, body in [("get", me.url("/snapshot"), None), ("get", me.url("/sync/pull?cursor=0"), None),
                               ("post", me.url("/sync/push"), {"ops": []}), ("get", me.url("/events"), None),
                               ("patch", me.url(""), {"name": "mine now"}), ("delete", me.url(""), None)]:
        r = getattr(other.c, method)(path, **({"json": body} if body is not None else {}))
        assert r.status_code == 404, (method, path, r.status_code)
    assert me.snap()["name"] != "mine now"


def test_private_things_stay_private(me, signup):
    set_plan(me.wid, "plus")
    other = signup("tunde@example.com", "Tunde")
    tok = me.c.post(me.url("/invites"), json={"email": "tunde@example.com"}).json()["link"].split("#/invite/")[1]
    other.c.post(f"/api/invites/{tok}/accept")
    me.push([{"k": "chat", "id": "c_1", "create": {"title": "Secret plans", "helper": "aiki", "at": 1}}])
    me.push([{"k": "inbox", "id": "i_1", "create": {"title": "For me", "kind": "system", "unread": True, "thread": []}}])
    assert other.c.get(me.url("/snapshot")).json()["chats"] == []
    assert other.c.get(me.url("/snapshot")).json()["inbox"] == []
    assert not other.c.get(me.url("/sync/pull?cursor=0")).json()["upserts"] or all(u["k"] not in ("chat", "inbox") for u in other.c.get(me.url("/sync/pull?cursor=0")).json()["upserts"])
    r = other.c.post(me.url("/sync/push"), json={"ops": [{"k": "chat", "id": "c_1", "set": {"title": "hijack"}}]}).json()
    assert r["rejected"][0]["code"] == "not_found"
    assert me.snap()["chats"][0]["title"] == "Secret plans"


def test_messages_live_under_their_chat(me):
    me.push([{"k": "chat", "id": "c_1", "create": {"title": "Hi", "helper": "aiki", "at": 1, "msgs": [{"junk": 1}]}}])
    me.push([{"k": "msg", "id": "m_1", "parent": "c_1", "create": {"role": "user", "text": "hello", "at": 1}},
             {"k": "msg", "id": "m_2", "parent": "c_1", "create": {"role": "helper", "text": "hi!", "at": 2, "state": "done"}}])
    c = me.snap()["chats"][0]
    assert [m["text"] for m in c["msgs"]] == ["hello", "hi!"] and "junk" not in str(c["msgs"])
    me.push([{"k": "chat", "id": "c_1", "del": True}])
    assert me.snap()["chats"] == []
    assert me.pull(0)["deletes"]


def _join(me, signup, app_client_factory, email, role):
    a = signup(email, email.split("@")[0])
    tok = me.c.post(me.url("/invites"), json={"email": email, "role": role}).json()["link"].split("#/invite/")[1]
    assert a.c.post(f"/api/invites/{tok}/accept").status_code == 200
    return a.c


def test_roles_limit_what_people_can_change(me, signup):
    set_plan(me.wid, "plus")
    mem = _join(me, signup, None, "m@example.com", "member")
    gst = _join(me, signup, None, "g@example.com", "guest")
    push = lambda c, ops: c.post(me.url("/sync/push"), json={"ops": ops}).json()
    assert not push(mem, [{"k": "todo", "id": "t_m", "create": todo("t_m")}])["rejected"]
    assert push(mem, [{"k": "helper", "id": "h_x", "create": {"name": "X", "abilities": []}}])["rejected"][0]["code"] == "forbidden"
    assert push(gst, [{"k": "todo", "id": "t_g", "create": todo("t_g")}])["rejected"][0]["code"] == "forbidden"
    assert gst.get(me.url("/snapshot")).json()["role"] == "guest"
    assert gst.get(me.url("/snapshot")).json()["todos"] == []  # a guest, like a member, only sees work that is theirs, for everyone or pinned
    assert not push(me.c, [{"k": "todo", "id": "t_m", "set": {"pinned": True}}])["rejected"]
    assert len(gst.get(me.url("/snapshot")).json()["todos"]) == 1
    assert not push(me.c, [{"k": "helper", "id": "h_x", "create": {"name": "X", "abilities": []}}])["rejected"]
    assert push(me.c, [{"k": "helper", "id": "aiki", "del": True}])["rejected"][0]["code"] == "forbidden"


def test_routine_server_fields_and_limits(me):
    r = me.push([{"k": "routine", "id": "r_1", "create": {"name": "Daily", "prompt": "Plan my day", "freq": "daily", "time": "07:30", "tz": "Africa/Lagos", "on": True,
                                                            "runs": [{"fake": 1}], "next": 5}}])
    assert not r["rejected"]
    rt = me.snap()["routines"][0]
    assert rt["runs"] == [] and rt["next"] > 1_700_000_000_000 and r["patches"][0]["set"]["next"] == rt["next"]
    me.push([{"k": "routine", "id": "r_1", "set": {"runs": [{"hacked": 1}], "next": 1, "freq": "hourly"}}])
    rt = me.snap()["routines"][0]
    assert rt["runs"] == [] and rt["next"] != 1 and rt["freq"] == "hourly"
    me.push([{"k": "routine", "id": f"r_{i}", "create": {"name": f"R{i}", "prompt": "x", "freq": "daily", "time": "09:00"}} for i in (2, 3)])
    r = me.push([{"k": "routine", "id": "r_4", "create": {"name": "R4", "prompt": "x", "freq": "daily", "time": "09:00"}}])
    assert r["rejected"][0]["code"] == "limit_routines"  # free plan: 3 routines
    set_plan(me.wid, "plus")
    assert not me.push([{"k": "routine", "id": "r_4", "create": {"name": "R4", "prompt": "x", "freq": "daily"}}])["rejected"]


def test_paused_routine_is_not_scheduled(me):
    from aiki.db import session_scope
    from aiki.models import Entity
    me.push([{"k": "routine", "id": "r_1", "create": {"name": "D", "prompt": "x", "freq": "daily", "on": True}}])
    with session_scope() as db:
        assert db.get(Entity, (me.wid, "r_1")).next_run_at
    me.push([{"k": "routine", "id": "r_1", "set": {"on": False}}])
    with session_scope() as db:
        assert db.get(Entity, (me.wid, "r_1")).next_run_at is None


def test_approvals_cannot_be_marked_sent_by_the_client(me):
    me.push([{"k": "approval", "id": "a_1", "create": {"kind": "email", "to": "x@y.com", "subject": "Hi", "body": "b", "state": "sent", "sentAt": 1}}])
    a = me.snap()["approvals"][0]
    assert a["state"] == "pending" and "sentAt" not in a
    r = me.push([{"k": "approval", "id": "a_1", "set": {"state": "sent"}}])
    assert r["rejected"][0]["code"] == "forbidden"
    assert not me.push([{"k": "approval", "id": "a_1", "set": {"subject": "Better subject"}}])["rejected"]
    assert not me.push([{"k": "approval", "id": "a_1", "set": {"state": "declined"}}])["rejected"]
    assert me.push([{"k": "approval", "id": "a_1", "set": {"subject": "Too late"}}])["rejected"][0]["code"] == "locked"


def test_files_cannot_be_invented_through_push(me):
    r = me.push([{"k": "file", "id": "f_1", "create": {"name": "x.txt", "size": 5}}])
    assert r["rejected"][0]["code"] == "use_upload"


def test_oversized_items_are_refused(me):
    r = me.push([{"k": "todo", "id": "t_big", "create": todo("t_big", desc="x" * 300_000)}])
    assert r["rejected"][0]["code"] == "too_big"


def test_activity_is_trimmed(me):
    ops = [{"k": "activity", "id": f"l_{i:03d}", "create": {"at": i, "text": f"did {i}", "helper": "aiki"}} for i in range(150)]
    me.push(ops[:75]); me.push(ops[75:])
    assert len(me.snap()["activity"]) == 100
