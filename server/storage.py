"""SQLite storage for chat messages and user accounts."""

import base64
import hashlib
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path

DB_PATH = Path(__file__).with_name("chat.db")
PASSWORD_ITERATIONS = 600_000
SESSION_SECONDS = 24 * 60 * 60
MESSAGE_COLUMNS = """'chat' AS type, id, sender AS "from", recipient AS "to",
                     text, sent_at AS time"""


def _connect(db_path):
    return sqlite3.connect(db_path, timeout=10)


def init_db(db_path=DB_PATH):
    """Create the database tables when the server starts."""
    with closing(_connect(db_path)) as db:
        db.execute("PRAGMA journal_mode = WAL")
        db.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY NOT NULL,
                sender TEXT NOT NULL,
                recipient TEXT NOT NULL,
                text TEXT NOT NULL,
                sent_at INTEGER NOT NULL,
                acknowledged INTEGER NOT NULL DEFAULT 0
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY NOT NULL,
                password_salt BLOB NOT NULL,
                password_hash BLOB NOT NULL
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash BLOB PRIMARY KEY NOT NULL,
                username TEXT NOT NULL REFERENCES users(username),
                expires_at INTEGER NOT NULL
            )
        """)
        # Upgrade a database made by the earlier version of this exercise.
        columns = db.execute("PRAGMA table_info(messages)").fetchall()
        if "acknowledged" not in {column[1] for column in columns}:
            db.execute("ALTER TABLE messages ADD COLUMN acknowledged INTEGER NOT NULL DEFAULT 0")
        db.execute("""
            CREATE INDEX IF NOT EXISTS messages_pending
            ON messages (recipient, sent_at, id) WHERE acknowledged = 0
        """)
        db.commit()


def _hash_password(password, salt):
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )


def register_user(username, password, db_path=DB_PATH):
    """Create an account and return False if the username is taken."""
    salt = secrets.token_bytes(16)
    password_hash = _hash_password(password, salt)
    with closing(_connect(db_path)) as db:
        result = db.execute(
            """
            INSERT INTO users (username, password_salt, password_hash)
            VALUES (?, ?, ?)
            ON CONFLICT(username) DO NOTHING
            """,
            (username, salt, password_hash),
        )
        db.commit()
        return result.rowcount == 1


def verify_password(username, password, db_path=DB_PATH):
    """Return whether the password matches the account."""
    with closing(_connect(db_path)) as db:
        account = db.execute(
            "SELECT password_salt, password_hash FROM users WHERE username = ?",
            (username,),
        ).fetchone()

    if account is None:
        # Do the same hashing work for an unknown username.
        _hash_password(password, bytes(16))
        return False

    salt, saved_hash = account
    login_hash = _hash_password(password, salt)
    return secrets.compare_digest(login_hash, saved_hash)


def _token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).digest()


def login_user(username, password, db_path=DB_PATH):
    """Check the password and return a token for the new session."""
    if not verify_password(username, password, db_path):
        return None
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with closing(_connect(db_path)) as db, db:
        db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        db.execute(
            "INSERT INTO sessions (token_hash, username, expires_at) VALUES (?, ?, ?)",
            (_token_hash(token), username, now + SESSION_SECONDS),
        )
    return token


def session_user(token, db_path=DB_PATH):
    """Return the account that owns the token if the session is still valid."""
    if not token:
        return None
    with closing(_connect(db_path)) as db:
        row = db.execute(
            "SELECT username FROM sessions WHERE token_hash = ? AND expires_at > ?",
            (_token_hash(token), int(time.time())),
        ).fetchone()
    return row[0] if row else None


def end_session(token, db_path=DB_PATH):
    if token:
        with closing(_connect(db_path)) as db, db:
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


def list_users(db_path=DB_PATH):
    with closing(_connect(db_path)) as db:
        return [row[0] for row in db.execute("SELECT username FROM users ORDER BY username")]


def user_exists(username, db_path=DB_PATH):
    with closing(_connect(db_path)) as db:
        return db.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone() is not None


def _check_encrypted_text(text):
    try:
        version, nonce, ciphertext = text.split(".")
        if (
            version == "v1"
            and len(nonce) == 16
            and len(base64.b64decode(nonce, validate=True)) == 12
            and len(base64.b64decode(ciphertext, validate=True)) >= 16
        ):
            return
    except (AttributeError, ValueError):
        pass
    raise ValueError("Message text must use the v1 encrypted envelope.")


class MessageConflict(ValueError):
    pass


def save_message(message, db_path=DB_PATH):
    """Save a message and return True if a new row was added."""
    values = (
        message["id"],
        message["from"],
        message["to"],
        message["text"],
        message["time"],
    )
    _check_encrypted_text(message["text"])
    with closing(_connect(db_path)) as db:
        result = db.execute(
            """
            INSERT INTO messages (id, sender, recipient, text, sent_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(id) DO NOTHING
            """,
            values,
        )
        if result.rowcount == 0:
            existing = db.execute(
                "SELECT id, sender, recipient, text, sent_at FROM messages WHERE id = ?",
                (message["id"],),
            ).fetchone()
            if existing != values:
                raise MessageConflict("Message ID already belongs to a different message.")
        db.commit()
        return result.rowcount == 1


def get_history(username, db_path=DB_PATH):
    """Return the messages the user sent or received, oldest first."""
    return _read_messages("recipient = ? OR sender = ?", (username, username), db_path)


def get_missed_messages(username, db_path=DB_PATH):
    """Return incoming messages that still need a receipt from this account."""
    return _read_messages("recipient = ? AND acknowledged = 0", (username,), db_path)


def _read_messages(condition, values, db_path):
    # Only the fixed conditions above become SQL. User values fill the placeholders.
    with closing(_connect(db_path)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            f"SELECT {MESSAGE_COLUMNS} FROM messages WHERE {condition} ORDER BY sent_at, id",
            values,
        ).fetchall()
    return [dict(row) for row in rows]


def mark_delivered(username, message_id, db_path=DB_PATH):
    """Record the receipt if it came from the recipient, once per message."""
    with closing(_connect(db_path)) as db, db:
        result = db.execute(
            """
            UPDATE messages SET acknowledged = 1
            WHERE recipient = ? AND id = ? AND acknowledged = 0
            """,
            (username, message_id),
        )
        return result.rowcount == 1
