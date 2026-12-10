"""Reviewing work, agreeing to policies, and the workspace's penalty rules."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import Ctx, err, workspace_ctx
from ..models import Entity, PolicyAck, ScoreEvent, utcnow
from ..services import polls, scoring, store

router = APIRouter(prefix="/api/w/{wid}", tags=["team"])


def _entity(db: Session, c: Ctx, id_: str, kind: str) -> Entity:
    e = db.get(Entity, (c.ws.id, id_), with_for_update=True)
    if not e or e.kind != kind or e.deleted:
        raise err(404, "not_found", "Not found.")
    return e


def _who(uid: str) -> dict:
    return {"type": "person", "id": uid}


# ------------------------------------------------------------------ review
class ReviewIn(BaseModel):
    decision: str = "accept"  # accept | rework
    stars: int | None = Field(default=None, ge=1, le=5)
    comment: str = Field(default="", max_length=2000)


@router.post("/todos/{tid}/review")
def review(tid: str, body: ReviewIn, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """The person who assigned a to-do looks at what was handed in. Accept it with 1 to 5 stars and a comment, and it is
    fully done and scored; or send it back with a comment."""
    c.need("member")
    e = _entity(db, c, tid, "todo")
    d = dict(e.data or {})
    if not store.needs_review(d):
        raise err(409, "no_review", "This to-do does not need a review.")
    if not scoring.reviewer_ok(db, c.ws, d, c.user.id, c.rank):
        raise err(403, "forbidden", "Only the person who assigned this to-do can review it.")
    if d.get("status") != "review":
        raise err(409, "not_submitted", "It has not been handed in for review yet.")
    comment = body.comment.strip()
    now = store.now_ms()
    uid = c.user.id
    if body.decision == "rework":
        if not comment:
            raise err(422, "comment_needed", "Say what needs to change, so they know what to fix.")
        scoring.miss(db, c.ws, store.person_id(d.get("assignee")), "rework", "todo", tid, scoring.todo_title(d), uid, note=comment)
        e = store.update_entity(db, c.ws, tid, set={"status": "progress", "reworks": int(d.get("reworks") or 0) + 1, "updated": now},
                                append={"comments": [{"who": _who(uid), "text": "Sent back: " + comment, "at": now}],
                                        "log": [{"who": _who(uid), "at": now, "text": "sent this back for rework"}]}, unset=["submittedAt"],
                                user_id=uid, force=True)
    elif body.decision == "accept":
        if body.stars is None:
            raise err(422, "stars_needed", "Pick a rating from 1 to 5 stars.")
        if body.stars < scoring.get_rules(c.ws)["goodStars"] and not comment:
            raise err(422, "comment_needed", "Add a short comment to explain a low rating.")
        fields = scoring.finish_review(db, c.ws, e, uid, body.stars, comment)
        app = {"log": [{"who": _who(uid), "at": now, "text": f"finished this and rated it {body.stars} out of 5"}]}
        if comment:
            app["comments"] = [{"who": _who(uid), "text": f"Review, {body.stars}/5: {comment}", "at": now}]
        e = store.update_entity(db, c.ws, tid, set=fields, append=app, user_id=uid, force=True)
        store.log_activity(db, c.ws, f"Finished “{d.get('title')}” with {body.stars} out of 5 stars", "aiki", uid)
    else:
        raise err(422, "bad_decision", "Choose to finish it or send it back.")
    db.commit()
    return {"todo": store._entity_out(e, uid)}


# ------------------------------------------------------------------ policies
@router.post("/policies/{pid}/agree")
def agree(pid: str, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """"I have read and agree." Recorded with the person's name and the time. On time earns a point and a streak step;
    after the deadline the policy penalty applies instead."""
    c.need("member")
    p = _entity(db, c, pid, "policy")
    d = p.data or {}
    ver = d.get("ver", 1)
    if db.get(PolicyAck, (c.ws.id, pid, c.user.id, ver)):
        return {"ok": True, "already": True}
    if c.user.id not in scoring._applicable(db, c.ws, p):
        raise err(403, "not_required", "This policy is for the team members. You do not need to agree to it.")
    dl = store.deadline_ms(c.ws, d.get("due"))
    late = bool(dl and store.now_ms() > dl)
    title, by, key = d.get("title", "Policy"), d.get("by"), f"{pid}:{ver}"
    if late:
        scoring.miss(db, c.ws, c.user.id, "policy", "policy", key, title, by)
    else:
        scoring.earn(db, c.ws, c.user.id, 1, "policy_ok", "policy", key, title, by)
    db.add(PolicyAck(workspace_id=c.ws.id, policy_id=pid, user_id=c.user.id, ver=ver, name=(c.user.name or c.user.email)[:80], at=utcnow()))
    store.next_change(db, c.ws.id)
    db.commit()
    return {"ok": True, "late": late}


class RenewIn(BaseModel):
    due: str | None = Field(default=None, max_length=10)


@router.post("/policies/{pid}/renew")
def renew(pid: str, body: RenewIn, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """Ask everyone to agree again, to a new version of the policy, by a new deadline."""
    c.need("admin")
    p = _entity(db, c, pid, "policy")
    d = p.data or {}
    st = {"ver": int(d.get("ver", 1)) + 1, "at": store.now_ms()}
    if body.due is not None:
        st["due"] = body.due or None
    cur = {**d, **st}
    try:
        store._policy_fields(db, c.ws, cur)
    except store.OpError as ex:
        raise err(422, ex.code, ex.message) from ex
    e = store.update_entity(db, c.ws, pid, set=st, unset=["penAt"], user_id=c.user.id, force=True)
    for u in scoring._applicable(db, c.ws, e):
        scoring._tell(db, c.ws, u, "Please agree to the updated policy", f"“{d.get('title')}” was updated. Open Policies and agree to the new version."
                      + (f" Deadline: {cur['due']}." if cur.get("due") else ""), {"type": "policy", "id": pid})
    db.commit()
    return {"ok": True, "ver": st["ver"]}


# ------------------------------------------------------------------ rules and waiving
class RulesIn(BaseModel):
    rules: dict


@router.put("/rules")
def set_rules(body: RulesIn, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("admin")
    try:
        new = scoring.check_rules(body.rules)
    except scoring.RuleError as ex:
        raise err(422, "bad_rules", str(ex)) from ex
    s = dict(c.ws.settings or {})
    s["rules"] = {**scoring.get_rules(c.ws), **new}
    c.ws.settings = s
    store.next_change(db, c.ws.id)
    db.commit()
    return {"rules": scoring.get_rules(c.ws)}


@router.post("/ledger/{eid}/waive")
def waive(eid: str, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    c.need("admin")
    ev = db.get(ScoreEvent, eid, with_for_update=True)
    if not ev or ev.workspace_id != c.ws.id:
        raise err(404, "not_found", "Not found.")
    try:
        scoring.waive(db, c.ws, ev, c.user.id)
    except scoring.RuleError as ex:
        raise err(409, "cannot_waive", str(ex)) from ex
    store.next_change(db, c.ws.id)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ polls
class VoteIn(BaseModel):
    choices: list[str] = Field(default_factory=list, max_length=10)  # an empty list withdraws the vote


@router.post("/polls/{pid}/vote")
def vote(pid: str, body: VoteIn, c: Ctx = Depends(workspace_ctx), db: Session = Depends(get_db)):
    """Vote in a poll, change the vote, or withdraw it (until the poll closes). Guests can read polls but not vote."""
    c.need("member")
    p = _entity(db, c, pid, "poll")
    try:
        picked = polls.vote(db, c.ws, p, c.user.id, body.choices)
    except store.OpError as ex:
        raise err(409 if ex.code == "closed" else 422, ex.code, ex.message) from ex
    db.commit()
    return {"ok": True, "mine": picked, "results": polls.results_for(db, c.ws, c.user.id, store.role_of(db, c.ws.id, c.user.id) or "member").get(pid)}
