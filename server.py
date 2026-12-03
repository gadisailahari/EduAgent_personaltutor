"""
EduAgent web server (Starlette).

  /api/...   JSON API used by the React front end (see frontend/src)
  /          the built front end (frontend/dist)

Run locally:   uvicorn server:app --reload --port 8000
"""
import os
import contextlib
import hmac
import hashlib
import json
import time
import uuid
import traceback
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
    init_db, get_tutor_settings, set_tutor_setting, get_or_create_student, set_student_level, rename_student,
    list_modules, get_module, create_module, update_module, delete_module, get_module_topics, set_module_topics,
    get_learner_profile, set_active_module, save_session, USE_POSTGRES,
)
from course_map import get_course_summary
from agents.module_builder import (
    save_note_files, save_pasted_notes, list_note_files, delete_note_file, rebuild_module_index,
    notes_excerpt, parse_topics_text, topics_to_text, generate_roadmap,
)

ROOT = os.path.dirname(os.path.abspath(__file__))
DIST = os.path.join(ROOT, "frontend", "dist")
STUDENT = "me"                      # single learner per deployment
APP_PASSWORD = os.environ.get("APP_PASSWORD", "")
COOKIE = "eduagent_session"
NOTE_EXTS = (".pdf", ".docx", ".md", ".txt")
MAX_UPLOAD = 25 * 1024 * 1024       # 25 MB per file

_quizzes = {}                       # quiz_id -> quiz (kept in memory until submitted)


# ---------------------------------------------------------------- helpers
class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _token() -> str:
    return hmac.new(APP_PASSWORD.encode(), b"eduagent-session-v1", hashlib.sha256).hexdigest()


def _authed(request: Request) -> bool:
    return not APP_PASSWORD or hmac.compare_digest(request.cookies.get(COOKIE, ""), _token())


async def _json(request: Request) -> dict:
    try:
        data = await request.json()
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def api(fn):
    """Wrap an endpoint: auth check, error handling, JSON response."""
    async def endpoint(request: Request):
        if not _authed(request):
            return JSONResponse({"error": "Please sign in."}, status_code=401)
        try:
            result = await fn(request)
            return result if isinstance(result, Response) else JSONResponse(result)
        except ApiError as e:
            return JSONResponse({"error": str(e)}, status_code=e.status)
        except Exception as e:
            traceback.print_exc()
            return JSONResponse({"error": f"Something went wrong: {e}"}, status_code=500)
    return endpoint


def _need_ai():
    if not llm.ai_ready():
        raise ApiError("No AI key is set. Add ANTHROPIC_API_KEY in Railway → tutor → Variables.", 503)


def _module_or_404(module_id: str) -> dict:
    m = get_module(module_id)
    if not m:
        raise ApiError("Module not found.", 404)
    return m


def _teacher(tid):
    t = TEACHERS.get(tid) or TEACHERS[DEFAULT_TEACHER]
    return {"id": tid if tid in TEACHERS else DEFAULT_TEACHER, "name": t["name"], "emoji": t["emoji"],
            "tagline": t["tagline"]}


def _module_card(m: dict) -> dict:
    prof = get_learner_profile(STUDENT, m["module_id"]) or {}
    s = get_course_summary(m["module_id"], prof.get("completed_topics", []), prof.get("weak_topics", []))
    return {"id": m["module_id"], "name": m["name"], "description": m["description"],
            "teacher": _teacher(m["teacher_id"]), "topics": s["total_topics"],
            "completion": s["completion_percent"], "next_topic": s["recommended_next_topic"],
            "notes": len(list_note_files(m["module_id"]))}


