"""Scores, streaks, penalties and policy agreements.

Every point earned and every miss is one ScoreEvent, kept for good. A MemberStat row holds the running totals
(points, streak, best streak, naira recorded) so they are quick to read. Both the person an event is about and the person
on the other side of it (whoever assigned the work, or published the policy) can see it, and so can admins.

What counts:
  - a to-do someone gave you, handed in on time and rated at least the workspace's "done well" stars: you earn that many
    points and the streak goes up by one;
  - a policy you agree to by its deadline: 1 point, streak up by one;
  - your own to-do (not given to anybody else, and with a due date): finished by its due day is 1 point and a streak step (at
    most PERSONAL_PER_DAY a day, so the streak cannot be padded with trivial to-dos); a due day that passes without it being
    done ends the streak, with no penalty amount, because there is nobody on the other side;
  - a missed deadline, a rating below "done well", or a policy not agreed to in time: the streak goes back to 0, and if the
    admin switched that rule on, its penalty (points and an optional naira amount) is taken off and recorded.
  - a penalty set on one to-do by the person who gave it (a share of salary or equity, a suspension, a sack, a removal, points
    off or a naira amount): when that to-do's deadline is missed it is recorded, and for the ones only a person can carry out the
    admins are told (see penalties.py).
The server never moves money. The naira amount is a record of what the workspace's rules say is owed.
"""
from __future__ import annotations

import logging

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Entity, MemberStat, Membership, PolicyAck, ScoreEvent, User, Workspace, utcnow
from . import penalties, store

log = logging.getLogger("aiki.score")

DEFAULT_RULES = {
    "late": {"on": False, "points": 5, "naira": 0},
    "low": {"on": False, "points": 3, "naira": 0},
    "policy": {"on": False, "points": 5, "naira": 0},
    "rework": {"on": False, "points": 2, "naira": 0},
    "goodStars": 3,
}
LABEL = {"late": "Missed the deadline", "low": "Not done well", "rework": "Sent back for rework", "policy": "Policy not agreed in time",
         "on_time": "Done well and on time", "policy_ok": "Agreed to a policy on time",
         "self_ok": "Finished your own to-do on time", "self_late": "Missed the deadline on your own to-do",
         "todopen": "Penalty set on the to-do"}
PERSONAL_PER_DAY = 5
MAX_POINTS = 1000
MAX_NAIRA = 100_000_000


class RuleError(ValueError):
    pass


# ---------------------------------------------------------------- the workspace's rules
def get_rules(ws: Workspace) -> dict:
    saved = (ws.settings or {}).get("rules") or {}
    out = {}
    for k, base in DEFAULT_RULES.items():
        if isinstance(base, dict):
            got = saved.get(k) if isinstance(saved.get(k), dict) else {}
            out[k] = {"on": bool(got.get("on", base["on"])), "points": _int(got.get("points"), base["points"], 0, MAX_POINTS),
                      "naira": _int(got.get("naira"), base["naira"], 0, MAX_NAIRA)}
        else:
            out[k] = _int(saved.get(k), base, 1, 5)
    return out


def _int(v, default: int, lo: int, hi: int) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


def check_rules(body: dict) -> dict:
    """Validates what an admin sent. Raises RuleError with a plain message."""
    out = {}
    for k, base in DEFAULT_RULES.items():
        if k not in body:
            continue
        v = body[k]
        if isinstance(base, dict):
            if not isinstance(v, dict):
                raise RuleError("That rule is not valid.")
            pts, nai = v.get("points", base["points"]), v.get("naira", base["naira"])
            for label, x, hi in (("Points", pts, MAX_POINTS), ("The naira amount", nai, MAX_NAIRA)):
                if isinstance(x, bool) or not isinstance(x, int) or not 0 <= x <= hi:
                    raise RuleError(f"{label} must be a whole number from 0 to {hi:,}.")
            out[k] = {"on": bool(v.get("on")), "points": pts, "naira": nai}
        else:
            if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 5:
                raise RuleError("Pick a rating from 1 to 5 stars.")
            out[k] = v
    return out


# ---------------------------------------------------------------- the record
def _stat(db: Session, ws_id: str, uid: str) -> MemberStat:
    st = db.get(MemberStat, (ws_id, uid), with_for_update=True)
    if not st:
        st = MemberStat(workspace_id=ws_id, user_id=uid, points=0, streak=0, best=0, naira=0)
        db.add(st)
        db.flush()
    return st


