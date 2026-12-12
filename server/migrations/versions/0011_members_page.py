"""suspending members and comments about members

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-12 12:00:00

- memberships.suspended_at: when an admin paused someone (they stay listed, but cannot open the workspace until resumed)
- member_notes: comments about a person, readable by only that person or by everyone in the workspace
Row level security is switched on for the new table (see 0002).
"""
from alembic import op
import sqlalchemy as sa

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('memberships', sa.Column('suspended_at', sa.DateTime(timezone=True), nullable=True))
    op.create_table('member_notes',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('workspace_id', sa.String(length=32), nullable=False),
    sa.Column('subject_id', sa.String(length=32), nullable=False),
    sa.Column('author_id', sa.String(length=32), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('audience', sa.String(length=8), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['subject_id'], ['users.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['author_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_member_notes_workspace_id'), 'member_notes', ['workspace_id'], unique=False)
    op.create_index(op.f('ix_member_notes_subject_id'), 'member_notes', ['subject_id'], unique=False)
    op.create_index('ix_member_notes_subject', 'member_notes', ['workspace_id', 'subject_id', 'created_at'], unique=False)
    if op.get_bind().dialect.name == 'postgresql':
        op.execute('alter table "member_notes" enable row level security')
        op.execute("""
        do $$ begin
          if exists (select 1 from pg_roles where rolname = 'anon') and exists (select 1 from pg_roles where rolname = 'authenticated') then
            execute 'revoke all on "member_notes" from anon, authenticated';
          end if;
        end $$""")


def downgrade() -> None:
    op.drop_index('ix_member_notes_subject', table_name='member_notes')
    op.drop_index(op.f('ix_member_notes_subject_id'), table_name='member_notes')
    op.drop_index(op.f('ix_member_notes_workspace_id'), table_name='member_notes')
    op.drop_table('member_notes')
    op.drop_column('memberships', 'suspended_at')
