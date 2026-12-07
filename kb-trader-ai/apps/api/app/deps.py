from dataclasses import dataclass
from datetime import datetime, timezone

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import AuthSession, User
from app.security import decode_access_token

_bearer = HTTPBearer(auto_error=False)
_unauth = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Not authenticated.",
    headers={"WWW-Authenticate": "Bearer"},
)


@dataclass
class AuthContext:
    user: User
    session: AuthSession


def context_from_token(db: Session, token: str) -> AuthContext | None:
    """A token is honoured only while its server-side session is live (not revoked, not expired)."""
    try:
        claims = decode_access_token(token)
        user_id = int(claims["sub"])
        sid = str(claims["sid"])
    except (jwt.PyJWTError, ValueError, KeyError):
        return None
    sess = db.get(AuthSession, sid)
    if sess is None or sess.user_id != user_id or sess.revoked_at is not None:
        return None
    exp = sess.expires_at if sess.expires_at.tzinfo else sess.expires_at.replace(tzinfo=timezone.utc)
    if exp <= datetime.now(timezone.utc):
        return None
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        return None
    return AuthContext(user, sess)


def get_context(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> AuthContext:
    ctx = context_from_token(db, creds.credentials) if creds else None
    if ctx is None:
        raise _unauth
    return ctx


def get_current_user(ctx: AuthContext = Depends(get_context)) -> User:
    return ctx.user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator access required.")
    return user
