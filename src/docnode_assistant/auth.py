from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from .security import ROLES, ROLE_ADMIN
from .storage import DB_PATH


PBKDF2_ITERATIONS = 260_000
SESSION_TOKEN_BYTES = 32
DEFAULT_SESSION_TTL_DAYS = 7


@dataclass(frozen=True)
class User:
    id: int
    username: str
    role: str
    display_name: str
    created_at: str
    last_login_at: str
    is_active: bool


@dataclass(frozen=True)
class AuthResult:
    ok: bool
    user: User | None = None
    message: str = ""


def init_auth_db(db_path: Path = DB_PATH) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path)) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL,
                display_name TEXT NOT NULL,
                created_at TEXT NOT NULL,
                last_login_at TEXT NOT NULL,
                is_active INTEGER NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS auth_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token_hash TEXT NOT NULL UNIQUE,
                user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                revoked_at TEXT NOT NULL DEFAULT '',
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
            """
        )
        connection.commit()


def ensure_admin_user(admin_username: str, admin_password: str, db_path: Path = DB_PATH) -> str:
    init_auth_db(db_path)
    with closing(sqlite3.connect(db_path)) as connection:
        row = connection.execute(
            "SELECT id FROM users WHERE role = ? AND is_active = 1 LIMIT 1",
            (ROLE_ADMIN,),
        ).fetchone()
        if row is not None:
            return "ready"
    if not admin_password:
        return "missing_admin_password"
    create_user(
        username=admin_username,
        password=admin_password,
        role=ROLE_ADMIN,
        display_name=admin_username,
        db_path=db_path,
    )
    return "created"


def hash_password(password: str, salt: bytes | None = None) -> str:
    if salt is None:
        salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, password_hash: str) -> bool:
    try:
        algorithm, iterations_text, salt_hex, digest_hex = password_hash.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iterations_text)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except (ValueError, TypeError):
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual, expected)


def hash_session_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_auth_session(user_id: int, db_path: Path = DB_PATH, ttl_days: int = DEFAULT_SESSION_TTL_DAYS) -> str:
    token = secrets.token_urlsafe(SESSION_TOKEN_BYTES)
    token_hash = hash_session_token(token)
    now = datetime.now()
    expires_at = now + timedelta(days=max(1, ttl_days))
    init_auth_db(db_path)
    with closing(sqlite3.connect(db_path)) as connection:
        row = connection.execute("SELECT is_active FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None or not bool(row[0]):
            raise ValueError("active user is required")
        connection.execute(
            """
            INSERT INTO auth_sessions (
                token_hash, user_id, created_at, expires_at, last_seen_at, revoked_at
            )
            VALUES (?, ?, ?, ?, ?, '')
            """,
            (
                token_hash,
                user_id,
                now.isoformat(timespec="seconds"),
                expires_at.isoformat(timespec="seconds"),
                now.isoformat(timespec="seconds"),
            ),
        )
        connection.commit()
    return token


def get_user_by_session_token(token: str, db_path: Path = DB_PATH) -> User | None:
    clean_token = token.strip()
    if not clean_token:
        return None
    token_hash = hash_session_token(clean_token)
    now = datetime.now()
    now_text = now.isoformat(timespec="seconds")
    init_auth_db(db_path)
    with closing(sqlite3.connect(db_path)) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            """
            SELECT users.*, auth_sessions.expires_at AS session_expires_at
            FROM auth_sessions
            JOIN users ON users.id = auth_sessions.user_id
            WHERE auth_sessions.token_hash = ?
              AND auth_sessions.revoked_at = ''
              AND users.is_active = 1
            """,
            (token_hash,),
        ).fetchone()
        if row is None:
            return None
        try:
            expires_at = datetime.fromisoformat(str(row["session_expires_at"]))
        except ValueError:
            expires_at = now
        if expires_at <= now:
            connection.execute(
                "UPDATE auth_sessions SET revoked_at = ? WHERE token_hash = ?",
                (now_text, token_hash),
            )
            connection.commit()
            return None
        connection.execute(
            "UPDATE auth_sessions SET last_seen_at = ? WHERE token_hash = ?",
            (now_text, token_hash),
        )
        connection.commit()
    return _row_to_user(row)


def revoke_auth_session(token: str, db_path: Path = DB_PATH) -> bool:
    clean_token = token.strip()
    if not clean_token:
        return False
    init_auth_db(db_path)
    with closing(sqlite3.connect(db_path)) as connection:
        cursor = connection.execute(
            "UPDATE auth_sessions SET revoked_at = ? WHERE token_hash = ? AND revoked_at = ''",
            (datetime.now().isoformat(timespec="seconds"), hash_session_token(clean_token)),
        )
        connection.commit()
        return cursor.rowcount > 0


def create_user(
    *,
    username: str,
    password: str,
    role: str,
    display_name: str,
    db_path: Path = DB_PATH,
) -> int:
    if role not in ROLES:
        raise ValueError("invalid role")
    clean_username = username.strip()
    if not clean_username:
        raise ValueError("username is required")
    if not password:
        raise ValueError("password is required")
    now = datetime.now().isoformat(timespec="seconds")
    init_auth_db(db_path)
    with closing(sqlite3.connect(db_path)) as connection:
        cursor = connection.execute(
            """
            INSERT INTO users (
                username, password_hash, role, display_name, created_at, last_login_at, is_active
            )
            VALUES (?, ?, ?, ?, ?, '', 1)
            """,
            (clean_username, hash_password(password), role, display_name.strip() or clean_username, now),
        )
        connection.commit()
        return int(cursor.lastrowid)


def authenticate(username: str, password: str, db_path: Path = DB_PATH) -> AuthResult:
    init_auth_db(db_path)
    with closing(sqlite3.connect(db_path)) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            "SELECT * FROM users WHERE username = ?",
            (username.strip(),),
        ).fetchone()
        if row is None:
            return AuthResult(False, message="用户不存在或密码错误")
        if not bool(row["is_active"]):
            return AuthResult(False, message="用户已停用")
        if not verify_password(password, str(row["password_hash"])):
            return AuthResult(False, message="用户不存在或密码错误")
        now = datetime.now().isoformat(timespec="seconds")
        connection.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (now, int(row["id"])))
        connection.commit()
        updated = dict(row)
        updated["last_login_at"] = now
    return AuthResult(True, user=_row_to_user(updated))


def list_users(db_path: Path = DB_PATH) -> list[User]:
    init_auth_db(db_path)
    with closing(sqlite3.connect(db_path)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute("SELECT * FROM users ORDER BY id ASC").fetchall()
    return [_row_to_user(row) for row in rows]


def set_user_active(user_id: int, is_active: bool, db_path: Path = DB_PATH) -> bool:
    init_auth_db(db_path)
    with closing(sqlite3.connect(db_path)) as connection:
        cursor = connection.execute("UPDATE users SET is_active = ? WHERE id = ?", (1 if is_active else 0, user_id))
        connection.commit()
        return cursor.rowcount > 0


def update_user_role(user_id: int, role: str, db_path: Path = DB_PATH) -> bool:
    if role not in ROLES:
        return False
    init_auth_db(db_path)
    with closing(sqlite3.connect(db_path)) as connection:
        cursor = connection.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))
        connection.commit()
        return cursor.rowcount > 0


def reset_user_password(user_id: int, new_password: str, db_path: Path = DB_PATH) -> bool:
    if not new_password:
        return False
    init_auth_db(db_path)
    with closing(sqlite3.connect(db_path)) as connection:
        cursor = connection.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (hash_password(new_password), user_id),
        )
        connection.commit()
        return cursor.rowcount > 0


def _row_to_user(row: sqlite3.Row | dict[str, object]) -> User:
    return User(
        id=int(row["id"]),
        username=str(row["username"]),
        role=str(row["role"]),
        display_name=str(row["display_name"]),
        created_at=str(row["created_at"]),
        last_login_at=str(row["last_login_at"]),
        is_active=bool(row["is_active"]),
    )
