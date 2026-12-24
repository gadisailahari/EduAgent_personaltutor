"""Wraps the whole site: real visitor address, request size limits, input cleaning and security headers."""
import json

MB = 1024 * 1024
MAX_BODY, MAX_NOTES = 3 * MB, 100 * MB          # notes upload: several files, 25 MB each

CSP = ("default-src 'self'; script-src 'self' https://plausible.io; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
       "font-src 'self' data: https://fonts.gstatic.com; img-src 'self' data: blob:; connect-src 'self' https://plausible.io; "
       "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
HEADERS = [(b"x-content-type-options", b"nosniff"), (b"x-frame-options", b"DENY"), (b"referrer-policy", b"no-referrer"),
           (b"strict-transport-security", b"max-age=31536000"), (b"content-security-policy", CSP.encode())]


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

        # Railway's proxy sets X-Real-IP itself; X-Forwarded-For can be typed in by the caller to dodge the login limits.
        real = h.get(b"x-real-ip", b"").decode("latin-1").strip()
        if real:
            scope = {**scope, "client": (real, 0)}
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
