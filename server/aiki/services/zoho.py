"""Reply tracking for a Zoho mailbox, read-only, over Zoho's Mail API (which does not need a paid plan's IMAP or forwarding).

The person makes their own "Self Client" key in Zoho's API console with three read permissions and pastes it in once. Aiki
keeps the long-lived token and the client secret encrypted, looks at the Inbox and Spam every hour, and hands only the
likely replies to the same matcher as the other inboxes. It never sends, moves, deletes or marks anything.
"""
from __future__ import annotations

import html
import logging
import re
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

import httpx
from sqlalchemy import select

from .. import runtime
from ..db import session_scope
from ..models import ApplyPref, Membership, User, utcnow
from ..security import decrypt, encrypt
from . import applications as svc
from . import applymail

log = logging.getLogger("aiki.zoho")
# only these hosts are ever called, whatever the person types
REGIONS = {"com": "zoho.com", "eu": "zoho.eu", "in": "zoho.in", "com.au": "zoho.com.au", "jp": "zoho.jp", "sa": "zoho.sa", "ca": "zohocloud.ca"}
SCOPES = "ZohoMail.accounts.READ,ZohoMail.folders.READ,ZohoMail.messages.READ"
EVERY = timedelta(minutes=55)
BACK = timedelta(days=4)
FIRST_BACK = timedelta(days=14)
MOST_BACK = timedelta(days=30)
PER_CHECK = 25          # messages opened in one check; the rest wait for the next one
LIKELY = re.compile(r"\b(applications?|applicant|applying|submissions?|submitted|shortlist(ed)?|selected|unfortunately|regret|interview|"
                    r"congratulations|cohort)\b", re.I)


class ZohoError(Exception):
    """A plain sentence the person can act on. Never contains a key or a token."""


def http() -> httpx.Client:
    """Replaced in tests."""
    return httpx.Client(timeout=httpx.Timeout(20, connect=10))


def _token(region: str, fields: dict) -> dict:
    try:
        with http() as c:
            r = c.post(f"https://accounts.{REGIONS[region]}/oauth/v2/token", data=fields)
        out = r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise ZohoError("Zoho could not be reached. It will be tried again.") from e
    if not isinstance(out, dict) or not out.get("access_token"):
        why = str((out or {}).get("error", "")) if isinstance(out, dict) else ""
        if why.startswith("invalid_client"):
            raise ZohoError("Zoho did not recognise the Client ID and Client Secret. Copy both again, and check the Zoho website chosen.")
        if why == "invalid_code" and fields.get("grant_type") == "refresh_token":
            raise ZohoError("Zoho no longer accepts this connection. Connect Zoho again.")
        if why == "invalid_code":
            raise ZohoError("Zoho did not accept the code. It only lasts a few minutes: make a new one and paste it straight away.")
        raise ZohoError(f"Zoho refused the connection{f' ({why[:60]})' if why else ''}. It will be tried again.")
    return out


def _get(region: str, access: str, path: str, params: dict | None = None):
    try:
        with http() as c:
            r = c.get(f"https://mail.{REGIONS[region]}/api/accounts{path}", params=params,
                      headers={"Authorization": f"Zoho-oauthtoken {access}", "Accept": "application/json"})
        out = r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise ZohoError("Zoho Mail could not be read. It will be tried again.") from e
    if r.status_code != 200 or not isinstance(out, dict):
        said = ""
        if isinstance(out, dict):
            said = str((out.get("status") or {}).get("description") or (out.get("data") or {}).get("errorCode") or "")[:80]
        raise ZohoError(f"Zoho would not let Aiki read this mailbox (answer {r.status_code}{f', {said}' if said else ''}).")
    return out.get("data")


def connect(region: str, client_id: str, secret: str, code: str) -> dict:
    """Swaps the one-time code for a lasting read-only token and checks that the mailbox can really be read."""
    tok = _token(region, {"grant_type": "authorization_code", "client_id": client_id, "client_secret": secret, "code": code})
    if not tok.get("refresh_token"):
        raise ZohoError("Zoho did not give a lasting connection. Make a new code and try again.")
    accounts = _get(region, tok["access_token"], "") or []
    box = next((a for a in accounts if isinstance(a, dict) and a.get("accountId")), None)
    if not box:
        raise ZohoError("Zoho shows no mailbox for this key. Make the key while signed in to the mailbox you want watched.")
    account = str(box["accountId"])
    if not account.isdigit():
        raise ZohoError("Zoho sent something unexpected.")
    folders = _get(region, tok["access_token"], f"/{account}/folders") or []
    watched = [str(f["folderId"]) for f in folders if isinstance(f, dict) and str(f.get("folderType")) in ("Inbox", "Spam")
               and str(f.get("folderId", "")).isdigit()]
    if not watched:
        raise ZohoError("Aiki could not find the Inbox of this mailbox.")
    email = str(box.get("primaryEmailAddress") or box.get("mailboxAddress") or "Zoho mailbox")[:254]
    return {"region": region, "email": email, "account": account, "folders": watched, "client": client_id,
            "secret": encrypt(secret), "refresh": encrypt(tok["refresh_token"]), "checked": "", "ok": "", "problem": "", "looked": []}


def revoke(box: dict) -> None:
    """Best effort: tells Zoho to forget the token when the person turns this off."""
    token, region = decrypt(box.get("refresh")), box.get("region")
    if not token or region not in REGIONS:
        return
    try:
        with http() as c:
            c.post(f"https://accounts.{REGIONS[region]}/oauth/v2/token/revoke", data={"token": token})
    except httpx.HTTPError:
        log.warning("could not revoke a Zoho token")


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "head", "title"):
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in ("style", "script", "head", "title"):
            self.skip = max(0, self.skip - 1)

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def plain(markup: str) -> str:
    p = _Text()
    p.feed(str(markup or "")[:200_000])
    p.close()
    return " ".join(" ".join(p.out).split())