def _module_detail(module_id: str) -> dict:
    m = _module_or_404(module_id)
    prof = get_learner_profile(STUDENT, module_id) or {}
    done, weak = set(prof.get("completed_topics", [])), set(prof.get("weak_topics", []))
    s = get_course_summary(module_id, list(done), list(weak))
    topics = []
    for t in get_module_topics(module_id):
        status = ("passed" if t["topic"] in done else "review" if t["topic"] in weak
                  else "next" if t["topic"] == s["recommended_next_topic"] else "todo")
        topics.append({**t, "status": status})
    return {**_module_card(m), "topics_list": topics, "topics_text": topics_to_text(get_module_topics(module_id)),
            "notes_list": list_note_files(module_id), "weak": prof.get("weak_topics", []),
            "strong": prof.get("strong_topics", []), "last_topic": prof.get("last_topic"),
            "recent_quizzes": prof.get("recent_quiz_attempts", [])}


def _learner():
    name = get_tutor_settings().get("learner_name")
    if not name:
        return None
    prof = get_learner_profile(STUDENT) or {}
    return {"name": name, "level": prof.get("level", "beginner")}


# ---------------------------------------------------------------- session
async def session(request: Request):
    authed = _authed(request)
    return JSONResponse({
        "auth_required": bool(APP_PASSWORD), "authed": authed,
        "learner": _learner() if authed else None,
        "ai_ready": llm.ai_ready(), "provider": llm.PROVIDER,
        "storage": "postgres" if USE_POSTGRES else "sqlite",
    })


async def login(request: Request):
    data = await _json(request)
    if not APP_PASSWORD or hmac.compare_digest(str(data.get("password", "")), APP_PASSWORD):
        resp = JSONResponse({"ok": True})
        secure = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
        resp.set_cookie(COOKIE, _token() if APP_PASSWORD else "", max_age=60 * 60 * 24 * 60,
                        httponly=True, samesite="lax", secure=secure)
        return resp
    time.sleep(0.5)
    return JSONResponse({"error": "Wrong password."}, status_code=401)


async def logout(request: Request):
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE)
    return resp


@api
async def save_learner(request: Request):
    d = await _json(request)
    name = str(d.get("name", "")).strip()
    if not name:
        raise ApiError("Please enter your name.")
    get_or_create_student(STUDENT, name)
    rename_student(STUDENT, name)
    if d.get("level") in ("beginner", "intermediate", "advanced"):
        set_student_level(STUDENT, d["level"])
    set_tutor_setting("learner_name", name)
    return {"learner": _learner()}


@api
async def teachers(request: Request):
    return {"teachers": [{"id": k, **v} for k, v in TEACHERS.items()]}


# ---------------------------------------------------------------- modules
@api
async def modules(request: Request):
    if request.method == "GET":
        return {"modules": [_module_card(m) for m in list_modules()]}
    d = await _json(request)
    name = str(d.get("name", "")).strip()
    if not name:
        raise ApiError("Give the module a name.")
    teacher_id = d.get("teacher_id") if d.get("teacher_id") in TEACHERS else DEFAULT_TEACHER
    mid = create_module(name, str(d.get("description", "")), parse_topics_text(d.get("topics_text", "")),
                        teacher_id=teacher_id)
    get_or_create_student(STUDENT, get_tutor_settings().get("learner_name") or "Learner")
    set_active_module(STUDENT, mid)
    return {"module": _module_detail(mid)}


@api
async def module(request: Request):
    mid = request.path_params["mid"]
    _module_or_404(mid)
    if request.method == "GET":
        return {"module": _module_detail(mid)}
    if request.method == "DELETE":
        delete_module(mid)
        return {"ok": True}
    d = await _json(request)
    tid = d.get("teacher_id")
    update_module(mid, d.get("name"), d.get("description"), tid if tid in TEACHERS else None)
    return {"module": _module_detail(mid)}


@api
async def topics(request: Request):
    mid = request.path_params["mid"]
    _module_or_404(mid)
    d = await _json(request)
    set_module_topics(mid, parse_topics_text(d.get("text", "")))
    return {"module": _module_detail(mid)}


