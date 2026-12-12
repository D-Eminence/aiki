"""The Members page: pausing someone's access, and comments about a person with an audience."""
from helpers import set_plan


def join(me, signup, email, name, role="member"):
    set_plan(me.wid, "business")
    tok = me.c.post(me.url("/invites"), json={"email": email, "role": role}).json()["link"].split("#/invite/")[1]
    a = signup(email, name)
    assert a.c.post(f"/api/invites/{tok}/accept").status_code == 200
    return a


def uid(a):
    return a.user["id"]


def test_suspend_blocks_the_workspace_and_resume_brings_it_back(me, signup):
    tunde = join(me, signup, "tunde@example.com", "Tunde")
    assert tunde.c.get(me.url("/snapshot")).status_code == 200
    r = me.c.post(me.url(f"/members/{uid(tunde)}/suspend"), json={"suspended": True})
    assert r.status_code == 200 and r.json()["suspended"] is True
    r = tunde.c.get(me.url("/snapshot"))
    assert r.status_code == 403 and r.json()["error"]["code"] == "suspended"
    assert tunde.c.post(me.url("/sync/push"), json={"ops": []}).status_code == 403
    assert tunde.c.get(me.url("/events")).status_code == 403
    # still listed, flagged as paused, and the person's own account list says so
    m = next(x for x in me.snap()["members"] if x.get("uid") == uid(tunde))
    assert m["status"] == "suspended" and m["joined"] > 0
    ws = next(w for w in tunde.c.get("/api/auth/me").json()["user"]["workspaces"] if w["id"] == me.wid)
    assert ws.get("suspended") is True
    # resume
    assert me.c.post(me.url(f"/members/{uid(tunde)}/suspend"), json={"suspended": False}).status_code == 200
    assert tunde.c.get(me.url("/snapshot")).status_code == 200
    assert next(x for x in me.snap()["members"] if x.get("uid") == uid(tunde))["status"] == "active"
    ws = next(w for w in tunde.c.get("/api/auth/me").json()["user"]["workspaces"] if w["id"] == me.wid)
    assert "suspended" not in ws


def test_who_may_suspend(me, signup):
    tunde = join(me, signup, "tunde@example.com", "Tunde")
    ada = join(me, signup, "ada@example.com", "Ada", role="admin")
    zed = join(me, signup, "zed@example.com", "Zed", role="admin")
    # a plain member cannot
    assert tunde.c.post(me.url(f"/members/{uid(ada)}/suspend"), json={"suspended": True}).status_code == 403
    # nobody pauses themselves or the owner
    assert ada.c.post(me.url(f"/members/{uid(ada)}/suspend"), json={"suspended": True}).status_code == 403
    assert ada.c.post(me.url(f"/members/{me.user['id']}/suspend"), json={"suspended": True}).status_code == 403
    # an admin can pause a member, but only the owner can pause an admin
    assert ada.c.post(me.url(f"/members/{uid(tunde)}/suspend"), json={"suspended": True}).status_code == 200
    assert ada.c.post(me.url(f"/members/{uid(zed)}/suspend"), json={"suspended": True}).status_code == 403
    assert me.c.post(me.url(f"/members/{uid(zed)}/suspend"), json={"suspended": True}).status_code == 200
    assert me.c.post(me.url("/members/nobody/suspend"), json={"suspended": True}).status_code == 404


def test_a_paused_person_gets_no_poll_notice_and_no_badge(me, signup):
    tunde = join(me, signup, "tunde@example.com", "Tunde")
    me.c.post(me.url(f"/members/{uid(tunde)}/suspend"), json={"suspended": True})
    from aiki.db import session_scope
    from aiki.models import Entity
    from sqlalchemy import select
    me.push([{"k": "poll", "id": "p_one", "set": {"title": "Lunch?", "options": [{"id": "a", "label": "Rice"}, {"id": "b", "label": "Beans"}], "status": "open"}}])
    with session_scope() as db:
        got = db.scalars(select(Entity).where(Entity.kind == "inbox", Entity.owner_id == uid(tunde))).all()
    assert not [e for e in got if "poll" in (e.data or {}).get("title", "").lower()]
    r = tunde.c.get("/api/workspaces/badges")
    if r.status_code == 200:
        assert me.wid not in (r.json().get("counts") or r.json())