def _clean(value: object, limit: int) -> str:
    return html.unescape(str(value or ""))[:limit].replace("\x00", "").encode("utf-8", "replace").decode("utf-8")


def read(box: dict, since: datetime) -> tuple[list[dict], list[str]]:
    """(likely replies, ids opened that are clearly not replies) among the messages not looked at before."""
    region, account = box["region"], box["account"]
    secret, refresh = decrypt(box.get("secret")), decrypt(box.get("refresh"))
    if not secret or not refresh or region not in REGIONS:
        raise ZohoError("This connection can no longer be read. Connect Zoho again.")
    access = _token(region, {"grant_type": "refresh_token", "client_id": box["client"], "client_secret": secret, "refresh_token": refresh})["access_token"]
    looked, floor = set(box.get("looked") or []), since.replace(tzinfo=since.tzinfo or timezone.utc).timestamp() * 1000
    new: list[tuple[int, str, str, dict]] = []
    for folder in box["folders"]:
        for m in _get(region, access, f"/{account}/messages/view", {"folderId": folder, "limit": 100, "sortBy": "date", "sortorder": "false"}) or []:
            mid = str((m or {}).get("messageId") or "")
            try:
                when = int(m.get("receivedTime") or 0)
            except (TypeError, ValueError):
                continue
            if mid.isdigit() and mid not in looked and when >= floor and str(m.get("fromAddress", "")).lower() != box["email"].lower():
                new.append((when, mid, folder, m))
    likely, not_likely = [], []
    for when, mid, folder, m in sorted(new, key=lambda x: x[0], reverse=True)[:PER_CHECK]:
        body = _get(region, access, f"/{account}/folders/{folder}/messages/{mid}/content") or {}
        text = plain(body.get("content", "")) or _clean(m.get("summary"), 2500)
        subject = _clean(m.get("subject"), 500)
        if not LIKELY.search(f"{subject} {text[:20_000]}"):
            not_likely.append(mid)
            continue
        likely.append({"id": mid, "from": _clean(f"{m.get('sender', '')} <{m.get('fromAddress', '')}>", 300), "subject": subject,
                       "date": datetime.fromtimestamp(when / 1000, timezone.utc).strftime("%Y-%m-%d"), "text": _clean(text, 2500)})
    return likely, not_likely


def _member(db, ws_id: str, user_id: str) -> bool:
    member = db.scalar(select(Membership).where(Membership.workspace_id == ws_id, Membership.user_id == user_id))
    user = db.get(User, user_id)
    return bool(member and not member.suspended_at and user and not user.disabled)


def _save(ws_id: str, user_id: str, token: str, **changes) -> None:
    """Writes onto the connection that was checked, unless it was turned off or replaced meanwhile."""
    with session_scope() as db:
        row = db.get(ApplyPref, (ws_id, user_id), with_for_update=True)
        box = (row.data or {}).get("zoho") if row else None
        if box and box.get("refresh") == token:
            row.data = {**row.data, "zoho": {**box, **changes}}


def check(ws_id: str, user_id: str) -> int:
    """Looks once for replies in the person's Zoho mailbox. Returns how many were found."""
    try:
        with session_scope() as db:
            row = db.get(ApplyPref, (ws_id, user_id))
            box = dict((row.data or {}).get("zoho") or {}) if row else {}
            if not box or not _member(db, ws_id, user_id):
                return 0
        now = utcnow()
        since = now - FIRST_BACK
        if box.get("ok"):
            since = max(min(now - BACK, datetime.fromisoformat(box["ok"]) - timedelta(days=1)), now - MOST_BACK)
        try:
            likely, not_likely = read(box, since)
        except ZohoError as e:
            _save(ws_id, user_id, box["refresh"], problem=str(e))
            return 0
        found = applymail.take(ws_id, user_id, likely) if likely else 0
        with session_scope() as db:
            row = db.get(ApplyPref, (ws_id, user_id))
            matched = set((row.data or {}).get("seenMail") or []) if row else set()
        # a likely reply is only forgotten once the matcher has really taken it, so a failure is tried again
        done = not_likely + [m["id"] for m in likely if m["id"] in matched]
        _save(ws_id, user_id, box["refresh"], problem="", ok=utcnow().isoformat(), looked=[*(box.get("looked") or []), *done][-600:])
        return found
    except Exception:  # noqa: BLE001
        log.exception("checking Zoho replies failed")
        return 0


def start_check(ws_id: str, user_id: str) -> None:
    runtime.background(svc.POOL, check, ws_id, user_id)


def tick(limit: int = 3) -> int:
    """Called by the scheduler: every hour for each connected Zoho mailbox."""
    due: list[tuple[str, str]] = []
    with session_scope() as db:
        for row in db.scalars(select(ApplyPref).with_for_update(skip_locked=True)).all():
            if len(due) >= limit:
                break
            box = (row.data or {}).get("zoho")
            if not box or (box.get("checked") and utcnow() - datetime.fromisoformat(box["checked"]) < EVERY):
                continue
            row.data = {**row.data, "zoho": {**box, "checked": utcnow().isoformat()}}
            due.append((row.workspace_id, row.user_id))
    for ws_id, user_id in due:
        start_check(ws_id, user_id)
    return len(due)
