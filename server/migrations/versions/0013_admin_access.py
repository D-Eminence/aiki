"""admin controls: parts switched off per person, and switches for everybody

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-31 09:00:00

- users.limits: the parts of Aiki switched off for that person
- app_settings: settings for the whole of Aiki (what is switched off for everybody)
Row level security is switched on for the new table (see 0002).
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None


def _json():
    return sa.JSON().with_variant(postgresql.JSONB(), 'postgresql')


def upgrade() -> None:
    op.add_column('users', sa.Column('limits', _json(), nullable=False, server_default=sa.text("'[]'")))
    op.create_table('app_settings',
    sa.Column('key', sa.String(length=32), nullable=False),
    sa.Column('value', _json(), nullable=False),
    sa.PrimaryKeyConstraint('key')
    )
    if op.get_bind().dialect.name == 'postgresql':
        op.execute('alter table "app_settings" enable row level security')
        op.execute("""
        do $$ begin
          if exists (select 1 from pg_roles where rolname = 'anon') and exists (select 1 from pg_roles where rolname = 'authenticated') then
            execute 'revoke all on "app_settings" from anon, authenticated';
          end if;
        end $$""")


def downgrade() -> None:
    op.drop_table('app_settings')
    op.drop_column('users', 'limits')
