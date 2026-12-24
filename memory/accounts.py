"""
User accounts and login sessions.

  users          one row per account (email, name, hashed password, plan)
  user_sessions  one row per logged-in browser (only a hash of the token is stored)

Passwords are hashed with scrypt (Python standard library) and a random salt.
Session tokens are random 256-bit values; the browser keeps the token in an HttpOnly
cookie, the database keeps only its SHA-256, so a database leak can't be used to log in.
"""
import hashlib
import hmac
import re
import secrets
import uuid
from datetime import datetime, timedelta

from memory.long_term_db import _connect, _now, get_or_create_student, USE_POSTGRES, system

SESSION_DAYS = 30
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD = 8
_COMMON = {"password", "password1", "password123", "12345678", "123456789", "1234567890", "qwertyuiop", "qwerty123", "iloveyou", "11111111", "abcd1234", "abc12345", "letmein123", "welcome123"}
_SCRYPT = dict(n=2 ** 14, r=8, p=1, dklen=32)


class AccountError(Exception):
    pass


# ---------------------------------------------------------------- schema
def init_accounts():
    conn = _connect()
    conn.execute("""CREATE TABLE IF NOT EXISTS users (
        user_id TEXT PRIMARY KEY,
        email TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        is_admin INTEGER DEFAULT 0,
        plan TEXT DEFAULT 'free',
        created_at TEXT,
        last_login TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS user_sessions (
        token_hash TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        created_at TEXT,
        expires_at TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS user_tokens (
        token_hash TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        kind TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        used INTEGER DEFAULT 0)""")
    conn.commit()
    for col, typ in (("email_verified", "INTEGER DEFAULT 0"), ("referral_code", "TEXT"), ("referred_by", "TEXT"),
                     ("bonus_lessons", "INTEGER DEFAULT 0"), ("pay_subscription_id", "TEXT"), ("pay_portal_url", "TEXT"),
                     ("pay_status", "TEXT"), ("pay_renews_at", "TEXT"), ("billing_period", "TEXT"),
                     ("pay_updated_at", "TEXT")):
        try:
            conn.execute(f"ALTER TABLE users ADD COLUMN IF NOT EXISTS {col} {typ}" if USE_POSTGRES
                         else f"ALTER TABLE users ADD COLUMN {col} {typ}")
            conn.commit()
        except Exception:
            pass  # SQLite: column already exists
    conn.close()


# ---------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, digest = stored.split("$")
        test = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p),
                              dklen=len(bytes.fromhex(digest)))
        return hmac.compare_digest(test.hex(), digest)
    except Exception:
        return False


_DUMMY_HASH = hash_password("not-a-real-password")


# ---------------------------------------------------------------- users
def _user_row(r):
    if not r:
        return None
    return {"user_id": r[0], "email": r[1], "name": r[2], "is_admin": bool(r[3]), "plan": r[4] or "free",
            "created_at": r[5], "email_verified": bool(r[6]), "referral_code": r[7], "referred_by": r[8],
            "bonus_lessons": int(r[9] or 0), "pay_subscription_id": r[10], "pay_portal_url": r[11],
            "pay_status": r[12], "pay_renews_at": r[13], "billing_period": r[14] or "monthly", "pay_updated_at": r[15]}


_COLS = ("user_id, email, name, is_admin, plan, created_at, email_verified, referral_code, referred_by, "
         "bonus_lessons, pay_subscription_id, pay_portal_url, pay_status, pay_renews_at, billing_period, pay_updated_at")


@system
def count_users() -> int:
    conn = _connect()
    n = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    conn.close()
    return int(n)


@system
def list_users() -> list:
    conn = _connect()
    rows = conn.execute(f"SELECT {_COLS} FROM users ORDER BY created_at").fetchall()
    conn.close()
    return [_user_row(r) for r in rows]


def set_plan(user_id: str, plan: str):
    conn = _connect()
    conn.execute("UPDATE users SET plan=? WHERE user_id=?", (plan, user_id))
    conn.commit()
    conn.close()


@system
def get_user_by_email(email: str):
    conn = _connect()
    r = conn.execute(f"SELECT {_COLS} FROM users WHERE email=?", ((email or "").strip().lower(),)).fetchone()
    conn.close()
    return _user_row(r)


