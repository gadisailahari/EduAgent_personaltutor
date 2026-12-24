"""Security checks. Run on a scratch copy (it creates a SQLite database): python -m pytest tests"""
import json
import pytest
import server
from memory import accounts
from memory import long_term_db as db
from starlette.testclient import TestClient

PW = "correct-horse-9"


@pytest.fixture(scope="module")
def app():
    server.OPEN_SIGNUPS = True
    with TestClient(server.app, base_url="http://localhost") as c:
        c.post("/api/auth/signup", json={"name": "Boss", "email": "boss@example.com", "password": PW, "agree": True})   # first account = admin
        conn = db._connect(); conn.execute("UPDATE users SET is_admin=1 WHERE email=?", ("boss@example.com",)); conn.commit(); conn.close()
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


# ---------------------------------------------------------------- added: HTTPS, CSRF, rate limit, uploads, CAPTCHA, audit
import io, zipfile
import security


def test_plain_http_is_redirected_to_https(app):
    r = client(app).get("/pricing?x=1", headers={"Host": "eduagent.example", "X-Forwarded-Proto": "http"}, follow_redirects=False)
    assert r.status_code == 308 and r.headers["location"] == "https://eduagent.example/pricing?x=1"
    assert "max-age=31536000" in r.headers["strict-transport-security"]
    assert client(app).get("/api/health", headers={"X-Forwarded-Proto": "https"}).status_code == 200


def test_writes_from_another_site_are_refused(app):
    a, _ = student(app)
    evil = a.post("/api/modules", json={"name": "csrf"}, headers={"Origin": "https://evil.test"})
    assert evil.status_code == 403
    assert a.post("/api/modules", json={"name": "ok"}, headers={"Origin": "http://localhost"}).status_code == 200
    assert a.post("/api/modules", json={"name": "no origin header"}).status_code == 200      # same-origin fetches, curl


def test_api_rate_limit_per_address(app, monkeypatch):
    monkeypatch.setattr(security, "API_PER_MINUTE", 5); security._hits.clear()
    codes = [client(app).get("/api/health", headers={"X-Real-IP": "7.7.7.7"}).status_code for _ in range(7)]
    assert codes[:5] == [200] * 5 and codes[5:] == [429, 429]
    assert client(app).get("/api/health", headers={"X-Real-IP": "8.8.8.8"}).status_code == 200     # others unaffected
    security._hits.clear()


def test_uploads_are_checked_by_content_not_name(app, monkeypatch):
    monkeypatch.setattr(server, "rebuild_module_index", lambda mid: 1)
    a, _ = student(app)
    mid = a.post("/api/modules", json={"name": "Uploads"}).json()["module"]["id"]
    docx = io.BytesIO(); z = zipfile.ZipFile(docx, "w"); z.writestr("word/document.xml", "<w/>"); z.close()
    files = [("files", ("real.pdf", b"%PDF-1.7\n...", "application/pdf")),
             ("files", ("virus.pdf", b"MZ\x90\x00 not a pdf", "application/pdf")),
             ("files", ("notes.docx", docx.getvalue(), "application/octet-stream")),
             ("files", ("fake.docx", b"<script>alert(1)</script>", "application/octet-stream")),
             ("files", ("bin.txt", b"\x00\x01\x02", "text/plain")),
             ("files", ("tool.exe", b"MZ", "application/octet-stream"))]
    r = a.post(f"/api/modules/{mid}/notes", files=files).json()
    assert sorted(r["saved"]) == ["notes.docx", "real.pdf"]
    assert len(r["problems"]) == 4 and any("isn't a real PDF" in p for p in r["problems"])


def test_captcha_guards_public_forms_when_switched_on(app, monkeypatch):
    monkeypatch.setattr(security, "CAPTCHA_SITE_KEY", "site"); monkeypatch.setattr(security, "CAPTCHA_SECRET", "secret")
    asked = []
    monkeypatch.setattr(server, "captcha_ok", lambda token, ip="": asked.append(token) or token == "good")
    c = client(app)
    assert c.post("/api/auth/login", json={"email": "boss@example.com", "password": PW}).status_code == 400
    assert c.post("/api/auth/forgot", json={"email": "x@example.com", "captcha": "bad"}).json().get("captcha")
    assert c.post("/api/auth/signup", json={"name": "B", "email": "bot@example.com", "password": PW, "agree": True}).status_code == 400
    assert c.post("/api/auth/login", json={"email": "boss@example.com", "password": PW, "captcha": "good"}).status_code == 200
    assert "good" in asked
    assert client(app).get("/api/session").json()["site"]["captcha_site_key"] == "site"


