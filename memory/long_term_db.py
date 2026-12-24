"""
Long-term memory.

Uses Postgres when DATABASE_URL is set (e.g. a Railway Postgres service), otherwise a
local SQLite file (database/eduagent.db). The same tables are used in both.

Tables
------
students         learner name, level, currently active module
tutor_settings   app settings such as quiz length (key/value)
modules          each study module you add (name, description, teacher, where its notes live)
module_topics    the ordered roadmap of topics for a module, with prerequisites
module_progress  per learner + module: weak / strong / completed topics, last topic
quiz_attempts    every quiz result (now tagged with module_id)
sessions         short activity log
"""
import contextvars
import functools
import sqlite3
import json
import os
import re
from datetime import datetime

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
# Where your database and uploaded notes live. On Railway, attach a volume and this
# picks up its mount path automatically; locally it's the project folder.
DATA_ROOT = os.path.abspath(os.environ.get("EDUAGENT_DATA_DIR")
                            or os.environ.get("RAILWAY_VOLUME_MOUNT_PATH")
                            or PROJECT_ROOT)
DB_PATH = os.path.join(DATA_ROOT, "database", "eduagent.db")
DATABASE_URL = os.environ.get("DATABASE_URL", "")
USE_POSTGRES = DATABASE_URL.startswith(("postgres://", "postgresql://"))


def _abs(rel_path: str) -> str:
    """Module folders under my_modules/ live in DATA_ROOT; bundled sample files live in the project."""
    root = DATA_ROOT if rel_path.startswith("my_modules") else PROJECT_ROOT
    return os.path.join(root, rel_path)

DEFAULT_SETTINGS = {
    "app_name": "EduAgent",
    "quiz_length": "5",
}

DEFAULT_MODULE_ID = "python-fundamentals"


def _now() -> str:
    return datetime.now().isoformat()


# ---------------------------------------------------------------- row-level security (Postgres)
# While a logged-in student's request runs, every connection switches to the limited role APP_ROLE and records the
# student's id; table policies then only return and accept that student's own rows, even if a query forgets a
# WHERE clause. Startup, sign-in, payment webhooks and admin actions run as the system and see everything.
APP_ROLE = "eduagent_app"
_db_user = contextvars.ContextVar("eduagent_db_user", default=None)
_RLS = {"ready": False}
OWNED = {   # table -> column holding the owner's user id
    "users": "user_id", "user_sessions": "user_id", "user_tokens": "user_id", "students": "student_id",
    "modules": "owner_id", "module_progress": "student_id", "quiz_attempts": "student_id", "sessions": "student_id",
    "saved_lessons": "owner_id", "study_plans": "owner_id", "usage_events": "user_id", "upgrade_requests": "user_id",
    "feedback": "user_id",
}


def bind_user(user_id):
    """Scope this request's database access to one user. Returns a token for unbind()."""
    return _db_user.set(user_id or None)


def unbind(token):
    _db_user.reset(token)


def system(fn):
    """Run fn with full access: for the few lookups that must see other users (global spend cap, referrals, e-mail taken)."""
    @functools.wraps(fn)
    def wrapper(*a, **k):
        tok = _db_user.set(None)
        try:
            return fn(*a, **k)
        finally:
            _db_user.reset(tok)
    return wrapper


def rls_active() -> bool:
    return USE_POSTGRES and _RLS["ready"]