def _seen(db: Session, ws_id: str, uid: str, reason: str, ref_id: str) -> bool:
    return db.scalar(select(ScoreEvent.id).where(ScoreEvent.workspace_id == ws_id, ScoreEvent.user_id == uid, ScoreEvent.reason == reason,
                                                 ScoreEvent.ref_id == ref_id).limit(1)) is not None


def _name(db: Session, uid: str | None) -> str:
    u = db.get(User, uid) if uid else None
    return ((u.name or u.email.split("@")[0]) if u else "Someone")


def _member(db: Session, ws_id: str, uid: str | None) -> bool:
    return bool(uid) and db.get(Membership, (ws_id, uid)) is not None


def _tell(db: Session, ws: Workspace, uid: str | None, title: str, text: str, ref: dict):
    if uid and _member(db, ws.id, uid):
        store.inbox_item(db, ws, uid, title[:120], text, kind="system", ref=ref)


def _money(n: int) -> str:
    return f"₦{n:,}"


def earn(db: Session, ws: Workspace, uid: str, points: int, reason: str, ref_type: str, ref_id: str, title: str, other: str | None) -> ScoreEvent | None:
    """Adds points and one to the streak. Does nothing if this has already been recorded."""
    if _seen(db, ws.id, uid, reason, ref_id):
        return None
    st = _stat(db, ws.id, uid)
    st.points += points
    st.streak += 1
    st.best = max(st.best, st.streak)
    st.updated_at = utcnow()
    ev = ScoreEvent(workspace_id=ws.id, user_id=uid, kind="earn", reason=reason, points=points, naira=0, ref_type=ref_type, ref_id=ref_id,
                    title=title[:200], other_id=other)
    db.add(ev)
    db.flush()
    return ev


def miss(db: Session, ws: Workspace, uid: str, reason: str, ref_type: str, ref_id: str, title: str, other: str | None, note: str = "") -> ScoreEvent | None:
    """Ends the streak and, if the admin switched this rule on, takes off its penalty. Recorded for the person and for
    whoever is on the other side, and both are told. A rework request only counts when its rule is on."""
    rule = get_rules(ws).get(reason) or {"on": False, "points": 0, "naira": 0}  # your own deadline has no penalty amount
    if reason == "rework" and not rule["on"]:
        return None
    if reason != "rework" and _seen(db, ws.id, uid, reason, ref_id):
        return None
    want, nai = (rule["points"], rule["naira"]) if rule["on"] else (0, 0)
    st = _stat(db, ws.id, uid)
    pts = min(st.points, want)  # points never go below 0, and only what was really taken is recorded, so a waiver gives back exactly that
    if pts < want:
        note = (note + " " if note else "") + f"The rule takes {want} points; only {pts} were available."
    st.points -= pts
    st.naira += nai
    st.streak = 0
    st.updated_at = utcnow()
    ev = ScoreEvent(workspace_id=ws.id, user_id=uid, kind="penalty" if (want or nai) else "miss", reason=reason, points=pts, naira=nai,
                    ref_type=ref_type, ref_id=ref_id, title=title[:200], other_id=other, note=note[:300])
    db.add(ev)
    db.flush()
    amount = " and ".join(x for x in ([f"{pts} point{'s' if pts != 1 else ''}"] if pts else []) + ([_money(nai)] if nai else []))
    what = f"{LABEL[reason]}: {title}"
    ref = {"type": ref_type, "id": ref_id.split(":")[0]}
    mine = f"{what}.\n\n" + (f"Penalty recorded: {amount}.\n" if amount else "") + "Your streak is back to 0."
    _tell(db, ws, uid, "Penalty recorded" if amount else "Streak ended", mine, ref)
    if other and other != uid:
        theirs = f"{what}.\nThis was recorded for {_name(db, uid)}" + (f": {amount}." if amount else ", with no penalty amount set.")
        _tell(db, ws, other, f"Recorded for {_name(db, uid)}", theirs, ref)
    return ev


def _admins(db: Session, ws: Workspace) -> list[str]:
    return list(db.scalars(select(Membership.user_id).where(Membership.workspace_id == ws.id, Membership.role.in_(("owner", "admin")))))


