"""A monthly AI allowance for each person, set on /admin, and the tokens each has used.

Revision ID: 0016
Revises: 0015
"""
from alembic import op
import sqlalchemy as sa

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("ai_allowance", sa.BigInteger, nullable=True))
    op.create_table("ai_use", sa.Column("user_id", sa.String(40), primary_key=True), sa.Column("day", sa.String(10), primary_key=True),
                    sa.Column("tokens", sa.BigInteger, nullable=False, server_default="0"),
                    sa.Column("requests", sa.Integer, nullable=False, server_default="0"))
    if op.get_bind().dialect.name == "postgresql":  # as for every other table: nothing but the server may read it
        op.execute("ALTER TABLE ai_use ENABLE ROW LEVEL SECURITY")
        op.execute("DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='anon') THEN REVOKE ALL ON ai_use FROM anon, authenticated; END IF; END $$")


def downgrade() -> None:
    op.drop_table("ai_use")
    op.drop_column("users", "ai_allowance")