def setup_rls():
    """Create the limited role and the per-user policies. Safe to run on every start."""
    if not USE_POSTGRES or os.environ.get("DB_ROW_SECURITY", "on").lower() == "off":
        return False
    conn = _connect()
    try:
        conn.execute(f"DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{APP_ROLE}') "
                     f"THEN CREATE ROLE {APP_ROLE} NOLOGIN; END IF; END $$")
        conn.execute(f"GRANT {APP_ROLE} TO CURRENT_USER")
        conn.execute(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}")
        conn.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE}")
        conn.execute(f"GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE}")
        # Rows aren't enough: a student may never change their own plan, admin flag, credits or billing,
        # nor the app-wide settings, even through a bug. Only these user columns are writable.
        conn.execute(f"REVOKE UPDATE ON users FROM {APP_ROLE}")
        conn.execute(f"GRANT UPDATE (name, password_hash, last_login, referral_code) ON users TO {APP_ROLE}")
        conn.execute(f"REVOKE INSERT, UPDATE, DELETE ON tutor_settings FROM {APP_ROLE}")
        me = "current_setting('app.user_id', true)"
        rules = {t: f"{col} = {me}" for t, col in OWNED.items()}
        rules["module_topics"] = f"module_id IN (SELECT module_id FROM modules WHERE owner_id = {me})"
        rules["admin_audit"] = "false"          # admins only (they run as the system)
        rules["tutor_settings"] = None          # app-wide settings: readable by everyone, no per-user rows
        for table, rule in rules.items():
            if rule is None:
                continue
            conn.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            conn.execute(f"DROP POLICY IF EXISTS eduagent_own ON {table}")
            conn.execute(f"CREATE POLICY eduagent_own ON {table} USING ({rule}) WITH CHECK ({rule})")
        conn.commit()
        _RLS["ready"] = True
    except Exception as e:                       # never take the site down over this; report it loudly instead
        print(f"[security] row-level security NOT active: {e}", flush=True)
        _RLS["ready"] = False
    finally:
        conn.close()
    return _RLS["ready"]


class _Conn:
    """Tiny wrapper so the same code runs on SQLite and Postgres (converts ? placeholders)."""

    def __init__(self):
        if USE_POSTGRES:
            import psycopg
            self._c = psycopg.connect(DATABASE_URL)
            uid = _db_user.get()
            if uid and _RLS["ready"]:
                self._c.execute("SELECT set_config('app.user_id', %s, false)", (uid,))
                self._c.execute(f"SET ROLE {APP_ROLE}")
        else:
            os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
            self._c = sqlite3.connect(DB_PATH)

    def execute(self, sql, params=()):
        if USE_POSTGRES:
            sql = sql.replace("?", "%s")
        return self._c.execute(sql, params)

    def cursor(self):
        return self

    def commit(self):
        self._c.commit()

    def close(self):
        self._c.close()


def _connect():
    return _Conn()


def normalize_topic(text) -> str:
    """Light normalization so topics compare reliably (keeps symbols like C++ or 3.2)."""
    if not text:
        return ""
    text = str(text).lower().strip()
    text = re.sub(r"\s+", " ", text)
    return text.strip(" .?!:;,\"'")


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "module"


# --------------------------------------------------------------------------
# Schema
# --------------------------------------------------------------------------
def init_db():
    conn = _connect()
    c = conn.cursor()

    c.execute("""CREATE TABLE IF NOT EXISTS students (
        student_id TEXT PRIMARY KEY,
        name TEXT,
        level TEXT DEFAULT 'beginner',
        preferred_style TEXT DEFAULT 'simple',
        created_at TEXT)""")
    _add_column(c, "students", "active_module", "TEXT")
    _add_column(c, "students", "quiz_length", "INTEGER DEFAULT 5")

    c.execute("""CREATE TABLE IF NOT EXISTS tutor_settings (
        key TEXT PRIMARY KEY,
        value TEXT)""")

    c.execute("""CREATE TABLE IF NOT EXISTS modules (
        module_id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        description TEXT DEFAULT '',
        notes_dir TEXT NOT NULL,
        index_dir TEXT NOT NULL,
        created_at TEXT)""")
    _add_column(c, "modules", "teacher_id", "TEXT DEFAULT 'mia'")
    _add_column(c, "modules", "owner_id", "TEXT")

    c.execute("""CREATE TABLE IF NOT EXISTS module_topics (
        module_id TEXT NOT NULL,
        position INTEGER NOT NULL,
        topic TEXT NOT NULL,
        prerequisites TEXT DEFAULT '[]',
        PRIMARY KEY (module_id, topic))""")

    c.execute("""CREATE TABLE IF NOT EXISTS module_progress (
        student_id TEXT NOT NULL,
        module_id TEXT NOT NULL,
        weak_topics TEXT DEFAULT '[]',
        strong_topics TEXT DEFAULT '[]',
        completed_topics TEXT DEFAULT '[]',
        last_topic TEXT,
        last_updated TEXT,
        PRIMARY KEY (student_id, module_id))""")

    c.execute(f"""CREATE TABLE IF NOT EXISTS quiz_attempts (
        attempt_id {"SERIAL PRIMARY KEY" if USE_POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT"},
        student_id TEXT,
        topic TEXT,
        score INTEGER,
        total INTEGER,
        mistakes TEXT DEFAULT '[]',
        timestamp TEXT)""")
    _add_column(c, "quiz_attempts", "module_id", f"TEXT DEFAULT '{DEFAULT_MODULE_ID}'")

    c.execute(f"""CREATE TABLE IF NOT EXISTS sessions (
        session_id {"SERIAL PRIMARY KEY" if USE_POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT"},
        student_id TEXT,
        topic TEXT,
        summary TEXT,
        timestamp TEXT)""")
    _add_column(c, "sessions", "module_id", "TEXT")

    conn.commit()
    conn.close()

    _seed_defaults()
    _migrate_legacy_profiles()
    from memory.accounts import init_accounts
    init_accounts()
    from memory.usage import init_usage
    init_usage()
    from memory.upgrades import init_upgrades
    init_upgrades()
    from memory.extras import init_extras
    init_extras()
    from memory.audit import init_audit
    init_audit()
    setup_rls()


