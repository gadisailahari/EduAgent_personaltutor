# EduAgent: your notes, taught on a whiteboard

A personal AI teacher. Upload your lectures, slides, photos of notes or homework, and EduAgent's teachers
**teach them to you on a whiteboard, out loud, step by step**: equations, diagrams, graphs, code and tables
appear as they explain. Interrupt any time with a question, then take a quiz to lock it in.

## Features

- **Whiteboard lessons.** Claude plans a 6–10 step lesson from your notes and draws it as it teaches. You can
  pause, rewind, change speed, or jump back to any step.
- **Teaches out loud.** Every step is spoken (browser voice: free, no extra key), with subtitles.
- **Interrupt with questions.** "Give me another example", "Explain that differently", or type your own. The answer
  is added to the board, then the lesson carries on.
- **Your own material.** PDF, Word, Markdown, text, **photos & screenshots** (read by Claude's vision),
  **YouTube lecture** transcripts, and **Google Docs** shared by link. Or just type a topic or paste a homework problem.
- **Five teachers**, one per module: Ms. Mia (friendly), Professor Ada (rigorous), Socrates (asks you questions),
  Coach Max (practice-heavy), Dr. Kai (exam-focused).
- **Roadmaps & progress.** Each module has topics in order with prerequisites. Quizzes come from your notes;
  70%+ marks a topic passed, less flags it for review, and "Up next" suggests what to study.
- **Chat** with the module's teacher for quick explanations, worked solutions and progress notes.

## Architecture

```text
Browser (React app, frontend/)  ──/api──▶  server.py (Starlette, Python)
  landing page, dashboard,                   ├─ agents/lesson_agent.py   whiteboard lessons + mid-lesson questions
  whiteboard player + voice,                 ├─ agents/ingest.py         photos (vision), YouTube, Google Docs
  quizzes, chat, material                    ├─ agents/…                 explain / quiz / feedback / roadmap
                                             ├─ graph/workflow.py        chat routing (LangGraph)
                                             ├─ rag/                     notes search (embeddings + FAISS)
                                             ├─ llm.py                   Claude (Sonnet + Haiku) or Groq
                                             └─ memory/long_term_db.py   Postgres (Railway) or SQLite (local)
```

The front end is built with esbuild into `frontend/dist`, which `server.py` serves. On Railway the Dockerfile
builds it automatically.

## Run it on your computer

Needs Python 3.11+ and Node 18+.

```bash
python -m venv venv
venv\Scripts\activate                 # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env                # macOS/Linux: cp …  then add your ANTHROPIC_API_KEY

cd frontend && npm install && npm run build && cd ..
uvicorn server:app --reload --port 8000
```

Open http://localhost:8000. While editing the front end, run `npm run watch` in `frontend/` to rebuild on save.

## Settings (environment variables)

| Variable | What it does |
|---|---|
| `ANTHROPIC_API_KEY` | Claude key. Required for lessons, photos and quizzes. |
| `SIGNUP_CODE` | Invite code needed to create an account (the old `APP_PASSWORD` also works as the code). |
| `OPEN_SIGNUPS` | `true` lets anyone sign up without a code. |
| `PLAN_PLUS_USD` / `PLAN_PRO_USD` / `PLAN_PREMIUM_USD` | Monthly AI allowance per plan in dollars of Claude cost (defaults `1.25` / `3.00` / `7.00`). Free uses no AI. Admins are unlimited. |
| `PRICE_PLUS` / `PRICE_PRO` / `PRICE_PREMIUM` | Prices shown on the plans page (defaults `$4.99` / `$9.99` / `$19.99`). |
| `PAYMENT_INSTRUCTIONS` | Shown when a student clicks Subscribe, e.g. "Pay by UPI to you@upi and add the transaction ID". |
| `PAYMENT_LINK` | Optional payment page button (PayPal.me, UPI link, Gumroad…). |
| `DAILY_BUDGET_USD` | Safety cap on everyone's combined AI spend per day (default `10`). |
| `BURST_LIMIT` | Max AI actions per person in 10 minutes (default `20`). |

### Plans
| Plan | Price | Teaching |
|---|---|---|
| Free | $0 | From the student's own documents only. No AI, no tokens: lessons are built from the notes' sections, read aloud by the browser, with fill-in-the-blank quizzes from the text. |
| Plus | $4.99 | AI teaching with Mia |
| Pro | $9.99 | AI teaching with all 5 teachers |
| Premium | $19.99 | All 5 teachers, the biggest allowance |

Students click **Subscribe** on the Plans page; this sends a request. The admin checks the payment and clicks
**Activate** in the admin console (`/admin`), or changes the plan from the user table.

### Usage and limits
Every Claude call is metered (tokens and dollar cost) per user and per feature in the `usage_events` table.
When someone runs out, AI actions return a friendly "allowance reached" message (HTTP 402); their notes, progress and quiz
submissions keep working. Admins see everyone's spend and can change plans in the admin console.

### Personal study planner (agents)
When a student creates a module they answer four quick questions: level, deadline, minutes a day, goal.
- **Planner agent** (`agents/planner.py`) picks the best-fitting teacher (and what their plan allows), a
  **lesson depth**, and a day-by-day schedule over the module's topics, with an estimate of the AI lessons needed.
- **Lesson depths** set how long each lesson is and how many tokens it uses: Glimpse (3–5 steps, 2,500 tokens max),
  Focused (5–7, 4,500), Standard (6–10, 7,000), Deep dive (8–12, 9,000). The no-AI notes teacher has a Glimpse mode too.
- **Coach agent** checks every quiz score and suggests a change when the plan stops fitting (slow down, speed up,
  go deeper, update level), applied with one tap.
Planning and coaching are rules, not AI calls, so they cost nothing and always explain their choice.

### Launch features
Password reset and email confirmation, 3 free AI lessons for new Free accounts, referral links with bonus lessons,
saved lessons (replaying a topic costs no tokens), yearly plans, online payments through Lemon Squeezy, Terms /
Privacy / Refunds pages, a feedback button, a sign-up → paying funnel in the admin console, `/api/health`,
error reporting, and install-to-phone (PWA). See **LAUNCH.md** for the keys that switch each one on.

### Two links
- **Students:** `https://<your-app>/`, for signing up, learning, quizzes and progress.
- **Admin:** `https://<your-app>/admin`, a separate sign-in for the admin account only. Student accounts are refused there,
  and the student site never shows admin controls.
| `DATABASE_URL` | Postgres connection (Railway sets it via `${{Postgres.DATABASE_URL}}`). Without it: local SQLite file. |
| `CLAUDE_MODEL` / `CLAUDE_FAST_MODEL` | Override models (defaults: `claude-sonnet-5-5`, `claude-haiku-5-5`). |
| `GROQ_API_KEY` | Alternative AI (no photo reading). |

## Deploy on Railway

The project **eduagent-tutor** has a **tutor** service (this repo, built from the `Dockerfile`, redeploys on every
push to `main`), a **Postgres** service, and a volume at `/data` for uploaded files and search indexes.
Add `ANTHROPIC_API_KEY` and `SIGNUP_CODE` under **tutor → Variables**.

## Notes and limits

- **YouTube:** transcripts need captions on the video. YouTube sometimes blocks requests from cloud servers; if a
  link fails, download the transcript and paste it instead.
- **Google Docs** must be shared as "Anyone with the link can view".
- **Voice** uses the browser's built-in voices: best in Chrome, Edge and Safari. If a browser can't speak, the
  lesson continues with subtitles.
- **Accounts:** each person signs up with email and password; modules, uploads and progress are private to them.
  The first account becomes the admin and inherits any data created before accounts existed.

## Tests

```bash
python quick_test.py      # offline checks: database, roadmaps, notes, safety
```
