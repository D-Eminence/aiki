"""Web push: a notification that reaches a phone or computer even when Aiki is closed.

Written against the Web Push standards directly (RFC 8030 delivery, RFC 8291 encryption, RFC 8292 server identification) with the
`cryptography` package, so there is nothing extra to install. The server's own key pair is made the first time it is needed and kept in the
database, so nothing has to be set up by hand. A device is only ever contacted at the address its browser gave, and only if that address
belongs to a real push service (a person cannot make the server call any other address).
"""
from __future__ import annotations

import base64
import json
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from ..config import get_settings
from ..db import session_scope
from ..models import PushKey, PushSubscription, User, utcnow
from ..security import decrypt, encrypt
from .. import runtime

log = logging.getLogger("aiki.push")
POOL = ThreadPoolExecutor(max_workers=6, thread_name_prefix="aiki-push")
SYNC = False                      # tests set this so a send finishes before the test goes on
MAX_PAYLOAD = 3000                # bytes; push services accept about 4000
MAX_DEVICES = 8                   # per person
TIMEOUT = 6.0

# the push services browsers use: Chrome, Edge, Opera, Brave and Samsung (Google), Firefox (Mozilla), Safari (Apple), old Edge (Microsoft)
ALLOWED_HOSTS = ("fcm.googleapis.com", "android.googleapis.com", "updates.push.services.mozilla.com", ".push.services.mozilla.com", ".push.apple.com",
                 ".notify.windows.com", ".push.microsoft.com")


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def allowed_endpoint(url: str) -> bool:
    try:
        u = urlparse(url)
    except ValueError:
        return False
    host = (u.hostname or "").lower()
    if u.scheme != "https" or not host or u.username or u.password or (u.port not in (None, 443)):
        return False
    return any(host == h or (h.startswith(".") and host.endswith(h)) for h in ALLOWED_HOSTS)


# ------------------------------------------------------------------ the server's key pair
_KEYS: dict = {}


def _make() -> tuple[str, str]:
    key = ec.generate_private_key(ec.SECP256R1())
    pub = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    return b64u(pub), pem


def keys() -> tuple[str, ec.EllipticCurvePrivateKey]:
    """(public key as the browser wants it, private key). Made once and shared by every instance through the database."""
    if _KEYS:
        return _KEYS["pub"], _KEYS["priv"]
    with session_scope() as db:
        row = db.get(PushKey, "vapid")
        if row is None:
            pub, pem = _make()
            db.add(PushKey(id="vapid", public=pub, private_enc=encrypt(pem), created_at=utcnow()))
            try:
                db.commit()
            except IntegrityError:        # another instance made it at the same moment: use theirs
                db.rollback()
            row = db.get(PushKey, "vapid")
        pem = decrypt(row.private_enc)
        if not pem:
            raise RuntimeError("the push key cannot be read (the encryption secret changed)")
        _KEYS.update(pub=row.public, priv=serialization.load_pem_private_key(pem.encode(), None))
    return _KEYS["pub"], _KEYS["priv"]


def public_key() -> str:
    return keys()[0]


def forget_keys() -> None:
    _KEYS.clear()


# ------------------------------------------------------------------ the message (RFC 8291) and who sent it (RFC 8292)
def encrypt_payload(payload: bytes, ua_public: bytes, auth_secret: bytes, *, as_private: ec.EllipticCurvePrivateKey | None = None, salt: bytes | None = None) -> bytes:
    as_private = as_private or ec.generate_private_key(ec.SECP256R1())
    as_public = as_private.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    ua_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    shared = as_private.exchange(ec.ECDH(), ua_key)
    ikm = HKDF(algorithm=hashes.SHA256(), length=32, salt=auth_secret, info=b"WebPush: info\x00" + ua_public + as_public).derive(shared)
    salt = salt or os.urandom(16)
    cek = HKDF(algorithm=hashes.SHA256(), length=16, salt=salt, info=b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(algorithm=hashes.SHA256(), length=12, salt=salt, info=b"Content-Encoding: nonce\x00").derive(ikm)
    body = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)     # 0x02 marks the last (here the only) record
    return salt + (4096).to_bytes(4, "big") + bytes([len(as_public)]) + as_public + body


def vapid_header(endpoint: str, *, now: float | None = None) -> str:
    pub, priv = keys()
    u = urlparse(endpoint)
    s = get_settings()
    sub = s.base_url if s.base_url.startswith("https://") else "mailto:" + (next(iter(sorted(s.admin_set)), "") or "admin@example.com")
    head = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    claims = b64u(json.dumps({"aud": f"{u.scheme}://{u.netloc}", "exp": int((now or time.time()) + 12 * 3600), "sub": sub}, separators=(",", ":")).encode())
    r, s_ = decode_dss_signature(priv.sign(f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256())))
    sig = b64u(r.to_bytes(32, "big") + s_.to_bytes(32, "big"))
    return f"vapid t={head}.{claims}.{sig}, k={pub}"


