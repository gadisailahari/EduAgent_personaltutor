"""
EduAgent web server (Starlette).

  /api/...   JSON API used by the React front end (see frontend/src)
  /          the built front end (frontend/dist)

Every /api endpoint except auth and session requires a logged-in user, and every
module endpoint checks that the module belongs to that user.

Run locally:   uvicorn server:app --reload --port 8000
"""
import os
from datetime import datetime
import contextlib
import hmac
import time
import uuid
import traceback
from collections import defaultdict, deque
from dotenv import load_dotenv

load_dotenv()

if os.environ.get("SENTRY_DSN"):          # error alerts (optional): https://sentry.io
    try:
        import sentry_sdk
        sentry_sdk.init(dsn=os.environ["SENTRY_DSN"], traces_sample_rate=0.0, send_default_pii=False)
    except Exception as _e:
        print(f"Sentry not started: {_e}")

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, FileResponse, Response
from starlette.routing import Route, Mount
from starlette.staticfiles import StaticFiles

import llm
import security
from security import Guard, clean, check_upload, captcha_ok, captcha_on
from teachers import TEACHERS, DEFAULT_TEACHER
from memory.long_term_db import (
    init_db, get_or_create_student, set_student_level, get_student, set_student_quiz_length,
    list_modules, get_module, create_module, update_module, delete_module, get_module_topics, set_module_topics,
    get_learner_profile, set_active_module, save_session, USE_POSTGRES,
)
from memory import accounts, usage, upgrades, extras, audit
from memory import long_term_db as db
from agents import planner
import emailer
import payments
from payments import PaymentError
from memory.accounts import AccountError
import plans
from plans import LimitReached
from course_map import get_course_summary
from agents.module_builder import (
    save_note_files, save_pasted_notes, list_note_files, delete_note_file, rebuild_module_index,
    notes_excerpt, parse_topics_text, topics_to_text, generate_roadmap,
)

ROOT = os.path.dirname(os.path.abspath(__file__))
DIST = os.path.join(ROOT, "frontend", "dist")
COOKIE = "eduagent_session"
NOTE_EXTS = (".pdf", ".docx", ".md", ".txt")
MAX_UPLOAD = 25 * 1024 * 1024       # 25 MB per file

# Sign-ups: until usage limits exist, new accounts need an invite code so strangers can't run up the AI bill.
# SIGNUP_CODE (or the old APP_PASSWORD) is the code. OPEN_SIGNUPS=true removes the requirement.
SIGNUP_CODE = os.environ.get("SIGNUP_CODE") or os.environ.get("APP_PASSWORD", "")
OPEN_SIGNUPS = os.environ.get("OPEN_SIGNUPS", "").lower() in ("1", "true", "yes")
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").rstrip("/")          # e.g. https://eduagent.app (used in email links)
SITE = {"company": os.environ.get("COMPANY_NAME", "EduAgent"),
        "support_email": os.environ.get("SUPPORT_EMAIL", ""),
        "plausible": os.environ.get("PLAUSIBLE_DOMAIN", ""),
        "refund_days": int(os.environ.get("REFUND_DAYS", "7") or 7)}

_quizzes = {}                       # quiz_id -> quiz (kept in memory until submitted)
_attempts = defaultdict(deque)      # rate limiting: key -> recent failure times


# ---------------------------------------------------------------- helpers
class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


async def _json(request: Request) -> dict:
    try:
        data = await request.json()
        return clean(data) if isinstance(data, dict) else {}
    except Exception:
        return {}


def _current_user(request: Request):
    return accounts.user_for_session(request.cookies.get(COOKIE, ""))


def _signup_mode() -> str:
    """'open' | 'code' (invite code needed) | 'closed'"""
    if OPEN_SIGNUPS:
        return "open"
    if SIGNUP_CODE:
        return "code"
    return "open" if accounts.count_users() == 0 else "closed"


def _rate_limited(key: str, limit: int = 8, window: int = 900) -> bool:
    now = time.time()
    if len(_attempts) > 20000:          # keep memory bounded
        for k in [k for k, v in _attempts.items() if not v or now - v[-1] > 3600]:
            _attempts.pop(k, None)
    q = _attempts[key]
    while q and now - q[0] > window:
        q.popleft()
    return len(q) >= limit


def _record_failure(key: str):
    _attempts[key].append(time.time())


def _set_session_cookie(request: Request, resp: Response, token: str):
    secure = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    resp.set_cookie(COOKIE, token, max_age=60 * 60 * 24 * accounts.SESSION_DAYS,
                    httponly=True, samesite="lax", secure=secure)


def api(fn, as_system: bool = False):
    """Wrap an endpoint: require login, handle errors, return JSON. The user is in request.state.user.
    The database is scoped to that user (row-level security) unless as_system (admin endpoints)."""
    async def endpoint(request: Request):
        user = await run_in_threadpool(_current_user, request)
        if not user:
            return JSONResponse({"error": "Please log in."}, status_code=401)
        request.state.user = user
        scope = db.bind_user(None if as_system else user["user_id"])
        try:
            result = await fn(request)
            return result if isinstance(result, Response) else JSONResponse(result)
        except (ApiError, AccountError, PaymentError) as e:
            return JSONResponse({"error": str(e)}, status_code=getattr(e, "status", 400))
        except LimitReached as e:
            return JSONResponse({"error": str(e), "limit": e.code}, status_code=402)
        except Exception as e:
            traceback.print_exc()
            return JSONResponse({"error": "Something went wrong on our side. Please try again."}, status_code=500)
        finally:
            db.unbind(scope)
    return endpoint


async def no_such_api(request: Request):
    return JSONResponse({"error": "Not found."}, status_code=404)


def admin_api(fn):
    """Admin endpoints look exactly like an address that doesn't exist, unless an admin is logged in."""
    inner = api(fn, as_system=True)

    async def endpoint(request: Request):
        user = await run_in_threadpool(_current_user, request)
        return await inner(request) if user and user.get("is_admin") else await no_such_api(request)
    return endpoint


def _audit(request: Request, action: str, target: str = "", **detail):
    audit.log(request.state.user, action, target, detail, request.client.host if request.client else "")


def _text(value, limit: int, what: str = "That text") -> str:
    out = str(value or "").strip()
    if len(out) > limit:
        raise ApiError(f"{what} is too long (up to {limit:,} characters).")
    return out


def _check_password(request: Request, password: str, message: str):
    """Ask for the current password before a sensitive change, with a limit on wrong tries."""
    user, key = request.state.user, "pw:" + _uid(request)
    if _rate_limited(key):
        raise ApiError("Too many failed attempts. Wait 15 minutes and try again.", 429)
    if not accounts.authenticate(user["email"], password):
        _record_failure(key)
        raise ApiError(message, 403)


