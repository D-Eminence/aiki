"""The migration matches the models, and the live-update stream is closed to outsiders."""
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from conftest import make_client
from aiki.db import engine
from aiki.models import Base


def test_migrations_match_the_models():
    """If someone changes models.py and forgets the migration, this fails."""
    import aiki.models  # noqa: F401
    with engine().connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == [], f"models.py and the migrations disagree: {diff}"


def test_events_need_a_session(me, app):
    anon = make_client(app)
    r = anon.get(me.url("/events"))
    assert r.status_code == 401


def test_events_are_closed_to_non_members(me, signup):
    other = signup("other@example.com", "Other Person")
    r = other.c.get(me.url("/events"))
    assert r.status_code in (403, 404)
