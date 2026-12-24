"""
Small tables for launch features:
  saved_lessons   lessons already generated, replayed without spending tokens
  feedback        messages from the in-app feedback button
"""
import json
import uuid
from memory.long_term_db import _connect, _now, system


def init_extras():
    conn = _connect()
    conn.execute("""CREATE TABLE IF NOT EXISTS saved_lessons (
        lesson_key TEXT PRIMARY KEY,
        owner_id TEXT,
        module_id TEXT,
        topic TEXT,
        teacher_id TEXT,
        lesson_json TEXT,
        created_at TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS study_plans (
        module_id TEXT PRIMARY KEY,
        owner_id TEXT,
        plan_json TEXT,
        updated_at TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS feedback (
        feedback_id TEXT PRIMARY KEY,
        user_id TEXT,
        message TEXT,
        page TEXT,
        created_at TEXT,
        done INTEGER DEFAULT 0)""")
    conn.commit()
    conn.close()


# ---------------------------------------------------------------- saved lessons
def _key(module_id, topic, teacher_id, mode="standard"):
    return f"{module_id}|{(topic or '').strip().lower()}|{teacher_id}|{mode}"


def get_lesson(module_id: str, topic: str, teacher_id: str, mode: str = "standard"):
    conn = _connect()
    r = conn.execute("SELECT lesson_json, created_at FROM saved_lessons WHERE lesson_key=?",
                     (_key(module_id, topic, teacher_id, mode),)).fetchone()
    conn.close()
    if not r:
        return None
    lesson = json.loads(r[0])
    lesson["saved_at"] = r[1]
    return lesson


def save_lesson(owner_id: str, module_id: str, topic: str, teacher_id: str, lesson: dict, mode: str = "standard"):
    k = _key(module_id, topic, teacher_id, mode)
    conn = _connect()
    conn.execute("DELETE FROM saved_lessons WHERE lesson_key=?", (k,))
    conn.execute("INSERT INTO saved_lessons (lesson_key, owner_id, module_id, topic, teacher_id, lesson_json, created_at) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?)", (k, owner_id, module_id, (topic or "").lower(), teacher_id,
                                                  json.dumps(lesson), _now()))
    conn.commit()
    conn.close()


def forget_module_lessons(module_id: str):
    """Notes changed: saved lessons may be out of date."""
    conn = _connect()
    conn.execute("DELETE FROM saved_lessons WHERE module_id=?", (module_id,))
    conn.commit()
    conn.close()


@system
def count_saved_replays() -> int:
    conn = _connect()
    n = conn.execute("SELECT COUNT(*) FROM saved_lessons").fetchone()[0]
    conn.close()
    return int(n)


# ---------------------------------------------------------------- study plans (planner + coach agents)
def get_plan(module_id: str):
    conn = _connect()
    r = conn.execute("SELECT plan_json FROM study_plans WHERE module_id=?", (module_id,)).fetchone()
    conn.close()
    return json.loads(r[0]) if r else None


def save_plan(owner_id: str, module_id: str, plan: dict):
    conn = _connect()
    conn.execute("DELETE FROM study_plans WHERE module_id=?", (module_id,))
    conn.execute("INSERT INTO study_plans (module_id, owner_id, plan_json, updated_at) VALUES (?, ?, ?, ?)",
                 (module_id, owner_id, json.dumps(plan), _now()))
    conn.commit()
    conn.close()


def delete_plan(module_id: str):
    conn = _connect()
    conn.execute("DELETE FROM study_plans WHERE module_id=?", (module_id,))
    conn.execute("DELETE FROM saved_lessons WHERE module_id=?", (module_id,))
    conn.commit()
    conn.close()


# ---------------------------------------------------------------- feedback
def add_feedback(user_id: str, message: str, page: str = ""):
    conn = _connect()
    conn.execute("INSERT INTO feedback (feedback_id, user_id, message, page, created_at, done) VALUES (?, ?, ?, ?, ?, 0)",
                 (uuid.uuid4().hex, user_id, message[:3000], (page or "")[:200], _now()))
    conn.commit()
    conn.close()


@system
def list_feedback(limit: int = 50) -> list:
    conn = _connect()
    rows = conn.execute("SELECT f.feedback_id, f.user_id, f.message, f.page, f.created_at, f.done, u.name, u.email "
                        "FROM feedback f LEFT JOIN users u ON u.user_id=f.user_id "
                        "ORDER BY f.created_at DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return [{"id": r[0], "user_id": r[1], "message": r[2], "page": r[3], "created_at": r[4], "done": bool(r[5]),
             "name": r[6], "email": r[7]} for r in rows]


def mark_feedback(feedback_id: str, done: bool = True):
    conn = _connect()
    conn.execute("UPDATE feedback SET done=? WHERE feedback_id=?", (1 if done else 0, feedback_id))
    conn.commit()
    conn.close()


# ---------------------------------------------------------------- funnel for the admin console
@system
def funnel() -> dict:
    conn = _connect()
    q = lambda sql: int(conn.execute(sql).fetchone()[0] or 0)
    students = "SELECT user_id FROM users WHERE is_admin=0"
    out = {
        "signed_up": q(f"SELECT COUNT(*) FROM ({students}) s"),
        "verified": q("SELECT COUNT(*) FROM users WHERE is_admin=0 AND email_verified=1"),
        "made_module": q(f"SELECT COUNT(DISTINCT owner_id) FROM modules WHERE owner_id IN ({students})"),
        "took_lesson": q(f"SELECT COUNT(DISTINCT student_id) FROM sessions WHERE student_id IN ({students})"),
        "took_quiz": q(f"SELECT COUNT(DISTINCT student_id) FROM quiz_attempts WHERE student_id IN ({students})"),
        "asked_upgrade": q(f"SELECT COUNT(DISTINCT user_id) FROM upgrade_requests WHERE user_id IN ({students})"),
        "paying": q("SELECT COUNT(*) FROM users WHERE is_admin=0 AND plan IN ('plus','pro','premium')"),
        "referred": q("SELECT COUNT(*) FROM users WHERE referred_by IS NOT NULL AND referred_by<>''"),
    }
    conn.close()
    return out
