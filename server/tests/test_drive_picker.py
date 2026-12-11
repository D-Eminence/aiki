"""Google Drive with the drive.file permission: people choose files in Google's file picker, and helpers can read only those."""
import json
import re
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from helpers import set_plan
from test_agent import FakeClaude, text, tool, wait_done, send  # noqa: F401
from test_google import FakeGoogle, g, connect, finish, reading, revoked  # noqa: F401
from sqlalchemy import text

from aiki.db import engine
from aiki.services import agent, google

FILE_SCOPE = "openid https://www.googleapis.com/auth/userinfo.email https://www.googleapis.com/auth/drive.file"  # as Google writes it back
FILES = {
    "pick1doc123": {"id": "pick1doc123", "name": "Product plan", "mimeType": "application/vnd.google-apps.document"},
    "pick2sheet1": {"id": "pick2sheet1", "name": "Budget 2027", "mimeType": "application/vnd.google-apps.spreadsheet"},
    "pick3txt123": {"id": "pick3txt123", "name": "notes.txt", "mimeType": "text/plain"},
    "folder12345": {"id": "folder12345", "name": "Reports", "mimeType": "application/vnd.google-apps.folder"},
    "binned12345": {"id": "binned12345", "name": "Old", "mimeType": "text/plain", "trashed": True},
}
BODIES = {"pick1doc123": "Goals for next year", "pick2sheet1": "item,amt\nrice,5\n", "pick3txt123": "remember the milk"}


