"""/admin (off by default, only for confirmed admin emails, counts only) and the speed work: few queries per request, a page that can
answer 304, a Server-Timing header, and a start-up that does not run migrations when the database is already current."""
import gzip
import time

import pytest
from sqlalchemy import event, text

from aiki import metrics
from aiki.config import get_settings
from aiki.db import engine
from aiki.models import User


class Queries:
    def __init__(self):
        self.n = 0

    def __enter__(self):
        event.listen(engine(), "before_cursor_execute", self.hook)
        return self

    def __exit__(self, *a):
        event.remove(engine(), "before_cursor_execute", self.hook)

    def hook(self, *a):
        self.n += 1


@pytest.fixture
def admin_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "admin_emails", "boss@example.com, Second@Example.com")


def confirm(email):
    with engine().begin() as c:
        c.execute(text("update users set email_verified=true where email=:e"), {"e": email})


# ------------------------------------------------------------------ /admin
def test_admin_is_off_when_the_admin_list_is_emptied(client, signup, monkeypatch):
    monkeypatch.setattr(get_settings(), "admin_emails", "")
    me = signup("boss@example.com")
    confirm("boss@example.com")
    assert client.get("/admin").status_code == 404
    assert me.c.get("/api/admin/overview").status_code == 404 and client.get("/api/admin/overview").status_code == 404  # same answer signed in or not


def test_only_a_confirmed_admin_email_gets_the_numbers(admin_on, client, signup):
    assert client.get("/api/admin/overview").status_code == 401  # signed out: the page asks you to sign in
    other = signup("someone@example.com")
    assert other.c.get("/api/admin/overview").status_code == 404  # signed in, not an admin: "Not found"
    boss = signup("boss@example.com")
    assert boss.c.get("/api/admin/overview").status_code == 404  # on the list, but never confirmed the address: a stranger could have typed it
    confirm("boss@example.com")
    r = boss.c.get("/api/admin/overview")
    assert r.status_code == 200
    d = r.json()
    assert d["users"]["total"] == 2 and d["users"]["confirmed"] == 1 and d["workspaces"]["total"] == 2
    # an address on the list matches whatever capitals it was written in
    second = signup("second@example.com")
    confirm("second@example.com")
    assert second.c.get("/api/admin/overview").status_code == 200


def test_the_overview_has_counts_only_and_masked_emails(admin_on, signup):
    boss = signup("boss@example.com", name="Big Boss")
    confirm("boss@example.com")
    boss.c.get(boss.url("/sync/pull?cursor=0"))
    raw = boss.c.get("/api/admin/overview").text
    d = boss.c.get("/api/admin/overview").json()
    assert any(r["route"] == "GET /api/w/{wid}/sync/pull" and r["queries"] <= 13 for r in d["latency"]["routes"]), d["latency"]["routes"]
    assert "Secret plan" not in raw and "boss@example.com" not in raw and "password" not in raw.lower() and "token" not in raw.lower().replace("tokens", "")
    assert d["recent"][0]["email"] == "b***@example.com" and d["recent"][0]["name"] == "Big Boss"
    assert len(d["signups"]) == 14 and sum(x["n"] for x in d["signups"]) == 1
    assert d["health"]["migration"]["ok"] is True and d["health"]["dbPingMedianMs"] >= 0
    assert set(d["latency"]) >= {"apiP50", "apiP95", "apiUnder200", "routes", "slow", "coldStartMs"}
    # settings show on/off, never values
    assert all(not isinstance(v, str) or v in ("local", "s3", "sse", "poll", "picked", "all") for v in d["settings"].values())


def test_the_admin_page_is_a_fixed_page_with_no_data_and_a_tight_policy(admin_on, client):
    r = client.get("/admin")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store" and "noindex" in r.headers["x-robots-tag"]
    csp = r.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "script-src 'sha256-" in csp and "'unsafe-inline'" not in csp and "frame-ancestors 'none'" in csp
    assert "boss@example.com" not in r.text and "api/admin/overview" in r.text  # the numbers come from the API, which checks who is asking


def test_google_connections_with_the_old_wider_permission_are_counted(admin_on, signup):
    from aiki.models import Connection
    from aiki.db import SessionLocal
    boss = signup("boss@example.com")
    confirm("boss@example.com")
    db = SessionLocal()
    uid = db.query(User).filter_by(email="boss@example.com").one().id
    db.add(Connection(workspace_id=boss.wid, user_id=uid, app_id="gmail", scope="personal", account_email="x@gmail.com",
                      scopes="https://www.googleapis.com/auth/gmail.send https://www.googleapis.com/auth/gmail.readonly", state="on"))
    db.commit(); db.close()
    g = boss.c.get("/api/admin/overview").json()["google"]
    assert g["gmail"] == {"connected": 1, "needsReconnect": 0, "broader": 1}


# ------------------------------------------------------------------ speed
def test_every_api_answer_says_how_long_it_took_and_how_many_queries_ran(me):
    r = me.c.get("/api/auth/me")
    t = r.headers["server-timing"]
    assert t.startswith("app;dur=") and "db;dur=" in t and 'desc="2 queries"' in t, t
    assert metrics.summary()["requests"] >= 1


