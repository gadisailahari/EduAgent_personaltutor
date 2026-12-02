import os
import hmac
import time
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

from memory.long_term_db import (
    init_db, get_or_create_student, get_learner_profile, save_session, get_tutor_settings, set_tutor_setting,
    list_modules, get_module, create_module, update_module, delete_module, set_module_topics, get_module_topics,
    get_active_module, set_active_module, set_student_level, slugify, USE_POSTGRES,
)
from memory.short_term import ShortTermMemory
from course_map import get_course_summary
from agents.module_builder import (
    save_note_files, save_pasted_notes, list_note_files, delete_note_file, rebuild_module_index,
    notes_excerpt, parse_topics_text, topics_to_text, generate_roadmap,
)
from teachers import TEACHERS, DEFAULT_TEACHER, get_teacher, teacher_label

APP = "EduAgent"
STUDY, MODULES = "💬 Study", "🗂️ My modules"
LEVELS = ["beginner", "intermediate", "advanced"]
TEACHER_IDS = list(TEACHERS)

st.set_page_config(page_title=f"{APP} · Study Tutor", page_icon="🎓", layout="wide")
init_db()
settings = get_tutor_settings()
ss = st.session_state

# ---------------------------------------------------------------------- password
_pw = os.environ.get("APP_PASSWORD", "")
if _pw and not ss.get("unlocked"):
    st.title(f"🔒 {APP}")
    entered = st.text_input("Password", type="password")
    if entered:
        if hmac.compare_digest(entered, _pw):
            ss.unlocked = True
            st.rerun()
        st.error("Wrong password.")
    st.stop()

HAS_AI_KEY = bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("GROQ_API_KEY"))

ss.setdefault("student_id", None)
ss.setdefault("chats", {})        # module_id -> list of messages
ss.setdefault("memories", {})     # module_id -> ShortTermMemory
ss.setdefault("quiz", None)       # active quiz dict
ss.setdefault("view", STUDY)

if "workflow" not in ss:
    from graph.workflow import build_workflow
    ss.workflow = build_workflow()


def go(view):
    ss.view = view
    st.rerun()


def start_student(name: str, level: str = None):
    sid = slugify(name).replace("-", "_")
    get_or_create_student(sid, name.strip())
    if level:
        set_student_level(sid, level)
    set_tutor_setting("last_student", f"{sid}|{name.strip()}")
    ss.student_id = sid


def chat_for(module_id):
    ss.chats.setdefault(module_id, [])
    ss.memories.setdefault(module_id, ShortTermMemory(max_messages=10))
    return ss.chats[module_id], ss.memories[module_id]


def teacher_select(label, current=DEFAULT_TEACHER, key=None):
    return st.selectbox(label, TEACHER_IDS, index=TEACHER_IDS.index(current) if current in TEACHER_IDS else 0,
                        format_func=teacher_label, key=key)


def build_module_from_inputs(name, description, files, pasted_title, pasted_text, topics_text, use_ai,
                             module_id=None, teacher_id=DEFAULT_TEACHER):
    """Create (or extend) a module: save notes, index them, set the roadmap. Returns module_id."""
    if module_id is None:
        module_id = create_module(name, description, parse_topics_text(topics_text), teacher_id=teacher_id)
    saved = save_note_files(module_id, [(f.name, f.getvalue()) for f in (files or [])])
    if pasted_text and pasted_text.strip():
        saved.append(save_pasted_notes(module_id, pasted_title or "my notes", pasted_text))
    if saved:
        with st.spinner(f"Reading {len(list_note_files(module_id))} note file(s)..."):
            try:
                chunks = rebuild_module_index(module_id)
                ss.flash = f"Saved {len(saved)} file(s) and indexed {chunks} passages from your notes."
            except Exception as e:
                ss.flash = f"Notes saved, but indexing failed ({e}). The teacher will use general knowledge."
    if use_ai and not get_module_topics(module_id):
        if not HAS_AI_KEY:
            ss.flash = (ss.get("flash", "") + " No AI key is set, so I couldn't draft a roadmap. "
                        "Add topics yourself in My modules.").strip()
        else:
            with st.spinner("Drafting a study roadmap..."):
                try:
                    m = get_module(module_id)
                    set_module_topics(module_id, generate_roadmap(m["name"], m["description"], notes_excerpt(module_id)))
                except Exception as e:
                    ss.flash = f"Couldn't draft a roadmap automatically ({e}). Add topics in My modules."
    return module_id


