"""Vercel + Supabase mode: the whole app run through a stand-in for Vercel's runtime (tests/vercel_sim.py), which uses
Vercel's own wait_until and deadline code and enforces its 4.5 MB request and response limits. Thread pools are swapped
for ones that refuse work, so anything that would rely on a thread surviving the response fails here."""
import asyncio
import io
import json
import os
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from conftest import H
from test_agent import FakeClaude, text as say, tool
from test_scheduler import make, make_due
from vercel_sim import LIMIT, RefusingPool, VercelSim
from aiki import ratelimit
from aiki.config import Settings, get_settings, reset_settings
from aiki.db import _pooler_url, engine, init_engine, session_scope
from aiki.models import Entity, RateHit, UploadChunk, Workspace, utcnow
from aiki.services import agent, bus, mailer, scheduler, store

CRON = "test-cron-secret-0123456789"
AUTH = {"Authorization": f"Bearer {CRON}"}
ROOT = Path(__file__).resolve().parent.parent.parent


@pytest.fixture(autouse=True)
def vercel_mode(monkeypatch):
    monkeypatch.setenv("SERVERLESS", "true")
    monkeypatch.setenv("CRON_SECRET", CRON)
    s = reset_settings()
    init_engine()
    monkeypatch.setattr(agent, "POOL", RefusingPool())
    monkeypatch.setattr(scheduler, "POOL", RefusingPool())
    monkeypatch.setattr(mailer, "_POOL", RefusingPool())
    yield s
    monkeypatch.undo()
    reset_settings()
    init_engine()


@pytest.fixture
def app(vercel_mode):
    from aiki.main import create_app
    return VercelSim(create_app())


@pytest.fixture
def claude(monkeypatch, vercel_mode):
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-ant-platform-key-000000")
    fc = FakeClaude()
    monkeypatch.setattr(agent, "http_client", lambda: httpx.Client(base_url="https://api.anthropic.com", transport=httpx.MockTransport(fc.handler)))
    return fc


def reply(me, chat):
    c = [c for c in me.snap()["chats"] if c["id"] == chat][0]
    return [m for m in c["msgs"] if m["role"] == "helper"][0]


# ------------------------------------------------------------------ settings and plumbing
def test_settings_switch_to_serverless_defaults(vercel_mode):
    s = vercel_mode
    assert s.is_serverless and s.rate_limit_backend == "db" and s.upload_chunk_mb == 4.0 and s.export_part_mb == 250


def test_production_on_vercel_needs_s3_and_a_cron_secret():
    base = dict(env="prod", secret_key="k" * 40, database_url="postgresql://a@b/c", serverless=True)
    with pytest.raises(Exception, match="STORAGE_BACKEND"):
        Settings(**base, storage_backend="local", cron_secret=CRON)
    with pytest.raises(Exception, match="CRON_SECRET"):
        Settings(**base, storage_backend="s3", cron_secret="")
    assert Settings(**base, storage_backend="s3", cron_secret=CRON).is_serverless


def test_supabase_pooler_urls():
    url, txn = _pooler_url("postgresql+psycopg://postgres.ref:pw@aws-0-eu.pooler.supabase.com:6543/postgres?pgbouncer=true&sslmode=require")
    assert txn and "pgbouncer" not in url and "sslmode=require" in url
    url, txn = _pooler_url("postgresql+psycopg://postgres.ref:pw@aws-0-eu.pooler.supabase.com:5432/postgres")
    assert not txn and url.endswith(":5432/postgres")


def test_engine_is_ready_for_a_transaction_pooler():
    with engine().connect() as c:
        assert c.connection.driver_connection.prepare_threshold is None  # no server-side prepared statements
        for _ in range(8):  # the same statement many times: would be prepared by default
            c.execute(text("select 1")).scalar()
    assert engine().pool.size() == 2


def test_every_table_has_row_level_security():
    with engine().connect() as c:
        open_tables = [r[0] for r in c.execute(text("select relname from pg_class c join pg_namespace n on n.oid=c.relnamespace "
                                                    "where n.nspname='public' and c.relkind='r' and not c.relrowsecurity"))]
    assert open_tables == []


def test_vercel_requirements_include_the_servers():
    names = lambda p: {l.split(">")[0].split("=")[0].split("[")[0].strip().lower() for l in p.read_text().splitlines() if l.strip() and not l.startswith(("#", "-"))}  # noqa: E731
    assert names(ROOT / "server/requirements.txt") <= names(ROOT / "requirements.txt")
    assert "vercel-cache" in names(ROOT / "requirements.txt")