def apply_todo_penalty(db: Session, ws: Workspace, row_id: str, d: dict, who: str | None, boss: str | None) -> ScoreEvent | None:
    """The deadline of a to-do was missed. If the person who gave it set a penalty on it, record that penalty, and tell
    the person, whoever gave the work and, when only a person can carry it out, the admins. Only once per to-do and person."""
    p = penalties.clean_or_none(d.get("penalty"))
    if not p or not who or _seen(db, ws.id, who, "todopen", row_id):
        return None
    kind, val = p["kind"], p.get("value")
    st = _stat(db, ws.id, who)
    pts = nai = 0
    note = ""
    if kind == "points":
        pts = min(st.points, int(val))
        if pts < val:
            note = f"The penalty takes {val} points; only {pts} were available."
        st.points -= pts
    elif kind == "naira":
        nai = int(val)
        st.naira += nai
    else:
        note = penalties.describe(p)
    st.updated_at = utcnow()
    title = todo_title(d)
    ev = ScoreEvent(workspace_id=ws.id, user_id=who, kind="penalty", reason="todopen", points=pts, naira=nai, ref_type="todo", ref_id=row_id,
                    title=title[:200], other_id=boss, note=note[:300])
    db.add(ev)
    db.flush()
    text = penalties.describe(p)
    ref = {"type": "todo", "id": row_id}
    carried = kind in penalties.FOR_ADMINS
    mine = f"{LABEL['late']}: {title}.\n\nThe penalty set on this to-do: {text}." + (" Aiki only keeps the record; your admins decide what happens next." if carried else "")
    _tell(db, ws, who, "Penalty recorded", mine, ref)
    theirs = f"{_name(db, who)} missed the deadline on “{title}”.\nThe penalty you set on it: {text}." + (" Aiki only keeps the record, so it is yours and the admins' to carry out." if carried else "")
    if boss and boss != who:
        _tell(db, ws, boss, f"Recorded for {_name(db, who)}", theirs, ref)
    if carried:
        for a in _admins(db, ws):
            if a not in (who, boss):
                _tell(db, ws, a, f"Penalty to carry out for {_name(db, who)}",
                      f"{_name(db, who)} missed the deadline on “{title}”.\nThe penalty set on it: {text}.\nAiki only keeps the record. An admin carries it out.", ref)
    return ev


def waive(db: Session, ws: Workspace, ev: ScoreEvent, by: str):
    """An admin forgives a penalty: the points and naira come back. The streak stays where it is."""
    if ev.kind == "earn" or ev.waived_at:
        raise RuleError("That cannot be waived.")
    st = _stat(db, ws.id, ev.user_id)
    st.points += ev.points
    st.naira = max(0, st.naira - ev.naira)
    st.updated_at = utcnow()
    ev.waived_at, ev.waived_by = utcnow(), by
    ref = {"type": ev.ref_type, "id": ev.ref_id.split(":")[0]}
    _tell(db, ws, ev.user_id, "Penalty waived", f"{_name(db, by)} waived this: {LABEL.get(ev.reason, ev.reason)}, {ev.title}.", ref)
    if ev.other_id and ev.other_id not in (ev.user_id, by):
        _tell(db, ws, ev.other_id, "Penalty waived", f"{_name(db, by)} waived the penalty for {_name(db, ev.user_id)}: {ev.title}.", ref)


# ---------------------------------------------------------------- to-do hand-in and review
def todo_title(d: dict) -> str:
    return f"{d.get('key', '')} · {d.get('title', '')}".strip(" ·")


def notify_submitted(db: Session, ws: Workspace, row: Entity, uid: str):
    d = row.data or {}
    boss = store.person_id(d.get("assignedBy"))
    _tell(db, ws, boss, "Ready for your review", f"{_name(db, uid)} handed in “{todo_title(d)}”. Open it, rate it from 1 to 5 stars and finish it, or send it back.",
          {"type": "todo", "id": row.id})


def reviewer_ok(db: Session, ws: Workspace, d: dict, uid: str, rank: int) -> bool:
    """The person who assigned it reviews it. An admin can step in when that person has left the workspace."""
    boss = store.person_id(d.get("assignedBy"))
    if uid == boss:
        return True
    return rank >= 2 and not _member(db, ws.id, boss)


def finish_review(db: Session, ws: Workspace, row: Entity, reviewer: str, stars: int, comment: str) -> dict:
    """Records an accepted review: scoring, then closes the to-do. Returns the fields to set on the to-do."""
    d = row.data or {}
    now = store.now_ms()
    who = store.person_id(d.get("assignee"))
    rules = get_rules(ws)
    dl = store.deadline_ms(ws, d.get("due"))
    first = d.get("firstSubmitted") or d.get("submittedAt") or now
    late = bool(d.get("penLate")) or bool(dl and first > dl)
    title = todo_title(d)
    if late and not d.get("penLate"):
        miss(db, ws, who, "late", "todo", row.id, title, reviewer)
        apply_todo_penalty(db, ws, row.id, d, who, store.person_id(d.get("assignedBy")) or reviewer)
    if stars < rules["goodStars"]:
        miss(db, ws, who, "low", "todo", row.id, title, reviewer, note=comment)
    elif not late:
        earn(db, ws, who, stars, "on_time", "todo", row.id, title, reviewer)
    msg = f"{_name(db, reviewer)} rated “{title}” {stars} out of 5." + (f"\n\n{comment}" if comment else "")
    _tell(db, ws, who, "Your work was reviewed", msg, {"type": "todo", "id": row.id})
    return {"review": {"stars": stars, "comment": comment, "by": reviewer, "at": now, "late": late}, "doneAt": now, "status": "done", "updated": now}