# ---------------------------------------------------------------------- learner
if not ss.student_id and settings.get("last_student"):
    sid, _, nm = settings["last_student"].partition("|")
    get_or_create_student(sid, nm or sid)
    ss.student_id = sid

if not ss.student_id:
    st.title(f"🎓 Welcome to {APP}")
    st.write("Your personal study tutor. Add the modules you want to learn, upload your notes, "
             "and pick a teacher for each one.")
    with st.form("welcome"):
        your_name = st.text_input("Your name")
        level = st.selectbox("Your general level", LEVELS)
        if st.form_submit_button("Start →", type="primary") and your_name.strip():
            start_student(your_name, level)
            st.rerun()
    st.stop()

if not HAS_AI_KEY:
    st.error("**No AI key is set**, so the teachers can't answer yet. Add `ANTHROPIC_API_KEY` "
             "(or `GROQ_API_KEY`) in Railway → your service → **Variables**, or in your local `.env` file.",
             icon="🔑")

if ss.get("flash"):
    st.success(ss.pop("flash"))

# ---------------------------------------------------------------------- sidebar
modules = list_modules()
active_id = get_active_module(ss.student_id)
if not active_id and modules:
    active_id = modules[-1]["module_id"]
    set_active_module(ss.student_id, active_id)
profile = get_learner_profile(ss.student_id, active_id) if active_id else {}
summary = get_course_summary(active_id, profile.get("completed_topics", []), profile.get("weak_topics", [])) \
    if active_id else {}

with st.sidebar:
    st.title(f"🎓 {APP}")
    st.caption(f"Hi {profile.get('name') or ''} 👋")

    if st.button("➕ Add a module", type="primary", use_container_width=True):
        ss.open_new_module = True
        go(MODULES)

    ss.view = st.radio("Go to", [STUDY, MODULES], horizontal=True, index=[STUDY, MODULES].index(ss.view))
    st.divider()

    if modules:
        ids = [m["module_id"] for m in modules]
        names = {m["module_id"]: m["name"] for m in modules}
        chosen = st.selectbox("📚 Module", ids, index=ids.index(active_id) if active_id in ids else 0,
                              format_func=lambda i: names[i])
        if chosen != active_id:
            set_active_module(ss.student_id, chosen)
            ss.quiz = None
            st.rerun()

        t = get_teacher(get_module(active_id)["teacher_id"])
        st.markdown(f"**Teacher:** {t['emoji']} {t['name']}")
        st.caption(t["tagline"])

        st.progress(summary["completion_percent"] / 100,
                    text=f"{summary['completion_percent']}% · {summary['completed_count']}/{summary['total_topics']} topics")
        attempts = profile.get("recent_quiz_attempts", [])
        scores = [a["score"] / a["total"] * 100 for a in attempts if a.get("total")]
        c1, c2 = st.columns(2)
        c1.metric("Level", profile.get("level", "beginner").title())
        c2.metric("Recent avg", f"{round(sum(scores) / len(scores))}%" if scores else "–")
        if profile.get("weak_topics"):
            st.markdown("**⚠️ Needs work:** " + ", ".join(profile["weak_topics"][-4:]))
        if profile.get("strong_topics"):
            st.markdown("**✅ Strong:** " + ", ".join(profile["strong_topics"][-4:]))

        st.divider()
        st.subheader("💡 Quick actions")
        nxt = summary["recommended_next_topic"]
        last = profile.get("last_topic")
        actions = []
        if nxt:
            actions.append(f"Teach me {nxt}")
        if last or nxt:
            actions.append(f"Quiz me on {last or nxt}")
        if profile.get("weak_topics"):
            actions.append(f"Explain {profile['weak_topics'][-1]} again, more simply")
        actions += ["Show my progress", "What should I study next?"]
        for a in actions:
            if st.button(a, use_container_width=True, key=f"qa_{a}", disabled=not HAS_AI_KEY):
                ss["pending_message"] = a
                go(STUDY)
    else:
        st.info("No modules yet. Click **➕ Add a module**.")

    st.divider()
    with st.expander("⚙️ Settings"):
        with st.form("settings"):
            qlen = st.slider("Questions per quiz", 3, 10, int(settings.get("quiz_length", 5)))
            cur_lvl = profile.get("level", "beginner") if profile else "beginner"
            new_level = st.selectbox("Your level", LEVELS, index=LEVELS.index(cur_lvl) if cur_lvl in LEVELS else 0)
            if st.form_submit_button("Save"):
                set_tutor_setting("quiz_length", str(qlen))
                set_student_level(ss.student_id, new_level)
                st.rerun()
        st.caption(f"Storage: {'Postgres' if USE_POSTGRES else 'local SQLite file'}")
        if st.button("Switch learner"):
            set_tutor_setting("last_student", "")
            ss.student_id = None
            st.rerun()

