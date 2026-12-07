import ipaddress
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import mfa, ratelimit
from app.config import settings
from app.db import get_db
from app.deps import AuthContext, _bearer, _unauth, context_from_token, get_context, get_current_user
from app.models import AuthSession, User
from app.schemas import (
    ChangePasswordRequest, CodeRequest, LoginRequest, MfaDisableRequest, MfaEnableResponse,
    MfaSetupResponse, RegisterRequest, TokenResponse, UserResponse,
)
from app.security import burn_password_check, create_access_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["authentication"])

MIN_PASSWORD = 12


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


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _issue(db: Session, user: User) -> TokenResponse:
    """Create a server-side session and its first access token."""
    db.execute(delete(AuthSession).where(AuthSession.user_id == user.id, AuthSession.expires_at < _now()))
    sess = AuthSession(id=uuid4().hex, user_id=user.id, expires_at=_now() + timedelta(hours=settings.session_hours))
    db.add(sess)
    db.commit()
    return TokenResponse(
        access_token=create_access_token(str(user.id), sess.id, sess.expires_at),
        expires_in=settings.access_token_minutes * 60,
    )


@router.get("/setup-status")
def setup_status(db: Session = Depends(get_db)):
    """True until the first administrator exists. Reveals nothing else."""
    return {"needs_setup": db.scalar(select(func.count()).select_from(User)) == 0}


@router.post("/register", response_model=UserResponse, status_code=201)
def register(payload: RegisterRequest, db: Session = Depends(get_db), creds=Depends(_bearer)):
    """Bootstrap: the first account becomes the administrator. After that only an admin can add users."""
    email = payload.email.lower()
    is_first = db.scalar(select(func.count()).select_from(User)) == 0
    if not is_first:
        ctx = context_from_token(db, creds.credentials) if creds else None
        if ctx is None:
            raise _unauth
        if not ctx.user.is_admin:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator access required.")
    if len(payload.password) < MIN_PASSWORD:
        raise HTTPException(status_code=422, detail=f"Password must be at least {MIN_PASSWORD} characters.")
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
    if user.mfa_enabled:
        if not payload.code:
            # Password was right; ask for the second factor. Not counted as a failure.
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="mfa_required")
        if not mfa.verify_second_factor(user, payload.code):
            db.rollback()
            ratelimit.record_failure(key)
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials.")
        db.commit()  # persists the consumed TOTP step / recovery code
    ratelimit.reset(key)
    return _issue(db, user)


@router.get("/me", response_model=UserResponse)
def me(user: User = Depends(get_current_user)):
    return user


@router.post("/refresh", response_model=TokenResponse)
def refresh(ctx: AuthContext = Depends(get_context)):
    """New access token for the same session. The session's absolute expiry still applies."""
    return TokenResponse(
        access_token=create_access_token(str(ctx.user.id), ctx.session.id, ctx.session.expires_at),
        expires_in=settings.access_token_minutes * 60,
    )


@router.post("/logout", status_code=204)
def logout(ctx: AuthContext = Depends(get_context), db: Session = Depends(get_db)):
    ctx.session.revoked_at = _now()
    db.commit()


@router.post("/logout-all", status_code=204)
def logout_all(ctx: AuthContext = Depends(get_context), db: Session = Depends(get_db)):
    db.execute(update(AuthSession).where(AuthSession.user_id == ctx.user.id, AuthSession.revoked_at.is_(None))
               .values(revoked_at=_now()))
    db.commit()


@router.post("/change-password", status_code=204)
def change_password(payload: ChangePasswordRequest, ctx: AuthContext = Depends(get_context),
                    db: Session = Depends(get_db)):
    if not verify_password(payload.current_password, ctx.user.password_hash):
        raise HTTPException(status_code=403, detail="Current password is incorrect.")
    if len(payload.new_password) < MIN_PASSWORD:
        raise HTTPException(status_code=422, detail=f"Password must be at least {MIN_PASSWORD} characters.")
    if payload.new_password == payload.current_password:
        raise HTTPException(status_code=422, detail="Choose a different password.")
    ctx.user.password_hash = hash_password(payload.new_password)
    # Every other device is signed out; this one stays.
    db.execute(update(AuthSession).where(AuthSession.user_id == ctx.user.id, AuthSession.id != ctx.session.id,
                                         AuthSession.revoked_at.is_(None)).values(revoked_at=_now()))
    db.commit()


@router.post("/mfa/setup", response_model=MfaSetupResponse)
def mfa_setup(ctx: AuthContext = Depends(get_context), db: Session = Depends(get_db)):
    """Start enrolment: returns a fresh secret. MFA is not active until /mfa/enable confirms a code."""
    user = ctx.user
    if user.mfa_enabled:
        raise HTTPException(status_code=409, detail="Two-factor authentication is already enabled.")
    secret = mfa.new_secret()
    user.totp_secret_enc = mfa.encrypt(secret)
    user.mfa_last_step = 0
    db.commit()
    return MfaSetupResponse(secret=secret, otpauth_uri=mfa.provisioning_uri(secret, user.email))


@router.post("/mfa/enable", response_model=MfaEnableResponse)
def mfa_enable(payload: CodeRequest, ctx: AuthContext = Depends(get_context), db: Session = Depends(get_db)):
    user = ctx.user
    if user.mfa_enabled:
        raise HTTPException(status_code=409, detail="Two-factor authentication is already enabled.")
    if not user.totp_secret_enc:
        raise HTTPException(status_code=400, detail="Start setup first.")
    if not mfa.verify_totp(user, payload.code):
        db.rollback()
        raise HTTPException(status_code=422, detail="That code is not valid. Check your authenticator and try again.")
    codes, hashes_json = mfa.new_recovery_codes()
    user.recovery_hashes = hashes_json
    user.mfa_enabled = True
    db.commit()
    return MfaEnableResponse(recovery_codes=codes)


@router.post("/mfa/disable", status_code=204)
def mfa_disable(payload: MfaDisableRequest, ctx: AuthContext = Depends(get_context), db: Session = Depends(get_db)):
    user = ctx.user
    if not user.mfa_enabled:
        raise HTTPException(status_code=409, detail="Two-factor authentication is not enabled.")
    if not verify_password(payload.password, user.password_hash) or not mfa.verify_second_factor(user, payload.code):
        db.rollback()
        raise HTTPException(status_code=403, detail="Password or code is incorrect.")
    user.mfa_enabled = False
    user.totp_secret_enc = None
    user.recovery_hashes = None
    user.mfa_last_step = 0
    db.commit()
