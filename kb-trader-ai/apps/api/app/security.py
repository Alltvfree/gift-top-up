from datetime import datetime, timedelta, timezone
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from app.config import settings

_hasher = PasswordHasher()

def hash_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("Password must be at least 12 characters.")
    return _hasher.hash(password)

def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


# Used to spend equal time when the account does not exist (prevents user enumeration by timing).
_DUMMY_HASH = _hasher.hash("dummy-password-for-timing")


def burn_password_check(password: str) -> None:
    verify_password(password, _DUMMY_HASH)


def decode_access_token(token: str) -> dict:
    return jwt.decode(
        token,
        settings.jwt_secret,
        algorithms=[settings.jwt_algorithm],
        options={"require": ["sub", "sid", "exp", "iat"]},
    )

def create_access_token(subject: str, session_id: str, session_expires: datetime) -> str:
    now = datetime.now(timezone.utc)
    if session_expires.tzinfo is None:  # SQLite returns naive datetimes; Postgres returns aware ones
        session_expires = session_expires.replace(tzinfo=timezone.utc)
    expires = min(now + timedelta(minutes=settings.access_token_minutes), session_expires)
    return jwt.encode(
        {"sub": subject, "sid": session_id, "iat": now, "exp": expires},
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
