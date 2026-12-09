"""Google sign-in and 6-digit email confirmation codes

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-09 12:00:00

- users.google_sub: Google's stable id for a person who signs in with "Continue with Google".
- users.has_password: false for accounts made through Google (they have no password until they set one).
- email_tokens.attempts: wrong guesses made against a 6-digit confirmation code (it is burned after a few).
"""
from alembic import op
import sqlalchemy as sa

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('has_password', sa.Boolean(), server_default=sa.true(), nullable=False))
    op.add_column('users', sa.Column('google_sub', sa.String(length=64), nullable=True))
    op.create_index(op.f('ix_users_google_sub'), 'users', ['google_sub'], unique=True)
    op.add_column('email_tokens', sa.Column('attempts', sa.Integer(), server_default='0', nullable=False))


def downgrade() -> None:
    op.drop_column('email_tokens', 'attempts')
    op.drop_index(op.f('ix_users_google_sub'), table_name='users')
    op.drop_column('users', 'google_sub')
    op.drop_column('users', 'has_password')