def _int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _keep_quiz(qid: str, q: dict):
    while len(_quizzes) >= 2000:                        # oldest unfinished quizzes go first
        _quizzes.pop(next(iter(_quizzes)), None)
    _quizzes[qid] = q


def _uid(request: Request) -> str:
    return request.state.user["user_id"]


def _need_ai(request: Request = None, enforce: bool = True, feature: str = None):
    """AI must be configured; if enforce, the user must also have allowance left (raises LimitReached)."""
    if not llm.ai_ready():
        raise ApiError("No AI key is set. Add ANTHROPIC_API_KEY in Railway → tutor → Variables.", 503)
    if enforce and request is not None:
        plans.check(request.state.user, feature)


async def _ai(request: Request, feature: str, fn, *args):
    """Run an AI-using function in a worker thread, billing every model call to this user and feature."""
    return await run_in_threadpool(llm.tracked, _uid(request), feature, fn, *args)


def _base_url(request: Request) -> str:
    if PUBLIC_URL:
        return PUBLIC_URL
    # Never build email links from the Host header on a live site: a caller could point a reset link at their own server.
    if os.environ.get("RAILWAY_PUBLIC_DOMAIN"):
        return "https://" + os.environ["RAILWAY_PUBLIC_DOMAIN"]
    if request.url.hostname in ("localhost", "127.0.0.1"):
        return f"{request.url.scheme}://{request.url.netloc}"
    raise ApiError("PUBLIC_URL isn't set on the server, so links can't be made.", 503)


def _send_verify(request: Request, user: dict):
    if user.get("email_verified") or not emailer.enabled():
        return
    try:
        link = f"{_base_url(request)}/#/verify?token={accounts.create_token(user['user_id'], 'verify')}"
    except ApiError as e:
        print(f"[email] verification not sent: {e}", flush=True)
        return
    emailer.send_verify(user["email"], user["name"], link)


def _reward_referral(user: dict):
    """Both people get bonus AI lessons once the new account is confirmed (or at sign-up if email isn't set up)."""
    if user.get("referred_by") and plans.REFERRAL_BONUS > 0:
        accounts.add_bonus_lessons(user["user_id"], plans.REFERRAL_BONUS)
        accounts.add_bonus_lessons(user["referred_by"], plans.REFERRAL_BONUS)


def _module_or_404(module_id: str, user_id: str) -> dict:
    m = get_module(module_id)
    if not m or m.get("owner_id") != user_id:   # someone else's module looks exactly like a missing one
        raise ApiError("Module not found.", 404)
    return m


def _teacher(tid):
    t = TEACHERS.get(tid) or TEACHERS[DEFAULT_TEACHER]
    return {"id": tid if tid in TEACHERS else DEFAULT_TEACHER, "name": t["name"],
            "tagline": t["tagline"]}


def _module_card(m: dict, uid: str) -> dict:
    prof = get_learner_profile(uid, m["module_id"]) or {}
    s = get_course_summary(m["module_id"], prof.get("completed_topics", []), prof.get("weak_topics", []))
    return {"id": m["module_id"], "name": m["name"], "description": m["description"],
            "teacher": _teacher(m["teacher_id"]), "topics": s["total_topics"],
            "completion": s["completion_percent"], "next_topic": s["recommended_next_topic"],
            "notes": len(list_note_files(m["module_id"]))}


def _module_detail(module_id: str, uid: str) -> dict:
    m = _module_or_404(module_id, uid)
    prof = get_learner_profile(uid, module_id) or {}
    done, weak = set(prof.get("completed_topics", [])), set(prof.get("weak_topics", []))
    s = get_course_summary(module_id, list(done), list(weak))
    topics = []
    for t in get_module_topics(module_id):
        status = ("passed" if t["topic"] in done else "review" if t["topic"] in weak
                  else "next" if t["topic"] == s["recommended_next_topic"] else "todo")
        topics.append({**t, "status": status})
    return {**_module_card(m, uid), "topics_list": topics, "topics_text": topics_to_text(get_module_topics(module_id)),
            "notes_list": list_note_files(module_id), "weak": prof.get("weak_topics", []),
            "strong": prof.get("strong_topics", []), "last_topic": prof.get("last_topic"),
            "recent_quizzes": prof.get("recent_quiz_attempts", []), "plan": _plan_view(module_id)}


def _plan_view(module_id: str):
    p = extras.get_plan(module_id)
    if not p:
        return None
    today = datetime.now().date().isoformat()
    return {**p, "today": planner.today_entry(p, today), "today_date": today,
            "tips": [t for t in p.get("tips", []) if not t.get("done")],
            "best_teacher_info": TEACHERS.get(p.get("best_teacher")), "teacher_info": TEACHERS.get(p.get("teacher"))}


def _me(user: dict) -> dict:
    st = get_student(user["user_id"]) or {}
    return {"id": user["user_id"], "name": user["name"], "email": user["email"], "plan": user["plan"],
            "is_admin": user["is_admin"], "level": st.get("level", "beginner"), "quiz_length": st.get("quiz_length", 5),
            "usage": plans.summary(user), "ai": plans.ai_allowed(user),
            "pending_request": upgrades.pending_for(user["user_id"]),
            "email_verified": user.get("email_verified", False), "email_enabled": emailer.enabled(),
            "referral_code": user.get("referral_code") or accounts.ensure_referral_code(user["user_id"]),
            "referrals": accounts.count_referrals(user["user_id"]), "referral_bonus": plans.REFERRAL_BONUS,
            "billing": {"period": user.get("billing_period", "monthly"), "status": user.get("pay_status"),
                        "renews_at": user.get("pay_renews_at"), "portal": user.get("pay_portal_url")}}


# ---------------------------------------------------------------- session & accounts
async def session(request: Request):
    user = await run_in_threadpool(_current_user, request)
    return JSONResponse({
        "user": _me(user) if user else None,
        "signup": _signup_mode(),
        "ai_ready": llm.ai_ready(), "provider": llm.PROVIDER,
        "storage": "postgres" if USE_POSTGRES else "sqlite",
        "plans": plans.public_plans(),
        "site": {**SITE, "email_enabled": emailer.enabled(), "payments": payments.enabled(),
                 "captcha_site_key": security.CAPTCHA_SITE_KEY if captcha_on() else "",
                 "trial": plans.FREE_AI_TRIAL, "referral_bonus": plans.REFERRAL_BONUS},
    })


async def _human(request: Request, d: dict) -> bool:
    ip = request.client.host if request.client else ""
    return await run_in_threadpool(captcha_ok, str(d.get("captcha", "")), ip)


CAPTCHA_FAIL = {"error": "Please complete the \"I'm human\" check and try again.", "captcha": True}


