"""To-dos are numbered AK-1, AK-2, ... by the server, so the highest number is how many there have ever been."""
import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from helpers import todo

from aiki.db import engine


def keys(me):
    return sorted(t["key"] for t in me.snap()["todos"])


def test_numbers_start_at_one_and_the_server_gives_them(me):
    r = me.push([{"k": "todo", "id": "t_a", "create": todo("t_a", key="AK-1")},
                 {"k": "todo", "id": "t_b", "create": todo("t_b", key="AK-100")}])   # a device still on the old numbers
    assert [p["set"]["key"] for p in r["patches"]] == ["AK-2"] and keys(me) == ["AK-1", "AK-2"]


def test_a_deleted_number_is_not_used_again_and_edits_cannot_change_it(me):
    me.push([{"k": "todo", "id": "t_a", "create": todo("t_a", key="AK-1")}])
    me.push([{"k": "todo", "id": "t_a", "del": True}])
    me.push([{"k": "todo", "id": "t_b", "create": todo("t_b", key="AK-1")}])
    me.push([{"k": "todo", "id": "t_b", "set": {"key": "AK-900", "title": "Renamed"}}])
    assert keys(me) == ["AK-2"]


def test_old_numbers_move_down_and_reach_devices(me):
    """Migration 0015 on a workspace numbered the old way: gaps stay, deleted rows count, and a synced device is told."""
    from sqlalchemy import update

    from aiki.db import session_scope
    from aiki.models import Entity, Workspace
    me.push([{"k": "todo", "id": f"t_{n}", "create": todo(f"t_{n}", key="AK-1")} for n in ("a", "b", "c")])
    me.push([{"k": "todo", "id": "t_b", "del": True}])
    with session_scope() as db:   # as it would have been stored before
        for n, key in (("a", "AK-100"), ("b", "AK-101"), ("c", "AK-102")):
            e = db.get(Entity, (me.wid, f"t_{n}"))
            e.data = {**e.data, "key": key}
        db.execute(update(Workspace).where(Workspace.id == me.wid).values(todo_seq=103))
    cursor = me.snap()["cursor"]

    path = Path(__file__).resolve().parent.parent / "migrations" / "versions" / "0015_todo_numbers_from_one.py"
    spec = importlib.util.spec_from_file_location("m0015", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    with engine().begin() as c, Operations.context(MigrationContext.configure(c)):
        m.upgrade()

    assert keys(me) == ["AK-1", "AK-3"] and me.snap()["seq"] == 4
    assert {u["id"]: u["data"]["key"] for u in me.pull(cursor)["upserts"] if u["k"] == "todo"} == {"t_a": "AK-1", "t_c": "AK-3"}
