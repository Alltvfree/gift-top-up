import pytest
from pydantic import ValidationError

PW = "correct-horse-battery"


def register(client, email="admin@example.com", pw=PW, token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return client.post("/auth/register", json={"email": email, "password": pw}, headers=headers)


def login(client, email="admin@example.com", pw=PW):
    return client.post("/auth/login", json={"email": email, "password": pw})


def test_first_user_is_admin_and_email_lowercased(client):
    r = register(client, "Admin@Example.com")
    assert r.status_code == 201
    assert r.json()["is_admin"] is True and r.json()["email"] == "admin@example.com"
    assert "password" not in r.text


def test_short_password_rejected(client):
    assert register(client, pw="short").status_code == 422


def test_registration_closed_after_bootstrap(client):
    register(client)
    assert register(client, "b@example.com").status_code == 401


def test_admin_can_add_users_and_user_cannot(client):
    register(client)
    admin_token = login(client).json()["access_token"]
    assert register(client, "b@example.com", token=admin_token).status_code == 201
    user_token = login(client, "b@example.com").json()["access_token"]
    assert register(client, "c@example.com", token=user_token).status_code == 403
    assert register(client, "b@example.com", token=admin_token).status_code == 409


def test_login_and_me(client):
    register(client)
    tok = login(client, "ADMIN@example.com").json()
    assert tok["token_type"] == "bearer" and tok["expires_in"] == 20 * 60
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {tok['access_token']}"})
    assert me.status_code == 200 and me.json()["email"] == "admin@example.com"


def test_me_requires_valid_token(client):
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_expired_and_forged_tokens_rejected(client):
    import jwt
    from datetime import datetime, timedelta, timezone
    from app.config import settings
    register(client)
    now = datetime.now(timezone.utc)
    expired = jwt.encode({"sub": "1", "iat": now - timedelta(hours=2), "exp": now - timedelta(hours=1)},
                         settings.jwt_secret, algorithm="HS256")
    forged = jwt.encode({"sub": "1", "iat": now, "exp": now + timedelta(hours=1)}, "y" * 40, algorithm="HS256")
    unsigned = jwt.encode({"sub": "1", "iat": now, "exp": now + timedelta(hours=1)}, None, algorithm="none")
    for t in (expired, forged, unsigned):
        assert client.get("/auth/me", headers={"Authorization": f"Bearer {t}"}).status_code == 401


def test_wrong_password_and_unknown_user_same_response(client):
    register(client)
    a, b = login(client, pw="wrong-password-123"), login(client, "nobody@example.com")
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_login_throttled_after_repeated_failures(client):
    register(client)
    for _ in range(5):
        assert login(client, pw="wrong-password-123").status_code == 401
    assert login(client).status_code == 429  # even the right password is blocked while throttled


def test_inactive_user_cannot_login(client):
    from app.db import SessionLocal
    from app.models import User
    register(client)
    with SessionLocal() as db:
        db.get(User, 1).is_active = False
        db.commit()
    assert login(client).status_code == 401


def test_weak_or_placeholder_jwt_secret_rejected():
    from app.config import Settings
    for bad in ("short", "CHANGE_ME_TO_A_LONG_RANDOM_SECRET_AT_LEAST_32_CHARS"):
        with pytest.raises(ValidationError):
            Settings(database_url="sqlite://", jwt_secret=bad, _env_file=None)


def test_live_trading_cannot_be_enabled():
    from app.config import Settings
    with pytest.raises(ValidationError):
        Settings(database_url="sqlite://", jwt_secret="z" * 40, live_trading_enabled=True, _env_file=None)


def test_setup_status_flips_after_first_user(client):
    assert client.get("/auth/setup-status").json() == {"needs_setup": True}
    register(client)
    assert client.get("/auth/setup-status").json() == {"needs_setup": False}


def test_throttle_is_per_forwarded_client_not_per_proxy(client):
    from fastapi.testclient import TestClient
    from app.main import app as fastapi_app
    register(client)
    client = TestClient(fastapi_app, client=("172.18.0.5", 40000))  # the web container, a private address
    attacker = {"X-Forwarded-For": "203.0.113.9"}
    for _ in range(5):
        client.post("/auth/login", json={"email": "admin@example.com", "password": "wrong-password-123"}, headers=attacker)
    blocked = client.post("/auth/login", json={"email": "admin@example.com", "password": PW}, headers=attacker)
    legit = client.post("/auth/login", json={"email": "admin@example.com", "password": PW},
                        headers={"X-Forwarded-For": "198.51.100.7"})
    assert blocked.status_code == 429 and legit.status_code == 200


def test_forwarded_header_ignored_from_public_peer(client):
    from fastapi.testclient import TestClient
    from app.main import app as fastapi_app
    register(client)
    c = TestClient(fastapi_app, client=("8.8.8.8", 40000))
    for i in range(5):  # spoofing a new XFF each time must not dodge the throttle
        c.post("/auth/login", json={"email": "admin@example.com", "password": "wrong-password-123"},
               headers={"X-Forwarded-For": f"203.0.113.{i}"})
    assert c.post("/auth/login", json={"email": "admin@example.com", "password": PW},
                  headers={"X-Forwarded-For": "203.0.113.200"}).status_code == 429
