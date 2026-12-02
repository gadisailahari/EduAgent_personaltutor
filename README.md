# EduAgent: your personal study tutor

A personal AI tutor that **you name**, that learns from **your own study material**, and that keeps track of how you're doing in every subject you add.

## What's new in this version

- **Pick a teacher for each module.** Choose from Ms. Mia (friendly & simple), Professor Ada (structured), Socrates (asks you questions), Coach Max (practice-heavy) or Dr. Kai (exam-focused). Switch any time in My modules.
- **Add any module you want to learn.** Chemistry, Spanish, machine learning, a certification exam... Each module has:
  - **Your notes**: upload PDF, Word (.docx), Markdown or text files, or paste notes. The tutor explains and quizzes from *your* material and tells you which file an idea came from.
  - **A roadmap**: type topics in study order, or let the tutor draft one from your notes. Prerequisites are written as `topic <- prerequisite, prerequisite`.
  - **Its own progress**: passed topics, weak topics, quiz history and a "next up" suggestion, tracked separately per module.
- **Study chat**: "teach me X", "quiz me", "solve this step by step", "show my progress", "what should I study next?". Quick-action buttons adapt to where you are in the roadmap.
- **Quizzes** (3–10 questions, you choose) with per-question feedback. Scoring 70%+ marks the topic as passed; less marks it for review.
- **Exam prep is allowed.** The safety check now only blocks real cheating (answers to a graded exam, "write my essay"), not "help me prepare for my exam".

## Quick start

```bash
python -m venv venv
venv\Scripts\activate          # Windows  (macOS/Linux: source venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env          # macOS/Linux: cp .env.example .env  -> then paste your ANTHROPIC_API_KEY
streamlit run app.py
```

Open http://localhost:8501, enter your name, then click **➕ Add a module** in the sidebar.

The first time you add notes, the embedding model (`all-MiniLM-L6-v2`, ~90 MB) downloads once.

## Which AI does it use?

- **Claude (recommended):** set `ANTHROPIC_API_KEY` (create one at https://platform.claude.com/, pay as you go).
  Explanations, quizzes and feedback use **Claude Sonnet 5.5**; quick behind-the-scenes checks
  (what you're asking for, which topic, safety) use the faster, cheaper **Claude Haiku 5.5**.
  Change them with `CLAUDE_MODEL` / `CLAUDE_FAST_MODEL`.
- **Groq (free tier):** set only `GROQ_API_KEY`.

If both keys are set, Claude is used unless you set `LLM_PROVIDER=groq`.

## Deploy on Railway

The repo includes a `Dockerfile`, which Railway detects automatically.

1. On https://railway.com: **New Project → Deploy from GitHub repo →** pick this repo.
2. In the service's **Variables** tab, add:
   - `ANTHROPIC_API_KEY`: your Claude API key (or `GROQ_API_KEY` to use Groq instead)
   - `APP_PASSWORD`: a password so only you can open your tutor
3. Add a **Postgres** database to the project and set `DATABASE_URL` on the tutor service to `${{Postgres.DATABASE_URL}}`.
   Your modules and progress are stored there, and you can browse the tables in Railway's Data tab.
4. Add a **Volume** (right-click the project canvas → Volume), attach it to the service, mount path `/data`.
   Uploaded note files and their search indexes are stored there, so they survive redeploys
   (the app finds the volume via `RAILWAY_VOLUME_MOUNT_PATH`).
5. **Settings → Networking → Generate Domain** to get your public URL.

The first build takes a few minutes (it installs PyTorch CPU and downloads the embedding model).

### Where things are stored

| What | Where |
|---|---|
| Modules, roadmaps, teachers, progress, quiz history | **Postgres** when `DATABASE_URL` is set (Railway), otherwise `database/eduagent.db` |
| Notes you upload for a module | `my_modules/<module-id>/notes/` |
| Each module's search index | `my_modules/<module-id>/index/` |
| Sample "Python Fundamentals" module | `knowledge_base/notes/` (delete the module in the app if you don't want it) |

If you edit note files by hand, run `python build_index.py` to re-index them.

## How It Works

Every message first passes a safety check, then a coordinator classifies it (`EXPLAIN`, `QUIZ`, `SOLVE`, `FEEDBACK`, `MEMORY`, `GENERAL`) and maps it to a topic on the **current module's** roadmap. LangGraph routes it to the right node:

- **Explain**: searches the module's notes (FAISS), falls back to Wikipedia if the notes don't cover it, and answers in your tutor's teaching style.
- **Quiz**: builds a multiple-choice quiz from your notes on that topic. Quizzes on topics outside the module's roadmap are redirected, so progress stays meaningful (explanations are always allowed).
- **Solve**: step-by-step worked solutions, with SymPy for exact algebra.
- **Memory**: completion %, passed / weak / remaining topics, next recommended topic, plus a personal note.

## Technology Stack

Python · Streamlit · LangGraph · Claude API (Sonnet 5.5 + Haiku 5.5) or Groq · FAISS · Sentence Transformers · SQLite · SymPy · Wikipedia API · pypdf · python-docx

## Project Structure

```text
agents/
  coordinator.py         intent + topic resolution for the active module
  concept_quiz_agent.py  explanations, quizzes, worked problems
  feedback_agent.py      quiz marking, progress notes
  module_builder.py      note uploads, indexing, roadmap parsing / AI drafting
graph/workflow.py        LangGraph routing
memory/long_term_db.py   Postgres or SQLite: modules, teachers, roadmaps, per-module progress
teachers.py              the teacher personalities
memory/short_term.py     recent chat context
rag/                     note loading (pdf/docx/md/txt), embeddings, per-module search
safety/guard.py          cheating / harm filter
tools/                   SymPy and Wikipedia
course_map.py            roadmap logic (next topic, completion)
llm.py                   AI provider (Claude or Groq) + tutor persona
app.py                   Streamlit app
build_index.py           re-index notes from the command line
quick_test.py            offline checks
```

## Example Prompts

```text
Teach me photosynthesis
Explain the last thing again, more simply
Quiz me on this
Solve: x^2 - 5x + 6 = 0
Show my progress
What should I study next?
```

## Testing

Run the included validation script with:

```powershell
python quick_test.py
```

The offline checks cover the database and module roadmaps, note loading, the safety rules, short-term memory and SymPy. They use a temporary database, so your progress is never touched. No API key needed.

## Current Scope

Single-user, runs locally. Learners are identified by name (no passwords), so treat it as a personal tool rather than a shared platform.