def test_query_budget_for_the_requests_every_screen_makes(me):
    """Each query is a round trip to the database. A sign-in check is one query, a workspace check one more; do not let them creep back up."""
    with Queries() as q:
        assert me.c.get("/api/auth/me").status_code == 200
    assert q.n <= 2, q.n
    with Queries() as q:
        assert me.c.get(me.url("/sync/pull?cursor=0")).status_code == 200
    assert q.n <= 13, q.n
    with Queries() as q:
        assert me.c.get(me.url("/snapshot")).status_code == 200
    assert q.n <= 13, q.n


def test_the_app_page_can_answer_304_and_is_sent_compressed(client, tmp_path, monkeypatch):
    page = tmp_path / "aiki.html"
    page.write_text("<!doctype html><title>Aiki</title><script>var a=1</script>" + "x" * 5000)
    st = get_settings()
    monkeypatch.setattr(st, "web_file", str(page))
    monkeypatch.setattr(st, "landing_page", False)
    from aiki.main import create_app
    from fastapi.testclient import TestClient
    c = TestClient(create_app())
    r = c.get("/", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers["content-encoding"] == "gzip" and "Aiki" in r.text and r.headers["x-aiki-page"] == "app"
    etag = r.headers["etag"]
    assert etag.startswith('"') and "no-cache" in r.headers["cache-control"] and "Accept-Encoding" in r.headers["vary"]
    again = c.get("/", headers={"If-None-Match": etag, "Accept-Encoding": "gzip"})
    assert again.status_code == 304 and again.content == b"" and again.headers["etag"] == etag
    assert c.get("/", headers={"If-None-Match": "W/" + etag}).status_code == 304  # a proxy may weaken the tag
    plain = c.get("/", headers={"Accept-Encoding": "identity"})
    assert plain.status_code == 200 and "content-encoding" not in plain.headers and plain.content.startswith(b"<!doctype html>")
    page.write_text("<!doctype html><title>Aiki 2</title>")
    import os
    os.utime(page, (time.time() + 5, time.time() + 5))
    new = c.get("/", headers={"If-None-Match": etag})
    assert new.status_code == 200 and "Aiki 2" in new.text and new.headers["etag"] != etag  # a new version is sent in full


def test_start_up_skips_alembic_when_the_database_is_already_current(monkeypatch):
    from alembic import command
    from aiki import main
    called = []
    monkeypatch.setattr(command, "upgrade", lambda *a, **k: called.append(a))
    main.run_migrations()
    assert called == []  # already at the latest version: one small query, no migration run
    with engine().begin() as c:
        c.execute(text("update alembic_version set version_num='0000'"))
    try:
        main.run_migrations()
        assert len(called) == 1  # behind: Alembic is asked to do the work
    finally:
        with engine().begin() as c:
            from alembic.config import Config
            from alembic.script import ScriptDirectory
            from pathlib import Path
            root = Path(main.__file__).resolve().parent.parent
            cfg = Config(str(root / "alembic.ini")); cfg.set_main_option("script_location", str(root / "migrations"))
            c.execute(text("update alembic_version set version_num=:v"), {"v": ScriptDirectory.from_config(cfg).get_current_head()})


def test_nobody_is_an_admin_unless_set_and_the_address_must_be_confirmed(client, signup, monkeypatch):
    """There is no built-in admin. Once one is set, typing the address when signing up is not enough: it must be confirmed."""
    assert get_settings().admin_set == set() and client.get("/admin").status_code == 404
    monkeypatch.setattr(get_settings(), "admin_emails", "aikiworkflow@gmail.com")
    me = signup("AikiWorkflow@gmail.com")
    assert client.get("/admin").status_code == 200
    assert me.c.get("/api/admin/overview").status_code == 404  # signed in with the address, but never proved it is theirs
    other = signup("someone@example.com")
    confirm("someone@example.com")
    assert other.c.get("/api/admin/overview").status_code == 404


def test_resetting_the_password_through_the_emailed_link_confirms_the_address_and_opens_admin(client, signup, monkeypatch):
    from aiki.services import mailer
    from fastapi.testclient import TestClient
    monkeypatch.setattr(get_settings(), "admin_emails", "aikiworkflow@gmail.com")
    me = signup("aikiworkflow@gmail.com")
    assert me.c.get("/api/admin/overview").status_code == 404  # not confirmed yet
    c = TestClient(client.app, headers={"X-Requested-With": "aiki-web"})
    assert c.post("/api/auth/forgot", json={"email": "aikiworkflow@gmail.com"}).status_code == 200
    mail = [m for m in mailer.OUTBOX if m["to"] == "aikiworkflow@gmail.com"][-1]
    import re
    tok = re.search(r"#/reset/([\w-]+)", mail["text"]).group(1)
    assert c.post("/api/auth/reset", json={"token": tok, "password": "a brand new pass 4417"}).status_code == 200
    r = c.post("/api/auth/login", json={"email": "aikiworkflow@gmail.com", "password": "a brand new pass 4417"})
    assert r.status_code == 200
    assert c.get("/api/admin/overview").status_code == 200  # the link proved they can read that inbox, so the address counts as confirmed
