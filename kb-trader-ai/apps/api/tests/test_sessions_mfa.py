import time

import pyotp
from datetime import datetime, timedelta, timezone

from tests.test_auth import PW, login, register

NEW_PW = "another-long-password-9"


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def signed_in(client):
    register(client)
    return login(client).json()["access_token"]


def code(secret, offset=0):
    """TOTP for the current 30 s step (+offset steps; the server accepts +/-1 for clock drift)."""
    return pyotp.TOTP(secret).at(int(time.time()) + offset * 30)


def enrol(client, tok):
    secret = client.post("/auth/mfa/setup", headers=auth(tok)).json()["secret"]
    r = client.post("/auth/mfa/enable", json={"code": code(secret)}, headers=auth(tok))
    assert r.status_code == 200
    return secret, r.json()["recovery_codes"]


# ---------- sessions ----------

def test_logout_revokes_the_token_server_side(client):
    tok = signed_in(client)
    assert client.get("/auth/me", headers=auth(tok)).status_code == 200
    assert client.post("/auth/logout", headers=auth(tok)).status_code == 204
    assert client.get("/auth/me", headers=auth(tok)).status_code == 401  # same JWT, still unexpired, now dead


def test_logout_all_kills_every_device(client):
    register(client)
    a, b = login(client).json()["access_token"], login(client).json()["access_token"]
    assert client.post("/auth/logout-all", headers=auth(a)).status_code == 204
    assert client.get("/auth/me", headers=auth(a)).status_code == 401
    assert client.get("/auth/me", headers=auth(b)).status_code == 401


def test_logout_one_device_leaves_the_other(client):
    register(client)
    a, b = login(client).json()["access_token"], login(client).json()["access_token"]
    client.post("/auth/logout", headers=auth(a))
    assert client.get("/auth/me", headers=auth(b)).status_code == 200


def test_refresh_keeps_the_session_alive_and_respects_revocation(client):
    tok = signed_in(client)
    new = client.post("/auth/refresh", headers=auth(tok)).json()["access_token"]
    assert client.get("/auth/me", headers=auth(new)).status_code == 200
    client.post("/auth/logout", headers=auth(new))
    assert client.post("/auth/refresh", headers=auth(tok)).status_code == 401  # same session: revoked


def test_session_has_an_absolute_lifetime(client):
    from app.db import SessionLocal
    from app.models import AuthSession
    tok = signed_in(client)
    with SessionLocal() as db:
        s = db.query(AuthSession).one()
        s.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    assert client.get("/auth/me", headers=auth(tok)).status_code == 401
    assert client.post("/auth/refresh", headers=auth(tok)).status_code == 401


def test_token_without_a_session_is_rejected(client):
    import jwt
    from app.config import settings
    signed_in(client)
    now = datetime.now(timezone.utc)
    orphan = jwt.encode({"sub": "1", "sid": "f" * 32, "iat": now, "exp": now + timedelta(minutes=5)},
                        settings.jwt_secret, algorithm="HS256")
    legacy = jwt.encode({"sub": "1", "iat": now, "exp": now + timedelta(minutes=5)},
                        settings.jwt_secret, algorithm="HS256")
    for t in (orphan, legacy):
        assert client.get("/auth/me", headers=auth(t)).status_code == 401


def test_change_password_signs_out_other_devices_only(client):
    register(client)
    a, b = login(client).json()["access_token"], login(client).json()["access_token"]
    assert client.post("/auth/change-password", headers=auth(a),
                       json={"current_password": "wrong-password-xx", "new_password": NEW_PW}).status_code == 403
    assert client.post("/auth/change-password", headers=auth(a),
                       json={"current_password": PW, "new_password": "short"}).status_code == 422
    assert client.post("/auth/change-password", headers=auth(a),
                       json={"current_password": PW, "new_password": NEW_PW}).status_code == 204
    assert client.get("/auth/me", headers=auth(a)).status_code == 200
    assert client.get("/auth/me", headers=auth(b)).status_code == 401
    assert login(client).status_code == 401
    assert login(client, pw=NEW_PW).status_code == 200


# ---------- MFA ----------

def test_mfa_enrolment_and_login_requires_code(client):
    tok = signed_in(client)
    secret, recovery = enrol(client, tok)
    assert len(recovery) == 8 and client.get("/auth/me", headers=auth(tok)).json()["mfa_enabled"] is True
    r = login(client)
    assert r.status_code == 401 and r.json()["detail"] == "mfa_required"
    ok = client.post("/auth/login", json={"email": "admin@example.com", "password": PW, "code": code(secret, 1)})
    assert ok.status_code == 200


def test_wrong_password_never_reveals_mfa_state(client):
    tok = signed_in(client)
    enrol(client, tok)
    r = login(client, pw="wrong-password-xx")
    assert r.status_code == 401 and r.json()["detail"] == "Invalid credentials."


def test_totp_code_cannot_be_replayed(client):
    tok = signed_in(client)
    secret, _ = enrol(client, tok)  # enrolment consumed the current step
    body = {"email": "admin@example.com", "password": PW}
    assert client.post("/auth/login", json={**body, "code": code(secret)}).status_code == 401  # same step
    c = code(secret, 1)
    assert client.post("/auth/login", json={**body, "code": c}).status_code == 200
    assert client.post("/auth/login", json={**body, "code": c}).status_code == 401  # replay


def test_wrong_code_rejected_and_counted_against_throttle(client):
    tok = signed_in(client)
    enrol(client, tok)
    body = {"email": "admin@example.com", "password": PW, "code": "000000"}
    for _ in range(5):
        assert client.post("/auth/login", json=body).status_code == 401
    assert client.post("/auth/login", json=body).status_code == 429


def test_recovery_codes_work_once(client):
    tok = signed_in(client)
    _, recovery = enrol(client, tok)
    body = {"email": "admin@example.com", "password": PW, "code": recovery[0]}
    assert client.post("/auth/login", json=body).status_code == 200
    assert client.post("/auth/login", json=body).status_code == 401
    assert client.post("/auth/login", json={**body, "code": recovery[1].upper()}).status_code == 200


def test_secret_is_encrypted_at_rest(client):
    from app.db import SessionLocal
    from app.models import User
    tok = signed_in(client)
    secret, recovery = enrol(client, tok)
    with SessionLocal() as db:
        u = db.get(User, 1)
        assert secret not in u.totp_secret_enc and not any(c in (u.recovery_hashes or "") for c in recovery)


def test_enable_rejects_bad_code_and_double_setup(client):
    tok = signed_in(client)
    client.post("/auth/mfa/setup", headers=auth(tok))
    assert client.post("/auth/mfa/enable", json={"code": "123456"}, headers=auth(tok)).status_code == 422
    assert client.get("/auth/me", headers=auth(tok)).json()["mfa_enabled"] is False  # not enabled by a bad code
    assert login(client).status_code == 200  # so login still works
    secret = client.post("/auth/mfa/setup", headers=auth(tok)).json()["secret"]
    client.post("/auth/mfa/enable", json={"code": code(secret)}, headers=auth(tok))
    assert client.post("/auth/mfa/setup", headers=auth(tok)).status_code == 409


def test_disable_needs_password_and_code(client):
    tok = signed_in(client)
    secret, _ = enrol(client, tok)
    assert client.post("/auth/mfa/disable", headers=auth(tok),
                       json={"password": "wrong-password-xx", "code": code(secret, 1)}).status_code == 403
    assert client.post("/auth/mfa/disable", headers=auth(tok),
                       json={"password": PW, "code": code(secret, 1)}).status_code == 204
    assert login(client).status_code == 200  # plain login again
