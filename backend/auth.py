# Password hashing, signed tokens and role guards for the FieldBeat API.
import base64
import hashlib
import hmac
import json
import os
import secrets
import time

from fastapi import Depends, Header, HTTPException

SECRET = os.environ.get(
    "FIELDBEAT_SECRET", "fieldbeat-demo-secret-change-me"
).encode()
TOKEN_TTL_SECONDS = 8 * 60 * 60
PBKDF2_ROUNDS = 120000
MAX_FAILED_ATTEMPTS = 5
LOCK_SECONDS = 10 * 60

_failures = {}


# ------------------------------------------------------------- passwords --
def hash_password(password, salt_hex=None):
    """Return (salt_hex, hash_hex) using PBKDF2-HMAC-SHA256."""
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS
    )
    return salt.hex(), digest.hex()


def verify_password(password, salt_hex, hash_hex):
    _, candidate = hash_password(password, salt_hex)
    return hmac.compare_digest(candidate, hash_hex)


def demo_password(bdm_id):
    """Documented demo password for a BDM, for example bdm005@2026."""
    return bdm_id.lower() + "@2026"


MANAGER_USERNAME = "manager"
MANAGER_PASSWORD = "manager@2026"


# ---------------------------------------------------------------- tokens --
def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def make_token(role, subject, name):
    payload = {
        "role": role,
        "sub": subject,
        "name": name,
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    body = _b64(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = hmac.new(SECRET, body.encode("ascii"), hashlib.sha256)
    return body + "." + _b64(signature.digest())


def read_token(token):
    """Return the payload dict, or None if invalid, tampered or expired."""
    try:
        body, signature = token.split(".")
        expected = hmac.new(SECRET, body.encode("ascii"), hashlib.sha256)
        if not hmac.compare_digest(_b64(expected.digest()), signature):
            return None
        payload = json.loads(_unb64(body))
    except (ValueError, TypeError, json.JSONDecodeError):
        return None
    if payload.get("exp", 0) < time.time():
        return None
    return payload


# ------------------------------------------------------------ rate limit --
def check_lock(key):
    entry = _failures.get(key)
    if entry and entry["count"] >= MAX_FAILED_ATTEMPTS:
        remaining = entry["until"] - time.time()
        if remaining > 0:
            raise HTTPException(
                status_code=429,
                detail="Too many failed attempts. Try again in %d minutes."
                % (int(remaining // 60) + 1),
            )
        _failures.pop(key, None)


def record_failure(key):
    entry = _failures.setdefault(key, {"count": 0, "until": 0})
    entry["count"] += 1
    entry["until"] = time.time() + LOCK_SECONDS


def clear_failures(key):
    _failures.pop(key, None)


def reset_rate_limits():
    _failures.clear()


# ---------------------------------------------------------------- guards --
def current_user(authorization: str = Header(default=None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Sign in required.")
    payload = read_token(authorization[len("Bearer "):])
    if not payload:
        raise HTTPException(
            status_code=401, detail="Session expired. Sign in again."
        )
    return payload


def require_bdm(user=Depends(current_user)):
    if user["role"] != "bdm":
        raise HTTPException(
            status_code=403, detail="This action is for BDM accounts."
        )
    return user


def require_manager(user=Depends(current_user)):
    if user["role"] != "manager":
        raise HTTPException(
            status_code=403, detail="Management access only."
        )
    return user


def ensure_bdm_access(user, bdm_id):
    """A BDM may only read their own data; management may read any."""
    if user["role"] == "manager":
        return
    if user["sub"] != bdm_id:
        raise HTTPException(
            status_code=403, detail="You can only open your own beat."
        )