async def signup(request: Request):
    d = await _json(request)
    ip = request.client.host if request.client else "?"
    if _rate_limited("signup:" + ip, limit=10, window=3600):
        return JSONResponse({"error": "Too many attempts. Try again later."}, status_code=429)
    if not await _human(request, d):
        return JSONResponse(CAPTCHA_FAIL, status_code=400)
    mode = _signup_mode()
    if mode == "closed":
        return JSONResponse({"error": "Sign-ups are closed right now."}, status_code=403)
    referrer = accounts.user_by_referral(str(d.get("ref", "")))
    if mode == "code" and not referrer and not hmac.compare_digest(str(d.get("invite_code", "")).strip(), SIGNUP_CODE):
        _record_failure("signup:" + ip)
        return JSONResponse({"error": "That invite code isn't right."}, status_code=403)
    if accounts.count_users() > 0 and not d.get("agree"):
        return JSONResponse({"error": "Please confirm you're 13 or older and agree to the Terms and Privacy Policy."},
                            status_code=400)
    try:
        user = await run_in_threadpool(accounts.create_user, d.get("name"), d.get("email"), d.get("password", ""))
    except AccountError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    if referrer:
        accounts.update_user(user["user_id"], referred_by=referrer["user_id"])
        user = accounts.get_user(user["user_id"])
        if not emailer.enabled():
            _reward_referral(user)
    if user.get("is_admin"):
        accounts.update_user(user["user_id"], email_verified=1)
        user = accounts.get_user(user["user_id"])
    await run_in_threadpool(_send_verify, request, user)
    if d.get("level") in ("beginner", "intermediate", "advanced"):
        set_student_level(user["user_id"], d["level"])
    token = await run_in_threadpool(accounts.create_session, user["user_id"])
    resp = JSONResponse({"user": _me(user)})
    _set_session_cookie(request, resp, token)
    return resp


async def login(request: Request):
    d = await _json(request)
    email = str(d.get("email", "")).strip().lower()
    ip = request.client.host if request.client else "?"
    if _rate_limited("login:" + email) or _rate_limited("login-ip:" + ip, limit=30):
        return JSONResponse({"error": "Too many failed attempts. Wait 15 minutes and try again."}, status_code=429)
    if not await _human(request, d):
        return JSONResponse(CAPTCHA_FAIL, status_code=400)
    user = await run_in_threadpool(accounts.authenticate, email, str(d.get("password", "")))
    if not user:
        _record_failure("login:" + email)
        _record_failure("login-ip:" + ip)
        return JSONResponse({"error": "Wrong email or password."}, status_code=401)
    _attempts.pop("login:" + email, None)
    token = await run_in_threadpool(accounts.create_session, user["user_id"])
    resp = JSONResponse({"user": _me(user)})
    _set_session_cookie(request, resp, token)
    return resp


async def forgot(request: Request):
    d = await _json(request)
    email = str(d.get("email", "")).strip().lower()
    ip = request.client.host if request.client else "?"
    if _rate_limited("forgot:" + ip, limit=5, window=3600):
        return JSONResponse({"error": "Too many requests. Try again later."}, status_code=429)
    if not await _human(request, d):
        return JSONResponse(CAPTCHA_FAIL, status_code=400)
    _record_failure("forgot:" + ip)
    user = await run_in_threadpool(accounts.get_user_by_email, email)
    if user:
        try:
            link = f"{_base_url(request)}/#/reset?token={accounts.create_token(user['user_id'], 'reset')}"
            await run_in_threadpool(emailer.send_reset, user["email"], user["name"], link)
        except ApiError as e:
            print(f"[email] reset link not sent: {e}", flush=True)
    # same answer either way, so this can't be used to find out who has an account
    return JSONResponse({"ok": True, "email_enabled": emailer.enabled()})


async def reset_password(request: Request):
    d = await _json(request)
    uid = await run_in_threadpool(accounts.use_token, str(d.get("token", "")), "reset")
    if not uid:
        return JSONResponse({"error": "This reset link has expired or was already used. Ask for a new one."},
                            status_code=400)
    try:
        await run_in_threadpool(accounts.set_password, uid, str(d.get("password", "")))
    except AccountError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    accounts.end_all_sessions(uid)
    accounts.update_user(uid, email_verified=1)        # they proved they own the inbox
    token = await run_in_threadpool(accounts.create_session, uid)
    resp = JSONResponse({"user": _me(accounts.get_user(uid))})
    _set_session_cookie(request, resp, token)
    return resp


async def verify_email(request: Request):
    d = await _json(request)
    uid = await run_in_threadpool(accounts.use_token, str(d.get("token", "")), "verify")
    if not uid:
        return JSONResponse({"error": "This link has expired or was already used."}, status_code=400)
    user = accounts.get_user(uid)
    if user and not user.get("email_verified"):
        accounts.update_user(uid, email_verified=1)
        _reward_referral(user)
    return JSONResponse({"ok": True})


@api
async def resend_verify(request: Request):
    user = request.state.user
    if _rate_limited("verify:" + user["user_id"], limit=3, window=3600):
        raise ApiError("Please wait a while before asking again.", 429)
    _record_failure("verify:" + user["user_id"])
    await run_in_threadpool(_send_verify, request, user)
    return {"ok": True}


async def logout(request: Request):
    await run_in_threadpool(accounts.end_session, request.cookies.get(COOKIE, ""))
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE)
    return resp


@api
async def me(request: Request):
    user, uid = request.state.user, _uid(request)
    if request.method == "DELETE":
        d = await _json(request)
        _check_password(request, str(d.get("password", "")), "Enter your password to delete your account.")
        await run_in_threadpool(payments.cancel, accounts.get_user(uid) or {})
        await run_in_threadpool(accounts.delete_user, uid)
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(COOKIE)
        return resp
    if request.method == "PATCH":
        d = await _json(request)
        if d.get("name") and _text(d["name"], 80, "That name") != user["name"]:
            accounts.rename_user(uid, _text(d["name"], 80))
        if d.get("level") in ("beginner", "intermediate", "advanced"):
            set_student_level(uid, d["level"])
        if "quiz_length" in d:
            set_student_quiz_length(uid, _int(d["quiz_length"], 5))
        if d.get("new_password"):
            _check_password(request, str(d.get("current_password", "")), "Your current password is incorrect.")
            accounts.set_password(uid, str(d["new_password"]))
            accounts.end_all_sessions(uid)              # signs out every other device
            resp = JSONResponse({"user": _me(accounts.get_user(uid))})
            _set_session_cookie(request, resp, accounts.create_session(uid))
            return resp
        user = accounts.get_user(uid)
    return {"user": _me(user)}