@api
async def draft_topics(request: Request):
    mid = request.path_params["mid"]
    m = _module_or_404(mid)
    _need_ai()
    roadmap = await run_in_threadpool(generate_roadmap, m["name"], m["description"], notes_excerpt(mid))
    if not roadmap:
        raise ApiError("Couldn't draft a roadmap. Try again or type topics yourself.")
    set_module_topics(mid, roadmap)
    return {"module": _module_detail(mid)}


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
    mid = request.path_params["mid"]
    _module_or_404(mid)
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
            try:
                _need_ai()
                text = await run_in_threadpool(photo_to_markdown, data, ext)
                saved.append(save_pasted_notes(mid, f"photo {os.path.splitext(name)[0]}", text))
            except Exception as e:
                problems.append(f"{name}: {e}")
        elif ext in NOTE_EXTS:
            saved += save_note_files(mid, [(name, data)])
        else:
            problems.append(f"{name}: unsupported type (use PDF, Word, Markdown, text or a photo)")
    chunks = await _reindex(mid) if saved else None
    return {"saved": saved, "problems": problems, "chunks": chunks, "module": _module_detail(mid)}


@api
async def paste_notes(request: Request):
    mid = request.path_params["mid"]
    _module_or_404(mid)
    d = await _json(request)
    text = str(d.get("text", "")).strip()
    if not text:
        raise ApiError("Paste some text first.")
    fname = save_pasted_notes(mid, str(d.get("title") or "my notes"), text)
    chunks = await _reindex(mid)
    return {"saved": [fname], "chunks": chunks, "module": _module_detail(mid)}


@api
async def link_notes(request: Request):
    from agents.ingest import link_to_notes
    mid = request.path_params["mid"]
    _module_or_404(mid)
    d = await _json(request)
    try:
        title, text, kind = await run_in_threadpool(link_to_notes, str(d.get("url", "")))
    except (ValueError, RuntimeError) as e:
        raise ApiError(str(e))
    fname = save_pasted_notes(mid, title, text)
    chunks = await _reindex(mid)
    return {"saved": [fname], "kind": kind, "chunks": chunks, "module": _module_detail(mid)}


@api
async def delete_note(request: Request):
    mid, fname = request.path_params["mid"], request.path_params["fname"]
    _module_or_404(mid)
    delete_note_file(mid, fname)
    await _reindex(mid)
    return {"module": _module_detail(mid)}


# ---------------------------------------------------------------- lessons
@api
async def lesson(request: Request):
    from agents.lesson_agent import build_lesson
    mid = request.path_params["mid"]
    _module_or_404(mid)
    _need_ai()
    d = await _json(request)
    topic, req = str(d.get("topic", "")).strip(), str(d.get("request", "")).strip()
    if not topic and not req:
        raise ApiError("What should the lesson be about?")
    lesson_data = await run_in_threadpool(build_lesson, mid, topic, STUDENT, req)
    save_session(STUDENT, mid, lesson_data["topic"], f"Whiteboard lesson: {lesson_data['title']}")
    return {"lesson": lesson_data}


@api
async def lesson_ask(request: Request):
    from agents.lesson_agent import answer_in_lesson
    mid = request.path_params["mid"]
    _module_or_404(mid)
    _need_ai()
    d = await _json(request)
    q = str(d.get("question", "")).strip()
    if not q:
        raise ApiError("Type your question.")
    steps = await run_in_threadpool(answer_in_lesson, mid, str(d.get("title", "")), d.get("steps", []) or [], q)
    return {"steps": steps}


# ---------------------------------------------------------------- quizzes
@api
async def quiz(request: Request):
    from agents.concept_quiz_agent import generate_quiz
    mid = request.path_params["mid"]
    _module_or_404(mid)
    _need_ai()
    d = await _json(request)
    topic = str(d.get("topic", "")).strip()
    if not topic:
        raise ApiError("Pick a topic to be quizzed on.")
    try:
        n = int(d.get("count") or get_tutor_settings().get("quiz_length", 5))
    except ValueError:
        n = 5
    q = await run_in_threadpool(generate_quiz, topic, get_learner_profile(STUDENT, mid) or {}, mid, max(3, min(n, 10)))
    if not q.get("questions"):
        raise ApiError("Couldn't write a quiz just now. Try again.", 502)
    qid = uuid.uuid4().hex
    _quizzes[qid] = {"module_id": mid, **q}
    return {"quiz": {"id": qid, "topic": q["topic"],
                     "questions": [{"question": x["question"], "options": x["options"]} for x in q["questions"]]}}


