"""Accounts and sessions: POST /auth/signup, POST /auth/login, GET /auth/me, POST /auth/logout."""

import hashlib
import re
import secrets
import sqlite3
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from .db import connect
from .errors import ApiError

router = APIRouter(prefix="/auth", tags=["auth"])

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")  # same rule as the frontend's Login.jsx
MIN_PASSWORD, MAX_PASSWORD = 6, 128
SESSION_EXPIRED = "Your session has expired. Please log in again."

_hasher = PasswordHasher()
# Verified against when the email is unknown, so both cases take about the same time.
_DUMMY_HASH = _hasher.hash("not-a-real-password")


class Credentials(BaseModel):
    email: str
    password: str


class LoginLimiter:
    """Counts failed logins per (client, email) in a sliding window."""

    def __init__(self, max_failures: int, window_seconds: int):
        self.max_failures = max_failures
        self.window = window_seconds
        self._failures = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key, now):
        q = self._failures[key]
        while q and now - q[0] > self.window:
            q.popleft()
        return q

    def blocked(self, key) -> bool:
        with self._lock:
            return len(self._prune(key, time.monotonic())) >= self.max_failures

    def fail(self, key) -> None:
        with self._lock:
            now = time.monotonic()
            self._prune(key, now).append(now)

    def clear(self, key) -> None:
        with self._lock:
            self._failures.pop(key, None)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def get_db(request: Request):
    conn = connect(request.app.state.settings.db_path)
    try:
        yield conn
    finally:
        conn.close()


def _bearer_token(request: Request):
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def current_user(request: Request, db: sqlite3.Connection = Depends(get_db)) -> sqlite3.Row:
    """Dependency for any endpoint that needs a logged-in user. Raises 401 otherwise."""
    token = _bearer_token(request)
    if not token:
        raise ApiError(401, "Please log in to continue.")
    row = db.execute(
        "SELECT users.id, users.email, sessions.expires_at FROM sessions "
        "JOIN users ON users.id = sessions.user_id WHERE sessions.token_hash = ?",
        (_hash_token(token),),
    ).fetchone()
    if row is None:
        raise ApiError(401, SESSION_EXPIRED)
    if datetime.fromisoformat(row["expires_at"]) <= _now():
        db.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash_token(token),))
        db.commit()
        raise ApiError(401, SESSION_EXPIRED)
    return row


def _clean(creds: Credentials):
    email = creds.email.strip().lower()
    if not EMAIL_RE.match(email) or len(email) > 254:
        raise ApiError(400, "Enter a valid email address.")
    if len(creds.password) < MIN_PASSWORD:
        raise ApiError(400, f"Password must be at least {MIN_PASSWORD} characters.")
    if len(creds.password) > MAX_PASSWORD:
        raise ApiError(400, f"Password must be at most {MAX_PASSWORD} characters.")
    return email, creds.password


def _create_session(db: sqlite3.Connection, user_id: int, days: int) -> str:
    token = secrets.token_urlsafe(32)
    now = _now()
    db.execute(
        "INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (_hash_token(token), user_id, now.isoformat(), (now + timedelta(days=days)).isoformat()),
    )
    db.commit()
    return token


@router.post("/signup", status_code=201)
def signup(creds: Credentials, request: Request, db: sqlite3.Connection = Depends(get_db)):
    email, password = _clean(creds)
    try:
        cur = db.execute(
            "INSERT INTO users (email, password_hash, created_at) VALUES (?, ?, ?)",
            (email, _hasher.hash(password), _now().isoformat()),
        )
    except sqlite3.IntegrityError:
        raise ApiError(409, "An account with this email already exists.")
    token = _create_session(db, cur.lastrowid, request.app.state.settings.session_days)
    return {"token": token, "user": {"email": email}}


@router.post("/login")
def login(creds: Credentials, request: Request, db: sqlite3.Connection = Depends(get_db)):
    email = creds.email.strip().lower()
    limiter: LoginLimiter = request.app.state.login_limiter
    key = (request.client.host if request.client else "?", email)
    if limiter.blocked(key):
        raise ApiError(429, "Too many failed attempts. Please wait a few minutes and try again.")

    row = db.execute("SELECT id, password_hash FROM users WHERE email = ?", (email,)).fetchone()
    try:
        _hasher.verify(row["password_hash"] if row else _DUMMY_HASH, creds.password)
        ok = row is not None
    except (VerificationError, InvalidHashError):
        ok = False
    if not ok:
        limiter.fail(key)
        raise ApiError(401, "Invalid email or password.")

    limiter.clear(key)
    if _hasher.check_needs_rehash(row["password_hash"]):
        db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (_hasher.hash(creds.password), row["id"]))
    token = _create_session(db, row["id"], request.app.state.settings.session_days)
    return {"token": token, "user": {"email": email}}


@router.get("/me")
def me(user: sqlite3.Row = Depends(current_user)):
    return {"user": {"email": user["email"]}}


@router.post("/logout")
def logout(request: Request, db: sqlite3.Connection = Depends(get_db)):
    """Revokes the session. Succeeds even when it is already gone, so logout never gets stuck."""
    token = _bearer_token(request)
    if token:
        db.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash_token(token),))
        db.commit()
    return {"ok": True}
