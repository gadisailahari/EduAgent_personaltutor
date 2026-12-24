"""Wraps the whole site: HTTPS only, real visitor address, per-address rate limit, same-site checks,
request size limits, input cleaning and security headers."""
import json
import os
import time
from collections import defaultdict, deque

MB = 1024 * 1024
MAX_BODY, MAX_NOTES = 3 * MB, 100 * MB          # notes upload: several files, 25 MB each

CAPTCHA_HOST = "https://challenges.cloudflare.com"      # Cloudflare Turnstile: allowed only when its keys are set
_CF = bool(os.environ.get("TURNSTILE_SITE_KEY") and os.environ.get("TURNSTILE_SECRET_KEY"))
CSP = ("default-src 'self'; script-src 'self' https://plausible.io" + (f" {CAPTCHA_HOST}; frame-src {CAPTCHA_HOST}" if _CF else "") + "; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
       "font-src 'self' data: https://fonts.gstatic.com; img-src 'self' data: blob:; connect-src 'self' https://plausible.io; "
       "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
HEADERS = [(b"x-content-type-options", b"nosniff"), (b"x-frame-options", b"DENY"), (b"referrer-policy", b"no-referrer"),
           (b"strict-transport-security", b"max-age=31536000; includeSubDomains"), (b"content-security-policy", CSP.encode()),
           (b"permissions-policy", b"camera=(), microphone=(), geolocation=(), payment=(), usb=()"),
           (b"cross-origin-opener-policy", b"same-origin"), (b"cross-origin-resource-policy", b"same-origin")]

API_PER_MINUTE = int(os.environ.get("API_RATE_LIMIT", "240"))      # requests per address per minute on /api/
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
NO_ORIGIN_CHECK = ("/api/payments/webhook",)                         # server-to-server, signed instead
_hits = defaultdict(deque)


def _too_many(ip: str, now: float) -> bool:
    if len(_hits) > 50000:                                           # keep memory bounded
        for k in [k for k, q in _hits.items() if not q or now - q[-1] > 120]:
            _hits.pop(k, None)
    q = _hits[ip]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= API_PER_MINUTE:
        return True
    q.append(now)
    return False


def _local(host: str) -> bool:
    return host.split(":")[0] in ("localhost", "127.0.0.1", "0.0.0.0", "testserver", "[::1]")


def clean(v, depth=0):
    """Remove control characters from form input and refuse over-nested input."""
    if depth > 12:
        raise ValueError("Input is nested too deeply")
    if isinstance(v, str):
        return "".join(c for c in v if c in "\n\t\r" or (ord(c) >= 32 and not 127 <= ord(c) < 160))
    if isinstance(v, list):
        return [clean(x, depth + 1) for x in v]
    if isinstance(v, dict):
        return {clean(k, depth + 1): clean(x, depth + 1) for k, x in v.items()}
    return v


class Guard:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        h, path = dict(scope["headers"]), scope["path"]
        private = path.startswith("/api/") or path.rstrip("/") == "/admin"

        async def send2(msg):
            if msg["type"] == "http.response.start":
                have = {k.lower() for k, _ in msg.get("headers", [])}
                extra = HEADERS + ([(b"cache-control", b"no-store"), (b"x-robots-tag", b"noindex, nofollow")] if private else [])
                msg["headers"] = list(msg.get("headers", [])) + [x for x in extra if x[0] not in have]
            await send(msg)

        host = h.get(b"host", b"").decode("latin-1")
        # HTTPS only: Railway's edge says how the visitor connected. Plain http gets a permanent redirect.
        if h.get(b"x-forwarded-proto", b"").decode("latin-1").split(",")[0].strip() == "http" and not _local(host):
            q = scope.get("query_string", b"")
            base = os.environ.get("PUBLIC_URL", "").rstrip("/") or f"https://{host}"   # don't let Host pick the target
            loc = f"{base}{scope.get('raw_path', path.encode()).decode('latin-1')}" + (f"?{q.decode('latin-1')}" if q else "")
            await send({"type": "http.response.start", "status": 308, "headers": [(b"location", loc.encode("latin-1"))] + HEADERS})
            return await send({"type": "http.response.body", "body": b""})

        # Railway's proxy sets X-Real-IP itself; X-Forwarded-For can be typed in by the caller to dodge the login limits.
        real = h.get(b"x-real-ip", b"").decode("latin-1").strip()
        if real:
            scope = {**scope, "client": (real, 0)}
        ip = (scope.get("client") or ("?", 0))[0]

        async def refuse(code: int, message: str):
            await send2({"type": "http.response.start", "status": code, "headers": [(b"content-type", b"application/json")]})
            await send2({"type": "http.response.body", "body": json.dumps({"error": message}).encode()})

        if path.startswith("/api/"):
            if _too_many(ip, time.time()):
                return await refuse(429, "Too many requests. Please slow down and try again in a minute.")
            # Never trust the browser to stay on our site: a write must come from our own pages (blocks CSRF).
            origin = h.get(b"origin", b"").decode("latin-1")
            if scope["method"] in WRITE_METHODS and origin and not path.startswith(NO_ORIGIN_CHECK):
                if origin.split("://", 1)[-1].rstrip("/") != host:
                    return await refuse(403, "Requests must come from this site.")
        size, status = h.get(b"content-length"), None
        limit = MAX_NOTES if path.startswith("/api/modules/") and path.endswith("/notes") else MAX_BODY
        if size is None and b"transfer-encoding" in h:
            status = 411
        elif size is not None and (not size.isdigit() or int(size) > limit):
            status = 413
        if status:
            await send2({"type": "http.response.start", "status": status, "headers": [(b"content-type", b"application/json")]})
            return await send2({"type": "http.response.body", "body": json.dumps({"error": "That request is too large."}).encode()})
        await self.app(scope, receive, send2)


# ---------------------------------------------------------------- uploaded files: check what's inside, not the name
def check_upload(name: str, data: bytes):
    """Return None if the file's content matches its type, otherwise a short reason. The extension alone is never trusted."""
    import io
    import zipfile
    ext = os.path.splitext(name or "")[1].lower()
    if not data:
        return "the file is empty"
    if ext == ".pdf":
        return None if data[:1024].lstrip().startswith(b"%PDF-") else "this isn't a real PDF"
    if ext == ".docx":
        if not data.startswith(b"PK\x03\x04"):
            return "this isn't a real Word (.docx) file"
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                infos = z.infolist()
                if "word/document.xml" not in {i.filename for i in infos}:
                    return "this isn't a real Word (.docx) file"
                if len(infos) > 2000 or sum(i.file_size for i in infos) > 200 * MB:      # zip bomb
                    return "this Word file is too large once unpacked"
        except zipfile.BadZipFile:
            return "this Word file is damaged"
        return None
    if ext in (".md", ".txt"):
        if b"\x00" in data[:65536]:
            return "this isn't a plain text file"
        try:
            data[:1 * MB].decode("utf-8")
        except UnicodeDecodeError as e:
            if e.start < 1 * MB - 4:          # a multi-byte character cut at the boundary is fine
                return "this text file isn't UTF-8 text"
        return None
    sig = {".png": [b"\x89PNG\r\n\x1a\n"], ".jpg": [b"\xff\xd8\xff"], ".jpeg": [b"\xff\xd8\xff"], ".gif": [b"GIF87a", b"GIF89a"]}
    if ext in sig:
        return None if any(data.startswith(m) for m in sig[ext]) else f"this isn't a real {ext[1:].upper()} image"
    if ext == ".webp":
        return None if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else "this isn't a real WEBP image"
    return "unsupported file type"


# ---------------------------------------------------------------- CAPTCHA (Cloudflare Turnstile) on public forms
CAPTCHA_SITE_KEY = os.environ.get("TURNSTILE_SITE_KEY", "")
CAPTCHA_SECRET = os.environ.get("TURNSTILE_SECRET_KEY", "")
CAPTCHA_VERIFY_URL = os.environ.get("TURNSTILE_VERIFY_URL", "https://challenges.cloudflare.com/turnstile/v0/siteverify")


def captcha_on() -> bool:
    return bool(CAPTCHA_SITE_KEY and CAPTCHA_SECRET)


def captcha_ok(token: str, ip: str = "") -> bool:
    """True when the CAPTCHA is off, or Cloudflare confirms this browser solved it. Fails closed if Cloudflare is unreachable."""
    if not captcha_on():
        return True
    if not token or len(token) > 4096:
        return False
    import urllib.parse
    import urllib.request
    body = urllib.parse.urlencode({"secret": CAPTCHA_SECRET, "response": token, "remoteip": ip}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(CAPTCHA_VERIFY_URL, data=body, method="POST"), timeout=8) as r:
            return bool(json.loads(r.read(65536)).get("success"))
    except Exception as e:
        print(f"[security] CAPTCHA check failed: {e}", flush=True)
        return False
