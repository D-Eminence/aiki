"""open groups: a group in team chat that anyone in the workspace can find and join

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-11 17:00:00

- rooms.joinable: true for a group that people can find in "Groups" and add themselves to. Existing groups stay private.
"""
from alembic import op
import sqlalchemy as sa

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('rooms', sa.Column('joinable', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column('rooms', 'joinable')
