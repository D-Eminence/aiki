import io
import zipfile

from helpers import set_plan

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40


def up(a, name, data, **form):
    return a.c.post(a.url("/files"), files={"file": (name, data)}, data=form)


def test_upload_read_edit_delete(me):
    r = up(me, "sales.csv", b"Item,Amount\nRice,5000\nBeans,3000\n")
    assert r.status_code == 200, r.text
    f = r.json()["file"]["data"]
    assert f["kind"] == "sheet" and f["size"] == 33 and f["by"] == "me" and f["vis"] == "private"
    fid = r.json()["file"]["id"]
    c = me.c.get(me.url(f"/files/{fid}/content"))
    assert c.status_code == 200 and c.text.startswith("Item,Amount") and c.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in c.headers["content-security-policy"]
    assert me.c.put(me.url(f"/files/{fid}/text"), json={"text": "a,b\n1,2\n"}).status_code == 200
    assert me.c.get(me.url(f"/files/{fid}/content")).text == "a,b\n1,2\n"
    assert me.snap()["files"][0]["size"] == 8
    me.push([{"k": "file", "id": fid, "set": {"name": "renamed.csv"}}])
    assert me.snap()["files"][0]["name"] == "renamed.csv"
    me.push([{"k": "file", "id": fid, "del": True}])
    assert me.c.get(me.url(f"/files/{fid}/content")).status_code == 404
    assert me.snap()["files"] == []


def test_new_doc_and_html_is_never_served_as_html(me):
    r = me.c.post(me.url("/files/doc"), json={"id": "f_doc1", "name": "Notes.md", "text": "# hi"})
    assert r.status_code == 200 and r.json()["file"]["id"] == "f_doc1"
    r = me.c.post(me.url("/files/doc"), json={"name": "evil.html", "text": "<script>alert(1)</script>"})
    fid = r.json()["file"]["id"]
    c = me.c.get(me.url(f"/files/{fid}/content"))
    assert c.headers["content-type"].startswith("application/octet-stream") and "attachment" in c.headers["content-disposition"]
    assert me.c.post(me.url("/files/doc"), json={"id": "f_doc1", "name": "again.md", "text": ""}).status_code == 409


def test_upload_checks(me):
    assert up(me, "fake.png", b"this is not an image").status_code == 415
    assert up(me, "pic.png", PNG).status_code == 200
    assert up(me, "../../etc/passwd.txt", b"x").json()["file"]["data"]["name"] == "passwd.txt"


def test_private_files_are_private_and_sharing_works(me, signup):
    set_plan(me.wid, "plus")
    other = signup("tunde@example.com", "Tunde")
    tok = me.c.post(me.url("/invites"), json={"email": "tunde@example.com"}).json()["link"].split("#/invite/")[1]
    other.c.post(f"/api/invites/{tok}/accept")
    fid = up(me, "mine.txt", b"secret").json()["file"]["id"]
    assert other.c.get(me.url(f"/files/{fid}/content")).status_code == 404
    assert other.c.get(me.url("/snapshot")).json()["files"] == []
    assert other.c.put(me.url(f"/files/{fid}/text"), json={"text": "x"}).status_code == 404
    me.push([{"k": "file", "id": fid, "set": {"vis": "shared"}}])
    assert other.c.get(me.url(f"/files/{fid}/content")).text == "secret"
    assert [f["id"] for f in other.c.get(me.url("/snapshot")).json()["files"]] == [fid]
    # a teammate cannot take over visibility of someone else's file
    other.c.post(me.url("/sync/push"), json={"ops": [{"k": "file", "id": fid, "set": {"vis": "private"}}]})
    assert other.c.get(me.url(f"/files/{fid}/content")).status_code == 200


def test_cross_workspace_file_access(me, signup):
    other = signup("eve@example.com", "Eve")
    fid = up(me, "mine.txt", b"secret").json()["file"]["id"]
    assert other.c.get(me.url(f"/files/{fid}/content")).status_code == 404
    assert other.c.get(other.url(f"/files/{fid}/content")).status_code == 404


def test_storage_limit(me, monkeypatch):
    from aiki.services import plans
    monkeypatch.setitem(plans.PLANS["free"], "storage_mb", 1)
    assert up(me, "a.txt", b"x" * 700_000).status_code == 200
    r = up(me, "b.txt", b"x" * 700_000)
    assert r.status_code == 413 and r.json()["error"]["code"] == "limit_storage"


def test_upload_size_cap(me, monkeypatch):
    from aiki.config import get_settings
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    assert up(me, "big.txt", b"x" * (1024 * 1024 + 5)).status_code == 413