@api
async def teachers(request: Request):
    user = request.state.user
    return {"teachers": [{"id": k, **v, "locked": not plans.teacher_allowed(user, k),
                          "plan_needed": plans.cheapest_plan_for(k)} for k, v in TEACHERS.items()]}


def _check_teacher(user: dict, tid: str, current: str = None):
    """Picking a teacher your plan doesn't include. Mia stays the default for Free modules."""
    if tid and tid != current and tid != DEFAULT_TEACHER and not plans.teacher_allowed(user, tid):
        raise LimitReached(f"{TEACHERS[tid]['name']} teaches on the {plans.cheapest_plan_for(tid)} plan and above. "
                           f"See Plans to upgrade.", "teacher")


# ---------------------------------------------------------------- modules
@api
async def modules(request: Request):
    uid = _uid(request)
    if request.method == "GET":
        return {"modules": [_module_card(m, uid) for m in list_modules(owner_id=uid)]}
    d = await _json(request)
    name = _text(d.get("name"), 120, "That name")
    if not name:
        raise ApiError("Give the module a name.")
    teacher_id = d.get("teacher_id") if d.get("teacher_id") in TEACHERS else DEFAULT_TEACHER
    _check_teacher(request.state.user, teacher_id)
    mid = create_module(name, _text(d.get("description"), 2000, "That description"), parse_topics_text(_text(d.get("topics_text"), 20000, "That topic list")),
                        teacher_id=teacher_id, owner_id=uid)
    set_active_module(uid, mid)
    return {"module": _module_detail(mid, uid)}


@api
async def module(request: Request):
    uid, mid = _uid(request), request.path_params["mid"]
    _module_or_404(mid, uid)
    if request.method == "GET":
        return {"module": _module_detail(mid, uid)}
    if request.method == "DELETE":
        delete_module(mid)
        extras.delete_plan(mid)
        return {"ok": True}
    d = await _json(request)
    tid = d.get("teacher_id")
    if tid in TEACHERS:
        _check_teacher(request.state.user, tid, (get_module(mid) or {}).get("teacher_id"))
    update_module(mid, _text(d["name"], 120, "That name") if d.get("name") is not None else None,
                  _text(d["description"], 2000, "That description") if d.get("description") is not None else None, tid if tid in TEACHERS else None)
    return {"module": _module_detail(mid, uid)}


@api
async def topics(request: Request):
    uid, mid = _uid(request), request.path_params["mid"]
    _module_or_404(mid, uid)
    d = await _json(request)
    set_module_topics(mid, parse_topics_text(_text(d.get("text"), 20000, "That topic list")))
    return {"module": _module_detail(mid, uid)}


@api
async def draft_topics(request: Request):
    uid, mid = _uid(request), request.path_params["mid"]
    m = _module_or_404(mid, uid)
    if not plans.ai_allowed(request.state.user):          # Free: topics from the document's headings, no AI
        from agents.doc_teacher import doc_topics
        roadmap = await run_in_threadpool(doc_topics, mid)
        if not roadmap:
            raise ApiError("Add your notes first. Topics are made from their headings.")
        set_module_topics(mid, roadmap)
        return {"module": _module_detail(mid, uid)}
    _need_ai(request)
    roadmap = await _ai(request, "roadmap", generate_roadmap, m["name"], m["description"], notes_excerpt(mid))
    if not roadmap:
        raise ApiError("Couldn't draft a roadmap. Try again or type topics yourself.")
    set_module_topics(mid, roadmap)
    return {"module": _module_detail(mid, uid)}


# ---------------------------------------------------------------- notes
async def _reindex(mid):
    extras.forget_module_lessons(mid)       # notes changed, so saved lessons may be out of date
    try:
        return await run_in_threadpool(rebuild_module_index, mid)
    except Exception:
        traceback.print_exc()
        raise ApiError("Notes saved, but they could not be indexed. Please try again.", 500)


@api
async def upload_notes(request: Request):
    from agents.ingest import IMAGE_TYPES, photo_to_markdown
    uid, mid = _uid(request), request.path_params["mid"]
    _module_or_404(mid, uid)
    form = await request.form(max_files=30)
    saved, problems = [], []
    for f in form.getlist("files"):
        if not hasattr(f, "filename"):
            continue
        name = f.filename or "file"
        ext = os.path.splitext(name)[1].lower()
        data = await f.read()
        if len(data) > MAX_UPLOAD:
            problems.append(f"{name}: larger than 25 MB")
            continue
        bad = check_upload(name, data) if (ext in IMAGE_TYPES or ext in NOTE_EXTS) else None
        if bad:
            problems.append(f"{name}: {bad}")
            continue
        if ext in IMAGE_TYPES:
            if not plans.ai_allowed(request.state.user):
                problems.append(f"{name}: reading photos uses AI (Plus and above). Upload a PDF, Word or text file instead.")
                continue
            try:
                _need_ai(request)
                text = await _ai(request, "photo", photo_to_markdown, data, ext)
                saved.append(save_pasted_notes(mid, f"photo {os.path.splitext(name)[0]}", text))
            except (ApiError, LimitReached, ValueError) as e:
                problems.append(f"{name}: {e}")
            except Exception:
                traceback.print_exc()
                problems.append(f"{name}: this photo could not be read")
        elif ext in NOTE_EXTS:
            saved += save_note_files(mid, [(name, data)])
        else:
            problems.append(f"{name}: unsupported type (use PDF, Word, Markdown, text or a photo)")
    chunks = await _reindex(mid) if saved else None
    return {"saved": saved, "problems": problems, "chunks": chunks, "module": _module_detail(mid, uid)}


@api
async def paste_notes(request: Request):
    uid, mid = _uid(request), request.path_params["mid"]
    _module_or_404(mid, uid)
    d = await _json(request)
    text = _text(d.get("text"), 1_000_000, "That text")
    if not text:
        raise ApiError("Paste some text first.")
    fname = save_pasted_notes(mid, str(d.get("title") or "my notes")[:80], text)
    chunks = await _reindex(mid)
    return {"saved": [fname], "chunks": chunks, "module": _module_detail(mid, uid)}


@api
async def link_notes(request: Request):
    from agents.ingest import link_to_notes
    uid, mid = _uid(request), request.path_params["mid"]
    _module_or_404(mid, uid)
    d = await _json(request)
    try:
        title, text, kind = await run_in_threadpool(link_to_notes, _text(d.get("url"), 500, "That link"))
    except (ValueError, RuntimeError) as e:
        raise ApiError(str(e))
    fname = save_pasted_notes(mid, title, text)
    chunks = await _reindex(mid)
    return {"saved": [fname], "kind": kind, "chunks": chunks, "module": _module_detail(mid, uid)}


