"""Accounts and sessions for a shared deployment (Phase 23). Off unless ``WSI_AUTH_ENABLED`` is set.

Accounts are created by the operator with ``python -m app.auth_cli``; there is no sign-up. Everyone with an account sees
the same slides and results. Passwords are stored as salted scrypt hashes and session tokens as SHA-256, so the database
alone lets nobody in. A session ends on sign-out, on a password change, when the account is removed, or after
``SESSION_HOURS``.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from app.errors import InvalidCredentialsError, TooManyAttemptsError

SESSION_HOURS = 12
MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 1024
USERNAME_PATTERN = re.compile(r"[a-z0-9][a-z0-9._-]{0,31}")

# 32 MB and roughly 0.1 s per hash.
_SCRYPT = {"n": 2**15, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024, "dklen": 32}

#: Failed attempts allowed per window: from one address for one account, and for one account from everywhere.
ATTEMPT_WINDOW_S = 15 * 60
MAX_FAILURES_PER_CLIENT = 5
MAX_FAILURES_PER_ACCOUNT = 50

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY,
    salt BLOB NOT NULL,
    password_hash BLOB NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_sha256 TEXT PRIMARY KEY,
    username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
    expires_at INTEGER NOT NULL
);
"""


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, **_SCRYPT)


def _token_key(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class AuthService:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Created with owner-only permissions before SQLite writes to it.
        os.close(os.open(self.db_path, os.O_CREAT | os.O_RDWR, 0o600))
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
        self._failures: dict[tuple[str, str], list[float]] = {}
        self._lock = threading.Lock()
        self._hashing = threading.BoundedSemaphore(2)  # a burst of sign-ins cannot exhaust memory or all CPU cores
        self._dummy_salt = os.urandom(16)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            with conn:
                yield conn
        finally:
            conn.close()

    # ---------------------------------------------------------------- accounts
    def set_password(self, username: str, password: str) -> bool:
        """Create the account or replace its password (which ends its sessions). True when it was created."""
        if not USERNAME_PATTERN.fullmatch(username):
            raise ValueError("A username has 1 to 32 characters: a-z, 0-9, dot, dash or underscore.")
        if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
            raise ValueError(f"A password has at least {MIN_PASSWORD_LENGTH} characters.")
        salt = os.urandom(16)
        password_hash = _hash(password, salt)
        with self._connect() as conn:
            exists = conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone() is not None
            conn.execute(
                "INSERT INTO users (username, salt, password_hash, created_at) VALUES (?, ?, ?, ?)"
                " ON CONFLICT (username) DO UPDATE SET salt = excluded.salt, password_hash = excluded.password_hash",
                (username, salt, password_hash, int(time.time())),
            )
            conn.execute("DELETE FROM sessions WHERE username = ?", (username,))
        return not exists

    def remove_user(self, username: str) -> bool:
        with self._connect() as conn:
            return conn.execute("DELETE FROM users WHERE username = ?", (username,)).rowcount > 0

    def usernames(self) -> list[str]:
        with self._connect() as conn:
            return [row["username"] for row in conn.execute("SELECT username FROM users ORDER BY username")]

    # ---------------------------------------------------------------- sessions
    def sign_in(self, username: str, password: str, client: str) -> tuple[str, str]:
        """``(session token, username)``. The same error for an unknown account and a wrong password."""
        username = username.strip().lower()
        limits = {(username, client): MAX_FAILURES_PER_CLIENT, (username, ""): MAX_FAILURES_PER_ACCOUNT}
        # Counted before the check and given back on success, so parallel guesses cannot slip past the limit.
        attempt = self._count_attempt(limits)
        with self._connect() as conn:
            row = conn.execute("SELECT salt, password_hash FROM users WHERE username = ?", (username,)).fetchone()
        with self._hashing:
            candidate = _hash(password[:MAX_PASSWORD_LENGTH], row["salt"] if row else self._dummy_salt)
        if row is None or not hmac.compare_digest(candidate, row["password_hash"]):
            raise InvalidCredentialsError("The username or password is not correct.")
        self._forget_attempt(limits, attempt)
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        with self._connect() as conn:
            conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
            # Only while the account still has the password just checked.
            created = conn.execute(
                "INSERT INTO sessions (token_sha256, username, expires_at)"
                " SELECT ?, username, ? FROM users WHERE username = ? AND password_hash = ?",
                (_token_key(token), now + SESSION_HOURS * 3600, username, row["password_hash"]),
            ).rowcount
        if not created:
            raise InvalidCredentialsError("The username or password is not correct.")
        return token, username

    def user_for(self, token: str | None) -> str | None:
        if not token:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT username FROM sessions WHERE token_sha256 = ? AND expires_at > ?",
                (_token_key(token), int(time.time())),
            ).fetchone()
        return row["username"] if row else None

    def sign_out(self, token: str | None) -> None:
        if token:
            with self._connect() as conn:
                conn.execute("DELETE FROM sessions WHERE token_sha256 = ?", (_token_key(token),))

    # ---------------------------------------------------------------- attempts
    def _count_attempt(self, limits: dict[tuple[str, str], int]) -> float:
        now = time.monotonic()
        with self._lock:
            self._failures = {
                key: kept
                for key, times in self._failures.items()
                if (kept := [t for t in times if now - t < ATTEMPT_WINDOW_S])
            }
            if any(len(self._failures.get(key, ())) >= limit for key, limit in limits.items()):
                raise TooManyAttemptsError("Too many failed attempts. Wait 15 minutes, then try again.")
            for key in limits:
                self._failures.setdefault(key, []).append(now)
        return now

    def _forget_attempt(self, limits: dict[tuple[str, str], int], attempt: float) -> None:
        with self._lock:
            for key in limits:
                times = self._failures.get(key, [])
                if attempt in times:
                    times.remove(attempt)
