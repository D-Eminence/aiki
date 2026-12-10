"""workspace polls

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-10 18:00:00

- poll_votes: who voted for which options in a workspace poll. Row level security is switched on, as for every other table (see 0002).
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('poll_votes',
    sa.Column('workspace_id', sa.String(length=32), nullable=False),
    sa.Column('poll_id', sa.String(length=64), nullable=False),
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('choices', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('workspace_id', 'poll_id', 'user_id')
    )
    if op.get_bind().dialect.name == 'postgresql':
        op.execute('alter table "poll_votes" enable row level security')
        op.execute("""
            do $$ begin
              if exists (select 1 from pg_roles where rolname = 'anon') and exists (select 1 from pg_roles where rolname = 'authenticated') then
                execute 'revoke all on "poll_votes" from anon, authenticated';
              end if;
            end $$""")


def downgrade() -> None:
    op.drop_table('poll_votes')