# ---------------------------------------------------------------- your own to-dos
def personal_done(db: Session, ws: Workspace, row: Entity, uid: str):
    """You finished a to-do you keep for yourself. With a due date, doing it by the end of that day counts. Only the person
    it belongs to is scored, not somebody else who ticks it off for them."""
    d = row.data or {}
    if not store.personal(d) or store.person_id(d.get("assignee")) != uid:
        return
    dl = store.deadline_ms(ws, d.get("due"))
    if not dl:
        return
    title = todo_title(d)
    if store.now_ms() > dl:  # finished after its day: nothing is earned. The streak only ends if it was still open when the day ended.
        return
    start = store.day_start_ms(ws)
    today = db.scalar(select(func.count()).select_from(ScoreEvent).where(
        ScoreEvent.workspace_id == ws.id, ScoreEvent.user_id == uid, ScoreEvent.reason == "self_ok",
        ScoreEvent.created_at >= datetime.fromtimestamp(start / 1000, timezone.utc))) or 0
    if today < PERSONAL_PER_DAY:
        earn(db, ws, uid, 1, "self_ok", "todo", row.id, title, None)


# ---------------------------------------------------------------- deadlines (run by the scheduler every minute)
def _applicable(db: Session, ws: Workspace, p: Entity, penalty: bool = False) -> list[str]:
    """Who must agree to a policy: everyone except guests and the person who published it. For penalties, only people who
    were already in the workspace when it was published."""
    d = p.data or {}
    out = []
    for m in db.scalars(select(Membership).where(Membership.workspace_id == ws.id)):
        if m.role == "guest" or m.user_id == d.get("by"):
            continue
        if penalty and int(m.created_at.timestamp() * 1000) > int(d.get("at") or 0):
            continue
        out.append(m.user_id)
    return out


def _todo_deadline(db: Session, ws: Workspace, e: Entity):
    d = e.data or {}
    who = store.person_id(d.get("assignee"))
    open_ = d.get("status") in ("todo", "progress", "blocked") and not d.get("penLate") and _member(db, ws.id, who)
    if store.needs_review(d) and open_:
        boss = store.person_id(d.get("assignedBy"))
        miss(db, ws, who, "late", "todo", e.id, todo_title(d), boss)
        apply_todo_penalty(db, ws, e.id, d, who, boss)
        store.update_entity(db, ws, e.id, set={"penLate": True})
    elif store.personal(d) and open_:
        if not _seen(db, ws.id, who, "self_ok", e.id):  # done on time once and reopened: that earlier success stands
            miss(db, ws, who, "self_late", "todo", e.id, todo_title(d), None)
        store.update_entity(db, ws, e.id, set={"penLate": True})
    else:
        store.track(e, ws)


def _policy_deadline(db: Session, ws: Workspace, e: Entity):
    d = e.data or {}
    ver = d.get("ver", 1)
    got = {a.user_id for a in db.scalars(select(PolicyAck).where(PolicyAck.workspace_id == ws.id, PolicyAck.policy_id == e.id, PolicyAck.ver == ver))}
    for uid in _applicable(db, ws, e, penalty=True):
        if uid not in got:
            miss(db, ws, uid, "policy", "policy", f"{e.id}:{ver}", d.get("title", "Policy"), d.get("by"))
    store.update_entity(db, ws, e.id, set={"penAt": ver})


def run_deadlines(limit: int = 50) -> int:
    from ..db import session_scope
    now = store.now_ms()
    n = 0
    with session_scope() as db:
        rows = db.scalars(select(Entity).where(Entity.kind.in_(("todo", "policy")), Entity.deleted.is_(False), Entity.next_run_at.is_not(None),
                                               Entity.next_run_at <= now).order_by(Entity.next_run_at).limit(limit).with_for_update(skip_locked=True)).all()
        for e in rows:
            ws = db.get(Workspace, e.workspace_id)
            sp = db.begin_nested()
            try:
                (_todo_deadline if e.kind == "todo" else _policy_deadline)(db, ws, e)
                sp.commit()
                n += 1
            except Exception:  # noqa: BLE001
                sp.rollback()
                log.exception("deadline check failed for %s", e.id)
                e.next_run_at = None  # do not retry a broken row every minute
    return n