def test_vercel_entry_point_exposes_the_app():
    out = subprocess.run([sys.executable, "-c", "import app; print(type(app.app).__name__)"], cwd=ROOT, capture_output=True, text=True,
                         env={**os.environ, "SERVERLESS": "true"})
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "FastAPI"
    cfg = json.loads((ROOT / "vercel.json").read_text())
    assert cfg["functions"]["app.py"]["maxDuration"] == get_settings().function_max_seconds


def test_web_app_is_built_from_source_when_not_prebuilt(monkeypatch):
    from aiki.main import create_app
    monkeypatch.setattr(get_settings(), "web_file", "/nonexistent/aiki.html")
    c = TestClient(VercelSim(create_app()))
    r = c.get("/?app=1")
    assert r.status_code == 200 and "<script>" in r.text and "script-src 'sha256-" in r.headers["content-security-policy"]


def test_big_responses_are_streamed_instead_of_refused():
    from fastapi import FastAPI
    from aiki.main import StreamLargeResponses
    big = FastAPI()

    @big.get("/big")
    def _big():
        return {"x": "a" * (6 * 1024 * 1024)}

    assert TestClient(VercelSim(big)).get("/big").status_code == 500  # what Vercel would do
    sim = VercelSim(StreamLargeResponses(big))
    r = TestClient(sim).get("/big")
    assert r.status_code == 200 and len(r.json()["x"]) == 6 * 1024 * 1024 and sim.stats["streamed_big"] == 1


