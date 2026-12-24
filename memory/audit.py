"""Admin audit log: who did what, to whom, from where. Rows are only ever added, never changed."""
import json
import uuid

from memory.long_term_db import _connect, _now, system


def init_audit():
    conn = _connect()
    conn.execute("""CREATE TABLE IF NOT EXISTS admin_audit (
        audit_id TEXT PRIMARY KEY,
        admin_id TEXT,
        admin_email TEXT,
        action TEXT NOT NULL,
        target TEXT,
        detail TEXT,
        ip TEXT,
        created_at TEXT)""")
    conn.commit()
    conn.close()


@system
def log(admin: dict, action: str, target: str = "", detail: dict = None, ip: str = ""):
    conn = _connect()
    conn.execute("INSERT INTO admin_audit (audit_id, admin_id, admin_email, action, target, detail, ip, created_at) "
                  "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                  (uuid.uuid4().hex, (admin or {}).get("user_id"), (admin or {}).get("email"), action[:80],
                   str(target or "")[:200], json.dumps(detail or {}, default=str)[:2000], (ip or "")[:64], _now()))
    conn.commit()
    conn.close()


@system
def recent(limit: int = 100) -> list:
    conn = _connect()
    rows = conn.execute("SELECT admin_email, action, target, detail, ip, created_at FROM admin_audit "
                        "ORDER BY created_at DESC LIMIT ?", (int(limit),)).fetchall()
    conn.close()
    out = []
    for email, action, target, detail, ip, at in rows:
        try:
            detail = json.loads(detail or "{}")
        except ValueError:
            detail = {}
        out.append({"admin": email, "action": action, "target": target, "detail": detail, "ip": ip, "at": at})
    return out
