import streamlit as st
from dotenv import load_dotenv

load_dotenv()

from memory.long_term_db import (
    init_db, get_or_create_student, get_learner_profile, save_session, get_tutor_settings, set_tutor_setting,
    list_modules, get_module, create_module, update_module, delete_module, set_module_topics, get_module_topics,
    get_active_module, set_active_module, set_student_level, slugify,
)
from memory.short_term import ShortTermMemory
from course_map import get_course_summary
from agents.module_builder import (
    save_note_files, save_pasted_notes, list_note_files, delete_note_file, rebuild_module_index,
    notes_excerpt, parse_topics_text, topics_to_text, generate_roadmap,
)

init_db()
settings = get_tutor_settings()
TUTOR = settings["tutor_name"]

st.set_page_config(page_title=f"{TUTOR} · Study Tutor", page_icon="🎓", layout="wide")

ss = st.session_state

# Optional password screen: set APP_PASSWORD (e.g. on Railway) so only you can use your tutor.
import os, hmac
_pw = os.environ.get("APP_PASSWORD", "")
if _pw and not ss.get("unlocked"):
    st.title(f"🔒 {TUTOR}")
    entered = st.text_input("Password", type="password")
    if entered:
        if hmac.compare_digest(entered, _pw):
            ss.unlocked = True
            st.rerun()
        st.error("Wrong password.")
    st.stop()

ss.setdefault("student_id", None)
ss.setdefault("chats", {})        # module_id -> list of messages
ss.setdefault("memories", {})     # module_id -> ShortTermMemory
ss.setdefault("quiz", None)       # active quiz dict
ss.setdefault("view", "💬 Study")

if "workflow" not in ss:
    from graph.workflow import build_workflow
    ss.workflow = build_workflow()


def start_student(name: str):
    sid = slugify(name).replace("-", "_")
    get_or_create_student(sid, name.strip())
    set_tutor_setting("last_student", f"{sid}|{name.strip()}")
    ss.student_id = sid


def chat_for(module_id):
    ss.chats.setdefault(module_id, [])
    ss.memories.setdefault(module_id, ShortTermMemory(max_messages=10))
    return ss.chats[module_id], ss.memories[module_id]


def build_module_from_inputs(name, description, files, pasted_title, pasted_text, topics_text, use_ai, module_id=None):
    """Create (or extend) a module: save notes, index them, set the roadmap. Returns module_id."""
    if module_id is None:
        module_id = create_module(name, description, parse_topics_text(topics_text))
    saved = save_note_files(module_id, [(f.name, f.getvalue()) for f in (files or [])])
    if pasted_text and pasted_text.strip():
        saved.append(save_pasted_notes(module_id, pasted_title or "my notes", pasted_text))
    if saved or list_note_files(module_id):
        with st.spinner(f"Reading {len(list_note_files(module_id))} note file(s) into {TUTOR}'s memory..."):
            try:
                chunks = rebuild_module_index(module_id)
                st.success(f"Indexed {chunks} passages from your notes.")
            except Exception as e:
                st.warning(f"Notes saved, but indexing failed ({e}). {TUTOR} will still teach from general knowledge.")
    if use_ai and not get_module_topics(module_id):
        with st.spinner("Drafting a study roadmap..."):
            try:
                m = get_module(module_id)
                set_module_topics(module_id, generate_roadmap(m["name"], m["description"], notes_excerpt(module_id)))
            except Exception as e:
                st.warning(f"Couldn't draft a roadmap automatically ({e}). Add topics in My modules.")
    return module_id


# ======================================================================
# First run: name your tutor
# ======================================================================
if settings.get("onboarded") != "1":
    st.title("🎓 Let's set up your personal tutor")
    st.write("Give your tutor a name and tell it how you like to learn. You can change all of this later.")
    with st.form("onboarding"):
        tutor_name = st.text_input("Tutor's name", placeholder="e.g. Sage, Professor Ada, Mentor Max")
        your_name = st.text_input("Your name")
        style = st.text_area("How should your tutor teach you?", value=settings["teaching_style"],
                             help="e.g. 'short and direct, lots of real-world examples', 'Socratic: ask me questions first'")
        level = st.selectbox("Your general level", ["beginner", "intermediate", "advanced"])
        if st.form_submit_button("Meet my tutor →", type="primary"):
            if not tutor_name.strip() or not your_name.strip():
                st.error("Please fill in both names.")
            else:
                set_tutor_setting("tutor_name", tutor_name.strip())
                set_tutor_setting("teaching_style", style.strip())
                start_student(your_name)
                set_student_level(ss.student_id, level)
                set_tutor_setting("onboarded", "1")
                st.rerun()
    st.stop()