@api
async def quiz_submit(request: Request):
    from agents.feedback_agent import evaluate_quiz_results
    mid, qid = request.path_params["mid"], request.path_params["qid"]
    q = _quizzes.get(qid)
    if not q or q["module_id"] != mid:
        raise ApiError("This quiz has expired. Start a new one.", 404)
    d = await _json(request)
    answers = d.get("answers") or []
    if len(answers) != len(q["questions"]) or any(a is None for a in answers):
        raise ApiError("Answer every question first.")
    r = await run_in_threadpool(evaluate_quiz_results, STUDENT, mid, q["topic"], q["questions"], answers)
    for item, qq in zip(r["feedback_items"], q["questions"]):
        item["explanation"] = qq.get("explanation", "")
    _quizzes.pop(qid, None)
    return {"result": r, "module": _module_detail(mid)}


# ---------------------------------------------------------------- chat & progress
@api
async def chat(request: Request):
    mid = request.path_params["mid"]
    _module_or_404(mid)
    _need_ai()
    d = await _json(request)
    message = str(d.get("message", "")).strip()
    if not message:
        raise ApiError("Type a message.")
    history = d.get("history") or []
    hist = "\n".join(f"{h.get('role', 'user')}: {str(h.get('content', ''))[:1500]}" for h in history[-10:])
    from graph.workflow import build_workflow
    wf = request.app.state.workflow if hasattr(request.app.state, "workflow") else None
    if wf is None:
        wf = request.app.state.workflow = build_workflow()
    result = await run_in_threadpool(wf.invoke, {
        "student_id": STUDENT, "module_id": mid, "message": message, "chat_history": hist,
        "profile": get_learner_profile(STUDENT, mid) or {}})
    out = {"response": result.get("response") or "Sorry, I couldn't answer that.", "intent": result.get("intent")}
    q = result.get("quiz_data")
    if q and q.get("questions"):
        qid = uuid.uuid4().hex
        _quizzes[qid] = {"module_id": mid, **q}
        out["quiz"] = {"id": qid, "topic": q["topic"],
                       "questions": [{"question": x["question"], "options": x["options"]} for x in q["questions"]]}
    return out


@api
async def report(request: Request):
    from agents.feedback_agent import generate_progress_report
    mid = request.path_params["mid"]
    _module_or_404(mid)
    _need_ai()
    text = await run_in_threadpool(generate_progress_report, STUDENT, mid)
    return {"report": text}


@api
async def settings(request: Request):
    if request.method == "POST":
        d = await _json(request)
        if "quiz_length" in d:
            set_tutor_setting("quiz_length", str(max(3, min(int(d["quiz_length"]), 10))))
        if d.get("level") in ("beginner", "intermediate", "advanced"):
            set_student_level(STUDENT, d["level"])
    s = get_tutor_settings()
    return {"quiz_length": int(s.get("quiz_length", 5)), "learner": _learner()}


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
          f"AI={llm.PROVIDER if llm.ai_ready() else 'NOT SET'} · password={'on' if APP_PASSWORD else 'OFF'}", flush=True)
    yield


M = "/api/modules/{mid}"
routes = [
    Route("/api/session", session),
    Route("/api/login", login, methods=["POST"]),
    Route("/api/logout", logout, methods=["POST"]),
    Route("/api/learner", save_learner, methods=["POST"]),
    Route("/api/teachers", teachers),
    Route("/api/settings", settings, methods=["GET", "POST"]),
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