@api
async def delete_note(request: Request):
    uid, mid, fname = _uid(request), request.path_params["mid"], request.path_params["fname"]
    _module_or_404(mid, uid)
    delete_note_file(mid, fname)
    await _reindex(mid)
    return {"module": _module_detail(mid, uid)}


# ---------------------------------------------------------------- lessons
@api
async def lesson(request: Request):
    from agents.lesson_agent import build_lesson
    uid, mid = _uid(request), request.path_params["mid"]
    m = _module_or_404(mid, uid)
    d = await _json(request)
    topic, req = _text(d.get("topic"), 300, "That topic"), _text(d.get("request"), 2000, "That request")
    if not topic and not req:
        raise ApiError("What should the lesson be about?")
    user = request.state.user
    plan = extras.get_plan(mid) or {}
    depth = d.get("depth") if d.get("depth") in planner.MODES else plan.get("mode", "standard")
    use_ai = d.get("mode") != "notes" and plans.ai_now(user, "lesson") and llm.ai_ready()
    if not use_ai:                                      # Free: teach from the documents, no AI
        from agents.doc_teacher import doc_lesson, has_documents
        if not await run_in_threadpool(has_documents, mid):
            if d.get("mode") != "notes" and plans.trial_left(user) > 0 and plans.needs_verify(user):
                raise LimitReached("Confirm your email to unlock your free AI lessons with Mia (we sent you a link), "
                                   "or add your notes and I'll teach from them.", "verify")
            raise LimitReached("On the Free plan I teach from your own documents. Add notes in the Material tab "
                               "first, or upgrade for AI teachers who can teach any topic.", "no_notes")
        try:
            lesson_data = await run_in_threadpool(doc_lesson, mid, topic or req, uid, depth)
        except ValueError as e:
            raise ApiError(str(e))
        save_session(uid, mid, lesson_data["topic"], f"Notes lesson: {lesson_data['title']}")
        return {"lesson": lesson_data}
    tid = m.get("teacher_id") or DEFAULT_TEACHER
    trial = not plans.ai_allowed(user)
    if not trial and not plans.teacher_allowed(user, tid):
        raise LimitReached(f"{TEACHERS[tid]['name']} teaches on the {plans.cheapest_plan_for(tid)} plan and above. "
                           f"Switch this module to Mia in Settings, or upgrade.", "teacher")
    if topic and not req and not d.get("fresh"):        # replay a saved lesson: no tokens
        saved = await run_in_threadpool(extras.get_lesson, mid, topic, tid, depth)
        if saved:
            save_session(uid, mid, saved["topic"], f"Replayed lesson: {saved['title']}")
            return {"lesson": {**saved, "saved": True}}
    _need_ai(request, feature="lesson")
    lesson_data = await _ai(request, "lesson", build_lesson, mid, topic, uid, req, depth)
    if topic and not req:
        await run_in_threadpool(extras.save_lesson, uid, mid, topic, tid, lesson_data, depth)
    save_session(uid, mid, lesson_data["topic"], f"Blackboard lesson: {lesson_data['title']}")
    if trial:
        lesson_data = {**lesson_data, "trial_left": plans.trial_left(accounts.get_user(uid))}
    return {"lesson": lesson_data}


@api
async def lesson_ask(request: Request):
    from agents.lesson_agent import answer_in_lesson
    uid, mid = _uid(request), request.path_params["mid"]
    _module_or_404(mid, uid)
    d = await _json(request)
    q = _text(d.get("question"), 2000, "That question")
    if not q:
        raise ApiError("Type your question.")
    _need_ai(request, feature="lesson_ask")
    steps = await _ai(request, "lesson_ask", answer_in_lesson, mid, str(d.get("title", ""))[:300], (d.get("steps") if isinstance(d.get("steps"), list) else [])[:60], q)
    return {"steps": steps}


# ---------------------------------------------------------------- quizzes
def _public_quiz(qid, q):
    return {"id": qid, "topic": q["topic"],
            "questions": [{"question": x["question"], "options": x["options"]} for x in q["questions"]]}


@api
async def quiz(request: Request):
    from agents.concept_quiz_agent import generate_quiz
    uid, mid = _uid(request), request.path_params["mid"]
    _module_or_404(mid, uid)
    d = await _json(request)
    topic = _text(d.get("topic"), 300, "That topic")
    if not topic:
        raise ApiError("Pick a topic to be quizzed on.")
    n = _int(d.get("count") or (get_student(uid) or {}).get("quiz_length", 5), 5)
    if not plans.ai_allowed(request.state.user):        # Free: fill-in-the-blank from the documents
        from agents.doc_teacher import doc_quiz, has_documents
        if not await run_in_threadpool(has_documents, mid):
            raise LimitReached("On the Free plan quizzes are made from your own documents. Add notes in the "
                               "Material tab first.", "no_notes")
        try:
            q = await run_in_threadpool(doc_quiz, mid, topic, max(3, min(n, 10)))
        except ValueError as e:
            raise ApiError(str(e))
        qid = uuid.uuid4().hex
        _keep_quiz(qid, {"module_id": mid, "user_id": uid, **q})
        return {"quiz": _public_quiz(qid, q)}
    _need_ai(request)
    q = await _ai(request, "quiz", generate_quiz, topic, get_learner_profile(uid, mid) or {}, mid, max(3, min(n, 10)))
    if not q.get("questions"):
        raise ApiError("Couldn't write a quiz just now. Try again.", 502)
    qid = uuid.uuid4().hex
    _keep_quiz(qid, {"module_id": mid, "user_id": uid, **q})
    return {"quiz": _public_quiz(qid, q)}


@api
async def quiz_submit(request: Request):
    from agents.feedback_agent import evaluate_quiz_results
    uid, mid, qid = _uid(request), request.path_params["mid"], request.path_params["qid"]
    q = _quizzes.get(qid)
    if not q or q["module_id"] != mid or q.get("user_id") != uid:
        raise ApiError("This quiz has expired. Start a new one.", 404)
    d = await _json(request)
    answers = d.get("answers") or []
    if len(answers) != len(q["questions"]) or any(a is None for a in answers):
        raise ApiError("Answer every question first.")
    if plans.ai_allowed(request.state.user) and q.get("mode") != "notes" and llm.ai_ready():
        r = await _ai(request, "quiz_feedback", evaluate_quiz_results, uid, mid, q["topic"], q["questions"], answers)
    else:   # no AI: feedback comes from the stored explanations
        r = await run_in_threadpool(evaluate_quiz_results, uid, mid, q["topic"], q["questions"], answers, False)
    for item, qq in zip(r["feedback_items"], q["questions"]):
        item["explanation"] = qq.get("explanation", "")
    _quizzes.pop(qid, None)
    plan = extras.get_plan(mid)
    if plan and r.get("total"):
        plan = planner.coach(plan, q["topic"], 100 * r.get("score", 0) / r["total"], TEACHERS)
        extras.save_plan(uid, mid, plan)
    return {"result": r, "module": _module_detail(mid, uid)}