def _add_column(cursor, table, column, decl):
    if USE_POSTGRES:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} {decl}")
        return
    try:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
    except sqlite3.OperationalError:
        pass  # already exists


def _seed_defaults():
    """First run only: default tutor settings + the sample Python Fundamentals module."""
    conn = _connect()
    c = conn.cursor()
    for k, v in DEFAULT_SETTINGS.items():
        c.execute("INSERT INTO tutor_settings (key, value) VALUES (?, ?) ON CONFLICT DO NOTHING", (k, v))
    seeded = c.execute("SELECT value FROM tutor_settings WHERE key='seeded_sample_module'").fetchone()
    conn.commit()
    conn.close()

    if not seeded:
        from course_map import SAMPLE_COURSE_NAME, SAMPLE_COURSE_STRUCTURE
        create_module(
            SAMPLE_COURSE_NAME,
            "Sample module that ships with the project. Delete it any time.",
            SAMPLE_COURSE_STRUCTURE,
            module_id=DEFAULT_MODULE_ID,
            notes_dir="knowledge_base/notes",
            index_dir="vector_store/faiss_index",
        )
        set_tutor_setting("seeded_sample_module", "1")


def _migrate_legacy_profiles():
    """Copy rows from the old single-course learning_profile table into module_progress (SQLite only)."""
    if USE_POSTGRES:
        return
    conn = _connect()
    c = conn.cursor()
    has_legacy = c.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='learning_profile'").fetchone()
    if has_legacy and get_module(DEFAULT_MODULE_ID):
        rows = c.execute("""SELECT student_id, weak_topics, strong_topics,
                            COALESCE(completed_topics,'[]'), last_topic, last_updated
                            FROM learning_profile""").fetchall()
        for r in rows:
            c.execute("""INSERT INTO module_progress
                (student_id, module_id, weak_topics, strong_topics, completed_topics, last_topic, last_updated)
                VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING""", (r[0], DEFAULT_MODULE_ID, r[1], r[2], r[3], r[4], r[5]))
        c.execute("ALTER TABLE learning_profile RENAME TO learning_profile_legacy")
        conn.commit()
    conn.close()


# --------------------------------------------------------------------------
# Tutor settings
# --------------------------------------------------------------------------
def get_tutor_settings() -> dict:
    conn = _connect()
    rows = conn.execute("SELECT key, value FROM tutor_settings").fetchall()
    conn.close()
    settings = dict(DEFAULT_SETTINGS)
    settings.update({k: v for k, v in rows})
    return settings


