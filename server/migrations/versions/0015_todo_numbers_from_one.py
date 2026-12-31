"""To-do numbers count from 1: AK-100 becomes AK-1, AK-101 becomes AK-2, and so on.

The first to-do used to be AK-100. Every number is moved down by the same amount, so gaps left by deleted to-dos stay, and the
highest number is still how many to-dos the workspace has ever had. Deleted rows are renumbered too. Each changed row gets a new
change number, so phones and laptops pick up the new keys on their next sync.

Revision ID: 0015
Revises: 0014
"""
import re

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

JSONType = sa.JSON().with_variant(JSONB(), "postgresql")
ws = sa.table("workspaces", sa.column("id", sa.String), sa.column("todo_seq", sa.Integer), sa.column("change_seq", sa.BigInteger))
ent = sa.table("entities", sa.column("workspace_id", sa.String), sa.column("id", sa.String), sa.column("kind", sa.String),
               sa.column("data", JSONType), sa.column("rev", sa.Integer), sa.column("change_id", sa.BigInteger))


def _move(by: int, first: int) -> None:
    """Adds `by` to every to-do number of each workspace whose next number is at least `first`."""
    db = op.get_bind()
    for wid, seq, change in db.execute(sa.select(ws.c.id, ws.c.todo_seq, ws.c.change_seq).where(ws.c.todo_seq >= first)).all():
        rows = db.execute(sa.select(ent.c.id, ent.c.data, ent.c.rev).where(ent.c.workspace_id == wid, ent.c.kind == "todo")).all()
        keys = {i: int(m.group(1)) for i, d, _ in rows if (m := re.fullmatch(r"AK-(\d+)", str((d or {}).get("key") or "")))}
        # never below 1: a number lower than expected (none should exist) limits how far the others can move
        step = max(by, 1 - min(keys.values())) if by < 0 and keys else by
        for i, data, rev in rows:
            if i in keys:
                change += 1
                db.execute(ent.update().where(ent.c.workspace_id == wid, ent.c.id == i)
                           .values(data={**data, "key": f"AK-{keys[i] + step}"}, rev=rev + 1, change_id=change))
        db.execute(ws.update().where(ws.c.id == wid).values(todo_seq=seq + step, change_seq=change))


def upgrade() -> None:
    _move(-99, 100)


def downgrade() -> None:
    _move(99, 1)