# Auto-resume the last learner (personal app)
if not ss.student_id and settings.get("last_student"):
    sid, _, nm = settings["last_student"].partition("|")
    get_or_create_student(sid, nm or sid)
    ss.student_id = sid

# ======================================================================
# Sidebar
# ======================================================================
modules = list_modules()
active_id = get_active_module(ss.student_id) if ss.student_id else None
if ss.student_id and not active_id and modules:
    active_id = modules[-1]["module_id"]
    set_active_module(ss.student_id, active_id)

with st.sidebar:
    st.title(f"🎓 {TUTOR}")
    st.caption("Your personal study tutor")

    if not ss.student_id:
        name = st.text_input("Your name")
        if st.button("Start", type="primary", use_container_width=True) and name.strip():
            start_student(name)
            st.rerun()

if not ss.student_id:
    st.title(f"🎓 {TUTOR}")
    st.info("👈 Enter your name in the sidebar to start studying.")
    st.stop()

with st.sidebar:

    ss.view = st.radio("View", ["💬 Study", "🗂️ My modules"], horizontal=True,
                       index=0 if ss.view == "💬 Study" else 1, label_visibility="collapsed")
    st.divider()

    if modules:
        ids = [m["module_id"] for m in modules]
        names = {m["module_id"]: m["name"] for m in modules}
        chosen = st.selectbox("📚 Studying", ids, index=ids.index(active_id) if active_id in ids else 0,
                              format_func=lambda i: names[i])
        if chosen != active_id:
            set_active_module(ss.student_id, chosen)
            ss.quiz = None
            st.rerun()
    else:
        st.info("No modules yet. Add one in **My modules**.")

    profile = get_learner_profile(ss.student_id, active_id) if active_id else {}
    if active_id:
        summary = get_course_summary(active_id, profile.get("completed_topics", []), profile.get("weak_topics", []))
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
            if st.button(a, use_container_width=True, key=f"qa_{a}"):
                ss["pending_message"] = a
                ss.view = "💬 Study"
                st.rerun()

    st.divider()
    with st.expander("⚙️ Tutor settings"):
        with st.form("settings"):
            new_name = st.text_input("Tutor's name", value=TUTOR)
            new_style = st.text_area("Teaching style", value=settings["teaching_style"])
            qlen = st.slider("Questions per quiz", 3, 10, int(settings.get("quiz_length", 5)))
            lvl_opts = ["beginner", "intermediate", "advanced"]
            cur_lvl = profile.get("level", "beginner") if profile else "beginner"
            new_level = st.selectbox("Your level", lvl_opts, index=lvl_opts.index(cur_lvl) if cur_lvl in lvl_opts else 0)
            if st.form_submit_button("Save"):
                set_tutor_setting("tutor_name", new_name.strip() or TUTOR)
                set_tutor_setting("teaching_style", new_style.strip())
                set_tutor_setting("quiz_length", str(qlen))
                set_student_level(ss.student_id, new_level)
                st.rerun()
        if st.button("Switch learner"):
            set_tutor_setting("last_student", "")
            ss.student_id = None
            st.rerun()

