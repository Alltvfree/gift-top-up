import ipaddress

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import ratelimit
from app.config import settings
from app.db import get_db
from app.deps import get_current_user, _bearer, _unauth
from app.models import User
from app.schemas import LoginRequest, RegisterRequest, TokenResponse, UserResponse
from app.security import (
    burn_password_check,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["authentication"])


def client_ip(request: Request) -> str:
    """Real client address. X-Forwarded-For is honoured only when the direct peer is a private/loopback
    address, i.e. our own web container; the API port is never published beyond 127.0.0.1."""
    peer = request.client.host if request.client else "unknown"
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        try:
            if ipaddress.ip_address(peer).is_private:
                return fwd.split(",")[0].strip()[:64]
        except ValueError:
            pass
    return peer


@router.get("/setup-status")
def setup_status(db: Session = Depends(get_db)):
    """True until the first administrator exists. Reveals nothing else."""
    return {"needs_setup": db.scalar(select(func.count()).select_from(User)) == 0}


@router.post("/register", response_model=UserResponse, status_code=201)
def register(
    payload: RegisterRequest,
    db: Session = Depends(get_db),
    creds=Depends(_bearer),
):
    """Bootstrap: the first account becomes the administrator. After that only an admin can add users."""
    email = payload.email.lower()
    is_first = db.scalar(select(func.count()).select_from(User)) == 0
    if not is_first:
        if creds is None:
            raise _unauth
        try:
            admin = db.get(User, int(decode_access_token(creds.credentials)["sub"]))
        except (jwt.PyJWTError, ValueError, KeyError):
            raise _unauth
        if admin is None or not admin.is_active:
            raise _unauth
        if not admin.is_admin:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator access required.")
    if len(payload.password) < 12:
        raise HTTPException(status_code=422, detail="Password must be at least 12 characters.")
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="Account already exists.")
    user = User(email=email, password_hash=hash_password(payload.password), is_admin=is_first)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Account already exists.")
    db.refresh(user)
    return user


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    email = payload.email.lower()
    key = f"{client_ip(request)}|{email}"
    if ratelimit.is_blocked(key):
        raise HTTPException(status_code=429, detail="Too many failed attempts. Try again later.")
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        burn_password_check(payload.password)
        ok = False
    else:
        ok = verify_password(payload.password, user.password_hash) and user.is_active
    if not ok:
        ratelimit.record_failure(key)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials.")
    ratelimit.reset(key)
    return TokenResponse(
        access_token=create_access_token(str(user.id)),
        expires_in=settings.access_token_minutes * 60,
    )


@router.get("/me", response_model=UserResponse)
def me(user: User = Depends(get_current_user)):
    return user
