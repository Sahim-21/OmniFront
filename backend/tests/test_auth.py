import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

EMAIL, PASSWORD = "ana@example.com", "secret123"


@pytest.fixture
def settings(tmp_path):
    return Settings(db_path=tmp_path / "test.db", allowed_hosts=["testserver"], login_max_failures=3)


@pytest.fixture
def client(settings):
    return TestClient(create_app(settings))


def signup(client, email=EMAIL, password=PASSWORD):
    return client.post("/auth/signup", json={"email": email, "password": password})


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_signup_returns_token_and_user(client):
    r = signup(client, email="  Ana@Example.COM ")
    assert r.status_code == 201
    body = r.json()
    assert body["user"] == {"email": EMAIL}
    assert len(body["token"]) > 30


def test_password_is_hashed_and_token_not_stored(client, settings):
    token = signup(client).json()["token"]
    db = sqlite3.connect(settings.db_path)
    (stored,) = db.execute("SELECT password_hash FROM users").fetchone()
    assert stored.startswith("$argon2") and PASSWORD not in stored
    (session_key,) = db.execute("SELECT token_hash FROM sessions").fetchone()
    assert session_key != token


def test_duplicate_signup_is_rejected(client):
    signup(client)
    r = signup(client, email=EMAIL.upper())
    assert r.status_code == 409
    assert r.json() == {"error": "An account with this email already exists."}


@pytest.mark.parametrize(
    "email,password,message",
    [
        ("not-an-email", PASSWORD, "Enter a valid email address."),
        (EMAIL, "12345", "Password must be at least 6 characters."),
        (EMAIL, "x" * 129, "Password must be at most 128 characters."),
    ],
)
def test_signup_validation(client, email, password, message):
    r = signup(client, email=email, password=password)
    assert r.status_code == 400
    assert r.json() == {"error": message}


def test_missing_fields_use_the_error_format(client):
    r = client.post("/auth/signup", json={"email": EMAIL})
    assert r.status_code == 422
    assert set(r.json()) == {"error"}


def test_login_and_me(client):
    signup(client)
    r = client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert r.status_code == 200
    token = r.json()["token"]
    me = client.get("/auth/me", headers=bearer(token))
    assert me.status_code == 200
    assert me.json() == {"user": {"email": EMAIL}}


def test_wrong_password_and_unknown_email_look_the_same(client):
    signup(client)
    wrong = client.post("/auth/login", json={"email": EMAIL, "password": "nope-nope"})
    unknown = client.post("/auth/login", json={"email": "who@example.com", "password": PASSWORD})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"error": "Invalid email or password."}


def test_login_is_rate_limited_then_recovers_after_success_elsewhere(client):
    signup(client)
    for _ in range(3):
        assert client.post("/auth/login", json={"email": EMAIL, "password": "bad-pass"}).status_code == 401
    blocked = client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert blocked.status_code == 429
    # Other accounts are not affected.
    signup(client, email="ben@example.com")
    assert client.post("/auth/login", json={"email": "ben@example.com", "password": PASSWORD}).status_code == 200


def test_me_without_or_with_bad_token_is_401(client):
    assert client.get("/auth/me").status_code == 401
    r = client.get("/auth/me", headers=bearer("made-up"))
    assert r.status_code == 401
    assert set(r.json()) == {"error"}


def test_logout_revokes_only_that_session(client):
    first = signup(client).json()["token"]
    second = client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD}).json()["token"]
    assert client.post("/auth/logout", headers=bearer(first)).json() == {"ok": True}
    assert client.get("/auth/me", headers=bearer(first)).status_code == 401
    assert client.get("/auth/me", headers=bearer(second)).status_code == 200
    # Logging out twice, or with no token, still succeeds.
    assert client.post("/auth/logout", headers=bearer(first)).status_code == 200
    assert client.post("/auth/logout").status_code == 200


def test_expired_session_is_401_and_removed(client, settings):
    token = signup(client).json()["token"]
    db = sqlite3.connect(settings.db_path)
    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    db.execute("UPDATE sessions SET expires_at = ?", (past,))
    db.commit()
    r = client.get("/auth/me", headers=bearer(token))
    assert r.status_code == 401
    assert db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0


def test_cors_allows_only_the_frontend_origin(tmp_path):
    app = create_app(Settings(db_path=tmp_path / "c.db", allowed_hosts=["testserver"],
                              allowed_origins=["http://localhost:5173"]))
    client = TestClient(app)
    preflight = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization"}
    ok = client.options("/auth/login", headers={"Origin": "http://localhost:5173", **preflight})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    bad = client.options("/auth/login", headers={"Origin": "http://evil.example", **preflight})
    assert "access-control-allow-origin" not in bad.headers


def test_unknown_host_header_is_refused(tmp_path):
    client = TestClient(create_app(Settings(db_path=tmp_path / "h.db")))  # allows only 127.0.0.1/localhost
    assert client.get("/health", headers={"Host": "attacker.example"}).status_code == 400
    assert client.get("/health", headers={"Host": "127.0.0.1:8000"}).status_code == 200


def test_unknown_route_uses_the_error_format(client):
    r = client.get("/nope")
    assert r.status_code == 404
    assert r.json() == {"error": "Not found."}
