"""Passwords, tokens and encryption."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from .config import get_settings

_ph = PasswordHasher()  # argon2id with library defaults
_DUMMY = _ph.hash("not-a-real-password")

COMMON = {
    "password", "12345678", "123456789", "1234567890", "qwertyuiop", "11111111", "iloveyou", "password1",
    "password123", "abcd1234", "admin123", "welcome1", "welcome123", "letmein123", "aikiaiki", "00000000",
    "123123123", "987654321", "qwerty123", "1q2w3e4r", "nigeria123", "lagos1234",
}


def password_problem(pw: str, email: str = "", name: str = "") -> str | None:
    if len(pw) < 8:
        return "Use at least 8 characters."
    if len(pw) > 128:
        return "Use 128 characters or fewer."
    low = pw.lower()
    if low in COMMON or len(set(low)) < 3:
        return "That password is too easy to guess. Try a longer one."
    local = email.split("@")[0].lower() if email else ""
    if local and len(local) >= 4 and low == local:
        return "Your password cannot be your email name."
    return None


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(pw: str, hashed: str | None) -> bool:
    """Constant-ish time: always runs one argon2 verify, even when the user does not exist."""
    try:
        return _ph.verify(hashed or _DUMMY, pw) and hashed is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(hashed: str) -> bool:
    try:
        return _ph.check_needs_rehash(hashed)
    except Exception:
        return False


def random_token(n: int = 32) -> str:
    return secrets.token_urlsafe(n)


def new_code() -> str:
    """A 6-digit confirmation code. Only guessable within the few tries the server allows, then it is burned."""
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_token(tok: str) -> str:
    return hashlib.sha256(tok.encode()).hexdigest()


def safe_eq(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def _signer(salt: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().secret_key, salt=salt)


def sign(payload: dict, salt: str) -> str:
    return _signer(salt).dumps(payload)


def unsign(token: str, salt: str, max_age: int) -> dict | None:
    try:
        v = _signer(salt).loads(token, max_age=max_age)
        return v if isinstance(v, dict) else None
    except (BadSignature, SignatureExpired):
        return None


def _fernet() -> Fernet:
    key = hashlib.sha256(("aiki-fernet|" + get_settings().secret_key).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(s: str) -> str:
    return _fernet().encrypt(s.encode()).decode()


def decrypt(s: str | None) -> str | None:
    if not s:
        return None
    try:
        return _fernet().decrypt(s.encode()).decode()
    except InvalidToken:
        return None


def now_ms() -> int:
    return int(time.time() * 1000)
