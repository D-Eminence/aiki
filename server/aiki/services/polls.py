"""Workspace polls: a question with options that members vote on.

A poll is an ordinary synced item (kind "poll", written by whoever made it, or an admin); the votes are not. They live in the
poll_votes table and are written only through the vote endpoint, so nobody can vote for somebody else. Results are shown to a
person once they have voted, when the poll is closed, and always to whoever made the poll and to admins. In an anonymous poll
nobody, admins included, is told who voted for what.
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Entity, Membership, PollVote, Workspace, utcnow
from . import store

MAX_OPTIONS = 10


def is_open(ws: Workspace, d: dict) -> bool:
    if d.get("closed"):
        return False
    dl = store.deadline_ms(ws, d.get("closes"))
    return not (dl and store.now_ms() > dl)


def count_votes(db: Session, ws_id: str, poll_id: str) -> int:
    return db.scalar(select(func.count()).select_from(PollVote).where(PollVote.workspace_id == ws_id, PollVote.poll_id == poll_id)) or 0


def notify_new(db: Session, ws: Workspace, e: Entity, uid: str):
    """Tells every member (not guests) that there is a poll to answer."""
    d = e.data or {}
    when = f" Voting closes on {d['closes']}." if d.get("closes") else ""
    who = store.display_name(db, uid)
    rows = db.scalars(select(Membership).where(Membership.workspace_id == ws.id, Membership.role != "guest", Membership.suspended_at.is_(None), Membership.user_id != uid).limit(200)).all()
    for m in rows:
        store.inbox_item(db, ws, m.user_id, f"New poll: {d.get('title', '')}"[:120], f"{who} started a poll: “{d.get('title', '')}”.{when} Open Polls to vote.",
                         kind="system", ref={"type": "poll", "id": e.id})


def vote(db: Session, ws: Workspace, poll: Entity, uid: str, choices: list) -> list[str]:
    """Records, changes or (with an empty list) withdraws a person's vote. Raises store.OpError with a plain message."""
    d = poll.data or {}
    if not is_open(ws, d):
        raise store.OpError("closed", "Voting on this poll has closed.")
    valid = {o["id"] for o in d.get("options", [])}
    picked = []
    for c in choices:
        if c not in valid:
            raise store.OpError("bad_choice", "That option is not in this poll.")
        if c not in picked:
            picked.append(c)
    if len(picked) > 1 and not d.get("multi"):
        raise store.OpError("single_choice", "Pick one option.")
    row = db.get(PollVote, (ws.id, poll.id, uid), with_for_update=True)
    if not picked:
        if row:
            db.delete(row)
    elif row:
        row.choices, row.at = picked, utcnow()
    else:
        db.add(PollVote(workspace_id=ws.id, poll_id=poll.id, user_id=uid, choices=picked, at=utcnow()))
    db.flush()
    store.next_change(db, ws.id)
    return picked


def results_for(db: Session, ws: Workspace, viewer: str, role: str) -> dict:
    """For each poll: how many voted, what the viewer picked and, when the viewer may see them, the counts per option (and who
    voted for what in a poll that is not anonymous)."""
    polls = store.entities(db, ws.id, "poll")
    if not polls:
        return {}
    admin = store.ROLE_RANK[role] >= 2
    votes: dict[str, list[PollVote]] = {}
    for v in db.scalars(select(PollVote).where(PollVote.workspace_id == ws.id)):
        votes.setdefault(v.poll_id, []).append(v)
    out = {}
    for p in polls:
        d = p.data or {}
        vs = votes.get(p.id, [])
        mine = next((v for v in vs if v.user_id == viewer), None)
        open_ = is_open(ws, d)
        row = {"total": len(vs), "mine": list(mine.choices) if mine else [], "open": open_, "counts": None}
        if mine or not open_ or admin or p.created_by == viewer:
            counts = {o["id"]: 0 for o in d.get("options", [])}
            who: dict[str, list] = {o["id"]: [] for o in d.get("options", [])}
            for v in vs:
                for c in v.choices:
                    if c in counts:
                        counts[c] += 1
                        who[c].append("me" if v.user_id == viewer else v.user_id)
            row["counts"] = counts
            if not d.get("anon"):
                row["who"] = who
        out[p.id] = row
    return out