# ---------------------------------------------------------------- chat & progress
@api
async def chat(request: Request):
    uid, mid = _uid(request), request.path_params["mid"]
    _module_or_404(mid, uid)
    d = await _json(request)
    message = _text(d.get("message"), 4000, "That message")
    if not message:
        raise ApiError("Type a message.")
    _need_ai(request)
    history = [h for h in d["history"] if isinstance(h, dict)] if isinstance(d.get("history"), list) else []
    hist = "\n".join(f"{'assistant' if h.get('role') == 'assistant' else 'user'}: {str(h.get('content', ''))[:1500]}" for h in history[-10:])
    from graph.workflow import build_workflow
    wf = getattr(request.app.state, "workflow", None)
    if wf is None:
        wf = request.app.state.workflow = build_workflow()
    result = await _ai(request, "chat", wf.invoke, {
        "student_id": uid, "module_id": mid, "message": message, "chat_history": hist,
        "profile": get_learner_profile(uid, mid) or {}})
    out = {"response": result.get("response") or "Sorry, I couldn't answer that.", "intent": result.get("intent")}
    q = result.get("quiz_data")
    if q and q.get("questions"):
        qid = uuid.uuid4().hex
        _keep_quiz(qid, {"module_id": mid, "user_id": uid, **q})
        out["quiz"] = _public_quiz(qid, q)
    return out


@api
async def report(request: Request):
    from agents.feedback_agent import generate_progress_report
    uid, mid = _uid(request), request.path_params["mid"]
    _module_or_404(mid, uid)
    if not plans.ai_allowed(request.state.user):        # Free: a plain summary, no AI
        p = get_learner_profile(uid, mid) or {}
        done, weak = p.get("completed_topics", []), p.get("weak_topics", [])
        total = len(get_module_topics(mid))
        lines = [f"**Progress:** {len(done)} of {total} topics passed." if total else "**Progress:** no topics yet."]
        if done:
            lines.append("**Passed:** " + ", ".join(done[:10]))
        if weak:
            lines.append("**Worth another look:** " + ", ".join(weak[:10]))
        lines.append("Keep going: take a lesson on the next topic, then its quiz.")
        return {"report": "\n\n".join(lines)}
    _need_ai(request)
    text = await _ai(request, "report", generate_progress_report, uid, mid)
    return {"report": text}


# ---------------------------------------------------------------- study planner (agent)
def _module_topic_names(mid):
    return [t["topic"] for t in get_module_topics(mid)]


@api
async def plan_preview(request: Request):
    d = await _json(request)
    uid, mid = _uid(request), d.get("module_id")
    topics, done = [], []
    if mid:
        _module_or_404(mid, uid)
        topics = _module_topic_names(mid)
        done = (get_learner_profile(uid, mid) or {}).get("completed_topics", [])
    p = await run_in_threadpool(planner.recommend, d.get("answers") or {}, topics, request.state.user, TEACHERS,
                                d.get("today"), done)
    return {"plan": {**p, "best_teacher_info": TEACHERS.get(p["best_teacher"]), "teacher_info": TEACHERS.get(p["teacher"])},
            "modes": {k: {f: v[f] for f in ("name", "blurb", "minutes")} for k, v in planner.MODES.items()}}


@api
async def module_plan(request: Request):
    uid, mid = _uid(request), request.path_params["mid"]
    m = _module_or_404(mid, uid)
    user = request.state.user
    if request.method == "DELETE":
        extras.delete_plan(mid)
        return {"module": _module_detail(mid, uid)}
    d = await _json(request)
    done = (get_learner_profile(uid, mid) or {}).get("completed_topics", [])
    p = await run_in_threadpool(planner.recommend, d.get("answers") or {}, _module_topic_names(mid), user, TEACHERS,
                                d.get("today"), done)
    old = extras.get_plan(mid) or {}
    p["scores"] = old.get("scores", [])
    if d.get("mode") in planner.MODES:                 # learner chose a different lesson depth
        p["mode"] = d["mode"]
        p["mode_info"] = {k: v for k, v in planner.MODES[d["mode"]].items() if k != "max_tokens"}
    tid = d.get("teacher") if d.get("teacher") in TEACHERS else p["teacher"]
    if not plans.teacher_allowed(user, tid):
        tid = p["teacher"]
    p["teacher"] = tid
    extras.save_plan(uid, mid, p)
    if tid != m.get("teacher_id"):
        update_module(mid, teacher_id=tid)
    level = p["answers"]["level"]
    set_student_level(uid, level)
    return {"module": _module_detail(mid, uid)}


@api
async def plan_tip(request: Request):
    uid, mid, tip_id = _uid(request), request.path_params["mid"], request.path_params["tid"]
    _module_or_404(mid, uid)
    plan = extras.get_plan(mid)
    if not plan:
        raise ApiError("No plan for this module.", 404)
    action = (await _json(request)).get("action")
    tip = next((t for t in plan.get("tips", []) if t["id"] == tip_id), None)
    if not tip:
        raise ApiError("That suggestion is no longer available.", 404)
    tip["done"] = True
    if action == "apply":
        a = tip.get("apply", {})
        if a.get("level"):                               # re-plan with the new level
            answers = {**plan["answers"], "level": a["level"]}
            done = (get_learner_profile(uid, mid) or {}).get("completed_topics", [])
            new = planner.recommend(answers, _module_topic_names(mid), request.state.user, TEACHERS, None, done)
            new["scores"] = plan.get("scores", [])
            plan = new
        if a.get("mode") in planner.MODES:
            plan["mode"] = a["mode"]
            plan["mode_info"] = {k: v for k, v in planner.MODES[a["mode"]].items() if k != "max_tokens"}
        if a.get("teacher") in TEACHERS and plans.teacher_allowed(request.state.user, a["teacher"]):
            plan["teacher"] = a["teacher"]
            update_module(mid, teacher_id=a["teacher"])
    extras.save_plan(uid, mid, plan)
    return {"module": _module_detail(mid, uid)}


# ---------------------------------------------------------------- plans & requests
PAYMENT_INSTRUCTIONS = os.environ.get("PAYMENT_INSTRUCTIONS", "")
PAYMENT_LINK = os.environ.get("PAYMENT_LINK", "")