# ------------------------------------------------------------------ sending
def _post(endpoint: str, body: bytes, headers: dict) -> int:
    """One request to a push service. Its own function so tests can stand in for the push service."""
    r = httpx.post(endpoint, content=body, headers=headers, timeout=TIMEOUT, follow_redirects=False)
    return r.status_code


RING_TTL = 60   # seconds. A call that nobody picked up a minute ago is not worth ringing a phone that was off or out of range for.


def send_one(sub: dict, payload: dict, *, urgency: str = "normal", ttl: int | None = None) -> int:
    ttl = ttl if ttl is not None else payload.get("ttl")
    payload = {k: v for k, v in payload.items() if k != "ttl"}   # the push service needs it, the phone does not
    data = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
    if len(data) > MAX_PAYLOAD:
        payload = {**payload, "body": str(payload.get("body", ""))[:200]}
        data = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
    body = encrypt_payload(data, unb64u(sub["p256dh"]), unb64u(sub["auth"]))
    headers = {"Authorization": vapid_header(sub["endpoint"]), "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
               "TTL": str(int(ttl) if ttl else 86400), "Urgency": urgency}
    if payload.get("tag"):
        headers["Topic"] = b64u(str(payload["tag"]).encode())[:32]     # a newer message with the same tag replaces one still waiting
    return _post(sub["endpoint"], body, headers)


def _deliver(jobs: list[tuple[dict, dict]]) -> None:
    dead: list[str] = []
    ok: list[str] = []
    bad: list[str] = []
    for sub, payload in jobs:
        try:
            code = send_one(sub, payload, urgency=payload.get("urgency", "normal"))
        except Exception as e:  # noqa: BLE001
            log.warning("push to %s failed: %s", sub["id"], e)
            bad.append(sub["id"])
            continue
        if code in (404, 410):
            dead.append(sub["id"])
        elif 200 <= code < 300:
            ok.append(sub["id"])
        else:
            log.warning("push service answered %s for %s", code, sub["id"])
            bad.append(sub["id"])
    if not (dead or ok or bad):
        return
    try:
        with session_scope() as db:
            if dead:
                db.execute(delete(PushSubscription).where(PushSubscription.id.in_(dead)))
            now = utcnow()
            for sid in ok:
                s = db.get(PushSubscription, sid)
                if s:
                    s.last_ok_at, s.fails = now, 0
            for sid in bad:
                s = db.get(PushSubscription, sid)
                if s:
                    s.fails = (s.fails or 0) + 1
                    if s.fails >= 8:
                        db.delete(s)
    except Exception:  # noqa: BLE001
        log.exception("could not record push results")


def _quiet(prefs: dict, tz: str) -> bool:
    n = (prefs or {}).get("notif") or {}
    if not n.get("quiet"):
        return False
    try:
        h = datetime.now(ZoneInfo(tz or "Africa/Lagos")).hour
    except Exception:  # noqa: BLE001
        return False
    return h >= 22 or h < 7


def notify(user_ids: list[str], title: str, body: str = "", url: str = "/?app=1", *, tag: str | None = None, urgent: bool = False, force: bool = False,
           kind: str | None = None, ttl: int | None = None) -> int:
    """Pushes a notification to every device of these people who agreed to them. Returns how many devices it will try.
    Never raises: a notification must not break what caused it. People who turned push off, or are in their quiet hours, are skipped
    (unless force, which only the "send a test" button uses)."""
    try:
        ids = [i for i in dict.fromkeys(user_ids or []) if i and not i.startswith("g_")]
        if not ids:
            return 0
        with session_scope() as db:
            rows = db.execute(select(PushSubscription, User).join(User, User.id == PushSubscription.user_id).where(PushSubscription.user_id.in_(ids))
                              .order_by(PushSubscription.created_at.desc())).all()
            jobs = []
            for sub, u in rows:
                n = (u.prefs or {}).get("notif") or {}
                if u.disabled or (not force and (n.get("push") is False or _quiet(u.prefs, u.tz))):
                    continue
                payload = {"title": title[:120], "body": (body or "")[:300], "url": url, "tag": tag or "", "urgency": "high" if urgent else "normal"}
                if kind:   # call, message or work: the phone shows each its own way (a call keeps ringing, a message buzzes once)
                    payload["kind"] = kind
                if ttl:
                    payload["ttl"] = int(ttl)
                if force:
                    payload["force"] = True
                jobs.append(({"id": sub.id, "endpoint": sub.endpoint, "p256dh": sub.p256dh, "auth": sub.auth}, payload))
        if not jobs:
            return 0
        if SYNC:
            _deliver(jobs)
        else:
            runtime.background(POOL, _deliver, jobs)
        return len(jobs)
    except Exception:  # noqa: BLE001
        log.exception("push notify failed")
        return 0
