"""
EduAgent web server (Starlette).

  /api/...   JSON API used by the React front end (see frontend/src)
  /          the built front end (frontend/dist)

Every /api endpoint except auth and session requires a logged-in user, and every
module endpoint checks that the module belongs to that user.

Run locally:   uvicorn server:app --reload --port 8000
"""
import os
import contextlib
import hmac
import time
import uuid
import traceback
from collections import defaultdict, deque
from dotenv import load_dotenv

load_dotenv()

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, FileResponse, Response
from starlette.routing import Route, Mount
from starlette.staticfiles import StaticFiles

import llm
from teachers import TEACHERS, DEFAULT_TEACHER
from memory.long_term_db import (
    init_db, get_or_create_student, set_student_level, get_student, set_student_quiz_length,
    list_modules, get_module, create_module, update_module, delete_module, get_module_topics, set_module_topics,
    get_learner_profile, set_active_module, save_session, USE_POSTGRES,
)
from memory import accounts, usage, upgrades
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
        return data if isinstance(data, dict) else {}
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
    q, now = _attempts[key], time.time()
    while q and now - q[0] > window:
        q.popleft()
    return len(q) >= limit


def _record_failure(key: str):
    _attempts[key].append(time.time())


def _set_session_cookie(request: Request, resp: Response, token: str):
    secure = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    resp.set_cookie(COOKIE, token, max_age=60 * 60 * 24 * accounts.SESSION_DAYS,
                    httponly=True, samesite="lax", secure=secure)


def api(fn):
    """Wrap an endpoint: require login, handle errors, return JSON. The user is in request.state.user."""
    async def endpoint(request: Request):
        user = await run_in_threadpool(_current_user, request)
        if not user:
            return JSONResponse({"error": "Please log in."}, status_code=401)
        request.state.user = user
        try:
            result = await fn(request)
            return result if isinstance(result, Response) else JSONResponse(result)
        except (ApiError, AccountError) as e:
            return JSONResponse({"error": str(e)}, status_code=getattr(e, "status", 400))
        except LimitReached as e:
            return JSONResponse({"error": str(e), "limit": e.code}, status_code=402)
        except Exception as e:
            traceback.print_exc()
            return JSONResponse({"error": f"Something went wrong: {e}"}, status_code=500)
    return endpoint


def _uid(request: Request) -> str:
    return request.state.user["user_id"]


def _need_ai(request: Request = None, enforce: bool = True):
    """AI must be configured; if enforce, the user must also have allowance left (raises LimitReached)."""
    if not llm.ai_ready():
        raise ApiError("No AI key is set. Add ANTHROPIC_API_KEY in Railway → tutor → Variables.", 503)
    if enforce and request is not None:
        plans.check(request.state.user)


async def _ai(request: Request, feature: str, fn, *args):
    """Run an AI-using function in a worker thread, billing every model call to this user and feature."""
    return await run_in_threadpool(llm.tracked, _uid(request), feature, fn, *args)


def _module_or_404(module_id: str, user_id: str) -> dict:
    m = get_module(module_id)
    if not m or m.get("owner_id") != user_id:   # someone else's module looks exactly like a missing one
        raise ApiError("Module not found.", 404)
    return m


def _teacher(tid):
    t = TEACHERS.get(tid) or TEACHERS[DEFAULT_TEACHER]
    return {"id": tid if tid in TEACHERS else DEFAULT_TEACHER, "name": t["name"], "emoji": t["emoji"],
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
            "recent_quizzes": prof.get("recent_quiz_attempts", [])}


def _me(user: dict) -> dict:
    st = get_student(user["user_id"]) or {}
    return {"id": user["user_id"], "name": user["name"], "email": user["email"], "plan": user["plan"],
            "is_admin": user["is_admin"], "level": st.get("level", "beginner"), "quiz_length": st.get("quiz_length", 5),
            "usage": plans.summary(user), "ai": plans.ai_allowed(user),
            "pending_request": upgrades.pending_for(user["user_id"])}


# ---------------------------------------------------------------- session & accounts
async def session(request: Request):
    user = await run_in_threadpool(_current_user, request)
    return JSONResponse({
        "user": _me(user) if user else None,
        "signup": _signup_mode(),
        "ai_ready": llm.ai_ready(), "provider": llm.PROVIDER,
        "storage": "postgres" if USE_POSTGRES else "sqlite",
    })


