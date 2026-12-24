"""Row-level security: the database itself refuses other users' rows. Needs Postgres:
DATABASE_URL=postgresql://... python -m pytest tests/test_row_security.py"""
import pytest
import server
from memory import long_term_db as db
from starlette.testclient import TestClient

pytestmark = pytest.mark.skipif(not db.USE_POSTGRES, reason="row-level security is a Postgres feature")
PW = "correct-horse-9"


def _student(app, email):
    c = TestClient(app, base_url="http://localhost")
    r = c.post("/api/auth/signup", json={"name": "Stu", "email": email, "password": PW, "agree": True})
    assert r.status_code == 200, r.text
    return c, r.json()["user"]["id"]


@pytest.fixture(scope="module")
def two():
    server.OPEN_SIGNUPS = True
    with TestClient(server.app, base_url="http://localhost") as boss:
        boss.post("/api/auth/signup", json={"name": "Boss", "email": "rls-boss@example.com", "password": PW, "agree": True})
        a, aid = _student(server.app, "rls-a@example.com")
        b, bid = _student(server.app, "rls-b@example.com")
        ma = a.post("/api/modules", json={"name": "A private"}).json()["module"]["id"]
        mb = b.post("/api/modules", json={"name": "B private"}).json()["module"]["id"]
        yield {"a": aid, "b": bid, "ma": ma, "mb": mb, "client_a": a}


def _rows(uid, sql, params=()):
    tok = db.bind_user(uid)
    try:
        c = db._connect(); r = c.execute(sql, params).fetchall(); c.close(); return r
    finally:
        db.unbind(tok)


def test_policies_are_on(two):
    assert db.rls_active()
    rows = _rows(None, "SELECT tablename FROM pg_policies WHERE policyname='eduagent_own'")
    assert {"modules", "users", "usage_events", "module_topics", "admin_audit"} <= {r[0] for r in rows}


def test_a_query_without_where_still_sees_only_your_rows(two):
    owners = {r[0] for r in _rows(two["a"], "SELECT owner_id FROM modules")}
    assert owners == {two["a"]}
    assert {r[0] for r in _rows(two["a"], "SELECT user_id FROM users")} == {two["a"]}
    assert _rows(two["a"], "SELECT module_id FROM module_topics WHERE module_id=?", (two["mb"],)) == []
    assert _rows(two["a"], "SELECT * FROM admin_audit") == []
    assert len({r[0] for r in _rows(None, "SELECT owner_id FROM modules")}) >= 2      # the system sees everyone


def test_writing_someone_elses_rows_is_refused(two):
    tok = db.bind_user(two["a"])
    try:
        c = db._connect()
        with pytest.raises(Exception):
            c.execute("INSERT INTO modules (module_id, name, notes_dir, index_dir, owner_id) VALUES ('x1','x','n','i',?)", (two["b"],))
        c.close()
        c = db._connect()
        c.execute("UPDATE modules SET name='hacked' WHERE module_id=?", (two["mb"],)); c.commit(); c.close()
    finally:
        db.unbind(tok)
    assert _rows(None, "SELECT name FROM modules WHERE module_id=?", (two["mb"],))[0][0] == "B private"


def test_the_app_still_works_under_the_policies(two):
    a = two["client_a"]
    assert a.get("/api/me").status_code == 200
    assert a.get(f"/api/modules/{two['ma']}").status_code == 200
    assert a.get(f"/api/modules/{two['mb']}").status_code == 404
    assert a.post("/api/feedback", json={"message": "works"}).status_code == 200
    assert a.get("/api/modules").json()["modules"][0]["id"] == two["ma"]


def test_students_cannot_change_their_own_plan_or_admin_flag(two):
    for sql in ("UPDATE users SET plan='premium' WHERE user_id=?", "UPDATE users SET is_admin=1 WHERE user_id=?",
                "UPDATE users SET bonus_lessons=999 WHERE user_id=?"):
        tok = db.bind_user(two["a"])
        try:
            c = db._connect()
            with pytest.raises(Exception):
                c.execute(sql, (two["a"],))
            c.close()
        finally:
            db.unbind(tok)
    u = _rows(None, "SELECT plan, is_admin FROM users WHERE user_id=?", (two["a"],))[0]
    assert u[0] == "free" and not u[1]
    tok = db.bind_user(two["a"])
    try:                                              # their own name is still theirs to change
        c = db._connect(); c.execute("UPDATE users SET name='Ana' WHERE user_id=?", (two["a"],)); c.commit(); c.close()
    finally:
        db.unbind(tok)


def test_health_reports_row_security(two):
    r = TestClient(server.app, base_url="http://localhost").get("/api/health").json()
    assert r["ok"] and r["row_security"] == "on"
