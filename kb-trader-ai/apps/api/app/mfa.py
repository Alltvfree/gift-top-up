"""TOTP (RFC 6238) second factor with one-time recovery codes.

Secrets are stored Fernet-encrypted with a key derived from JWT_SECRET, so a database leak alone does
not reveal them. Rotating JWT_SECRET therefore invalidates enrolled authenticators (and signs everyone
out); recovery is documented in docs/SETUP.md.
"""
import base64
import hashlib
import hmac
import json
import secrets
import time

import pyotp
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import settings
from app.models import User

ISSUER = "KB Trader AI"
STEP = 30


def _fernet() -> Fernet:
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"kbt-totp-secret-v1").derive(
        settings.jwt_secret.encode())
    return Fernet(base64.urlsafe_b64encode(key))


def new_secret() -> str:
    return pyotp.random_base32()


def encrypt(secret: str) -> str:
    return _fernet().encrypt(secret.encode()).decode()


def decrypt(token: str) -> str | None:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return None


def provisioning_uri(secret: str, email: str) -> str:
    return pyotp.TOTP(secret, interval=STEP).provisioning_uri(name=email, issuer_name=ISSUER)


def _matching_step(secret: str, code: str, now: float | None = None) -> int | None:
    """Step number whose code matches (current step +/- 1 for clock drift), else None."""
    code = code.strip().replace(" ", "")
    if not (code.isdigit() and len(code) == 6):
        return None
    totp = pyotp.TOTP(secret, interval=STEP)
    cur = int((now if now is not None else time.time()) // STEP)
    for step in (cur, cur - 1, cur + 1):
        if hmac.compare_digest(totp.at(step * STEP), code):
            return step
    return None


def verify_totp(user: User, code: str) -> bool:
    """Accepts a code once: a step already used (or older) is rejected, defeating replay."""
    if not user.totp_secret_enc:
        return False
    secret = decrypt(user.totp_secret_enc)
    step = _matching_step(secret, code) if secret else None
    if step is None or step <= (user.mfa_last_step or 0):
        return False
    user.mfa_last_step = step
    return True


def _h(code: str) -> str:
    return hashlib.sha256(code.strip().lower().replace("-", "").encode()).hexdigest()


def new_recovery_codes(n: int = 8) -> tuple[list[str], str]:
    codes = [f"{secrets.token_hex(3)}-{secrets.token_hex(3)}" for _ in range(n)]
    return codes, json.dumps([_h(c) for c in codes])


def use_recovery_code(user: User, code: str) -> bool:
    hashes_ = json.loads(user.recovery_hashes or "[]")
    h = _h(code)
    for known in hashes_:
        if hmac.compare_digest(known, h):
            hashes_.remove(known)
            user.recovery_hashes = json.dumps(hashes_)
            return True
    return False


def verify_second_factor(user: User, code: str) -> bool:
    return verify_totp(user, code) or use_recovery_code(user, code)