def test_invite_flow_and_seat_limits(me, signup):
    r = me.c.post(me.url("/invites"), json={"email": "tunde@example.com"})
    assert r.status_code == 402 and r.json()["error"]["code"] == "limit_members"  # free = just you
    set_plan(me.wid, "plus")
    r = me.c.post(me.url("/invites"), json={"email": "tunde@example.com", "role": "admin"})
    assert r.status_code == 200
    link = r.json()["link"]; tok = link.split("#/invite/")[1]
    info = me.c.get(f"/api/invites/{tok}").json()
    assert info["email"] == "tunde@example.com" and info["workspace"] and info["hasAccount"] is False
    assert any(m["status"] == "invited" for m in me.snap()["members"])
    wrong = signup("eve@example.com", "Eve")
    assert wrong.c.post(f"/api/invites/{tok}/accept").status_code == 403  # token alone is not enough
    tunde = signup("tunde@example.com", "Tunde", invite=tok)  # sign up straight from the invitation
    assert any(w["id"] == me.wid for w in tunde.user["workspaces"]) and len(tunde.user["workspaces"]) == 1
    assert me.c.get(f"/api/invites/{tok}").status_code == 404  # used up
    roles = {m["name"]: m["role"] for m in me.snap()["members"]}
    assert roles["Tunde"] == "Admin"


def test_member_management(me, signup):
    set_plan(me.wid, "business")
    users = {}
    for em, role in (("a@example.com", "admin"), ("m@example.com", "member")):
        a = signup(em, em[0].upper())
        tok = me.c.post(me.url("/invites"), json={"email": em, "role": role}).json()["link"].split("#/invite/")[1]
        a.c.post(f"/api/invites/{tok}/accept"); users[role] = a
    adm, mem = users["admin"], users["member"]
    assert mem.c.patch(me.url(f"/members/{adm.user['id']}"), json={"role": "member"}).status_code == 403
    assert adm.c.patch(me.url(f"/members/{mem.user['id']}"), json={"role": "guest"}).status_code == 200
    assert adm.c.patch(me.url(f"/members/{mem.user['id']}"), json={"role": "admin"}).status_code == 403  # only the owner makes admins
    assert adm.c.patch(me.url(f"/members/{me.user['id']}"), json={"role": "guest"}).status_code == 403  # nobody demotes the owner
    assert adm.c.delete(me.url(f"/members/{me.user['id']}")).status_code == 403
    assert mem.c.delete(me.url(f"/members/{mem.user['id']}")).status_code == 200  # leaving
    assert mem.c.get(me.url("/snapshot")).status_code == 404
    assert me.c.delete(me.url(f"/members/{adm.user['id']}")).status_code == 200


def test_workspace_create_rename_delete(me):
    r = me.c.post("/api/w", json={"name": "Shop", "template": "shop"})
    wid = r.json()["id"]
    assert me.c.patch(f"/api/w/{wid}", json={"name": "Shop Two"}).status_code == 200
    assert me.c.get(f"/api/w/{wid}/snapshot").json()["name"] == "Shop Two"
    me.c.post(f"/api/w/{wid}/files", files={"file": ("a.txt", b"hello")})
    assert me.c.delete(f"/api/w/{wid}").status_code == 200
    assert me.c.get(f"/api/w/{wid}/snapshot").status_code == 404
    assert len(me.c.get("/api/w").json()["workspaces"]) == 1


def test_export_and_account_deletion(me, signup):
    up(me, "keep.txt", b"remember me")
    me.push([{"k": "todo", "id": "t_a", "create": {"title": "x", "status": "todo", "priority": "low", "assignee": None}}])
    r = me.c.get("/api/account/export")
    assert r.status_code == 200
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = z.namelist()
    assert "aiki-data.json" in names and any(n.endswith("keep.txt") for n in names)
    assert b"remember me" in [z.read(n) for n in names if n.endswith("keep.txt")][0]
    assert me.c.post("/api/account/delete", json={"password": "nope"}).status_code == 403
    assert me.c.post("/api/account/delete", json={"password": "correct-horse-9"}).status_code == 200
    assert me.c.get("/api/auth/me").status_code == 401
    from aiki.db import session_scope
    from aiki.models import Entity, User, Workspace
    with session_scope() as db:
        assert db.query(User).count() == 0 and db.query(Workspace).count() == 0 and db.query(Entity).count() == 0
    import os
    leftovers = [f for _, _, fs in os.walk("/tmp/aiki-test-files") for f in fs]
    assert leftovers == []  # no orphaned file contents


def test_events_stream_requires_membership(me, signup):
    other = signup("eve@example.com", "Eve")
    assert other.c.get(me.url("/events")).status_code == 404
