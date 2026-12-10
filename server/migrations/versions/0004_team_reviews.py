"""scores, penalties and policy agreements

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-10 12:00:00

- member_stats: each person's points, streak, best streak and recorded penalty amount in a workspace.
- score_events: every point earned and every miss or penalty, with who it was about and who was on the other side.
- policy_acks: who agreed to which version of a workspace policy, and when.
Row level security is switched on for the new tables, as for every other table (see 0002).
"""
from alembic import op
import sqlalchemy as sa

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None

TABLES = ['member_stats', 'score_events', 'policy_acks']


def upgrade() -> None:
    op.create_table('member_stats',
    sa.Column('workspace_id', sa.String(length=32), nullable=False),
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('points', sa.Integer(), nullable=False),
    sa.Column('streak', sa.Integer(), nullable=False),
    sa.Column('best', sa.Integer(), nullable=False),
    sa.Column('naira', sa.BigInteger(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('workspace_id', 'user_id')
    )
    op.create_table('score_events',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('workspace_id', sa.String(length=32), nullable=False),
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('kind', sa.String(length=8), nullable=False),
    sa.Column('reason', sa.String(length=12), nullable=False),
    sa.Column('points', sa.Integer(), nullable=False),
    sa.Column('naira', sa.BigInteger(), nullable=False),
    sa.Column('ref_type', sa.String(length=8), nullable=False),
    sa.Column('ref_id', sa.String(length=64), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('other_id', sa.String(length=32), nullable=True),
    sa.Column('note', sa.String(length=300), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('waived_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('waived_by', sa.String(length=32), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_score_events_workspace_id'), 'score_events', ['workspace_id'], unique=False)
    op.create_index(op.f('ix_score_events_user_id'), 'score_events', ['user_id'], unique=False)
    op.create_index('ix_score_events_ws_time', 'score_events', ['workspace_id', 'created_at'], unique=False)
    op.create_index('ix_score_events_ref', 'score_events', ['workspace_id', 'ref_id'], unique=False)
    op.create_table('policy_acks',
    sa.Column('workspace_id', sa.String(length=32), nullable=False),
    sa.Column('policy_id', sa.String(length=64), nullable=False),
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('ver', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=80), nullable=False),
    sa.Column('at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('workspace_id', 'policy_id', 'user_id', 'ver')
    )
    if op.get_bind().dialect.name == 'postgresql':
        for t in TABLES:
            op.execute(f'alter table "{t}" enable row level security')
        names = ', '.join(f'"{t}"' for t in TABLES)
        op.execute(f"""
            do $$ begin
              if exists (select 1 from pg_roles where rolname = 'anon') and exists (select 1 from pg_roles where rolname = 'authenticated') then
                execute 'revoke all on {names} from anon, authenticated';
              end if;
            end $$""")


def downgrade() -> None:
    op.drop_table('policy_acks')
    op.drop_index('ix_score_events_ref', table_name='score_events')
    op.drop_index('ix_score_events_ws_time', table_name='score_events')
    op.drop_index(op.f('ix_score_events_user_id'), table_name='score_events')
    op.drop_index(op.f('ix_score_events_workspace_id'), table_name='score_events')
    op.drop_table('score_events')
    op.drop_table('member_stats')
