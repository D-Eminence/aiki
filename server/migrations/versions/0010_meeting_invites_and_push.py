"""email invites for meetings (PIN for people outside the workspace) and web push

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-11 18:00:00

- calls.pin_enc: the PIN a guest from outside the workspace types to join (encrypted, so the host can read it again)
- call_invites: the email addresses a host invited, and whether each is a person in the workspace or an outsider
- push_subscriptions: one row per device that allowed push notifications; push_keys: the server's own VAPID key pair
- push_sent: which reminders were already pushed to whom, so each goes out once
Row level security is switched on for the new tables (see 0002).
"""
from alembic import op
import sqlalchemy as sa

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None

TABLES = ('call_invites', 'push_subscriptions', 'push_keys', 'push_sent')


def upgrade() -> None:
    op.add_column('calls', sa.Column('pin_enc', sa.String(length=200), nullable=True))
    op.create_table('call_invites',
    sa.Column('call_id', sa.String(length=32), nullable=False),
    sa.Column('email', sa.String(length=254), nullable=False),
    sa.Column('kind', sa.String(length=8), nullable=False),
    sa.Column('user_id', sa.String(length=32), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('sends', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['call_id'], ['calls.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('call_id', 'email')
    )
    op.create_table('push_subscriptions',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('endpoint', sa.Text(), nullable=False),
    sa.Column('p256dh', sa.String(length=200), nullable=False),
    sa.Column('auth', sa.String(length=100), nullable=False),
    sa.Column('ua', sa.String(length=200), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_ok_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('fails', sa.Integer(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('endpoint')
    )
    op.create_index(op.f('ix_push_subscriptions_user_id'), 'push_subscriptions', ['user_id'], unique=False)
    op.create_table('push_keys',
    sa.Column('id', sa.String(length=16), nullable=False),
    sa.Column('public', sa.String(length=200), nullable=False),
    sa.Column('private_enc', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('push_sent',
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('key', sa.String(length=120), nullable=False),
    sa.Column('at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('user_id', 'key')
    )
    op.create_index(op.f('ix_push_sent_at'), 'push_sent', ['at'], unique=False)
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
    op.drop_index(op.f('ix_push_sent_at'), table_name='push_sent')
    op.drop_table('push_sent')
    op.drop_table('push_keys')
    op.drop_index(op.f('ix_push_subscriptions_user_id'), table_name='push_subscriptions')
    op.drop_table('push_subscriptions')
    op.drop_table('call_invites')
    op.drop_column('calls', 'pin_enc')
