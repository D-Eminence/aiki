"""Database engine and session helpers (SQLAlchemy 2, synchronous)."""
from __future__ import annotations

from contextlib import contextmanager
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from .config import get_settings

_engine: Engine | None = None
_Session: sessionmaker | None = None


def _pooler_url(url: str) -> tuple[str, bool]:
    """Strips "pgbouncer=true" (copied from Supabase or Prisma docs; psycopg rejects it) and says whether the URL
    points at a transaction-mode pooler, where prepared statements and LISTEN do not work."""
    parts = urlsplit(url)
    q = parse_qsl(parts.query, keep_blank_values=True)
    flagged = any(k == "pgbouncer" and v.lower() in ("1", "true", "yes") for k, v in q)
    if any(k == "pgbouncer" for k, _ in q):  # only rebuild the URL when there is something to remove
        url = urlunsplit(parts._replace(query=urlencode([(k, v) for k, v in q if k != "pgbouncer"])))
    try:
        port = parts.port
    except ValueError:
        port = None
    return url, flagged or port == 6543


def init_engine(url: str | None = None) -> Engine:
    global _engine, _Session
    s = get_settings()
    url = url or s.database_url
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    kw: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kw["connect_args"] = {"check_same_thread": False}
    else:
        url, txn_pooler = _pooler_url(url)
        if txn_pooler or s.is_serverless:
            # Supabase's transaction pooler (port 6543) hands each transaction to any free server connection, so
            # server-side prepared statements would collide. Vercel runs many small instances: keep few connections each.
            kw["connect_args"] = {"prepare_threshold": None}
        if s.is_serverless:
            kw.update(pool_size=2, max_overflow=8, pool_recycle=300, pool_timeout=20)
        else:
            kw.update(pool_size=10, max_overflow=20, pool_recycle=1800)
    _engine = create_engine(url, **kw)
    from . import metrics
    metrics.attach(_engine)
    if url.startswith("sqlite"):
        @event.listens_for(_engine, "connect")
        def _fk(dbapi, _):  # pragma: no cover
            cur = dbapi.cursor(); cur.execute("PRAGMA foreign_keys=ON"); cur.close()
    _Session = sessionmaker(bind=_engine, expire_on_commit=False, autoflush=False)
    return _engine


def engine() -> Engine:
    return _engine or init_engine()


def is_postgres() -> bool:
    return engine().dialect.name == "postgresql"


def SessionLocal() -> Session:
    if _Session is None:
        init_engine()
    return _Session()  # type: ignore[misc]


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope():
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
