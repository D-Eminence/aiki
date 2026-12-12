"""The penalty a person can attach to one to-do: what happens if the person it is given to misses its deadline.

It is a record, not an action. Aiki keeps it in the score record, tells the people on both sides, and tells the admins when the
penalty is something only a person can carry out (a share of pay or equity, a suspension, a sack, a removal). It never moves
money, shares, pay or access by itself. Points and a fixed naira amount are the exceptions in the sense that the points really
come off the person's score and the naira amount is added to their recorded total, as with the workspace's own penalty rules.
"""
from __future__ import annotations

import math

MAX_POINTS = 1000
MAX_NAIRA = 100_000_000
MAX_DAYS = 365

# kind -> (label, what the value is, whether the value may be left empty)
KINDS: dict[str, tuple[str, str | None, bool]] = {
    "points": ("Points off", "points", False),
    "naira": ("A fixed amount (naira)", "naira", False),
    "salary_pct": ("A share of salary", "percent", False),
    "equity_pct": ("A share of equity", "percent", False),
    "suspension": ("Suspension", "days", True),
    "sack": ("Sack", None, True),
    "removal": ("Removal from the workspace", None, True),
}
# the ones that only a person can carry out, so admins are told about them
FOR_ADMINS = {"salary_pct", "equity_pct", "suspension", "sack", "removal"}


def clean(raw) -> dict | None:
    """Checks a penalty sent by a browser and returns it in its canonical form, or None when there is no penalty.
    Raises ValueError with a message for the person when it is not valid."""
    if raw in (None, "", {}, False):
        return None
    if not isinstance(raw, dict):
        raise ValueError("That penalty is not valid.")
    kind = raw.get("kind")
    if kind in (None, "", "none"):
        return None
    if kind not in KINDS:
        raise ValueError("That kind of penalty is not one Aiki knows.")
    label, unit, optional = KINDS[kind]
    if unit is None:
        return {"kind": kind}
    v = raw.get("value")
    if v in (None, ""):
        if optional:
            return {"kind": kind}
        raise ValueError(f"Say how much the penalty is ({label.lower()}).")
    try:
        n = float(v)
    except (TypeError, ValueError):
        raise ValueError("The penalty amount must be a number.") from None
    if isinstance(v, bool) or not math.isfinite(n):
        raise ValueError("The penalty amount must be a number.")
    if unit == "percent":
        if not 0.01 <= n <= 100:
            raise ValueError("A share must be between 0.01% and 100%.")
        return {"kind": kind, "value": round(n, 2)}
    if n != int(n) or n < 1:
        raise ValueError("The penalty amount must be a whole number, 1 or more.")
    hi = {"points": MAX_POINTS, "naira": MAX_NAIRA, "days": MAX_DAYS}[unit]
    if n > hi:
        raise ValueError(f"The penalty amount can be at most {hi:,}.")
    return {"kind": kind, "value": int(n)}


def clean_or_none(raw) -> dict | None:
    try:
        return clean(raw)
    except ValueError:
        return None


def _num(n) -> str:
    return f"{n:g}" if isinstance(n, float) else f"{n:,}"


def describe(p: dict | None) -> str:
    """The penalty in words, for the record and for the people told about it."""
    if not p:
        return ""
    k, v = p.get("kind"), p.get("value")
    if k == "points":
        return f"{v} point{'s' if v != 1 else ''} off"
    if k == "naira":
        return f"₦{v:,}"
    if k == "salary_pct":
        return f"{_num(v)}% of salary"
    if k == "equity_pct":
        return f"{_num(v)}% of equity"
    if k == "suspension":
        return f"Suspension for {v} day{'s' if v != 1 else ''}" if v else "Suspension (an admin decides how long)"
    if k == "sack":
        return "Sack"
    if k == "removal":
        return "Removal from the workspace"
    return ""
