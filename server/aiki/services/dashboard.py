"""Turns the stored counts into the numbers on the /admin overview."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import distinct, func, select, union
from sqlalchemy.orm import Session

from ..models import ApiHour, AuthSession, UptimeSlot, UseDay, User, utcnow
from . import access, usage

DAY = "%Y-%m-%d"


def _active_since(db: Session, t: datetime) -> int:
    q = union(select(UseDay.user_id).where(UseDay.last_at >= t), select(AuthSession.user_id).where(AuthSession.last_used_at >= t)).subquery()
    return int(db.execute(select(func.count()).select_from(q)).scalar() or 0)


def _periods(now: datetime) -> dict[str, list[tuple[str, str, str]]]:
    """(label, first day, last day) for the last 14 days, 8 weeks (from Monday) and 12 months."""
    today = now.date()
    days = [(d.strftime("%d %b"), d.strftime(DAY), d.strftime(DAY)) for d in (today - timedelta(days=i) for i in range(13, -1, -1))]
    monday = today - timedelta(days=today.weekday())
    weeks = [(w.strftime("%d %b"), w.strftime(DAY), (w + timedelta(days=6)).strftime(DAY)) for w in (monday - timedelta(weeks=i) for i in range(7, -1, -1))]
    months = []
    y, m = today.year, today.month
    for i in range(11, -1, -1):
        yy, mm = divmod(y * 12 + m - 1 - i, 12)
        first = today.replace(year=yy, month=mm + 1, day=1)
        nxt = first.replace(year=yy + (mm == 11), month=(mm + 1) % 12 + 1)
        months.append((first.strftime("%b %y"), first.strftime(DAY), (nxt - timedelta(days=1)).strftime(DAY)))
    return {"day": days, "week": weeks, "month": months}


def activity(db: Session) -> dict:
    now = utcnow()
    periods = _periods(now)
    oldest = periods["month"][0][1]
    joined = [t.strftime(DAY) for (t,) in db.execute(select(User.created_at).where(User.created_at >= datetime.strptime(oldest, DAY)))]
    rows = db.execute(select(UseDay.day, UseDay.user_id, UseDay.feature, UseDay.n).where(UseDay.day >= oldest)).all()
    series = {}
    for name, ps in periods.items():
        out = []
        for label, a, b in ps:
            span = [r for r in rows if a <= r[0] <= b]
            out.append({"label": label, "joined": sum(1 for d in joined if a <= d <= b), "active": len({r[1] for r in span}),
                        "signedIn": len({r[1] for r in span if r[2] == "signin"})})
        series[name] = out
    most = {}
    for window in (7, 30):
        since = (now - timedelta(days=window - 1)).strftime(DAY)
        per: dict[str, list] = {}
        for d, uid, feature, n in rows:
            if d >= since and feature in access.FEATURES:
                e = per.setdefault(feature, [0, set()])
                e[0] += n
                e[1].add(uid)
        most[str(window)] = sorted(({"id": k, "label": access.FEATURES[k], "actions": v[0], "people": len(v[1])} for k, v in per.items()),
                                   key=lambda x: (-x["actions"], x["label"]))
    first = db.execute(select(func.min(UseDay.day))).scalar()
    return {"now": _active_since(db, now - timedelta(minutes=10)), "today": _active_since(db, now - timedelta(days=1)),
            "week": _active_since(db, now - timedelta(days=7)), "month": _active_since(db, now - timedelta(days=30)),
            "series": series, "most": most, "countedFrom": first}


def uptime(db: Session) -> dict:
    now = utcnow()
    here = usage.slot_of(now)
    first = db.execute(select(func.min(UptimeSlot.slot))).scalar()
    out: dict = {"since": first, "windows": {}, "days": []}
    if not first:
        return out
    have = {s for (s,) in db.execute(select(UptimeSlot.slot).where(UptimeSlot.slot >= usage.slot_of(now - timedelta(days=30))))}
    start = now.replace(minute=now.minute - now.minute % 5, second=0, microsecond=0)
    per_day: dict[str, list] = {}
    counts = {1: [0, 0], 7: [0, 0], 30: [0, 0]}
    for i in range(30 * 288):  # every finished five-minute slot, newest first (and the current one once it has been seen)
        slot = usage.slot_of(start - timedelta(minutes=5 * i))
        if slot < first:
            break
        if slot == here and slot not in have:
            continue
        up = slot in have
        for window, c in counts.items():
            if i < window * 288:
                c[0] += up
                c[1] += 1
        d = per_day.setdefault(slot[:10], [0, 0])
        d[0] += up
        d[1] += 1
    out["windows"] = {str(k): round(100 * a / b, 2) if b else None for k, (a, b) in counts.items()}
    out["days"] = [{"day": k, "pct": round(100 * a / b, 1)} for k, (a, b) in sorted(per_day.items())]
    return out


def _pct(buckets: list[int], p: float, top: float) -> int | None:
    total = sum(buckets)
    if not total:
        return None
    want, seen, low = p * total, 0, 0
    for i, n in enumerate(buckets):
        high = usage.BOUNDS[i] if i < len(usage.BOUNDS) else max(top, low)
        if n and seen + n >= want:
            return round(min(low + (high - low) * (want - seen) / n, top))
        seen, low = seen + n, high
    return round(top)


def _sum(rows: list) -> dict:
    buckets = [sum(getattr(r, f"b{i}") for r in rows) for i in range(len(usage.BOUNDS) + 1)]
    n, errors, top = sum(r.n for r in rows), sum(r.errors for r in rows), max((r.ms_max for r in rows), default=0)
    return {"requests": n, "errors": errors, "errorPct": round(100 * errors / n, 2) if n else None,
            "p50": _pct(buckets, .5, top), "p95": _pct(buckets, .95, top), "avg": round(sum(r.ms_total for r in rows) / n) if n else None,
            "max": round(top)}


def api(db: Session) -> dict:
    now = utcnow()
    hour = lambda t: t.strftime("%Y-%m-%dT%H")  # noqa: E731
    rows = list(db.scalars(select(ApiHour).where(ApiHour.hour >= hour(now - timedelta(days=14)))))
    out: dict = {"windows": {}, "days": [], "routes": []}
    for days in (1, 7):
        out["windows"][str(days)] = _sum([r for r in rows if r.hour > hour(now - timedelta(days=days))])
    for i in range(13, -1, -1):
        d = (now - timedelta(days=i)).strftime(DAY)
        s = _sum([r for r in rows if r.hour.startswith(d)])
        out["days"].append({"label": (now - timedelta(days=i)).strftime("%d %b"), "requests": s["requests"], "p95": s["p95"], "errors": s["errors"]})
    by: dict[str, list] = {}
    for r in rows:
        if r.hour > hour(now - timedelta(days=7)):
            by.setdefault(r.route, []).append(r)
    routes = [{"route": k, **_sum(v)} for k, v in by.items()]
    out["routes"] = sorted(routes, key=lambda x: (-x["requests"], x["route"]))[:12]
    return out
