"""team chat: channels, groups and one-to-one messages

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-11 09:00:00

- rooms, room_members, room_reads, room_posts. Row level security is switched on for each, as for every other table (see 0002).
"""
from alembic import op
import sqlalchemy as sa

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None

TABLES = ('rooms', 'room_members', 'room_reads', 'room_posts')


def upgrade() -> None:
    post_id = sa.BigInteger().with_variant(sa.Integer(), 'sqlite')
    op.create_table('rooms',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('workspace_id', sa.String(length=32), nullable=False),
    sa.Column('kind', sa.String(length=8), nullable=False),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('topic', sa.String(length=200), nullable=False),
    sa.Column('dm_key', sa.String(length=70), nullable=True),
    sa.Column('created_by', sa.String(length=32), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('archived_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('workspace_id', 'dm_key', name='uq_rooms_dm')
    )
    op.create_index(op.f('ix_rooms_workspace_id'), 'rooms', ['workspace_id'], unique=False)
    op.create_table('room_members',
    sa.Column('room_id', sa.String(length=32), nullable=False),
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('joined_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('added_by', sa.String(length=32), nullable=True),
    sa.ForeignKeyConstraint(['room_id'], ['rooms.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('room_id', 'user_id')
    )
    op.create_index(op.f('ix_room_members_user_id'), 'room_members', ['user_id'], unique=False)
    op.create_table('room_reads',
    sa.Column('room_id', sa.String(length=32), nullable=False),
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('last_read_id', post_id, nullable=False),
    sa.Column('at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['room_id'], ['rooms.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('room_id', 'user_id')
    )
    op.create_index(op.f('ix_room_reads_user_id'), 'room_reads', ['user_id'], unique=False)
    op.create_table('room_posts',
    sa.Column('id', post_id, autoincrement=True, nullable=False),
    sa.Column('room_id', sa.String(length=32), nullable=False),
    sa.Column('workspace_id', sa.String(length=32), nullable=False),
    sa.Column('author_id', sa.String(length=32), nullable=True),
    sa.Column('author_name', sa.String(length=80), nullable=False),
    sa.Column('kind', sa.String(length=8), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('call_id', sa.String(length=32), nullable=True),
    sa.Column('cid', sa.String(length=40), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('edited_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['room_id'], ['rooms.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['author_id'], ['users.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('room_id', 'author_id', 'cid', name='uq_room_posts_cid')
    )
    op.create_index('ix_room_posts_room', 'room_posts', ['room_id', 'id'], unique=False)
    op.create_index('ix_room_posts_ws_upd', 'room_posts', ['workspace_id', 'updated_at'], unique=False)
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
    for t in ('room_posts', 'room_reads', 'room_members', 'rooms'):
        op.drop_table(t)