def update_user(user_id: str, **fields):
    allowed = {"plan", "email_verified", "referred_by", "bonus_lessons", "pay_subscription_id", "pay_portal_url",
               "pay_status", "pay_renews_at", "billing_period", "pay_updated_at"}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if not fields:
        return
    conn = _connect()
    conn.execute(f"UPDATE users SET {', '.join(k + '=?' for k in fields)} WHERE user_id=?", (*fields.values(), user_id))
    conn.commit()
    conn.close()


@system
def add_bonus_lessons(user_id: str, n: int):
    conn = _connect()
    conn.execute("UPDATE users SET bonus_lessons=COALESCE(bonus_lessons, 0)+? WHERE user_id=?", (int(n), user_id))
    conn.commit()
    conn.close()


@system
def ensure_referral_code(user_id: str) -> str:
    u = get_user(user_id)
    if u and u.get("referral_code"):
        return u["referral_code"]
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    for _ in range(10):
        code = "".join(secrets.choice(alphabet) for _ in range(7))
        conn = _connect()
        taken = conn.execute("SELECT 1 FROM users WHERE referral_code=?", (code,)).fetchone()
        if not taken:
            conn.execute("UPDATE users SET referral_code=? WHERE user_id=?", (code, user_id))
            conn.commit()
            conn.close()
            return code
        conn.close()
    raise AccountError("Couldn't make a referral code. Try again.")


@system
def user_by_referral(code: str):
    code = (code or "").strip().lower()
    if not code:
        return None
    conn = _connect()
    r = conn.execute(f"SELECT {_COLS} FROM users WHERE referral_code=?", (code,)).fetchone()
    conn.close()
    return _user_row(r)


@system
def count_referrals(user_id: str) -> int:
    conn = _connect()
    n = conn.execute("SELECT COUNT(*) FROM users WHERE referred_by=?", (user_id,)).fetchone()[0]
    conn.close()
    return int(n)


def set_password(user_id: str, new: str):
    _check_new(new)
    conn = _connect()
    conn.execute("UPDATE users SET password_hash=? WHERE user_id=?", (hash_password(new), user_id))
    conn.commit()
    conn.close()


# ---------------------------------------------------------------- one-time links (password reset, email verification)
TOKEN_HOURS = {"reset": 2, "verify": 72}


def create_token(user_id: str, kind: str) -> str:
    token = secrets.token_urlsafe(32)
    conn = _connect()
    conn.execute("UPDATE user_tokens SET used=1 WHERE user_id=? AND kind=? AND used=0", (user_id, kind))
    conn.execute("INSERT INTO user_tokens (token_hash, user_id, kind, expires_at, used) VALUES (?, ?, ?, ?, 0)",
                 (_token_hash(token), user_id, kind,
                  (datetime.now() + timedelta(hours=TOKEN_HOURS.get(kind, 2))).isoformat()))
    conn.commit()
    conn.close()
    return token


def use_token(token: str, kind: str):
    """Return the user_id if the link is valid (and mark it used), else None."""
    if not token:
        return None
    conn = _connect()
    # One atomic statement: two requests racing with the same link can't both succeed.
    r = conn.execute("UPDATE user_tokens SET used=1 WHERE token_hash=? AND kind=? AND used=0 AND expires_at>? "
                     "RETURNING user_id", (_token_hash(token), kind, datetime.now().isoformat())).fetchone()
    conn.commit()
    conn.close()
    return r[0] if r else None


def get_user(user_id: str):
    conn = _connect()
    r = conn.execute(f"SELECT {_COLS} FROM users WHERE user_id=?", (user_id,)).fetchone()
    conn.close()
    return _user_row(r)


def _check_new(password):
    """Rules for a new password. Existing accounts keep working with the password they have."""
    if not isinstance(password, str) or not MIN_PASSWORD <= len(password) <= 200:
        raise AccountError(f"Password must be {MIN_PASSWORD} to 200 characters.")
    if len(set(password)) < 4 or password.lower() in _COMMON:
        raise AccountError("That password is too easy to guess. Please pick another.")


