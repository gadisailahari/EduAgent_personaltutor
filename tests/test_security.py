"""Security checks. Run on a scratch copy (it creates a SQLite database): python -m pytest tests"""
import json
import pytest
import server
from memory import accounts
from starlette.testclient import TestClient

PW = "correct-horse-9"


@pytest.fixture(scope="module")
def app():
    server.OPEN_SIGNUPS = True
    with TestClient(server.app, base_url="http://localhost") as c:
        c.post("/api/auth/signup", json={"name": "Boss", "email": "boss@example.com", "password": PW, "agree": True})   # first account = admin
        yield server.app


@pytest.fixture(autouse=True)
def fresh():
    server._attempts.clear()


def client(app): return TestClient(app, base_url="http://localhost")


def login(app, email, pw=PW):
    c = client(app); r = c.post("/api/auth/login", json={"email": email, "password": pw}); assert r.status_code == 200, r.text
    return c


_n = [0]
def student(app):
    _n[0] += 1; email = f"s{_n[0]}@example.com"; c = client(app)
    r = c.post("/api/auth/signup", json={"name": "Stu", "email": email, "password": PW, "agree": True}); assert r.status_code == 200, r.text
    assert not r.json()["user"]["is_admin"]
    return c, email


ADMIN = [("GET", "/api/admin/users"), ("PATCH", "/api/admin/users/x"), ("POST", "/api/admin/users/x/reset-link"), ("POST", "/api/admin/requests/x"), ("POST", "/api/admin/feedback/x")]


def test_admin_routes_look_like_missing_pages(app):
    stu, _ = student(app)
    for who in (client(app), stu):
        ref = who.get("/api/does-not-exist"); assert ref.status_code == 404
        for m, p in ADMIN:
            r = who.request(m, p, json=None if m == "GET" else {}); assert (r.status_code, r.json()) == (404, ref.json()), p
    assert login(app, "boss@example.com").get("/api/admin/users").status_code == 200


def test_everything_else_needs_a_login(app):
    public = {"/api/session", "/api/health", "/api/client-error", "/api/payments/webhook", "/api/{path:path}"}
    for r in server.routes:
        p = getattr(r, "path", "")
        if p.startswith("/api/") and not p.startswith(("/api/auth/", "/api/admin/")) and p not in public:
            m = sorted(r.methods - {"HEAD"})[0]
            assert client(app).request(m, p.replace("{", "").replace("}", "")).status_code == 401, p


def test_students_cannot_touch_each_others_modules(app):
    a, _ = student(app); b, _ = student(app)
    mid = a.post("/api/modules", json={"name": "Private"}).json()["module"]["id"]
    assert a.get(f"/api/modules/{mid}").status_code == 200
    for m, p in (("GET", ""), ("DELETE", ""), ("PATCH", ""), ("PUT", "/topics"), ("POST", "/chat"), ("POST", "/notes/text")):
        assert b.request(m, f"/api/modules/{mid}{p}", json=None if m in ("GET", "DELETE") else {"message": "x"}).status_code == 404, p


def test_reset_link_ignores_a_faked_host(app, monkeypatch):
    sent = []; _, email = student(app)
    monkeypatch.setattr(server.emailer, "send_reset", lambda to, name, link: sent.append(link))
    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "real.example")
    client(app).post("/api/auth/forgot", json={"email": email}, headers={"Host": "evil.test", "X-Forwarded-Host": "evil.test"})
    assert sent and sent[0].startswith("https://real.example/#/reset?token=")
    monkeypatch.delenv("RAILWAY_PUBLIC_DOMAIN")
    r = client(app).post("/api/auth/forgot", json={"email": email}, headers={"Host": "evil.test"})
    assert r.status_code == 200 and len(sent) == 1


def test_login_limit_cannot_be_dodged_with_a_fake_address(app):
    codes = [client(app).post("/api/auth/login", json={"email": f"n{i}@example.com", "password": "x"}, headers={"X-Forwarded-For": f"1.1.1.{i}", "X-Real-IP": "9.9.9.9"}).status_code for i in range(31)]
    assert codes[-1] == 429 and codes[0] == 401


def test_new_password_signs_out_other_devices(app):
    a, email = student(app); b = login(app, email)
    assert a.patch("/api/me", json={"current_password": "wrong", "new_password": "another-good-1"}).status_code == 403
    assert a.patch("/api/me", json={"current_password": PW, "new_password": "aaaaaaaa"}).status_code == 400
    assert a.patch("/api/me", json={"current_password": PW, "new_password": "another-good-1"}).status_code == 200
    assert b.get("/api/me").status_code == 401 and a.get("/api/me").status_code == 200
    codes = [a.request("DELETE", "/api/me", json={"password": "guess"}).status_code for _ in range(8)]
    assert codes == [403] * 7 + [429]          # the wrong try above counts too


def test_input_limits_and_cleaning(app, monkeypatch):
    monkeypatch.setattr(server, "rebuild_module_index", lambda mid: 1)      # skips the notes-search model
    a, _ = student(app)
    assert a.post("/api/modules", json={"name": "x" * 121}).status_code == 400
    m = a.post("/api/modules", json={"name": "Bio\x00logy\x1b"}).json()["module"]; assert m["name"] == "Biology"
    assert a.post(f"/api/modules/{m['id']}/notes/text", json={"title": "../../etc/passwd", "text": "hello"}).json()["saved"][0].count("/") == 0
    assert a.post("/api/feedback", json={"message": "y" * 5000}).status_code == 400
    assert a.post("/api/modules", content=b" " * (4 * 1024 * 1024)).status_code == 413
    assert a.patch("/api/me", json={"quiz_length": "abc"}).status_code == 200


def test_webhook_needs_a_signature_and_headers_are_set(app):
    assert client(app).post("/api/payments/webhook", content=json.dumps({"meta": {}})).status_code == 400
    r = client(app).get("/api/session")
    assert "script-src 'self' https://plausible.io;" in r.headers["content-security-policy"] and r.headers["x-frame-options"] == "DENY" and r.headers["cache-control"] == "no-store"
    assert client(app).get("/admin").headers["x-robots-tag"] == "noindex, nofollow"