def test_comment_audience_person_or_everyone(me, signup):
    tunde = join(me, signup, "tunde@example.com", "Tunde")
    ada = join(me, signup, "ada@example.com", "Ada")
    T, A = uid(tunde), uid(ada)
    # the owner writes to Tunde: one only he can read, one for everyone
    r1 = me.c.post(me.url(f"/members/{T}/notes"), json={"body": "Please be on time.", "audience": "person"})
    r2 = me.c.post(me.url(f"/members/{T}/notes"), json={"body": "Great job on the audit!", "audience": "everyone"})
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json()["note"]["mine"] is True and r1.json()["note"]["audience"] == "person"
    def read(a, who):
        r = a.c.get(me.url(f"/members/{who}/notes"))
        assert r.status_code == 200, r.text
        return [n["body"] for n in r.json()["notes"]]
    assert read(me, T) == ["Please be on time.", "Great job on the audit!"]       # the writer reads both
    assert read(tunde, T) == ["Please be on time.", "Great job on the audit!"]    # the person it is about reads both
    assert read(ada, T) == ["Great job on the audit!"]                           # a third person reads only the public one
    # admins do not get to read a private comment either
    boss2 = join(me, signup, "boss2@example.com", "Boss Two", role="admin")
    assert read(boss2, T) == ["Great job on the audit!"]
    # the person it is about was told, with the audience stated
    inbox = [i for i in tunde.c.get(me.url("/snapshot")).json()["inbox"] if "commented on you" in i["title"]]
    assert len(inbox) == 2
    assert any("Only you can read this" in i["thread"][0]["text"] for i in inbox)
    assert any("Everyone in the workspace can read this" in i["thread"][0]["text"] for i in inbox)
    # names come with the comments
    notes = ada.c.get(me.url(f"/members/{T}/notes")).json()["notes"]
    assert notes[0]["byName"] and notes[0]["mine"] is False and notes[0]["by"] != "me"


def test_comment_rules(me, signup):
    tunde = join(me, signup, "tunde@example.com", "Tunde")
    ada = join(me, signup, "ada@example.com", "Ada")
    T = uid(tunde)
    assert me.c.post(me.url(f"/members/{me.user['id']}/notes"), json={"body": "hi me"}).status_code == 422          # not about yourself
    assert me.c.post(me.url(f"/members/{T}/notes"), json={"body": "   "}).status_code in (422,)
    assert me.c.post(me.url(f"/members/{T}/notes"), json={"body": "x", "audience": "world"}).status_code == 422
    assert me.c.post(me.url("/members/nobody/notes"), json={"body": "x"}).status_code == 404
    assert me.c.get(me.url("/members/nobody/notes")).status_code == 404
    # a guest can neither read nor write comments
    gus = join(me, signup, "gus@example.com", "Gus", role="guest")
    assert gus.c.get(me.url(f"/members/{T}/notes")).status_code == 403
    assert gus.c.post(me.url(f"/members/{T}/notes"), json={"body": "hello"}).status_code == 403
    # delete: only the writer; an admin may take down one that everyone can read, never a private one
    priv = ada.c.post(me.url(f"/members/{T}/notes"), json={"body": "private", "audience": "person"}).json()["note"]["id"]
    pub = ada.c.post(me.url(f"/members/{T}/notes"), json={"body": "public", "audience": "everyone"}).json()["note"]["id"]
    assert tunde.c.delete(me.url(f"/member-notes/{pub}")).status_code == 403
    assert me.c.delete(me.url(f"/member-notes/{priv}")).status_code == 403
    assert me.c.delete(me.url(f"/member-notes/{pub}")).status_code == 200
    assert ada.c.delete(me.url(f"/member-notes/{priv}")).status_code == 200
    assert ada.c.delete(me.url(f"/member-notes/{priv}")).status_code == 404
    # a person in another workspace cannot reach any of it
    other = signup("eve@example.com", "Eve")
    assert other.c.get(me.url(f"/members/{T}/notes")).status_code == 404
    assert other.c.delete(me.url(f"/member-notes/{priv}")).status_code == 404


def test_removing_a_member_removes_what_was_written_about_them(me, signup):
    tunde = join(me, signup, "tunde@example.com", "Tunde")
    T = uid(tunde)
    me.c.post(me.url(f"/members/{T}/notes"), json={"body": "hello", "audience": "everyone"})
    assert me.c.delete(me.url(f"/members/{T}")).status_code == 200
    from aiki.db import session_scope
    from aiki.models import MemberNote
    from sqlalchemy import select
    with session_scope() as db:
        assert db.scalars(select(MemberNote).where(MemberNote.subject_id == T)).all() == []


def test_a_paused_person_gets_no_push_alerts(me, signup, monkeypatch):
    tunde = join(me, signup, "tunde@example.com", "Tunde")
    ada = join(me, signup, "ada@example.com", "Ada")
    me.c.post(me.url(f"/members/{uid(tunde)}/suspend"), json={"suspended": True})
    from aiki.db import session_scope
    from aiki.models import Workspace
    from aiki.services import push, store
    sent = []
    monkeypatch.setattr(push, "notify", lambda ids, *a, **k: sent.append(list(ids)) or 0)
    with session_scope() as db:
        assert store.not_paused(db, me.wid, [uid(tunde), uid(ada), ""]) == [uid(ada)]
        ws = db.get(Workspace, me.wid)
        store.inbox_item(db, ws, uid(tunde), "Hello", "paused person")
        store.inbox_item(db, ws, uid(ada), "Hello", "active person")
    assert sent == [[uid(ada)]]