@api
async def plans_info(request: Request):
    user = request.state.user
    if request.method == "GET":
        return {"plans": plans.public_plans(), "current": user.get("plan") or "free", "is_admin": user["is_admin"],
                "period": user.get("billing_period", "monthly"),
                "pending": upgrades.pending_for(user["user_id"]),
                "payment": {"instructions": PAYMENT_INSTRUCTIONS, "link": PAYMENT_LINK,
                            "online": {f"{k}:{p}": payments.available(k, p) for k in ("plus", "pro", "premium")
                                       for p in ("monthly", "yearly")},
                            "portal": user.get("pay_portal_url")}}
    if request.method == "DELETE":
        p = upgrades.pending_for(user["user_id"])
        if p:
            upgrades.resolve(p["id"], "cancelled")
        return {"pending": None}
    d = await _json(request)
    plan = d.get("plan")
    if plan not in plans.PUBLIC_PLANS:
        raise ApiError("Pick a plan.")
    if plan == (user.get("plan") or "free"):
        raise ApiError("You're already on that plan.")
    period = "yearly" if d.get("period") == "yearly" else "monthly"
    req = upgrades.create(user["user_id"], plan, _text(d.get("note"), 1000, "That note"), period)
    print(f"[plans] {user['email']} asked for {plan} ({period})", flush=True)
    return {"pending": req}


@api
async def plans_checkout(request: Request):
    d = await _json(request)
    plan, period = d.get("plan"), ("yearly" if d.get("period") == "yearly" else "monthly")
    if plan not in ("plus", "pro", "premium"):
        raise ApiError("Pick a plan.")
    url = await run_in_threadpool(payments.checkout_url, request.state.user, plan, period, _base_url(request))
    return {"url": url}


async def payments_webhook(request: Request):
    body = await request.body()
    try:
        event = payments.verify(body, request.headers.get("x-signature", ""))
    except PaymentError as e:
        print(f"[payments] webhook rejected: {e}", flush=True)
        return JSONResponse({"error": str(e)}, status_code=400)
    try:
        result = await run_in_threadpool(payments.handle, event)
    except Exception:
        traceback.print_exc()
        return JSONResponse({"error": "handler failed"}, status_code=500)
    return JSONResponse({"ok": True, "result": result})


# ---------------------------------------------------------------- feedback, health, client errors
@api
async def feedback(request: Request):
    d = await _json(request)
    msg = _text(d.get("message"), 4000, "That message")
    if len(msg) < 3:
        raise ApiError("Write a few words first.")
    if _rate_limited("fb:" + _uid(request), limit=10, window=3600):
        raise ApiError("Thanks! That's plenty for now.", 429)
    _record_failure("fb:" + _uid(request))
    extras.add_feedback(_uid(request), msg, str(d.get("page", ""))[:200])
    print(f"[feedback] {request.state.user['user_id']}: {msg[:120]!r}", flush=True)
    return {"ok": True}


async def health(request: Request):
    try:
        await run_in_threadpool(accounts.count_users)
        # Fail loudly, not open: on Postgres, row-level security must be active unless deliberately switched off.
        rls_expected = USE_POSTGRES and os.environ.get("DB_ROW_SECURITY", "on").lower() != "off"
        if rls_expected and not db.rls_active():
            return JSONResponse({"ok": False, "db": "ok", "row_security": "off"}, status_code=503)
        return JSONResponse({"ok": True, "db": "ok", "ai": llm.ai_ready(),
                             "row_security": "on" if db.rls_active() else "n/a"})
    except Exception as e:
        print(f"[health] {type(e).__name__}: {str(e)[:200]}", flush=True)
        return JSONResponse({"ok": False, "db": "error"}, status_code=503)


async def client_error(request: Request):
    ip = request.client.host if request.client else "?"
    if not _rate_limited("cerr:" + ip, limit=20, window=3600):
        _record_failure("cerr:" + ip)
        d = await _json(request)
        print(f"[client-error] {str(d.get('message', ''))[:300]!r} @ {str(d.get('page', ''))[:120]!r} "
              f"{str(d.get('stack', ''))[:500]!r}", flush=True)
    return JSONResponse({"ok": True})


# ---------------------------------------------------------------- usage & admin
@api
async def my_usage(request: Request):
    return {"usage": plans.summary(request.state.user)}


@admin_api
async def admin_users(request: Request):
    month = usage.all_users_month()
    users = []
    for u in accounts.list_users():
        m = month.get(u["user_id"], {})
        users.append({**u, "month_cost": m.get("cost", 0.0), "month_tokens": m.get("tokens", 0),
                      "lessons": m.get("lessons", 0), "quizzes": m.get("quizzes", 0), "chats": m.get("chats", 0),
                      "allowance": plans.allowance(u), "modules": len(list_modules(owner_id=u["user_id"]))})
    return {"users": users, "plans": {k: {"name": v["name"], "monthly_usd": v["monthly_usd"], "price": v["price"]}
                                      for k, v in plans.PLANS.items()},
            "today_spend": round(usage.today_spend_all(), 4), "daily_budget": plans.DAILY_BUDGET_USD,
            "month_spend": round(sum(m.get("cost", 0) for m in month.values()), 4), "signup": _signup_mode(),
            "funnel": extras.funnel(), "feedback": extras.list_feedback(30), "audit": audit.recent(50),
            "keys": {"email": emailer.enabled(), "payments": payments.enabled(), "sentry": bool(os.environ.get("SENTRY_DSN")),
                     "analytics": bool(SITE["plausible"]), "public_url": PUBLIC_URL or None},
            "requests": [{**r, "user": next(({"name": u["name"], "email": u["email"], "plan": u["plan"]}
                                             for u in users if u["user_id"] == r["user_id"]), None)}
                         for r in upgrades.list_pending()]}


@admin_api
async def admin_user(request: Request):
    d = await _json(request)
    plan = d.get("plan")
    if plan not in plans.PLANS:
        raise ApiError("Unknown plan.")
    if not accounts.get_user(request.path_params["uid"]):
        raise ApiError("User not found.", 404)
    before = accounts.get_user(request.path_params["uid"])["plan"]
    accounts.set_plan(request.path_params["uid"], plan)
    _audit(request, "change_plan", request.path_params["uid"], before=before, after=plan)
    p = upgrades.pending_for(request.path_params["uid"])
    if p and p["plan"] == plan:
        upgrades.resolve(p["id"], "activated")
    return {"ok": True}


@admin_api
async def admin_reset_link(request: Request):
    u = accounts.get_user(request.path_params["uid"])
    if not u:
        raise ApiError("User not found.", 404)
    _audit(request, "create_reset_link", u["user_id"], email=u["email"])
    return {"link": f"{_base_url(request)}/#/reset?token={accounts.create_token(u['user_id'], 'reset')}",
            "expires_hours": accounts.TOKEN_HOURS["reset"]}


@admin_api
async def admin_feedback(request: Request):
    done = bool((await _json(request)).get("done", True))
    extras.mark_feedback(request.path_params["fid"], done)
    _audit(request, "mark_feedback", request.path_params["fid"], done=done)
    return {"ok": True}