# ======================================================================
# View: My modules
# ======================================================================
if ss.view == "🗂️ My modules":
    st.title("🗂️ My modules")
    st.write(f"Add everything you want to learn. Upload notes, slides or readings and {TUTOR} will teach "
             f"and quiz you from them, and track your progress topic by topic.")

    with st.expander("➕ Add a new module", expanded=not modules or len(modules) <= 1):
        with st.form("new_module", clear_on_submit=True):
            name = st.text_input("Module name *", placeholder="e.g. Organic Chemistry, Spanish A2, Machine Learning")
            desc = st.text_area("What do you want to get out of it? (optional)",
                                placeholder="e.g. Pass my CHEM 201 final; focus on reaction mechanisms")
            files = st.file_uploader("Upload notes (PDF, Word, Markdown, text)", type=["pdf", "docx", "md", "txt"],
                                     accept_multiple_files=True)
            pasted_title = st.text_input("Or paste notes — title", placeholder="lecture 1")
            pasted = st.text_area("Pasted notes", height=120)
            topics_text = st.text_area(
                "Topics in study order (optional)", height=140,
                placeholder="One per line. Add prerequisites with <-\n\nalkanes\nalkenes <- alkanes\n"
                            "reaction mechanisms <- alkanes, alkenes")
            use_ai = st.checkbox(f"If I leave topics empty, let {TUTOR} draft the roadmap", value=True)
            if st.form_submit_button("Create module", type="primary"):
                if not name.strip():
                    st.error("Give the module a name.")
                else:
                    mid = build_module_from_inputs(name, desc, files, pasted_title, pasted, topics_text, use_ai)
                    set_active_module(ss.student_id, mid)
                    st.success(f"Module **{name}** is ready. Switch to 💬 Study to start.")
                    st.rerun()

    if modules:
        st.divider()
        ids = [m["module_id"] for m in modules]
        names = {m["module_id"]: m["name"] for m in modules}
        mid = st.selectbox("Edit module", ids, index=ids.index(active_id) if active_id in ids else 0,
                           format_func=lambda i: names[i])
        m = get_module(mid)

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
                    st.success("Roadmap saved.")
                    st.rerun()
                if b.form_submit_button(f"✨ Let {TUTOR} redraft it"):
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
                st.caption(f"No notes yet. {TUTOR} will teach from general knowledge until you add some.")
            for f in note_files:
                x, y = st.columns([5, 1])
                x.write(f"• {f}")
                if y.button("🗑️", key=f"del_{mid}_{f}", help="Remove this file"):
                    delete_note_file(mid, f)
                    rebuild_module_index(mid)
                    st.rerun()
            with st.form(f"add_notes_{mid}", clear_on_submit=True):
                more = st.file_uploader("Add files", type=["pdf", "docx", "md", "txt"], accept_multiple_files=True)
                p_title = st.text_input("Paste notes — title")
                p_text = st.text_area("Pasted notes", height=100)
                if st.form_submit_button("Add notes"):
                    build_module_from_inputs(None, None, more, p_title, p_text, "", False, module_id=mid)
                    st.rerun()

        with st.expander("Rename / delete"):
            with st.form(f"meta_{mid}"):
                nn = st.text_input("Name", value=m["name"])
                nd = st.text_area("Goal / description", value=m["description"])
                if st.form_submit_button("Save"):
                    update_module(mid, nn, nd)
                    st.rerun()
            confirm = st.checkbox(f"Yes, delete **{m['name']}** and its progress (your note files stay on disk)")
            if st.button("Delete module", disabled=not confirm):
                delete_module(mid)
                ss.chats.pop(mid, None)
                st.rerun()
    st.stop()

# ======================================================================
# View: Study
# ======================================================================
if not active_id:
    st.title(f"👋 Hi, I'm {TUTOR}")
    st.info("Add your first module in **🗂️ My modules** (sidebar) and we'll get started.")
    st.stop()

module = get_module(active_id)
messages, memory = chat_for(active_id)
st.title(f"📚 {module['name']}")
if module["description"]:
    st.caption(module["description"])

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
    with st.chat_message("assistant"):
        greet = f"Hi {profile.get('name', '')}! I'm **{TUTOR}**. "
        greet += (f"Ready for **{nxt}**? Say *teach me {nxt}*, ask me anything, or say *quiz me*."
                  if nxt else "Ask me anything about this module, or say *quiz me*.")
        st.markdown(greet)

for msg in messages:
    with st.chat_message(msg["role"]):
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
user_input = pending or st.chat_input(f"Ask {TUTOR} to explain, quiz you, solve a problem, or show progress...")

if user_input:
    messages.append({"role": "user", "content": user_input})
    memory.add_message("user", user_input)
    with st.chat_message("user"):
        st.markdown(user_input)
    with st.chat_message("assistant"):
        with st.spinner(f"{TUTOR} is thinking..."):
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
                response, quiz_data = f"⚠️ I hit an error: `{e}`. Check your API key (ANTHROPIC_API_KEY or GROQ_API_KEY) and internet connection.", None
        if quiz_data and quiz_data.get("questions"):
            import time
            ss.quiz = {**quiz_data, "module_id": active_id, "nonce": int(time.time())}
            save_session(ss.student_id, active_id, quiz_data["topic"], f"Quiz generated on {quiz_data['topic']}")
        messages.append({"role": "assistant", "content": response})
        memory.add_message("assistant", response)
        st.rerun()
