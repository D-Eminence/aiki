"""calls and meetings: the permanent record of every call, notes, short-lived signals and recordings

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-11 14:00:00

- calls, call_people, call_notes, call_messages (chat during a call), call_signals, call_reactions, call_recordings. Row level security is switched on for each (see 0002).
- Nothing here is ever deleted by a person: a call, its people, its notes and its recordings' entries stay. Only the signals (the
  messages browsers pass to connect) are removed when a call ends, and the recording files when a workspace admin deletes them.
"""
from alembic import op
import sqlalchemy as sa

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None

TABLES = ('calls', 'call_people', 'call_notes', 'call_signals', 'call_recordings', 'call_messages', 'call_reactions')


def upgrade() -> None:
    post_id = sa.BigInteger().with_variant(sa.Integer(), 'sqlite')
    op.create_table('calls',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('workspace_id', sa.String(length=32), nullable=False),
    sa.Column('room_id', sa.String(length=32), nullable=True),
    sa.Column('kind', sa.String(length=8), nullable=False),
    sa.Column('title', sa.String(length=120), nullable=False),
    sa.Column('agenda', sa.String(length=1000), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('created_by', sa.String(length=32), nullable=True),
    sa.Column('created_by_name', sa.String(length=80), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('scheduled_for', sa.DateTime(timezone=True), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('ended_by', sa.String(length=80), nullable=True),
    sa.Column('most_people', sa.Integer(), nullable=False),
    sa.Column('recording_id', sa.String(length=32), nullable=True),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['room_id'], ['rooms.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_calls_workspace_id'), 'calls', ['workspace_id'], unique=False)
    op.create_index('ix_calls_ws_status', 'calls', ['workspace_id', 'status'], unique=False)
    op.create_index('ix_calls_ws_created', 'calls', ['workspace_id', 'created_at'], unique=False)
    op.create_table('call_people',
    sa.Column('call_id', sa.String(length=32), nullable=False),
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('invited', sa.Boolean(), nullable=False),
    sa.Column('first_joined_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('joined_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('left_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('seconds', sa.Integer(), nullable=False),
    sa.Column('joins', sa.Integer(), nullable=False),
    sa.Column('sid', sa.String(length=24), nullable=False),
    sa.Column('state', sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), 'postgresql'), nullable=False),
    sa.ForeignKeyConstraint(['call_id'], ['calls.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('call_id', 'user_id')
    )
    op.create_table('call_notes',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('call_id', sa.String(length=32), nullable=False),
    sa.Column('author_id', sa.String(length=32), nullable=True),
    sa.Column('author_name', sa.String(length=80), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['call_id'], ['calls.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_call_notes_call_id'), 'call_notes', ['call_id'], unique=False)
    op.create_table('call_signals',
    sa.Column('id', post_id, autoincrement=True, nullable=False),
    sa.Column('call_id', sa.String(length=32), nullable=False),
    sa.Column('from_user', sa.String(length=32), nullable=False),
    sa.Column('to_user', sa.String(length=32), nullable=False),
    sa.Column('kind', sa.String(length=8), nullable=False),
    sa.Column('payload', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['call_id'], ['calls.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_call_signals_to', 'call_signals', ['call_id', 'to_user', 'id'], unique=False)
    op.create_table('call_recordings',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('call_id', sa.String(length=32), nullable=False),
    sa.Column('workspace_id', sa.String(length=32), nullable=False),
    sa.Column('started_by', sa.String(length=32), nullable=True),
    sa.Column('started_by_name', sa.String(length=80), nullable=False),
    sa.Column('mime', sa.String(length=60), nullable=False),
    sa.Column('parts', sa.Integer(), nullable=False),
    sa.Column('size', sa.BigInteger(), nullable=False),
    sa.Column('seconds', sa.Integer(), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('deleted_by_name', sa.String(length=80), nullable=False),
    sa.ForeignKeyConstraint(['call_id'], ['calls.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_call_recordings_call_id'), 'call_recordings', ['call_id'], unique=False)
    op.create_table('call_messages',
    sa.Column('id', post_id, autoincrement=True, nullable=False),
    sa.Column('call_id', sa.String(length=32), nullable=False),
    sa.Column('author_id', sa.String(length=32), nullable=True),
    sa.Column('author_name', sa.String(length=80), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('cid', sa.String(length=40), nullable=True),
    sa.Column('at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['call_id'], ['calls.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('call_id', 'author_id', 'cid', name='uq_call_message_cid')
    )
    op.create_index('ix_call_messages_call', 'call_messages', ['call_id', 'id'], unique=False)
    op.create_table('call_reactions',
    sa.Column('id', post_id, autoincrement=True, nullable=False),
    sa.Column('call_id', sa.String(length=32), nullable=False),
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('emoji', sa.String(length=16), nullable=False),
    sa.Column('at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['call_id'], ['calls.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_call_reactions_call', 'call_reactions', ['call_id', 'id'], unique=False)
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
    for t in ('call_reactions', 'call_messages', 'call_recordings', 'call_signals', 'call_notes', 'call_people', 'calls'):
        op.drop_table(t)