def test_captcha_fails_closed_when_cloudflare_is_unreachable(monkeypatch):
    monkeypatch.setattr(security, "CAPTCHA_SITE_KEY", "site"); monkeypatch.setattr(security, "CAPTCHA_SECRET", "secret")
    monkeypatch.setattr(security, "CAPTCHA_VERIFY_URL", "http://127.0.0.1:9/nothing-here")
    assert security.captcha_ok("anything") is False
    monkeypatch.setattr(security, "CAPTCHA_SECRET", "")
    assert security.captcha_ok("") is True             # switched off: forms work as before


def test_admin_actions_are_logged(app):
    _, email = student(app)
    boss = login(app, "boss@example.com")
    uid = next(u["user_id"] for u in boss.get("/api/admin/users").json()["users"] if u["email"] == email)
    assert boss.patch(f"/api/admin/users/{uid}", json={"plan": "pro"}).status_code == 200
    assert boss.post(f"/api/admin/users/{uid}/reset-link").status_code == 200
    log = boss.get("/api/admin/users").json()["audit"]
    assert log[0]["action"] == "create_reset_link" and log[0]["admin"] == "boss@example.com"
    assert log[1]["action"] == "change_plan" and log[1]["detail"] == {"before": "free", "after": "pro"}


def test_production_safety_headers_and_no_debug(app):
    r = client(app).get("/")
    for h in ("permissions-policy", "cross-origin-opener-policy", "content-security-policy", "x-content-type-options"):
        assert h in r.headers, h
    assert "challenges.cloudflare.com" not in r.headers["content-security-policy"]     # CAPTCHA off: not allowed either
    assert server.app.debug is False


def test_paying_for_the_wrong_product_never_grants_a_plan(app, monkeypatch):
    import hmac, hashlib, payments
    monkeypatch.setattr(payments, "SECRET", "whsec"); monkeypatch.setattr(payments, "STORE", "1")
    monkeypatch.setattr(payments, "VARIANTS", {("pro", "monthly"): "511", ("pro", "yearly"): "", ("plus", "monthly"): "", ("plus", "yearly"): "", ("premium", "monthly"): "", ("premium", "yearly"): ""})
    _, email = student(app)
    uid = accounts.get_user_by_email(email)["user_id"]

    def hook(variant, custom, updated="2027-01-02T00:00:00Z", status="active", store=1):
        ev = {"meta": {"event_name": "subscription_updated", "custom_data": {"user_id": uid, **custom}},
              "data": {"id": "77", "attributes": {"status": status, "variant_id": variant, "store_id": store, "updated_at": updated}}}
        b = json.dumps(ev).encode()
        return client(app).post("/api/payments/webhook", content=b, headers={"X-Signature": hmac.new(b"whsec", b, hashlib.sha256).hexdigest()})
    hook(999, {"plan": "premium", "period": "yearly"})                 # cheap/unknown product + typed-in "premium"
    assert accounts.get_user(uid)["plan"] == "free"
    hook(511, {"plan": "premium"}, store=2)                            # someone else's store
    assert accounts.get_user(uid)["plan"] == "free"
    hook(511, {"plan": "premium"})                                     # the real Pro product: Pro, whatever custom says
    assert accounts.get_user(uid)["plan"] == "pro"
    hook(511, {}, updated="2026-01-01T00:00:00Z", status="expired")    # an older, replayed event is ignored
    assert accounts.get_user(uid)["plan"] == "pro"


def test_reset_links_work_once(app):
    _, email = student(app)
    tok = accounts.create_token(accounts.get_user_by_email(email)["user_id"], "reset")
    assert accounts.use_token(tok, "reset") and accounts.use_token(tok, "reset") is None and accounts.use_token(tok, "verify") is None