def test_concurrent_cold_starts_migrate_once():
    base = os.environ["DATABASE_URL"]
    admin, fresh = base.rsplit("/", 1)[0] + "/postgres", base.rsplit("/", 1)[0] + "/aiki_migrate_race"
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute("drop database if exists aiki_migrate_race with (force)")
        c.execute("create database aiki_migrate_race")
    try:
        code = f"import sys; sys.path.insert(0, {str(ROOT / 'server')!r}); from aiki.main import run_migrations; run_migrations()"
        env = {**os.environ, "DATABASE_URL": fresh, "SERVERLESS": "true", "ENV": "test"}
        procs = [subprocess.Popen([sys.executable, "-c", code], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(4)]
        results = [p.communicate(timeout=120) + (p.returncode,) for p in procs]
        assert all(rc == 0 for _, _, rc in results), [err for _, err, rc in results if rc]
        with psycopg.connect(fresh) as c:
            from alembic.script import ScriptDirectory
            from alembic.config import Config
            cfg = Config()
            cfg.set_main_option("script_location", str(ROOT / "server" / "migrations"))
            head = ScriptDirectory.from_config(cfg).get_current_head()
            assert c.execute("select version_num from alembic_version").fetchall() == [(head,)]
    finally:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute("drop database if exists aiki_migrate_race with (force)")


# ------------------------------------------------------------------ helper replies and routines without threads
def test_chat_reply_finishes_inside_the_invocation(me, claude):
    claude.answers += [tool(("create_todo", {"title": "Buy rice"})), say("Added it.")]
    r = me.c.post(me.url("/chats/c_v1/send"), json={"text": "add a to-do to buy rice", "chat": {"title": "t", "helper": "aiki"}})
    assert r.status_code == 200, r.text
    # The response came back before the work; the stand-in runtime then waited for wait_until, as Vercel does.
    m = reply(me, "c_v1")
    assert m["state"] == "done" and m["text"] == "Added it."
    assert any(t["title"] == "Buy rice" for t in me.snap()["todos"])


def test_reply_wraps_up_before_the_deadline(me, claude, monkeypatch):
    monkeypatch.setattr(agent, "WRAP_UP_SECONDS", 2.5)

    def slow(request):
        time.sleep(1.0)
        return httpx.Response(200, json=tool(("list_todos", {})))
    monkeypatch.setattr(agent, "http_client", lambda: httpx.Client(base_url="https://api.anthropic.com", transport=httpx.MockTransport(slow)))
    from aiki.main import create_app
    short = TestClient(VercelSim(create_app(), max_seconds=4), headers=H, cookies=me.c.cookies)
    t0 = time.time()
    assert short.post(me.url("/chats/c_v2/send"), json={"text": "keep going", "chat": {"title": "t", "helper": "aiki"}}).status_code == 200
    assert time.time() - t0 < 4.5  # finished inside the 4 s "maxDuration"
    m = reply(me, "c_v2")
    assert m["state"] == "done" and agent.OUT_OF_TIME in m["text"]


def test_tick_needs_the_cron_secret(client):
    assert client.post("/api/internal/tick").status_code == 401
    assert client.post("/api/internal/tick", headers={"Authorization": "Bearer wrong"}).status_code == 401
    r = client.get("/api/internal/tick", headers=AUTH)
    assert r.status_code == 200 and r.json()["ok"] is True


def test_tick_runs_due_routines(me, claude, client):
    claude.answers.append(say("Here is your summary: 0 open to-dos."))
    make(me)
    make_due(me.wid)
    r = client.post("/api/internal/tick", headers=AUTH)
    assert r.json()["routines"] == 1
    assert any("summary" in (i.get("body") or i.get("text") or str(i)).lower() for i in me.snap()["inbox"])
    assert client.post("/api/internal/tick", headers=AUTH).json()["routines"] == 0  # claimed once only


def test_run_now_and_routine_email_go_through_wait_until(me, claude):
    claude.answers.append(say("Done the run."))
    make(me, id="r_now")
    assert me.c.post(me.url("/routines/r_now/run")).json() == {"started": True}
    r = me.snap()["routines"][0]
    assert r["runs"] and r["runs"][-1]["status"] == "ok"


def test_housekeeping_clears_leftovers_and_stuck_replies(me, client):
    from datetime import timedelta
    with session_scope() as db:
        db.add(UploadChunk(upload_id="up_old", n=0, data=b"x", created_at=utcnow() - timedelta(days=2)))
        db.add(RateHit(key="k", win=1, hits=1, expires_at=utcnow() - timedelta(minutes=1)))
        ws = db.get(Workspace, me.wid)
        store.create_entity(db, ws, "chat", {"title": "c", "helper": "aiki", "at": 1}, me.user["id"], id="c_st")
        for mid, age in (("m_recent", 200), ("m_old", 900)):
            store.create_entity(db, ws, "msg", {"role": "helper", "state": "working", "at": store.now_ms() - age * 1000, "steps": []}, me.user["id"],
                                id=mid, parent="c_st", owner=me.user["id"])
    out = client.post("/api/internal/tick", headers=AUTH).json()
    assert out["uploadChunks"] == 1 and out["rateHits"] == 1
    with session_scope() as db:
        assert db.get(Entity, (me.wid, "m_recent")).data["state"] == "working"  # may still be running on another instance
        assert db.get(Entity, (me.wid, "m_old")).data["state"] == "error"       # older than maxDuration + margin


# ------------------------------------------------------------------ files bigger than a request
def _chunked(me, data: bytes, name="big.bin", **extra):
    s = me.c.post(me.url("/files/uploads"), json={"name": name, "size": len(data), **extra})
    assert s.status_code == 200, s.text
    s = s.json()
    for n in range(s["chunks"]):
        r = me.c.put(me.url(f"/files/uploads/{s['upload']}/{n}"), content=data[n * s["chunkSize"]:(n + 1) * s["chunkSize"]],
                     headers={"content-type": "application/octet-stream"})
        assert r.status_code == 200, r.text
    return s, me.c.post(me.url(f"/files/uploads/{s['upload']}/complete"))


def test_file_over_the_request_limit_uploads_in_pieces_and_downloads_streamed(me, app):
    data = os.urandom(10 * 1024 * 1024)
    one = me.c.post(me.url("/files"), files={"file": ("big.bin", data)})
    assert one.status_code == 413 and app.stats["too_big_requests"] == 1  # what Vercel does with one big request
    s, r = _chunked(me, data, id="f_big")
    assert s["chunks"] == 3 and r.status_code == 200, r.text
    assert r.json()["file"]["data"]["size"] == len(data)
    again = me.c.post(me.url(f"/files/uploads/{s['upload']}/complete"))  # a retried "complete" gets the same file back
    assert again.status_code == 200 and again.json()["file"]["id"] == "f_big"
    got = me.c.get(me.url("/files/f_big/content"))
    assert got.status_code == 200 and got.content == data and app.stats["too_big_responses"] == 0
    with session_scope() as db:
        assert db.scalar(select(UploadChunk).limit(1)) is None  # pieces removed after joining


def test_upload_pieces_are_checked(me, signup):
    data = os.urandom(5 * 1024 * 1024)
    s = me.c.post(me.url("/files/uploads"), json={"name": "x.bin", "size": len(data)}).json()
    up = s["upload"]
    assert me.c.put(me.url(f"/files/uploads/{up}/0"), content=b"short").status_code == 422
    assert me.c.put(me.url(f"/files/uploads/{up}/9"), content=b"x").status_code == 422
    assert me.c.put(me.url(f"/files/uploads/{up[:-3]}abc/0"), content=data[:s["chunkSize"]]).status_code == 404  # tampered token
    other = signup("other@example.com", "Other Person")
    assert other.c.put(f"/api/w/{other.wid}/files/uploads/{up}/0", content=data[:s["chunkSize"]]).status_code == 404  # not theirs
    me.c.put(me.url(f"/files/uploads/{up}/0"), content=data[:s["chunkSize"]])
    assert me.c.post(me.url(f"/files/uploads/{up}/complete")).status_code == 409  # piece 1 missing
    assert me.c.post(me.url("/files/uploads"), json={"name": "huge.bin", "size": 26 * 1024 * 1024}).status_code == 413


def test_text_too_big_once_json_encoded_saves_in_pieces(me):
    assert me.c.post(me.url("/files/doc"), json={"id": "f_notes", "name": "notes.txt", "text": "hi"}).status_code == 200
    txt = "\x01\x02\x03\x04\n" * 280_000  # 1.4 MB of text, but control characters become 6-byte \u00XX in JSON
    assert len(json.dumps({"text": txt})) > LIMIT
    assert me.c.put(me.url("/files/f_notes/text"), json={"text": txt}).status_code == 413  # Vercel would refuse the JSON
    s, r = _chunked(me, txt.encode(), name="notes.txt", replace="f_notes")
    assert r.status_code == 200, r.text
    assert me.c.get(me.url("/files/f_notes/content")).content == txt.encode()


def test_export_comes_in_parts_that_each_fit(me, monkeypatch):
    monkeypatch.setattr(get_settings(), "export_part_mb", 1)
    for i in range(3):
        assert me.c.post(me.url("/files"), files={"file": (f"p{i}.bin", os.urandom(700 * 1024))}).status_code == 200
    assert me.c.get("/api/account/export/info").json() == {"parts": 3}
    seen = []
    for part in (1, 2, 3):
        r = me.c.get(f"/api/account/export?part={part}")
        assert r.status_code == 200 and f"part-{part}-of-3" in r.headers["content-disposition"]
        z = zipfile.ZipFile(io.BytesIO(r.content))
        assert z.testzip() is None
        names = z.namelist()
        assert ("aiki-data.json" in names) == (part == 1)
        seen += [n for n in names if n.startswith("files/")]
    assert len(seen) == 3
    assert me.c.get("/api/account/export?part=4").status_code == 404


# ------------------------------------------------------------------ shared state across instances
def test_rate_limits_are_kept_in_the_database():
    for _ in range(3):
        assert ratelimit.hit("t|1.2.3.4|", 3, 60)
    assert not ratelimit.hit("t|1.2.3.4|", 3, 60)
    assert not ratelimit._hits  # nothing in this process's memory
    with session_scope() as db:
        assert db.scalar(select(RateHit.hits).where(RateHit.key == "t|1.2.3.4|")) == 3


def test_client_ip_comes_from_vercel_headers(monkeypatch):
    from starlette.requests import Request
    monkeypatch.setenv("VERCEL", "1")
    req = Request({"type": "http", "headers": [(b"x-real-ip", b"102.89.1.1"), (b"x-forwarded-for", b"9.9.9.9")], "client": ("127.0.0.1", 1)})
    assert ratelimit.client_ip(req) == "102.89.1.1"


def test_watcher_nudges_streams_about_changes_made_elsewhere(me):
    bus.set_loop(None)
    with session_scope() as db:
        seq = db.get(Workspace, me.wid).change_seq
    q = bus.watch(me.wid, seq)
    try:
        with engine().begin() as c:  # "another instance" commits: no after-commit hook runs in this process
            c.execute(text("update workspaces set change_seq = change_seq + 1 where id = :w"), {"w": me.wid})
        got, end = None, time.time() + 6
        while got is None and time.time() < end:
            try:
                got = q.get_nowait()
            except asyncio.QueueEmpty:
                time.sleep(0.1)
        assert got == {"t": "changed"}
    finally:
        bus.unsubscribe(me.wid, q)


def test_event_stream_ends_before_the_deadline(me):
    from aiki.main import create_app
    short = TestClient(VercelSim(create_app(), max_seconds=20), headers=H, cookies=me.c.cookies)
    t0 = time.time()
    r = short.get(me.url("/events"))
    assert r.status_code == 200 and '"hello"' in r.text and '"bye"' in r.text
    assert 4 < time.time() - t0 < 12  # 20 s budget minus 15 s margin: the stream ends on its own, the browser reconnects


def test_config_tells_the_browser_how_to_behave(client):
    c = client.get("/api/config").json()
    assert c["live"] == "sse" and c["uploadChunkMb"] == 4.0 and c["exportPartMb"] == 250
