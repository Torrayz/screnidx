"""Private single-user authentication backed by the same SQLite database."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from backend.paper_trading import DB_PATH

SESSION_DAYS = 14


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _conn():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=10)
    c.row_factory = sqlite3.Row
    return c


def init_auth_db() -> None:
    with _conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          username TEXT NOT NULL UNIQUE,
          password_hash TEXT NOT NULL,
          created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions (
          token_hash TEXT PRIMARY KEY,
          user_id INTEGER NOT NULL,
          expires_at TEXT NOT NULL,
          created_at TEXT NOT NULL,
          FOREIGN KEY(user_id) REFERENCES users(id)
        );
        """)


def _hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def _verify_password(password: str, encoded: str) -> bool:
    try:
        _, salt_hex, digest_hex = encoded.split("$", 2)
        actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1)
        return hmac.compare_digest(actual.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def setup_required() -> bool:
    init_auth_db()
    with _conn() as c:
        return c.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0


def create_user(username: str, password: str) -> dict:
    username = username.strip()
    if len(username) < 3 or len(username) > 40:
        raise ValueError("Username minimal 3 karakter")
    if len(password) < 10:
        raise ValueError("Password minimal 10 karakter")
    if not setup_required():
        raise ValueError("Akun sudah dibuat")
    with _conn() as c:
        try:
            cur = c.execute("INSERT INTO users(username,password_hash,created_at) VALUES(?,?,?)", (username, _hash_password(password), _now()))
        except sqlite3.IntegrityError as exc:
            raise ValueError("Username sudah digunakan") from exc
        return {"id": cur.lastrowid, "username": username}


def authenticate(username: str, password: str) -> str:
    init_auth_db()
    with _conn() as c:
        row = c.execute("SELECT * FROM users WHERE username=?", (username.strip(),)).fetchone()
        if not row or not _verify_password(password, row["password_hash"]):
            raise ValueError("Username atau password salah")
        raw = secrets.token_urlsafe(48)
        token_hash = hashlib.sha256(raw.encode()).hexdigest()
        expires = (datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)).isoformat()
        c.execute("DELETE FROM sessions WHERE expires_at < ?", (_now(),))
        c.execute("INSERT INTO sessions(token_hash,user_id,expires_at,created_at) VALUES(?,?,?,?)", (token_hash, row["id"], expires, _now()))
        return raw


def session_user(raw_token: str | None) -> dict | None:
    if not raw_token:
        return None
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    with _conn() as c:
        row = c.execute("SELECT u.id,u.username,s.expires_at FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=?", (token_hash,)).fetchone()
        if not row or datetime.fromisoformat(row["expires_at"]) <= datetime.now(timezone.utc):
            return None
        return dict(row)


def revoke_session(raw_token: str | None) -> None:
    if raw_token:
        with _conn() as c:
            c.execute("DELETE FROM sessions WHERE token_hash=?", (hashlib.sha256(raw_token.encode()).hexdigest(),))