@pytest.fixture
def picker(me, g, monkeypatch):
    """Drive in picked mode: read access off, picker keys set, and a Google that knows a few files (and 404s for the rest)."""
    from aiki.config import get_settings
    s = get_settings()
    monkeypatch.setattr(s, "google_read_access", False)
    monkeypatch.setattr(s, "google_picker_key", "AIzaSyFakeKeyForTests")
    monkeypatch.setattr(s, "google_project_number", "123456789012")
    g.scopes = FILE_SCOPE
    base = g.handler

    def handler(req: httpx.Request):
        u = str(req.url)
        m = re.search(r"/drive/v3/files/([A-Za-z0-9_-]+)(/export)?", u)
        if m and u.startswith("https://www.googleapis.com/drive/v3/files/"):
            g.calls.append((req.method, u.split("?")[0], ""))
            f = FILES.get(m.group(1))
            if not f:
                return httpx.Response(404, json={})
            if m.group(2) or "alt=media" in u:
                return httpx.Response(200, text=BODIES.get(m.group(1), ""))
            return httpx.Response(200, json=f)
        return base(req)

    monkeypatch.setattr(google, "http", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    return g


def connect_drive(me, g, scope="personal"):
    state, sc = connect(me, g, "gdrive", scope)
    r = finish(me, state)
    assert r.status_code == 303 and r.headers["location"] == "/#/apps?connected=gdrive", r.headers["location"]
    return sc


def pick(me, *ids):
    return me.c.post(me.url("/apps/gdrive/files"), json={"ids": list(ids)})


def test_picked_mode_needs_the_picker_set_up(me, g, monkeypatch):
    from aiki.config import get_settings
    s = get_settings()
    monkeypatch.setattr(s, "google_read_access", False)
    assert google.drive_mode() is None and "gdrive" not in google.live_apps()
    assert me.c.get("/api/config").json()["googleDrive"] is None
    assert me.c.post(me.url("/apps/gdrive/connect"), json={}).json()["error"]["code"] == "coming_soon"
    monkeypatch.setattr(s, "google_picker_key", "AIzaSyFakeKeyForTests")
    assert google.drive_mode() is None  # the project number is needed too
    monkeypatch.setattr(s, "google_project_number", "not-a-number")
    assert google.drive_mode() is None
    monkeypatch.setattr(s, "google_project_number", "123456789012")
    assert google.drive_mode() == "picked" and "gdrive" in google.live_apps()
    # no GOOGLE_PROJECT_NUMBER needed when the client id starts with the project number (it normally does); a typed one wins
    monkeypatch.setattr(s, "google_project_number", "")
    assert google.drive_mode() is None and s.google_app_id == ""
    monkeypatch.setattr(s, "google_client_id", "805379827797-abc123.apps.googleusercontent.com")
    assert s.google_app_id == "805379827797" and google.drive_mode() == "picked"
    monkeypatch.setattr(s, "google_project_number", "123456789012")
    assert s.google_app_id == "123456789012"
    cfg = me.c.get("/api/config").json()
    assert cfg["googleDrive"] == "picked" and "gdrive" in cfg["googleApps"] and cfg["googleReading"] is False


def test_the_drive_access_setting(me, monkeypatch):
    from aiki.config import get_settings
    s = get_settings()
    monkeypatch.setattr(s, "google_picker_key", "AIzaSyFakeKeyForTests")
    monkeypatch.setattr(s, "google_project_number", "123456789012")
    assert google.drive_mode() == "picked"  # the default: only files the person picks (reading is off by default)
    monkeypatch.setattr(s, "google_drive_access", "auto")
    assert google.drive_mode() == "picked"  # auto follows reading, which is off
    monkeypatch.setattr(s, "google_read_access", True)
    assert google.drive_mode() == "all"  # auto: reading is on
    monkeypatch.setattr(s, "google_drive_access", "picked")
    assert google.drive_mode() == "picked"  # a careful server owner can keep Drive narrow even with full read access
    monkeypatch.setattr(s, "google_read_access", False)
    monkeypatch.setattr(s, "google_drive_access", "all")
    assert google.drive_mode() == "picked"  # "all" cannot override switching reading off


def test_connecting_asks_google_only_for_picked_files(me, picker):
    sc = connect_drive(me, picker)
    assert "drive.file" in sc and "readonly" not in sc and "gmail" not in sc
    a = me.snap()["apps"]["gdrive"]
    assert a["state"] == "on" and a["access"] == "picked" and a["mine"] is True and a["files"] == []


def test_unticking_the_permission_does_not_connect(me, picker):
    state, _ = connect(me, picker, "gdrive")
    picker.scopes = "openid email"
    assert "error=scopes" in finish(me, state).headers["location"]
    assert "gdrive" not in me.snap()["apps"]


def test_the_picker_gets_a_token_and_what_it_needs(me, picker):
    connect_drive(me, picker)
    r = me.c.post(me.url("/apps/gdrive/picker"))
    assert r.status_code == 200
    j = r.json()
    assert j["token"].startswith("ya29.") and j["apiKey"] == "AIzaSyFakeKeyForTests" and j["appId"] == "123456789012"
    assert "application/vnd.google-apps.document" in j["mimeTypes"] and "application/pdf" not in j["mimeTypes"]
    assert j["limit"] == google.PICK_LIMIT


def test_no_picker_without_a_drive_connection_or_keys(me, picker, monkeypatch):
    assert me.c.post(me.url("/apps/gdrive/picker")).status_code == 404
    connect_drive(me, picker)
    from aiki.config import get_settings
    monkeypatch.setattr(get_settings(), "google_picker_key", "")
    assert me.c.post(me.url("/apps/gdrive/picker")).status_code == 501


def test_only_the_person_who_connected_can_open_the_picker(me, picker, signup):
    """The picker shows the Google account behind the connection, so a workspace-wide connection must not hand it to others."""
    set_plan(me.wid, "plus")
    eve = signup("eve@example.com", "Eve")
    tok = me.c.post(me.url("/invites"), json={"email": "eve@example.com", "role": "member"}).json()["link"].split("#/invite/")[1]
    eve.c.post(f"/api/invites/{tok}/accept")
    connect_drive(me, picker, scope="workspace")
    seen = eve.c.get(me.url("/snapshot")).json()["apps"]["gdrive"]
    assert seen["scope"] == "workspace" and seen["mine"] is False
    assert eve.c.post(me.url("/apps/gdrive/picker")).status_code == 404
    assert eve.c.post(me.url("/apps/gdrive/files"), json={"ids": ["pick1doc123"]}).status_code == 404
    assert me.c.post(me.url("/apps/gdrive/picker")).status_code == 200


def test_the_picker_token_is_never_wider_than_drive_file(me, picker):
    connect_drive(me, picker)
    from aiki.db import session_scope
    from aiki.models import Connection
    with session_scope() as db:
        c = db.query(Connection).one()
        c.scopes = FILE_SCOPE + " https://www.googleapis.com/auth/gmail.send"
    assert me.c.post(me.url("/apps/gdrive/picker")).status_code == 400


def test_choosing_files_checks_each_one_with_google(me, picker):
    connect_drive(me, picker)
    r = pick(me, "pick1doc123", "pick2sheet1")
    assert r.status_code == 200 and [f["name"] for f in r.json()["files"]] == ["Product plan", "Budget 2027"]
    assert sum(1 for c in picker.calls if c[1].endswith("/drive/v3/files/pick1doc123")) == 1  # the name comes from Google, not the browser
    files = me.snap()["apps"]["gdrive"]["files"]
    assert {f["id"] for f in files} == {"pick1doc123", "pick2sheet1"} and all(f["at"] > 0 for f in files)
    again = pick(me, "pick1doc123")  # choosing it again changes nothing
    assert again.status_code == 200 and len(me.snap()["apps"]["gdrive"]["files"]) == 2


def test_files_google_does_not_vouch_for_are_refused(me, picker):
    connect_drive(me, picker)
    r = pick(me, "neverpicked99")  # an id the person did not pick: Google answers 404 for drive.file
    assert r.status_code == 400 and r.json()["error"]["code"] == "google" and "choose it again" in r.json()["error"]["message"]
    assert pick(me, "folder12345").status_code == 400
    assert pick(me, "binned12345").status_code == 400
    assert pick(me, "bad id!").status_code == 400
    assert pick(me).status_code == 400
    assert pick(me, *[f"id{i:08d}" for i in range(google.PICK_BATCH + 1)]).status_code == 422
    assert me.snap()["apps"]["gdrive"]["files"] == []


def test_a_connection_holds_at_most_the_pick_limit(me, picker, monkeypatch):
    monkeypatch.setattr(google, "PICK_LIMIT", 2)
    connect_drive(me, picker)
    assert pick(me, "pick1doc123", "pick2sheet1").status_code == 200
    assert pick(me, "pick3txt123").status_code == 400
    assert pick(me, "pick2sheet1").status_code == 200  # one it already has does not count again
    assert me.c.delete(me.url("/apps/gdrive/files/pick1doc123")).status_code == 200
    assert pick(me, "pick3txt123").status_code == 200


def test_taking_a_file_off_the_list(me, picker, signup):
    connect_drive(me, picker)
    pick(me, "pick1doc123")
    stranger = signup("mallory@example.com", "Mallory")
    assert stranger.c.delete(me.url("/apps/gdrive/files/pick1doc123")).status_code in (403, 404)
    assert len(me.snap()["apps"]["gdrive"]["files"]) == 1
    assert me.c.delete(me.url("/apps/gdrive/files/pick1doc123")).status_code == 200
    assert me.c.delete(me.url("/apps/gdrive/files/pick1doc123")).status_code == 404
    assert me.snap()["apps"]["gdrive"]["files"] == []


def test_helpers_can_read_only_the_picked_files(me, picker, monkeypatch):
    fc = FakeClaude()
    monkeypatch.setattr(agent, "http_client", lambda: httpx.Client(base_url="https://api.anthropic.com", transport=httpx.MockTransport(fc.handler)))
    from aiki.config import get_settings
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-ant-x-000000000000")
    set_plan(me.wid, "plus")
    connect_drive(me, picker)
    pick(me, "pick1doc123", "pick2sheet1")
    fc.answers = [tool(("drive_search", {"query": ""}), ("drive_search", {"query": "budget"}), ("drive_read", {"id": "pick1doc123"}),
                       ("drive_read", {"id": "pick3txt123"}), ("drive_read", {"id": "folder12345"})), text("done")]
    send(me, "what is in my drive")
    wait_done(me)
    defs = {t["name"]: t for t in fc.requests[0]["body"]["tools"]}
    assert {"drive_search", "drive_read"} <= set(defs) and "chose to share" in defs["drive_search"]["description"]
    assert defs["drive_search"]["input_schema"]["required"] == []  # listing everything needs no query
    res = fc.requests[1]["body"]["messages"][-1]["content"]
    out = [r["content"] for r in res]
    assert {x["name"] for x in json.loads(out[0])} == {"Product plan", "Budget 2027"}
    assert [x["name"] for x in json.loads(out[1])] == ["Budget 2027"]
    assert out[2] == "Goals for next year"
    assert "not shared with Aiki" in out[3] and "not shared with Aiki" in out[4]  # a real Drive file, but never picked
    assert not any(c[1].endswith("/files/pick3txt123") for c in picker.calls)  # refused before asking Google


def test_a_helper_is_told_how_to_share_files_when_none_are_chosen(me, picker, monkeypatch):
    fc = FakeClaude()
    monkeypatch.setattr(agent, "http_client", lambda: httpx.Client(base_url="https://api.anthropic.com", transport=httpx.MockTransport(fc.handler)))
    from aiki.config import get_settings
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-ant-x-000000000000")
    set_plan(me.wid, "plus")
    connect_drive(me, picker)
    fc.answers = [tool(("drive_search", {})), text("Nothing is shared yet.")]
    send(me, "what is in my drive")
    wait_done(me)
    got = json.loads(fc.requests[1]["body"]["messages"][-1]["content"][0]["content"])
    assert got["files"] == [] and "Choose files" in got["note"] and "cannot see any other file" in got["note"]


def test_taking_a_file_off_the_list_stops_helpers_reading_it(me, picker, monkeypatch):
    connect_drive(me, picker)
    pick(me, "pick3txt123")
    from aiki.db import session_scope
    from aiki.models import Connection
    with session_scope() as db:
        conn = db.query(Connection).one()
        assert google.drive_read(db, conn, "pick3txt123") == "remember the milk"
    me.c.delete(me.url("/apps/gdrive/files/pick3txt123"))
    with session_scope() as db:
        conn = db.query(Connection).one()
        assert "not shared with Aiki" in google.drive_read(db, conn, "pick3txt123")
        assert google.drive_search(db, conn, "") == []


def test_disconnecting_forgets_the_files(me, picker):
    connect_drive(me, picker)
    pick(me, "pick1doc123", "pick2sheet1")
    assert me.c.delete(me.url("/apps/gdrive")).status_code == 200
    from aiki.db import session_scope
    from aiki.models import DrivePick
    with session_scope() as db:
        assert db.query(DrivePick).count() == 0
    assert any(c[1].startswith("https://oauth2.googleapis.com/revoke") for c in picker.calls)


def test_an_old_whole_drive_connection_must_be_reconnected_when_the_server_goes_narrow(me, g, reading, monkeypatch):
    """Connected while the server read the whole Drive; the owner then chose picked files only. Helpers lose it, and the
    picker is not offered, until the person connects again. The app says "reconnect to use the narrower permission", and
    reconnecting revokes the old token before the narrow consent."""
    from aiki.config import get_settings
    from aiki.db import session_scope
    from aiki.models import Connection
    s = get_settings()
    monkeypatch.setattr(s, "google_picker_key", "AIzaSyFakeKeyForTests")
    monkeypatch.setattr(s, "google_project_number", "123456789012")
    connect_drive(me, g)  # reading on, auto: whole-Drive read only
    a = me.snap()["apps"]["gdrive"]
    assert a["access"] == "all" and "broader" not in a
    monkeypatch.setattr(s, "google_drive_access", "picked")
    a = me.snap()["apps"]["gdrive"]
    assert a["access"] == "off" and "files" not in a and a["broader"] is True
    assert me.c.post(me.url("/apps/gdrive/picker")).status_code == 400
    assert pick(me, "pick1doc123").status_code == 400
    # Reconnect: the old whole-Drive token is revoked first, then the person agrees to drive.file only
    assert not revoked(g)
    g.scopes = FILE_SCOPE
    state, scope = connect(me, g, "gdrive")
    assert "drive.file" in scope and "drive.readonly" not in scope and len(revoked(g)) == 1
    with session_scope() as db:
        c = db.query(Connection).one()
        assert c.refresh_token_enc is None and c.scopes == "" and c.state == "needs_reconnect"
    assert finish(me, state).headers["location"] == "/#/apps?connected=gdrive"
    a = me.snap()["apps"]["gdrive"]
    assert a["access"] == "picked" and a["state"] == "on" and "broader" not in a


def test_a_whole_drive_connection_keeps_working_as_before(me, g, reading, monkeypatch):
    fc = FakeClaude()
    monkeypatch.setattr(agent, "http_client", lambda: httpx.Client(base_url="https://api.anthropic.com", transport=httpx.MockTransport(fc.handler)))
    from aiki.config import get_settings
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-ant-x-000000000000")
    set_plan(me.wid, "plus")
    connect_drive(me, g)
    fc.answers = [tool(("drive_search", {"query": "budget"}), ("drive_read", {"id": "d1doc12345"})), text("ok")]
    send(me, "look")
    wait_done(me)
    defs = {t["name"]: t for t in fc.requests[0]["body"]["tools"]}
    assert "Search Google Drive file names" in defs["drive_search"]["description"] and defs["drive_search"]["input_schema"]["required"] == ["query"]
    out = [r["content"] for r in fc.requests[1]["body"]["messages"][-1]["content"]]
    assert json.loads(out[0])[0]["name"] == "Budget" and out[1].startswith("item,amt")
    assert me.c.post(me.url("/apps/gdrive/picker")).status_code == 400  # nothing to pick: the whole Drive is already readable


def test_the_picker_page_has_its_own_policy_and_the_app_keeps_its_strict_one(me, monkeypatch):
    import base64
    import hashlib
    r = me.c.get("/drive-picker?w=w_1")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    csp = r.headers["content-security-policy"]
    scripts = re.findall(r"<script>(.*?)</script>", r.text, re.S)
    assert len(scripts) == 1
    assert "'sha256-" + base64.b64encode(hashlib.sha256(scripts[0].encode()).digest()).decode() + "'" in csp  # the one inline script is pinned
    assert "https://apis.google.com" in csp and "frame-src https://docs.google.com" in csp and "frame-ancestors 'self'" in csp
    assert "'unsafe-inline'" not in csp.split("style-src")[0] and "unsafe-eval" not in csp  # no inline or eval scripts
    assert "'none'" in csp.split(";")[0]  # default-src
    assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin" and r.headers["cache-control"] == "no-store"
    assert "x-frame-options" in {k.lower() for k in r.headers} and r.headers["x-frame-options"].upper() == "SAMEORIGIN"
    assert "X-Requested-With" in scripts[0] and "location.origin" in scripts[0]  # sends the CSRF header, and only talks to its own app window
    # the main app's policy still lets no Google host run scripts or be framed
    from aiki.main import _csp
    app_csp = _csp("<script>var a=1</script>")
    assert "google" not in app_csp and "frame-src 'self' blob:" in app_csp


def test_a_connection_saved_the_way_google_really_writes_its_scopes_can_open_the_picker(me, picker):
    """Google reports the email permission as its long address (userinfo.email), not "email". Treating only the short name as harmless
    refused every real Drive connection with "This Drive connection does not use the file picker"."""
    connect_drive(me, picker)
    with engine().begin() as c:
        c.execute(text("update connections set scopes=:s where app_id='gdrive'"),
                  {"s": "openid https://www.googleapis.com/auth/userinfo.email https://www.googleapis.com/auth/userinfo.profile https://www.googleapis.com/auth/drive.file"})
    r = me.c.post(me.url("/apps/gdrive/picker"))
    assert r.status_code == 200 and r.json()["token"].startswith("ya29."), r.text
    # something wider than the picked files is still refused, so the picker page can never use its token for anything else
    with engine().begin() as c:
        c.execute(text("update connections set scopes=:s where app_id='gdrive'"),
                  {"s": "openid https://www.googleapis.com/auth/userinfo.email https://www.googleapis.com/auth/drive.file https://www.googleapis.com/auth/gmail.send"})
    assert me.c.post(me.url("/apps/gdrive/picker")).status_code == 400
