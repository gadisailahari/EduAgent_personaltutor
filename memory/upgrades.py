"""
Plan requests. A student clicks "Subscribe" on the plans page, pays you the way the page says,
and the request waits here until the admin activates it in the admin console.
"""
import uuid
from memory.long_term_db import _connect, _now, USE_POSTGRES, system


def init_upgrades():
    conn = _connect()
    conn.execute("""CREATE TABLE IF NOT EXISTS upgrade_requests (
        request_id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        plan TEXT NOT NULL,
        note TEXT,
        status TEXT DEFAULT 'pending',
        created_at TEXT,
        resolved_at TEXT)""")
    conn.commit()
    try:
        conn.execute("ALTER TABLE upgrade_requests ADD COLUMN IF NOT EXISTS period TEXT" if USE_POSTGRES
                     else "ALTER TABLE upgrade_requests ADD COLUMN period TEXT")
        conn.commit()
    except Exception:
        pass
    conn.close()


def _row(r):
    return {"id": r[0], "user_id": r[1], "plan": r[2], "note": r[3] or "", "status": r[4], "created_at": r[5],
            "resolved_at": r[6], "period": r[7] or "monthly"} if r else None


_COLS = "request_id, user_id, plan, note, status, created_at, resolved_at, period"


def create(user_id: str, plan: str, note: str = "", period: str = "monthly") -> dict:
    """One open request per person: a new one replaces the old."""
    conn = _connect()
    conn.execute("UPDATE upgrade_requests SET status='replaced', resolved_at=? WHERE user_id=? AND status='pending'",
                 (_now(), user_id))
    rid = uuid.uuid4().hex
    conn.execute(f"INSERT INTO upgrade_requests ({_COLS}) VALUES (?, ?, ?, ?, 'pending', ?, NULL, ?)",
                 (rid, user_id, plan, (note or "")[:500], _now(), period))
    conn.commit()
    conn.close()
    return get(rid)


def get(request_id: str):
    conn = _connect()
    r = conn.execute(f"SELECT {_COLS} FROM upgrade_requests WHERE request_id=?", (request_id,)).fetchone()
    conn.close()
    return _row(r)


def pending_for(user_id: str):
    conn = _connect()
    r = conn.execute(f"SELECT {_COLS} FROM upgrade_requests WHERE user_id=? AND status='pending' "
                     "ORDER BY created_at DESC", (user_id,)).fetchone()
    conn.close()
    return _row(r)


@system
def list_pending() -> list:
    conn = _connect()
    rows = conn.execute(f"SELECT {_COLS} FROM upgrade_requests WHERE status='pending' ORDER BY created_at").fetchall()
    conn.close()
    return [_row(r) for r in rows]


def resolve(request_id: str, status: str):
    conn = _connect()
    conn.execute("UPDATE upgrade_requests SET status=?, resolved_at=? WHERE request_id=?", (status, _now(), request_id))
    conn.commit()
    conn.close()


def delete_for_user(user_id: str):
    conn = _connect()
    conn.execute("DELETE FROM upgrade_requests WHERE user_id=?", (user_id,))
    conn.commit()
    conn.close()