def create_user(name: str, email: str, password: str) -> dict:
    name, email = (name or "").strip(), (email or "").strip().lower()
    if not name:
        raise AccountError("Please enter your name.")
    if not EMAIL_RE.match(email):
        raise AccountError("Please enter a valid email address.")
    if len(name) > 80 or len(email) > 254:
        raise AccountError("That name or email is too long.")
    _check_new(password)
    first = count_users() == 0
    user_id = uuid.uuid4().hex
    conn = _connect()
    if conn.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
        conn.close()
        raise AccountError("An account with this email already exists. Try logging in.")
    conn.execute("INSERT INTO users (user_id, email, name, password_hash, is_admin, plan, created_at) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?)", (user_id, email, name, hash_password(password), 1 if first else 0,
                                                  "free", _now()))
    conn.commit()
    conn.close()
    get_or_create_student(user_id, name)
    if first:
        claim_existing_data(user_id)
    return get_user(user_id)


def authenticate(email: str, password: str):
    conn = _connect()
    r = conn.execute("SELECT user_id, password_hash FROM users WHERE email=?",
                     ((email or "").strip().lower(),)).fetchone()
    conn.close()
    if not r:
        verify_password(password or "", _DUMMY_HASH)  # same work either way, so timing doesn't reveal emails
        return None
    if not verify_password(password or "", r[1]):
        return None
    conn = _connect()
    conn.execute("UPDATE users SET last_login=? WHERE user_id=?", (_now(), r[0]))
    conn.commit()
    conn.close()
    return get_user(r[0])


def rename_user(user_id: str, name: str):
    name = (name or "").strip()
    if not name:
        raise AccountError("Name can't be empty.")
    conn = _connect()
    conn.execute("UPDATE users SET name=? WHERE user_id=?", (name, user_id))
    conn.execute("UPDATE students SET name=? WHERE student_id=?", (name, user_id))
    conn.commit()
    conn.close()


def delete_user(user_id: str):
    """Delete an account and everything it owns (modules, progress, quiz history, sessions)."""
    from memory.long_term_db import list_modules, delete_module
    for m in list_modules(owner_id=user_id):
        delete_module(m["module_id"])
    conn = _connect()
    for table, col in (("user_sessions", "user_id"), ("user_tokens", "user_id"), ("usage_events", "user_id"),
                       ("upgrade_requests", "user_id"), ("feedback", "user_id"), ("saved_lessons", "owner_id"), ("study_plans", "owner_id"), ("quiz_attempts", "student_id"), ("sessions", "student_id"),
                       ("module_progress", "student_id"), ("students", "student_id"), ("users", "user_id")):
        conn.execute(f"DELETE FROM {table} WHERE {col}=?", (user_id,))
    conn.commit()
    conn.close()


def claim_existing_data(user_id: str):
    """The first account inherits everything created before accounts existed."""
    conn = _connect()
    conn.execute("UPDATE modules SET owner_id=? WHERE owner_id IS NULL OR owner_id=''", (user_id,))
    legacy = conn.execute("SELECT level, active_module FROM students WHERE student_id='me'").fetchone()
    if legacy:
        conn.execute("UPDATE students SET level=?, active_module=? WHERE student_id=?", (legacy[0], legacy[1], user_id))
    for table in ("module_progress", "quiz_attempts", "sessions"):
        conn.execute(f"UPDATE {table} SET student_id=? WHERE student_id='me'", (user_id,))
    conn.execute("DELETE FROM students WHERE student_id='me'")
    conn.commit()
    conn.close()


# ---------------------------------------------------------------- sessions
def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now()
    conn = _connect()
    conn.execute("INSERT INTO user_sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                 (_token_hash(token), user_id, now.isoformat(), (now + timedelta(days=SESSION_DAYS)).isoformat()))
    conn.commit()
    conn.close()
    return token


def user_for_session(token: str):
    if not token:
        return None
    conn = _connect()
    r = conn.execute("SELECT user_id, expires_at FROM user_sessions WHERE token_hash=?", (_token_hash(token),)).fetchone()
    conn.close()
    if not r or r[1] < datetime.now().isoformat():
        return None
    return get_user(r[0])


def end_session(token: str):
    if not token:
        return
    conn = _connect()
    conn.execute("DELETE FROM user_sessions WHERE token_hash=?", (_token_hash(token),))
    conn.commit()
    conn.close()


def end_all_sessions(user_id: str):
    conn = _connect()
    conn.execute("DELETE FROM user_sessions WHERE user_id=?", (user_id,))
    conn.commit()
    conn.close()
