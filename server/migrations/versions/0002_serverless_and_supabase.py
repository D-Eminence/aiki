"""shared rate limits, chunked uploads, and Supabase lock-down

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-01 18:00:00

- rate_hits: rate-limit counters every instance shares (Vercel runs many short-lived instances).
- upload_chunks: pieces of uploads bigger than Vercel's 4.5 MB request limit, until the upload completes.
- Row level security on every table. Supabase publishes the "public" schema through its Data API (PostgREST), where
  anyone with the project's public key could otherwise read these tables. With RLS on and no policies, that API sees
  nothing. Aiki connects as the tables' owner, which RLS does not restrict, so Aiki itself is unaffected; on a plain
  PostgreSQL server this changes nothing.
"""
from alembic import op
import sqlalchemy as sa

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None

TABLES = ['users', 'auth_sessions', 'email_tokens', 'workspaces', 'connections', 'entities', 'invitations', 'memberships',
          'stored_files', 'usage_days', 'billing_events', 'alembic_version', 'rate_hits', 'upload_chunks']


def upgrade() -> None:
    op.create_table('rate_hits',
    sa.Column('key', sa.String(length=200), nullable=False),
    sa.Column('win', sa.BigInteger(), nullable=False),
    sa.Column('hits', sa.Integer(), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('key', 'win')
    )
    op.create_index(op.f('ix_rate_hits_expires_at'), 'rate_hits', ['expires_at'], unique=False)
    op.create_table('upload_chunks',
    sa.Column('upload_id', sa.String(length=48), nullable=False),
    sa.Column('n', sa.Integer(), nullable=False),
    sa.Column('data', sa.LargeBinary(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('upload_id', 'n')
    )
    op.create_index(op.f('ix_upload_chunks_created_at'), 'upload_chunks', ['created_at'], unique=False)
    if op.get_bind().dialect.name == 'postgresql':
        for t in TABLES:
            op.execute(f'alter table "{t}" enable row level security')
        # Supabase's API roles. They exist only on Supabase; elsewhere this does nothing.
        names = ', '.join(f'"{t}"' for t in TABLES)
        op.execute(f"""
            do $$ begin
              if exists (select 1 from pg_roles where rolname = 'anon') and exists (select 1 from pg_roles where rolname = 'authenticated') then
                execute 'revoke all on {names} from anon, authenticated';
              end if;
            end $$""")


def downgrade() -> None:
    if op.get_bind().dialect.name == 'postgresql':
        for t in TABLES:
            if t not in ('rate_hits', 'upload_chunks'):
                op.execute(f'alter table "{t}" disable row level security')
    op.drop_index(op.f('ix_upload_chunks_created_at'), table_name='upload_chunks')
    op.drop_table('upload_chunks')
    op.drop_index(op.f('ix_rate_hits_expires_at'), table_name='rate_hits')
    op.drop_table('rate_hits')
