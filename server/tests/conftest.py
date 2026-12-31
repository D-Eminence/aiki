import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("DATABASE_URL", "postgresql://aiki@localhost:5433/aiki_test")
os.environ["ENV"] = "test"
os.environ["SECRET_KEY"] = "test-secret-key-test-secret-key-0123456789"
os.environ["STORAGE_DIR"] = "/tmp/aiki-test-files"
os.environ["RUN_SCHEDULER"] = "false"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["GOOGLE_CLIENT_ID"] = ""
os.environ["PAYSTACK_SECRET_KEY"] = ""
os.environ["SMTP_HOST"] = ""
os.environ["BASE_URL"] = "http://testserver"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from aiki import ratelimit  # noqa: E402
from aiki.config import reset_settings  # noqa: E402
from aiki.db import engine, init_engine  # noqa: E402
from aiki.services import mailer  # noqa: E402
from aiki.services.storage import reset_storage  # noqa: E402

H = {"X-Requested-With": "aiki-web"}


@pytest.fixture(scope="session", autouse=True)
def _db():
    reset_settings()
    init_engine()
    with engine().begin() as c:
        c.execute(text("drop schema public cascade"))
        c.execute(text("create schema public"))
    from aiki.main import run_migrations
    run_migrations()
    yield


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    # The server ships with FREE_FOR_ALL on (no Free plan limits). Most tests check those limits, so they run with it off;
    # test_free_for_all.py turns it on.
    from aiki.config import get_settings
    monkeypatch.setattr(get_settings(), "free_for_all", False)
    # The server ships with ALLOW_OWN_API_KEY off. The older tests exercise workspaces that bring their own key, so they run with it on;
    # test_own_key_off.py turns it off.
    monkeypatch.setattr(get_settings(), "allow_own_key", True)
    # A helper started by the previous test may still be finishing its last database write. Let it end before the tables
    # are wiped, otherwise TRUNCATE can deadlock with it (that was a rare test-only flake).
    from concurrent.futures import ThreadPoolExecutor
    from aiki.services import agent, applications, scheduler
    agent.POOL.shutdown(wait=True)
    agent.POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="aiki-agent")
    scheduler.POOL.shutdown(wait=True)
    scheduler.POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="aiki-routine")
    applications.POOL.shutdown(wait=True)
    applications.POOL = ThreadPoolExecutor(max_workers=3, thread_name_prefix="aiki-apply")
    with engine().begin() as c:
        names = [r[0] for r in c.execute(text("select tablename from pg_tables where schemaname='public' and tablename<>'alembic_version'"))]
        c.execute(text("truncate " + ", ".join(names) + " restart identity cascade"))
    ratelimit.reset()
    from aiki.services import usage
    usage.reset()   # counts still in memory belong to the previous test
    mailer.OUTBOX.clear()
    reset_storage()
    import shutil
    shutil.rmtree("/tmp/aiki-test-files", ignore_errors=True)
    yield


@pytest.fixture
def app():
    from aiki.main import create_app
    return create_app()


def make_client(app):
    c = TestClient(app, headers=H)
    return c


@pytest.fixture
def client(app):
    return make_client(app)


class Account:
    def __init__(self, c, user, wid):
        self.c, self.user, self.wid = c, user, wid

    def url(self, p=""):
        return f"/api/w/{self.wid}{p}"

    def push(self, ops):
        r = self.c.post(self.url("/sync/push"), json={"ops": ops})
        assert r.status_code == 200, r.text
        return r.json()

    def pull(self, cursor=0):
        r = self.c.get(self.url(f"/sync/pull?cursor={cursor}"))
        assert r.status_code == 200, r.text
        return r.json()

    def snap(self):
        r = self.c.get(self.url("/snapshot"))
        assert r.status_code == 200, r.text
        return r.json()


@pytest.fixture
def signup(app):
    def _signup(email="amina@example.com", name="Amina Bello", password="correct-horse-9", invite=None):
        c = make_client(app)
        body = {"name": name, "email": email, "password": password, "tz": "Africa/Lagos"}
        if invite:
            body["invite"] = invite
        r = c.post("/api/auth/signup", json=body)
        assert r.status_code == 200, r.text
        u = r.json()["user"]
        return Account(c, u, u["workspaces"][0]["id"])
    return _signup


@pytest.fixture
def me(signup):
    return signup()
