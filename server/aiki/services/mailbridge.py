"""Reply tracking without giving this server access to anyone's Gmail: a small script the person runs in their own Google
account reads likely replies (read-only) every hour and sends them here. Each inbox gets its own key, which can only hand in
email to be matched against that person's sent applications."""
from __future__ import annotations

from datetime import datetime, timedelta

from ..models import ApplyPref, utcnow
from ..security import hash_token, random_token, safe_eq
from . import applications as svc

CODE_LIFE = timedelta(minutes=30)
MAX_INBOXES = 5

MANIFEST = """{
  "timeZone": "Africa/Lagos",
  "dependencies": {"enabledAdvancedServices": [{"userSymbol": "Gmail", "serviceId": "gmail", "version": "v1"}]},
  "exceptionLogging": "STACKDRIVER",
  "runtimeVersion": "V8",
  "oauthScopes": [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/script.external_request",
    "https://www.googleapis.com/auth/script.scriptapp"
  ]
}
"""

# __AIKI__ is filled in by the app with its own address, __CODE__ by the server
SCRIPT = """// Aiki reply check. It reads this Gmail (read-only) for likely replies to applications and sends them to your Aiki.
// Choose "connect" above and press Run once. To stop: delete this project, or turn it off in Aiki.
const AIKI = '__AIKI__';
const CODE = '__CODE__';   // works once, to connect this inbox, for 30 minutes
const LOOK = 'newer_than:4d -from:me {application applicant applying submission submitted shortlisted shortlist selected unfortunately regret interview congratulations cohort}';

function connect() {
  const me = Gmail.Users.getProfile('me').emailAddress;
  const props = PropertiesService.getScriptProperties();
  try {
    props.setProperty('key', call_('/api/mail-in/connect', CODE, {email: me}).key);
  } catch (e) {
    if (!props.getProperty('key')) throw e;
  }
  ScriptApp.getProjectTriggers().forEach(t => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger('checkReplies').timeBased().everyHours(1).create();
  checkReplies();
  console.log('Connected ' + me + '. Aiki now looks for replies every hour.');
}

function checkReplies() {
  const key = PropertiesService.getScriptProperties().getProperty('key');
  if (!key) throw new Error('Run connect first.');
  const found = Gmail.Users.Messages.list('me', {q: LOOK, maxResults: 25}).messages || [];
  const emails = found.map(m => {
    const full = Gmail.Users.Messages.get('me', m.id, {format: 'full'});
    const h = {};
    (full.payload.headers || []).forEach(x => h[x.name.toLowerCase()] = x.value);
    return {id: m.id, sender: (h.from || '').slice(0, 200), subject: (h.subject || '').slice(0, 300), date: (h.date || '').slice(0, 60),
            text: (textOf_(full.payload) || full.snippet || '').slice(0, 2500)};
  });
  call_('/api/mail-in', key, {emails: emails});
}

function textOf_(part) {
  if (part.mimeType === 'text/plain' && part.body && part.body.data) {
    const d = part.body.data;
    return Utilities.newBlob(typeof d === 'string' ? Utilities.base64DecodeWebSafe(d) : d).getDataAsString();
  }
  for (const p of part.parts || []) {
    const t = textOf_(p);
    if (t) return t;
  }
  return '';
}

function call_(path, bearer, body) {
  const r = UrlFetchApp.fetch(AIKI + path, {method: 'post', contentType: 'application/json', headers: {Authorization: 'Bearer ' + bearer},
                                            payload: JSON.stringify(body), muteHttpExceptions: true});
  if (r.getResponseCode() !== 200) throw new Error('Aiki answered ' + r.getResponseCode() + ': ' + r.getContentText().slice(0, 200));
  return JSON.parse(r.getContentText());
}
"""


def new_code(db, ws_id: str, user_id: str) -> str:
    """The script with a fresh one-time code in it."""
    code = f"akc.{ws_id}.{user_id}.{random_token(18)}"
    svc.set_pref(db, ws_id, user_id, mailCode={"h": hash_token(code), "until": (utcnow() + CODE_LIFE).isoformat()})
    return SCRIPT.replace("__CODE__", code)


def connect(db, ws_id: str, user_id: str, code: str, email: str) -> str | None:
    """Swaps a fresh code for that inbox's own key. None if the code is wrong, used or old."""
    row = svc.prefs_row(db, ws_id, user_id)
    db.refresh(row, with_for_update=True)
    data = row.data or {}
    held = data.get("mailCode") or {}
    if not held.get("h") or not safe_eq(held["h"], hash_token(code)) or utcnow() > datetime.fromisoformat(held["until"]):
        return None
    key = f"akm.{ws_id}.{user_id}.{random_token(24)}"
    others = [x for x in data.get("inboxes") or [] if x.get("email") != email]
    row.data = {**data, "mailCode": None, "inboxes": [*others, {"email": email, "h": hash_token(key), "seen": ""}][-MAX_INBOXES:]}
    return key


def seen(db, ws_id: str, user_id: str, key: str) -> bool:
    """True when the key belongs to a connected inbox; notes that it has just checked in."""
    row = db.get(ApplyPref, (ws_id, user_id))
    if not row:
        return False
    data = row.data or {}
    mine = hash_token(key)
    boxes = [dict(x) for x in data.get("inboxes") or []]
    box = next((x for x in boxes if safe_eq(x.get("h", ""), mine)), None)
    if not box:
        return False
    box["seen"] = utcnow().isoformat() + ("" if utcnow().tzinfo else "Z")
    row.data = {**data, "inboxes": boxes}
    return True