@admin_api
async def admin_request(request: Request):
    r = upgrades.get(request.path_params["rid"])
    if not r or r["status"] != "pending":
        raise ApiError("That request is no longer open.", 404)
    action = (await _json(request)).get("action")
    if action == "activate":
        accounts.set_plan(r["user_id"], r["plan"])
        upgrades.resolve(r["id"], "activated")
    elif action == "dismiss":
        upgrades.resolve(r["id"], "dismissed")
    else:
        raise ApiError("Unknown action.")
    _audit(request, f"request_{action}", r["user_id"], plan=r["plan"], request_id=r["id"])
    return {"ok": True}


# ---------------------------------------------------------------- front end
async def spa(request: Request):
    index = os.path.join(DIST, "index.html")
    if os.path.exists(index):
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    return Response("Front end not built. Run: node frontend/build.mjs", status_code=503)


@contextlib.asynccontextmanager
async def lifespan(app):
    init_db()
    print(f"EduAgent ready · storage={'Postgres' if USE_POSTGRES else 'SQLite'} · "
          f"AI={llm.PROVIDER if llm.ai_ready() else 'NOT SET'} · accounts={accounts.count_users()} · "
          f"row security={'on' if db.rls_active() else 'off'} · captcha={'on' if captcha_on() else 'off'} · "
          f"signups={_signup_mode()} · daily cap=${plans.DAILY_BUDGET_USD:g} · "
          f"plans: " + ", ".join(f"{plans.PLANS[k]['name']} {plans.PLANS[k]['price']} (AI ${plans.PLANS[k]['monthly_usd']:g})"
                                 for k in plans.PUBLIC_PLANS) +
          f" · free AI trial={plans.FREE_AI_TRIAL} · email={'on' if emailer.enabled() else 'off'} · "
          f"payments={'on' if payments.enabled() else 'manual'} · sentry={'on' if os.environ.get('SENTRY_DSN') else 'off'}",
          flush=True)
    # Locked-out owner: set ADMIN_RECOVERY=1 in Railway, read the one-time link from the deploy log, then remove it.
    if os.environ.get("ADMIN_RECOVERY") == "1":
        base = os.environ.get("PUBLIC_URL", "").rstrip("/") or f"https://{os.environ.get('RAILWAY_PUBLIC_DOMAIN', 'localhost:8000')}"
        for u in [u for u in accounts.list_users() if u["is_admin"]]:
            tok = accounts.create_token(u["user_id"], "reset")
            print(f"[recovery] one-time password reset for admin {u['email']} (valid 2 hours): {base}/#/reset?token={tok}", flush=True)
    yield


M = "/api/modules/{mid}"
routes = [
    Route("/api/session", session),
    Route("/api/auth/signup", signup, methods=["POST"]),
    Route("/api/auth/login", login, methods=["POST"]),
    Route("/api/auth/logout", logout, methods=["POST"]),
    Route("/api/auth/forgot", forgot, methods=["POST"]),
    Route("/api/auth/reset", reset_password, methods=["POST"]),
    Route("/api/auth/verify", verify_email, methods=["POST"]),
    Route("/api/auth/resend", resend_verify, methods=["POST"]),
    Route("/api/health", health),
    Route("/api/client-error", client_error, methods=["POST"]),
    Route("/api/feedback", feedback, methods=["POST"]),
    Route("/api/plans/checkout", plans_checkout, methods=["POST"]),
    Route("/api/payments/webhook", payments_webhook, methods=["POST"]),
    Route("/api/admin/users/{uid}/reset-link", admin_reset_link, methods=["POST"]),
    Route("/api/admin/feedback/{fid}", admin_feedback, methods=["POST"]),
    Route("/api/me", me, methods=["GET", "PATCH", "DELETE"]),
    Route("/api/teachers", teachers),
    Route("/api/usage", my_usage),
    Route("/api/admin/users", admin_users),
    Route("/api/admin/users/{uid}", admin_user, methods=["PATCH"]),
    Route("/api/admin/requests/{rid}", admin_request, methods=["POST"]),
    Route("/api/plans", plans_info, methods=["GET", "POST", "DELETE"]),
    Route("/api/planner/preview", plan_preview, methods=["POST"]),
    Route("/api/modules/{mid}/plan", module_plan, methods=["PUT", "DELETE"]),
    Route("/api/modules/{mid}/plan/tips/{tid}", plan_tip, methods=["POST"]),
    Route("/api/modules", modules, methods=["GET", "POST"]),
    Route(M, module, methods=["GET", "PATCH", "DELETE"]),
    Route(M + "/topics", topics, methods=["PUT"]),
    Route(M + "/topics/draft", draft_topics, methods=["POST"]),
    Route(M + "/notes", upload_notes, methods=["POST"]),
    Route(M + "/notes/text", paste_notes, methods=["POST"]),
    Route(M + "/notes/link", link_notes, methods=["POST"]),
    Route(M + "/notes/{fname:path}", delete_note, methods=["DELETE"]),
    Route(M + "/lesson", lesson, methods=["POST"]),
    Route(M + "/lesson/ask", lesson_ask, methods=["POST"]),
    Route(M + "/quiz", quiz, methods=["POST"]),
    Route(M + "/quiz/{qid}/submit", quiz_submit, methods=["POST"]),
    Route(M + "/chat", chat, methods=["POST"]),
    Route(M + "/report", report, methods=["GET"]),
]
for _name, _type in (("manifest.webmanifest", "application/manifest+json"), ("sw.js", "text/javascript")):
    def _static(request, _n=_name, _t=_type):
        path = os.path.join(DIST, _n)
        return FileResponse(path, media_type=_t, headers={"Cache-Control": "no-cache"}) if os.path.exists(path) \
            else Response(status_code=404)
    routes.append(Route("/" + _name, _static))
if os.path.isdir(os.path.join(DIST, "teachers")):
    routes.append(Mount("/teachers", StaticFiles(directory=os.path.join(DIST, "teachers")), name="teachers"))
if os.path.isdir(os.path.join(DIST, "icons")):
    routes.append(Mount("/icons", StaticFiles(directory=os.path.join(DIST, "icons")), name="icons"))
if os.path.isdir(os.path.join(DIST, "assets")):
    routes.append(Mount("/assets", StaticFiles(directory=os.path.join(DIST, "assets")), name="assets"))
routes.append(Route("/api/{path:path}", no_such_api, methods=["GET", "POST", "PUT", "PATCH", "DELETE"]))
routes.append(Route("/{path:path}", spa))

app = Starlette(debug=False, routes=routes, lifespan=lifespan, middleware=[Middleware(Guard)])   # never show tracebacks to visitors
