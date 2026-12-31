"""Counts for the /admin dashboard: who was active on which day, how fast the API answered, and when the server was up.

Revision ID: 0014
Revises: 0013
"""
from alembic import op
import sqlalchemy as sa

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

TABLES = ("use_days", "api_hours", "uptime_slots")


def upgrade() -> None:
    op.create_table("use_days",
                    sa.Column("day", sa.String(10), primary_key=True), sa.Column("user_id", sa.String(40), primary_key=True),
                    sa.Column("feature", sa.String(24), primary_key=True), sa.Column("n", sa.Integer, nullable=False, server_default="0"),
                    sa.Column("last_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_use_days_last_at", "use_days", ["last_at"])
    op.create_table("api_hours",
                    sa.Column("hour", sa.String(13), primary_key=True), sa.Column("route", sa.String(120), primary_key=True),
                    sa.Column("n", sa.Integer, nullable=False, server_default="0"), sa.Column("errors", sa.Integer, nullable=False, server_default="0"),
                    sa.Column("ms_total", sa.Float, nullable=False, server_default="0"), sa.Column("ms_max", sa.Float, nullable=False, server_default="0"),
                    *[sa.Column(f"b{i}", sa.Integer, nullable=False, server_default="0") for i in range(9)])
    op.create_table("uptime_slots", sa.Column("slot", sa.String(16), primary_key=True))
    if op.get_bind().dialect.name == "postgresql":  # as for every other table: nothing but the server may read them
        for t in TABLES:
            op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
            op.execute(f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='anon') THEN REVOKE ALL ON {t} FROM anon, authenticated; END IF; END $$")


def downgrade() -> None:
    for t in TABLES:
        op.drop_table(t)
