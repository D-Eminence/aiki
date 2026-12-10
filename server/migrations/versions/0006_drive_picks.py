"""google drive files people picked

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-10 21:00:00

- drive_picks: the Google Drive files a person chose in Google's file picker (drive.file access). Helpers can read only these.
  Row level security is switched on, as for every other table (see 0002).
"""
from alembic import op
import sqlalchemy as sa

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('drive_picks',
    sa.Column('connection_id', sa.String(length=32), nullable=False),
    sa.Column('file_id', sa.String(length=80), nullable=False),
    sa.Column('name', sa.String(length=300), nullable=False),
    sa.Column('mime', sa.String(length=120), nullable=False),
    sa.Column('picked_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['connection_id'], ['connections.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('connection_id', 'file_id')
    )
    if op.get_bind().dialect.name == 'postgresql':
        op.execute('alter table "drive_picks" enable row level security')
        op.execute("""
            do $$ begin
              if exists (select 1 from pg_roles where rolname = 'anon') and exists (select 1 from pg_roles where rolname = 'authenticated') then
                execute 'revoke all on "drive_picks" from anon, authenticated';
              end if;
            end $$""")


def downgrade() -> None:
    op.drop_table('drive_picks')