def set_tutor_setting(key: str, value: str):
    conn = _connect()
    conn.execute("INSERT INTO tutor_settings (key, value) VALUES (?, ?) "
                 "ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, value))
    conn.commit()
    conn.close()


# --------------------------------------------------------------------------
# Modules
# --------------------------------------------------------------------------
@system
def _module_id_taken(module_id: str) -> bool:
    conn = _connect()
    r = conn.execute("SELECT 1 FROM modules WHERE module_id=?", (module_id,)).fetchone()
    conn.close()
    return bool(r)


def create_module(name: str, description: str = "", topics: list = None, module_id: str = None,
                  notes_dir: str = None, index_dir: str = None, teacher_id: str = "mia", owner_id: str = None) -> str:
    """
    topics: list of {"topic": str, "prerequisites": [str, ...]} in study order
            (plain strings are accepted too).
    Returns the new module_id.
    """
    conn = _connect()
    c = conn.cursor()
    if not module_id:
        base = slugify(name)
        if owner_id:  # accounts: add a random suffix so module ids can't be guessed
            import secrets
            base = f"{base[:40]}-{secrets.token_hex(6)}"
        module_id, n = base, 2
        while _module_id_taken(module_id):        # checked across all users, not just this one
            module_id, n = f"{base}-{n}", n + 1
    notes_dir = notes_dir or f"my_modules/{module_id}/notes"
    index_dir = index_dir or f"my_modules/{module_id}/index"
    c.execute("INSERT INTO modules (module_id, name, description, notes_dir, index_dir, created_at, teacher_id, owner_id) "
              "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
              (module_id, name.strip(), (description or "").strip(), notes_dir, index_dir, _now(), teacher_id, owner_id))
    conn.commit()
    conn.close()
    os.makedirs(_abs(notes_dir), exist_ok=True)
    set_module_topics(module_id, topics or [])
    return module_id


def update_module(module_id: str, name: str = None, description: str = None, teacher_id: str = None):
    conn = _connect()
    if teacher_id is not None:
        conn.execute("UPDATE modules SET teacher_id=? WHERE module_id=?", (teacher_id, module_id))
    if name is not None:
        conn.execute("UPDATE modules SET name=? WHERE module_id=?", (name.strip(), module_id))
    if description is not None:
        conn.execute("UPDATE modules SET description=? WHERE module_id=?", (description.strip(), module_id))
    conn.commit()
    conn.close()


def delete_module(module_id: str):
    conn = _connect()
    conn.execute("DELETE FROM module_topics WHERE module_id=?", (module_id,))
    conn.execute("DELETE FROM module_progress WHERE module_id=?", (module_id,))
    conn.execute("DELETE FROM modules WHERE module_id=?", (module_id,))
    conn.execute("UPDATE students SET active_module=NULL WHERE active_module=?", (module_id,))
    conn.commit()
    conn.close()


def list_modules(owner_id: str = None) -> list:
    """All modules, or only those owned by owner_id."""
    conn = _connect()
    sql = "SELECT module_id, name, description, notes_dir, index_dir, created_at, teacher_id, owner_id FROM modules"
    rows = (conn.execute(sql + " WHERE owner_id=? ORDER BY created_at", (owner_id,)) if owner_id
            else conn.execute(sql + " ORDER BY created_at")).fetchall()
    conn.close()
    return [_module_row(r) for r in rows]


def get_module(module_id: str):
    if not module_id:
        return None
    conn = _connect()
    r = conn.execute("SELECT module_id, name, description, notes_dir, index_dir, created_at, teacher_id, owner_id "
                     "FROM modules WHERE module_id=?", (module_id,)).fetchone()
    conn.close()
    return _module_row(r) if r else None


def _module_row(r) -> dict:
    return {
        "module_id": r[0], "name": r[1], "description": r[2] or "",
        "notes_dir": _abs(r[3]),
        "index_dir": _abs(r[4]),
        "created_at": r[5],
        "teacher_id": r[6] or "mia",
        "owner_id": r[7],
    }


def set_module_topics(module_id: str, topics: list):
    """Replace a module's roadmap. Unknown prerequisites are dropped."""
    cleaned = []
    for t in topics:
        if isinstance(t, str):
            t = {"topic": t, "prerequisites": []}
        name = normalize_topic(t.get("topic"))
        if name and name not in [x["topic"] for x in cleaned]:
            cleaned.append({"topic": name,
                            "prerequisites": [normalize_topic(p) for p in t.get("prerequisites", []) if p]})
    names = {x["topic"] for x in cleaned}
    conn = _connect()
    conn.execute("DELETE FROM module_topics WHERE module_id=?", (module_id,))
    for pos, t in enumerate(cleaned):
        prereqs = [p for p in t["prerequisites"] if p in names and p != t["topic"]]
        conn.execute("INSERT INTO module_topics (module_id, position, topic, prerequisites) VALUES (?, ?, ?, ?)",
                     (module_id, pos, t["topic"], json.dumps(prereqs)))
    conn.commit()
    conn.close()


def get_module_topics(module_id: str) -> list:
    conn = _connect()
    rows = conn.execute("SELECT topic, prerequisites FROM module_topics WHERE module_id=? ORDER BY position",
                        (module_id,)).fetchall()
    conn.close()
    return [{"topic": r[0], "prerequisites": json.loads(r[1] or "[]")} for r in rows]


def add_module_topic(module_id: str, topic: str, prerequisites: list = None):
    topics = get_module_topics(module_id)
    if normalize_topic(topic) not in [t["topic"] for t in topics]:
        topics.append({"topic": topic, "prerequisites": prerequisites or []})
        set_module_topics(module_id, topics)


# --------------------------------------------------------------------------
# Students
# --------------------------------------------------------------------------
def get_or_create_student(student_id: str, name: str = "Student"):
    conn = _connect()
    c = conn.cursor()
    if not c.execute("SELECT 1 FROM students WHERE student_id=?", (student_id,)).fetchone():
        c.execute("INSERT INTO students (student_id, name, level, preferred_style, created_at) "
                  "VALUES (?, ?, ?, ?, ?)", (student_id, name, "beginner", "simple", _now()))
        conn.commit()
    conn.close()
    return student_id


def rename_student(student_id: str, name: str):
    conn = _connect()
    conn.execute("UPDATE students SET name=? WHERE student_id=?", (name.strip(), student_id))
    conn.commit()
    conn.close()


def get_student(student_id: str) -> dict:
    conn = _connect()
    r = conn.execute("SELECT name, level, quiz_length, active_module FROM students WHERE student_id=?",
                     (student_id,)).fetchone()
    conn.close()
    if not r:
        return {}
    return {"name": r[0], "level": r[1] or "beginner", "quiz_length": int(r[2] or 5), "active_module": r[3]}


def set_student_quiz_length(student_id: str, n: int):
    conn = _connect()
    conn.execute("UPDATE students SET quiz_length=? WHERE student_id=?", (max(3, min(int(n), 10)), student_id))
    conn.commit()
    conn.close()


def set_student_level(student_id: str, level: str):
    conn = _connect()
    conn.execute("UPDATE students SET level=? WHERE student_id=?", (level, student_id))
    conn.commit()
    conn.close()


def get_active_module(student_id: str):
    conn = _connect()
    r = conn.execute("SELECT active_module FROM students WHERE student_id=?", (student_id,)).fetchone()
    conn.close()
    return r[0] if r and r[0] and get_module(r[0]) else None


def set_active_module(student_id: str, module_id: str):
    conn = _connect()
    conn.execute("UPDATE students SET active_module=? WHERE student_id=?", (module_id, student_id))
    conn.commit()
    conn.close()
    _ensure_progress_row(student_id, module_id)


# --------------------------------------------------------------------------
# Progress (per student + module)
# --------------------------------------------------------------------------
def _ensure_progress_row(student_id: str, module_id: str):
    if not module_id:
        return
    conn = _connect()
    conn.execute("INSERT INTO module_progress (student_id, module_id, last_updated) VALUES (?, ?, ?) "
                 "ON CONFLICT DO NOTHING",
                 (student_id, module_id, _now()))
    conn.commit()
    conn.close()


def get_learner_profile(student_id: str, module_id: str = None) -> dict:
    conn = _connect()
    student = conn.execute("SELECT student_id, name, level, preferred_style, active_module "
                           "FROM students WHERE student_id=?", (student_id,)).fetchone()
    if not student:
        conn.close()
        return {}
    module_id = module_id or student[4]
    prog = conn.execute("""SELECT weak_topics, strong_topics, completed_topics, last_topic
                           FROM module_progress WHERE student_id=? AND module_id=?""",
                        (student_id, module_id)).fetchone()
    attempts = conn.execute("""SELECT topic, score, total FROM quiz_attempts
                               WHERE student_id=? AND module_id=? ORDER BY timestamp DESC LIMIT 5""",
                            (student_id, module_id)).fetchall()
    conn.close()
    return {
        "name": student[1],
        "level": student[2],
        "preferred_style": student[3],
        "module_id": module_id,
        "weak_topics": json.loads(prog[0]) if prog and prog[0] else [],
        "strong_topics": json.loads(prog[1]) if prog and prog[1] else [],
        "completed_topics": json.loads(prog[2]) if prog and prog[2] else [],
        "last_topic": prog[3] if prog else None,
        "recent_quiz_attempts": [{"topic": a[0], "score": a[1], "total": a[2]} for a in attempts],
    }


def _edit_list(student_id: str, module_id: str, column: str, topic: str, add: bool):
    if column not in ("weak_topics", "strong_topics", "completed_topics"):     # column names can't be parameters
        raise ValueError("unknown progress column")
    topic = normalize_topic(topic)
    if not topic or not module_id:
        return
    _ensure_progress_row(student_id, module_id)
    conn = _connect()
    row = conn.execute(f"SELECT {column} FROM module_progress WHERE student_id=? AND module_id=?",
                       (student_id, module_id)).fetchone()
    items = json.loads(row[0]) if row and row[0] else []
    if add and topic not in items:
        items.append(topic)
    elif not add:
        items = [t for t in items if t != topic]
    conn.execute(f"UPDATE module_progress SET {column}=?, last_updated=? WHERE student_id=? AND module_id=?",
                 (json.dumps(items), _now(), student_id, module_id))
    conn.commit()
    conn.close()


def update_weak_topics(student_id, module_id, topic):   _edit_list(student_id, module_id, "weak_topics", topic, True)
def remove_weak_topic(student_id, module_id, topic):    _edit_list(student_id, module_id, "weak_topics", topic, False)
def update_strong_topics(student_id, module_id, topic): _edit_list(student_id, module_id, "strong_topics", topic, True)
def remove_strong_topic(student_id, module_id, topic):  _edit_list(student_id, module_id, "strong_topics", topic, False)
def add_completed_topic(student_id, module_id, topic):  _edit_list(student_id, module_id, "completed_topics", topic, True)


def update_last_topic(student_id: str, module_id: str, topic: str):
    topic = normalize_topic(topic)
    if not topic or not module_id:
        return
    _ensure_progress_row(student_id, module_id)
    conn = _connect()
    conn.execute("UPDATE module_progress SET last_topic=?, last_updated=? WHERE student_id=? AND module_id=?",
                 (topic, _now(), student_id, module_id))
    conn.commit()
    conn.close()


def save_quiz_attempt(student_id: str, module_id: str, topic: str, score: int, total: int, mistakes: list):
    topic = normalize_topic(topic)
    conn = _connect()
    conn.execute("""INSERT INTO quiz_attempts (student_id, module_id, topic, score, total, mistakes, timestamp)
                    VALUES (?, ?, ?, ?, ?, ?, ?)""",
                 (student_id, module_id, topic, score, total, json.dumps(mistakes), _now()))
    conn.commit()
    conn.close()
    update_last_topic(student_id, module_id, topic)


def save_session(student_id: str, module_id: str, topic: str, summary: str):
    conn = _connect()
    conn.execute("INSERT INTO sessions (student_id, module_id, topic, summary, timestamp) VALUES (?, ?, ?, ?, ?)",
                 (student_id, module_id, topic, summary, _now()))
    conn.commit()
    conn.close()