# ---------------------------------------------------------------- what each person may see
def _pid(uid: str | None, viewer: str) -> str | None:
    return "me" if uid == viewer else uid


# The streak ladder on the leaderboard: a streak is how many times in a row work was handed in on time and done well.
TIERS = [("diamond", "Diamond", 30), ("gold", "Gold", 15), ("silver", "Silver", 7), ("bronze", "Bronze", 3), ("copper", "Copper", 1)]


def tier_of(streak: int) -> str | None:
    return next((t[0] for t in TIERS if streak >= t[2]), None)


def stats_of(db: Session, ws: Workspace) -> dict:
    return {s.user_id: s for s in db.scalars(select(MemberStat).where(MemberStat.workspace_id == ws.id))}


def board_for(db: Session, ws: Workspace, viewer: str, rows: list | None = None, stats: dict | None = None) -> dict:
    """Everyone's streak, for everyone in the workspace. Only streaks: points and penalties are private to the person and the admins,
    because a penalty takes points off and the total would give it away."""
    stats = stats_of(db, ws) if stats is None else stats
    out = []
    for m in (r[0] for r in (store.member_rows(db, ws) if rows is None else rows)):
        if m.role == "guest":
            continue
        s = stats.get(m.user_id)
        streak = s.streak if s else 0
        out.append({"id": _pid(m.user_id, viewer), "streak": streak, "best": s.best if s else 0, "tier": tier_of(streak)})
    return {"tiers": [{"id": t[0], "name": t[1], "min": t[2]} for t in TIERS], "rows": out}


def scores_for(db: Session, ws: Workspace, viewer: str, role: str, rows: list | None = None, stats: dict | None = None) -> list[dict]:
    """`rows` is the member list (Membership, User pairs) when the caller already has it, so it is not read twice."""
    admin = store.ROLE_RANK[role] >= 2
    stats = stats_of(db, ws) if stats is None else stats
    out = []
    for m in (r[0] for r in (store.member_rows(db, ws) if rows is None else rows)):
        if m.role == "guest" or not (admin or m.user_id == viewer):
            continue
        s = stats.get(m.user_id)
        out.append({"id": _pid(m.user_id, viewer), "points": s.points if s else 0, "streak": s.streak if s else 0, "best": s.best if s else 0,
                    "naira": s.naira if s else 0})
    return out


def ledger_for(db: Session, ws: Workspace, viewer: str, role: str, limit: int = 200) -> list[dict]:
    q = select(ScoreEvent).where(ScoreEvent.workspace_id == ws.id)
    if store.ROLE_RANK[role] < 2:
        q = q.where((ScoreEvent.user_id == viewer) | (ScoreEvent.other_id == viewer))
    out = []
    for e in db.scalars(q.order_by(ScoreEvent.created_at.desc()).limit(limit)):
        out.append({"id": e.id, "who": _pid(e.user_id, viewer), "kind": e.kind, "reason": e.reason, "label": LABEL.get(e.reason, e.reason),
                    "points": e.points, "naira": e.naira, "ref": {"type": e.ref_type, "id": e.ref_id.split(":")[0]}, "title": e.title,
                    "other": _pid(e.other_id, viewer), "note": e.note, "at": int(e.created_at.timestamp() * 1000), "waived": bool(e.waived_at)})
    return out


def acks_for(db: Session, ws: Workspace, viewer: str, role: str) -> dict:
    """For each policy: when the viewer agreed to its current version and, for admins, who has and has not."""
    pols = store.entities(db, ws.id, "policy")
    if not pols:
        return {}
    admin = store.ROLE_RANK[role] >= 2
    acks = db.scalars(select(PolicyAck).where(PolicyAck.workspace_id == ws.id)).all()
    out = {}
    for p in pols:
        ver = (p.data or {}).get("ver", 1)
        cur = [a for a in acks if a.policy_id == p.id and a.ver == ver]
        mine = next((a for a in cur if a.user_id == viewer), None)
        row = {"ver": ver, "mine": int(mine.at.timestamp() * 1000) if mine else None}
        if admin:
            have = {a.user_id for a in cur}
            row["agreed"] = [{"id": _pid(a.user_id, viewer), "at": int(a.at.timestamp() * 1000)} for a in cur]
            row["missing"] = [_pid(u, viewer) for u in _applicable(db, ws, p) if u not in have]
        out[p.id] = row
    return out
