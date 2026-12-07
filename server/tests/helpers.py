from aiki.db import session_scope
from aiki.models import Workspace


def set_plan(wid, plan, status="active"):
    with session_scope() as db:
        w = db.get(Workspace, wid)
        w.plan, w.plan_status = plan, status


def todo(id="t_one", title="Call the supplier", **kw):
    d = {"id": id, "key": "AK-100", "title": title, "desc": "", "status": "todo", "priority": "medium", "assignee": {"type": "person", "id": "me"},
         "due": None, "space": None, "comments": [], "log": [], "created": 1, "updated": 1}
    d.update(kw)
    return d