async def signup(request: Request):
    d = await _json(request)
    ip = request.client.host if request.client else "?"
    if _rate_limited("signup:" + ip, limit=10, window=3600):
        return JSONResponse({"error": "Too many attempts. Try again later."}, status_code=429)
    mode = _signup_mode()
    if mode == "closed":
        return JSONResponse({"error": "Sign-ups are closed right now."}, status_code=403)
    if mode == "code" and not hmac.compare_digest(str(d.get("invite_code", "")).strip(), SIGNUP_CODE):
        _record_failure("signup:" + ip)
        return JSONResponse({"error": "That invite code isn't right."}, status_code=403)
    try:
        user = await run_in_threadpool(accounts.create_user, d.get("name"), d.get("email"), d.get("password", ""))
    except AccountError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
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
        if not accounts.authenticate(user["email"], str(d.get("password", ""))):
            raise ApiError("Enter your password to delete your account.", 403)
        await run_in_threadpool(accounts.delete_user, uid)
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(COOKIE)
        return resp
    if request.method == "PATCH":
        d = await _json(request)
        if d.get("name") and d["name"].strip() != user["name"]:
            accounts.rename_user(uid, d["name"])
        if d.get("level") in ("beginner", "intermediate", "advanced"):
            set_student_level(uid, d["level"])
        if "quiz_length" in d:
            set_student_quiz_length(uid, int(d["quiz_length"]))
        if d.get("new_password"):
            accounts.change_password(uid, d.get("current_password", ""), d["new_password"])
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
    name = str(d.get("name", "")).strip()
    if not name:
        raise ApiError("Give the module a name.")
    teacher_id = d.get("teacher_id") if d.get("teacher_id") in TEACHERS else DEFAULT_TEACHER
    _check_teacher(request.state.user, teacher_id)
    mid = create_module(name, str(d.get("description", "")), parse_topics_text(d.get("topics_text", "")),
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
        return {"ok": True}
    d = await _json(request)
    tid = d.get("teacher_id")
    if tid in TEACHERS:
        _check_teacher(request.state.user, tid, (get_module(mid) or {}).get("teacher_id"))
    update_module(mid, d.get("name"), d.get("description"), tid if tid in TEACHERS else None)
    return {"module": _module_detail(mid, uid)}


@api
async def topics(request: Request):
    uid, mid = _uid(request), request.path_params["mid"]
    _module_or_404(mid, uid)
    d = await _json(request)
    set_module_topics(mid, parse_topics_text(d.get("text", "")))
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
    try:
        return await run_in_threadpool(rebuild_module_index, mid)
    except Exception as e:
        traceback.print_exc()
        raise ApiError(f"Notes saved, but indexing failed: {e}", 500)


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
        if ext in IMAGE_TYPES:
            if not plans.ai_allowed(request.state.user):
                problems.append(f"{name}: reading photos uses AI (Plus and above). Upload a PDF, Word or text file instead.")
                continue
            try:
                _need_ai(request)
                text = await _ai(request, "photo", photo_to_markdown, data, ext)
                saved.append(save_pasted_notes(mid, f"photo {os.path.splitext(name)[0]}", text))
            except Exception as e:
                problems.append(f"{name}: {e}")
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
    text = str(d.get("text", "")).strip()
    if not text:
        raise ApiError("Paste some text first.")
    fname = save_pasted_notes(mid, str(d.get("title") or "my notes"), text)
    chunks = await _reindex(mid)
    return {"saved": [fname], "chunks": chunks, "module": _module_detail(mid, uid)}


@api
async def link_notes(request: Request):
    from agents.ingest import link_to_notes
    uid, mid = _uid(request), request.path_params["mid"]
    _module_or_404(mid, uid)
    d = await _json(request)
    try:
        title, text, kind = await run_in_threadpool(link_to_notes, str(d.get("url", "")))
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
    topic, req = str(d.get("topic", "")).strip(), str(d.get("request", "")).strip()
    if not topic and not req:
        raise ApiError("What should the lesson be about?")
    user = request.state.user
    if not plans.ai_allowed(user):                       # Free: teach from the documents, no AI
        from agents.doc_teacher import doc_lesson, has_documents
        if not await run_in_threadpool(has_documents, mid):
            raise LimitReached("On the Free plan I teach from your own documents. Add notes in the Material tab "
                               "first, or upgrade for AI teachers who can teach any topic.", "no_notes")
        try:
            lesson_data = await run_in_threadpool(doc_lesson, mid, topic or req, uid)
        except ValueError as e:
            raise ApiError(str(e))
        save_session(uid, mid, lesson_data["topic"], f"Notes lesson: {lesson_data['title']}")
        return {"lesson": lesson_data}
    tid = m.get("teacher_id") or DEFAULT_TEACHER
    if not plans.teacher_allowed(user, tid):
        raise LimitReached(f"{TEACHERS[tid]['name']} teaches on the {plans.cheapest_plan_for(tid)} plan and above. "
                           f"Switch this module to Mia in Settings, or upgrade.", "teacher")
    _need_ai(request)
    lesson_data = await _ai(request, "lesson", build_lesson, mid, topic, uid, req)
    save_session(uid, mid, lesson_data["topic"], f"Blackboard lesson: {lesson_data['title']}")
    return {"lesson": lesson_data}


@api
async def lesson_ask(request: Request):
    from agents.lesson_agent import answer_in_lesson
    uid, mid = _uid(request), request.path_params["mid"]
    _module_or_404(mid, uid)
    d = await _json(request)
    q = str(d.get("question", "")).strip()
    if not q:
        raise ApiError("Type your question.")
    _need_ai(request)
    steps = await _ai(request, "lesson_ask", answer_in_lesson, mid, str(d.get("title", "")), d.get("steps", []) or [], q)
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
    topic = str(d.get("topic", "")).strip()
    if not topic:
        raise ApiError("Pick a topic to be quizzed on.")
    n = int(d.get("count") or (get_student(uid) or {}).get("quiz_length", 5))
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
        _quizzes[qid] = {"module_id": mid, "user_id": uid, **q}
        return {"quiz": _public_quiz(qid, q)}
    _need_ai(request)
    q = await _ai(request, "quiz", generate_quiz, topic, get_learner_profile(uid, mid) or {}, mid, max(3, min(n, 10)))
    if not q.get("questions"):
        raise ApiError("Couldn't write a quiz just now. Try again.", 502)
    qid = uuid.uuid4().hex
    _quizzes[qid] = {"module_id": mid, "user_id": uid, **q}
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
    return {"result": r, "module": _module_detail(mid, uid)}


# ---------------------------------------------------------------- chat & progress
@api
async def chat(request: Request):
    uid, mid = _uid(request), request.path_params["mid"]
    _module_or_404(mid, uid)
    d = await _json(request)
    message = str(d.get("message", "")).strip()
    if not message:
        raise ApiError("Type a message.")
    _need_ai(request)
    history = d.get("history") or []
    hist = "\n".join(f"{h.get('role', 'user')}: {str(h.get('content', ''))[:1500]}" for h in history[-10:])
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
        _quizzes[qid] = {"module_id": mid, "user_id": uid, **q}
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


# ---------------------------------------------------------------- plans & requests
PAYMENT_INSTRUCTIONS = os.environ.get("PAYMENT_INSTRUCTIONS", "")
PAYMENT_LINK = os.environ.get("PAYMENT_LINK", "")


@api
async def plans_info(request: Request):
    user = request.state.user
    if request.method == "GET":
        return {"plans": plans.public_plans(), "current": user.get("plan") or "free", "is_admin": user["is_admin"],
                "pending": upgrades.pending_for(user["user_id"]),
                "payment": {"instructions": PAYMENT_INSTRUCTIONS, "link": PAYMENT_LINK}}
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
    req = upgrades.create(user["user_id"], plan, str(d.get("note") or ""))
    print(f"[plans] {user['email']} asked for {plan}", flush=True)
    return {"pending": req}


# ---------------------------------------------------------------- usage & admin
@api
async def my_usage(request: Request):
    return {"usage": plans.summary(request.state.user)}


def _require_admin(request: Request):
    if not request.state.user.get("is_admin"):
        raise ApiError("Admins only.", 403)


@api
async def admin_users(request: Request):
    _require_admin(request)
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
            "requests": [{**r, "user": next(({"name": u["name"], "email": u["email"], "plan": u["plan"]}
                                             for u in users if u["user_id"] == r["user_id"]), None)}
                         for r in upgrades.list_pending()]}


