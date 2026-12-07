from alembic import context
from sqlalchemy import pool, text

from aiki import models  # noqa: F401
from aiki.config import get_settings
from aiki.db import engine as get_engine, init_engine

target_metadata = models.Base.metadata
# Any fixed number: every instance that starts at the same moment (Vercel starts many) queues on this lock, so only one
# applies the migrations and the rest see them already done. It is released when the transaction ends, which also
# makes it safe behind Supabase's transaction pooler.
MIGRATION_LOCK = 7_242_011


def run_migrations_online():
    connectable = context.config.attributes.get("connection")
    if connectable is None:
        init_engine()
        connectable = get_engine()
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            if connection.dialect.name == "postgresql":
                connection.execute(text("select pg_advisory_xact_lock(:k)"), {"k": MIGRATION_LOCK})
            context.run_migrations()
        connection.commit()


run_migrations_online()