# ======================================================================
# View: My modules
# ======================================================================
if ss.view == MODULES:
    st.title("🗂️ My modules")
    st.write("Add everything you want to learn. Upload notes, slides or readings, pick a teacher, "
             "and you'll be taught and quizzed from your own material.")

    with st.expander("➕ Add a new module", expanded=ss.pop("open_new_module", False) or len(modules) <= 1):
        with st.form("new_module", clear_on_submit=True):
            name = st.text_input("Module name *", placeholder="e.g. Organic Chemistry, Spanish A2, Machine Learning")
            teacher_id = teacher_select("Teacher *")
            desc = st.text_area("What do you want to get out of it? (optional)",
                                placeholder="e.g. Pass my CHEM 201 final; focus on reaction mechanisms")
            files = st.file_uploader("Upload notes (PDF, Word, Markdown, text)", type=["pdf", "docx", "md", "txt"],
                                     accept_multiple_files=True)
            pasted_title = st.text_input("Or paste notes: title", placeholder="lecture 1")
            pasted = st.text_area("Pasted notes", height=120)
            topics_text = st.text_area(
                "Topics in study order (optional)", height=140,
                placeholder="One per line. Add prerequisites with <-\n\nalkanes\nalkenes <- alkanes\n"
                            "reaction mechanisms <- alkanes, alkenes")
            use_ai = st.checkbox("If I leave topics empty, draft the roadmap for me", value=True)
            if st.form_submit_button("Create module", type="primary"):
                if not name.strip():
                    st.error("Give the module a name.")
                else:
                    mid = build_module_from_inputs(name, desc, files, pasted_title, pasted, topics_text, use_ai,
                                                   teacher_id=teacher_id)
                    set_active_module(ss.student_id, mid)
                    ss.flash = (ss.get("flash", "") + f" Module **{name.strip()}** is ready with "
                                f"{get_teacher(teacher_id)['name']}.").strip()
                    go(STUDY)

    if modules:
        st.divider()
        ids = [m["module_id"] for m in modules]
        names = {m["module_id"]: m["name"] for m in modules}
        mid = st.selectbox("Edit module", ids, index=ids.index(active_id) if active_id in ids else 0,
                           format_func=lambda i: names[i])
        m = get_module(mid)

        with st.form(f"meta_{mid}"):
            st.subheader("⚙️ Module settings")
            nn = st.text_input("Name", value=m["name"])
            nt = teacher_select("Teacher", m["teacher_id"], key=f"teacher_{mid}")
            nd = st.text_area("Goal / description", value=m["description"])
            if st.form_submit_button("Save"):
                update_module(mid, nn, nd, nt)
                ss.flash = "Module updated."
                st.rerun()

        c1, c2 = st.columns([3, 2])
        with c1:
            st.subheader("🗺️ Roadmap")
            st.caption("One topic per line, in study order. `topic <- prerequisite, prerequisite`")
            with st.form(f"roadmap_{mid}"):
                txt = st.text_area("Topics", value=topics_to_text(get_module_topics(mid)), height=300,
                                   label_visibility="collapsed")
                a, b = st.columns(2)
                if a.form_submit_button("Save roadmap", type="primary"):
                    set_module_topics(mid, parse_topics_text(txt))
                    ss.flash = "Roadmap saved."
                    st.rerun()
                if b.form_submit_button("✨ Draft it for me", disabled=not HAS_AI_KEY):
                    with st.spinner("Drafting..."):
                        try:
                            set_module_topics(mid, generate_roadmap(m["name"], m["description"], notes_excerpt(mid)))
                            st.rerun()
                        except Exception as e:
                            st.error(f"Couldn't draft a roadmap: {e}")
        with c2:
            st.subheader("📄 Notes")
            note_files = list_note_files(mid)
            if not note_files:
                st.caption("No notes yet. The teacher uses general knowledge until you add some.")
            for f in note_files:
                x, y = st.columns([5, 1])
                x.write(f"• {f}")
                if y.button("🗑️", key=f"del_{mid}_{f}", help="Remove this file"):
                    delete_note_file(mid, f)
                    rebuild_module_index(mid)
                    st.rerun()
            with st.form(f"add_notes_{mid}", clear_on_submit=True):
                more = st.file_uploader("Add files", type=["pdf", "docx", "md", "txt"], accept_multiple_files=True)
                p_title = st.text_input("Paste notes: title")
                p_text = st.text_area("Pasted notes", height=100)
                if st.form_submit_button("Add notes"):
                    build_module_from_inputs(None, None, more, p_title, p_text, "", False, module_id=mid)
                    st.rerun()

        with st.expander("🗑️ Delete this module"):
            confirm = st.checkbox(f"Yes, delete **{m['name']}** and its progress")
            if st.button("Delete module", disabled=not confirm):
                delete_module(mid)
                ss.chats.pop(mid, None)
                st.rerun()
    st.stop()