@api
async def admin_user(request: Request):
    _require_admin(request)
    d = await _json(request)
    plan = d.get("plan")
    if plan not in plans.PLANS:
        raise ApiError("Unknown plan.")
    if not accounts.get_user(request.path_params["uid"]):
        raise ApiError("User not found.", 404)
    accounts.set_plan(request.path_params["uid"], plan)
    p = upgrades.pending_for(request.path_params["uid"])
    if p and p["plan"] == plan:
        upgrades.resolve(p["id"], "activated")
    return {"ok": True}


@api
async def admin_request(request: Request):
    _require_admin(request)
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
          f"signups={_signup_mode()} · daily cap=${plans.DAILY_BUDGET_USD:g} · "
          f"plans: " + ", ".join(f"{plans.PLANS[k]['name']} {plans.PLANS[k]['price']} (AI ${plans.PLANS[k]['monthly_usd']:g})"
                                 for k in plans.PUBLIC_PLANS), flush=True)
    yield


M = "/api/modules/{mid}"
routes = [
    Route("/api/session", session),
    Route("/api/auth/signup", signup, methods=["POST"]),
    Route("/api/auth/login", login, methods=["POST"]),
    Route("/api/auth/logout", logout, methods=["POST"]),
    Route("/api/me", me, methods=["GET", "PATCH", "DELETE"]),
    Route("/api/teachers", teachers),
    Route("/api/usage", my_usage),
    Route("/api/admin/users", admin_users),
    Route("/api/admin/users/{uid}", admin_user, methods=["PATCH"]),
    Route("/api/admin/requests/{rid}", admin_request, methods=["POST"]),
    Route("/api/plans", plans_info, methods=["GET", "POST", "DELETE"]),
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
if os.path.isdir(os.path.join(DIST, "assets")):
    routes.append(Mount("/assets", StaticFiles(directory=os.path.join(DIST, "assets")), name="assets"))
routes.append(Route("/{path:path}", spa))

app = Starlette(routes=routes, lifespan=lifespan)
