"""applications: grant and programme forms, drafted from facts the person has saved

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-30 12:00:00

- apply_items: one call or form, its questions and the drafted answers
- apply_facts: answers the person gave, reused on later forms
- apply_prefs: the person's own settings for this page
Row level security is switched on for the new tables (see 0002).
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None

TABLES = ('apply_items', 'apply_facts', 'apply_prefs')


def _json():
    return sa.JSON().with_variant(postgresql.JSONB(), 'postgresql')


def _owner():
    return (sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
            sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'))


def upgrade() -> None:
    op.create_table('apply_items',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('workspace_id', sa.String(length=32), nullable=False),
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('scope', sa.String(length=4), nullable=False),
    sa.Column('url', sa.Text(), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('deadline', sa.String(length=10), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('form', _json(), nullable=False),
    sa.Column('answers', _json(), nullable=False),
    sa.Column('questions', _json(), nullable=False),
    sa.Column('note', sa.Text(), nullable=False),
    sa.Column('replies', _json(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('submitted_at', sa.DateTime(timezone=True), nullable=True),
    *_owner(),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_apply_items_workspace_id'), 'apply_items', ['workspace_id'], unique=False)
    op.create_index(op.f('ix_apply_items_user_id'), 'apply_items', ['user_id'], unique=False)
    op.create_index('ix_apply_items_owner', 'apply_items', ['workspace_id', 'user_id', 'status'], unique=False)
    op.create_table('apply_facts',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('workspace_id', sa.String(length=32), nullable=False),
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('scope', sa.String(length=4), nullable=False),
    sa.Column('key', sa.String(length=200), nullable=False),
    sa.Column('question', sa.Text(), nullable=False),
    sa.Column('answer', sa.Text(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    *_owner(),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('workspace_id', 'user_id', 'scope', 'key', name='uq_apply_facts_owner_key')
    )
    op.create_index(op.f('ix_apply_facts_workspace_id'), 'apply_facts', ['workspace_id'], unique=False)
    op.create_index(op.f('ix_apply_facts_user_id'), 'apply_facts', ['user_id'], unique=False)
    op.create_table('apply_prefs',
    sa.Column('workspace_id', sa.String(length=32), nullable=False),
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('data', _json(), nullable=False),
    *_owner(),
    sa.PrimaryKeyConstraint('workspace_id', 'user_id')
    )
    op.create_index(op.f('ix_apply_prefs_user_id'), 'apply_prefs', ['user_id'], unique=False)
    if op.get_bind().dialect.name == 'postgresql':
        for t in TABLES:
            op.execute(f'alter table "{t}" enable row level security')
            op.execute(f"""
            do $$ begin
              if exists (select 1 from pg_roles where rolname = 'anon') and exists (select 1 from pg_roles where rolname = 'authenticated') then
                execute 'revoke all on "{t}" from anon, authenticated';
              end if;
            end $$""")


def downgrade() -> None:
    for t in reversed(TABLES):
        op.drop_table(t)