# ======================================================================
# View: Study
# ======================================================================
if not active_id:
    st.title("👋 Let's get started")
    st.info("Click **➕ Add a module** in the sidebar: name what you want to learn, pick a teacher, "
            "and upload your notes.")
    st.stop()

module = get_module(active_id)
teacher = get_teacher(module["teacher_id"])
AVATAR = teacher["emoji"]
messages, memory = chat_for(active_id)
st.title(f"📚 {module['name']}")
st.caption(f"with {teacher['emoji']} **{teacher['name']}**" + (f" · {module['description']}" if module["description"] else ""))

with st.expander("🗺️ Roadmap", expanded=not messages):
    topics = get_module_topics(active_id)
    if not topics:
        st.write("No topics yet. Add them in **🗂️ My modules**, or just start asking questions.")
    done, weak = set(profile.get("completed_topics", [])), set(profile.get("weak_topics", []))
    nxt = summary["recommended_next_topic"]
    for i, t in enumerate(topics, 1):
        icon = "✅" if t["topic"] in done else "⚠️" if t["topic"] in weak else "👉" if t["topic"] == nxt else "⬜"
        pre = f"  ·  _needs: {', '.join(t['prerequisites'])}_" if t["prerequisites"] else ""
        st.markdown(f"{icon} **{i}. {t['topic']}**{pre}")

