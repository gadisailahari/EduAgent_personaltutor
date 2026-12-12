"""
Sending email (password reset, email verification, welcome) through Resend's HTTP API.

  RESEND_API_KEY   re_... from resend.com (free tier: 3,000 emails a month)
  EMAIL_FROM       e.g. "EduAgent <hello@yourdomain.com>" (the domain must be verified in Resend)

Without a key nothing is sent: the link is printed to the server log instead, and the admin can
copy a reset link from the admin console.
"""
import json
import os
import urllib.error
import urllib.request

API_KEY = os.environ.get("RESEND_API_KEY", "")
API_BASE = os.environ.get("RESEND_API_BASE", "https://api.resend.com")   # overridable for tests
FROM = os.environ.get("EMAIL_FROM", "EduAgent <onboarding@resend.dev>")


def enabled() -> bool:
    return bool(API_KEY)


def _layout(title: str, body_html: str, button: tuple = None) -> str:
    btn = (f'<p style="margin:28px 0"><a href="{button[1]}" style="background:#f6e27a;color:#101613;padding:12px 22px;'
           f'border-radius:10px;font-weight:700;text-decoration:none">{button[0]}</a></p>'
           f'<p style="color:#777;font-size:13px">Or paste this link into your browser:<br>{button[1]}</p>') if button else ""
    return f"""<div style="font-family:Inter,Arial,sans-serif;max-width:520px;margin:auto;padding:24px;color:#1b1b1b">
<div style="font-size:22px;font-weight:700">Edu<span style="color:#b8962e">Agent</span></div><h2 style="margin:18px 0 8px">{title}</h2>
{body_html}{btn}<p style="color:#999;font-size:12px;margin-top:30px">You got this email because of your EduAgent account.
If you didn't ask for it, you can ignore it.</p></div>"""


def send(to: str, subject: str, title: str, body_html: str, button: tuple = None) -> bool:
    if not API_KEY:
        print(f"[email] (not sent: no RESEND_API_KEY) to={to} subject={subject!r} link={button[1] if button else '-'}",
              flush=True)
        return False
    data = json.dumps({"from": FROM, "to": [to], "subject": subject, "html": _layout(title, body_html, button)}).encode()
    req = urllib.request.Request(API_BASE + "/emails", data=data, method="POST", headers={
        "Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            r.read()
        return True
    except urllib.error.HTTPError as e:
        print(f"[email] Resend error {e.code}: {e.read()[:300]!r}", flush=True)
    except Exception as e:
        print(f"[email] failed: {e}", flush=True)
    return False


def send_reset(to: str, name: str, link: str) -> bool:
    return send(to, "Reset your EduAgent password", "Reset your password",
                f"<p>Hi {name}, someone (hopefully you) asked to reset your password. The link works for 2 hours.</p>",
                ("Choose a new password", link))


def send_verify(to: str, name: str, link: str) -> bool:
    return send(to, "Confirm your email for EduAgent", f"Welcome, {name}!",
                "<p>Confirm your email to unlock your free AI lessons with Mia.</p>", ("Confirm my email", link))
