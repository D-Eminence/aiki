"""Checks a deployment's settings before (or after) you go live.

    cd server && python -m aiki.check            # uses the environment / .env, like the server does
    python -m aiki.check --migrate               # also applies database migrations

It connects to the database, checks the migrations and Supabase lock-down, writes, reads and deletes a test file in
storage, and checks the settings Vercel needs. Nothing else is changed.
"""
from __future__ import annotations

import secrets
import sys


def main(argv: list[str]) -> int:
    ok = True

    def report(good: bool, label: str, hint: str = ""):
        nonlocal ok
        ok = ok and good
        print(("  ok   " if good else "  FAIL ") + label + ("" if good or not hint else f"\n         {hint}"))

    print("Aiki deployment check")
    try:
        from .config import get_settings
        s = get_settings()
        report(True, f"settings load (ENV={s.env}, serverless={s.is_serverless})")
    except Exception as e:  # noqa: BLE001
        report(False, "settings load", str(e))
        return 1

    report(s.base_url.startswith("https://") or s.env != "prod", f"BASE_URL is https ({s.base_url})", "Use your public https address.")
    if s.is_serverless:
        report(len(s.cron_secret) >= 16, "CRON_SECRET is set", "Routines only run when /api/internal/tick is called with it.")
        report(s.storage_backend == "s3", "STORAGE_BACKEND=s3", "Vercel has no lasting disk.")

    try:
        from sqlalchemy import text
        from .db import engine, init_engine
        init_engine()
        with engine().connect() as c:
            ver = c.execute(text("select version()")).scalar()
        report(True, "database reachable: " + str(ver).split(",")[0])
        if "--migrate" in argv:
            from .main import run_migrations
            run_migrations()
            report(True, "migrations applied")
        from alembic.config import Config
        from alembic.script import ScriptDirectory
        from pathlib import Path
        root = Path(__file__).resolve().parent.parent
        cfg = Config(str(root / "alembic.ini"))
        cfg.set_main_option("script_location", str(root / "migrations"))
        head = ScriptDirectory.from_config(cfg).get_current_head()
        with engine().connect() as c:
            try:
                cur = c.execute(text("select version_num from alembic_version")).scalar()
            except Exception:  # noqa: BLE001
                cur = None
        report(cur == head, f"database schema is current ({cur or 'empty'} / {head})",
               "Run: python -m aiki.check --migrate   (the server also does this on start when AUTO_MIGRATE=true)")
        if engine().dialect.name == "postgresql" and cur:
            with engine().connect() as c:
                open_tables = [r[0] for r in c.execute(text(
                    "select relname from pg_class c join pg_namespace n on n.oid = c.relnamespace "
                    "where n.nspname = 'public' and c.relkind = 'r' and not c.relrowsecurity"))]
            report(not open_tables, "row level security is on for every table (Supabase Data API sees nothing)",
                   "Tables without it: " + ", ".join(open_tables))
    except Exception as e:  # noqa: BLE001
        report(False, "database", str(e))

    try:
        from .services.storage import get_storage
        st = get_storage()
        key = f"_aiki_check/{secrets.token_hex(8)}"
        st.put(key, b"aiki check")
        back = st.get(key)
        st.delete(key)
        report(back == b"aiki check", f"storage round trip ({s.storage_backend})")
    except Exception as e:  # noqa: BLE001
        report(False, f"storage ({s.storage_backend})", str(e))

    print("All good." if ok else "Something needs fixing (see FAIL above).")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