if not messages:
    with st.chat_message("assistant", avatar=AVATAR):
        greet = f"Hi {profile.get('name', '')}! I'm **{teacher['name']}**, your {module['name']} teacher. "
        greet += (f"Ready for **{nxt}**? Say *teach me {nxt}*, ask me anything, or say *quiz me*."
                  if nxt else "Ask me anything about this module, or say *quiz me*.")
        st.markdown(greet)

for msg in messages:
    with st.chat_message(msg["role"], avatar=AVATAR if msg["role"] == "assistant" else None):
        st.markdown(msg["content"])

# ---- quiz form ----
if ss.quiz and ss.quiz.get("module_id") == active_id:
    quiz = ss.quiz
    st.subheader(f"📝 Quiz: {quiz['topic']}")
    with st.form("quiz_form"):
        answers = []
        for i, q in enumerate(quiz["questions"]):
            st.markdown(f"**Q{i + 1}. {q['question']}**")
            answers.append(st.radio(f"Q{i + 1}", q["options"], key=f"quiz_{quiz['nonce']}_{i}", index=None,
                                    label_visibility="collapsed"))
        c1, c2 = st.columns([1, 5])
        submitted = c1.form_submit_button("Submit", type="primary")
        skipped = c2.form_submit_button("Skip quiz")
    if skipped:
        ss.quiz = None
        st.rerun()
    if submitted:
        missing = [str(i + 1) for i, a in enumerate(answers) if a is None]
        if missing:
            st.warning(f"Answer all questions first. Missing: {', '.join(missing)}")
        else:
            from agents.feedback_agent import evaluate_quiz_results
            with st.spinner("Marking..."):
                r = evaluate_quiz_results(ss.student_id, active_id, quiz["topic"], quiz["questions"], answers)
            emoji = "🎉" if r["percentage"] >= 70 else "💪"
            out = f"{emoji} **{quiz['topic']}: {r['score']}/{r['total']} ({r['percentage']}%)**\n\n"
            for i, fb in enumerate(r["feedback_items"], 1):
                out += f"{'✅' if fb['correct'] else '❌'} **Q{i}.** {fb['feedback']}\n\n"
            out += ("Topic marked as passed. " if r["percentage"] >= 70 else
                    "I've marked this topic for review. Want me to explain it another way? ")
            messages.append({"role": "assistant", "content": out})
            memory.add_message("assistant", out)
            ss.quiz = None
            st.rerun()

# ---- chat ----
pending = ss.pop("pending_message", None)
user_input = pending or st.chat_input(
    f"Ask {teacher['name']} to explain, quiz you, solve a problem, or show progress..."
    if HAS_AI_KEY else "Add an AI key to start chatting", disabled=not HAS_AI_KEY)

if user_input:
    messages.append({"role": "user", "content": user_input})
    memory.add_message("user", user_input)
    with st.chat_message("user"):
        st.markdown(user_input)
    with st.chat_message("assistant", avatar=AVATAR):
        with st.spinner(f"{teacher['name']} is thinking..."):
            try:
                result = ss.workflow.invoke({
                    "student_id": ss.student_id,
                    "module_id": active_id,
                    "message": user_input,
                    "chat_history": memory.get_context_string(),
                    "profile": profile,
                })
                response = result.get("response") or "Something went wrong. Please try again."
                quiz_data = result.get("quiz_data")
            except Exception as e:
                response, quiz_data = f"⚠️ I hit an error: `{e}`", None
        if quiz_data and quiz_data.get("questions"):
            ss.quiz = {**quiz_data, "module_id": active_id, "nonce": int(time.time())}
            save_session(ss.student_id, active_id, quiz_data["topic"], f"Quiz generated on {quiz_data['topic']}")
        messages.append({"role": "assistant", "content": response})
        memory.add_message("assistant", response)
        st.rerun()
