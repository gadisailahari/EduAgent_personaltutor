"""
AI usage metering.

Every Claude/Groq call is recorded with the user, the feature (lesson, quiz, chat…),
the model, the exact token counts the API returned, and the cost in US dollars.
Plans give each user a monthly dollar allowance (see plans.py).
"""
from datetime import datetime
from memory.long_term_db import _connect, _now, USE_POSTGRES, system

# USD per million tokens (input, output). Source: platform.claude.com/docs/en/about-claude/pricing
PRICES = {
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-sonnet-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-haiku-4-5": (1.00, 5.00),
    "claude-sonnet-4-6": (3.00, 15.00),
}
CACHE_READ = {"claude-sonnet-5-5": 0.05, "claude-opus-5-5": 0.05}   # multiplier on input price (others 0.1)
DEFAULT_PRICE = (2.00, 10.00)   # unknown Claude model: assume Sonnet pricing so we never under-count
GROQ_PRICE = (0.59, 0.79)       # Llama 3.3 70B on Groq (approximate)

FEATURES = ("lesson", "lesson_ask", "quiz", "quiz_feedback", "chat", "roadmap", "photo", "report", "other")


def init_usage():
    conn = _connect()
    pk = "SERIAL PRIMARY KEY" if USE_POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT"
    conn.execute(f"""CREATE TABLE IF NOT EXISTS usage_events (
        event_id {pk},
        user_id TEXT,
        feature TEXT,
        model TEXT,
        input_tokens INTEGER DEFAULT 0,
        output_tokens INTEGER DEFAULT 0,
        cost_usd REAL DEFAULT 0,
        created_at TEXT)""")
    try:
        conn.execute("ALTER TABLE usage_events ADD COLUMN IF NOT EXISTS action_id TEXT" if USE_POSTGRES
                     else "ALTER TABLE usage_events ADD COLUMN action_id TEXT")
    except Exception:
        pass  # already there (SQLite)
    conn.commit()
    conn.close()


def price_for(model: str):
    if not model:
        return DEFAULT_PRICE
    if not model.startswith("claude"):
        return GROQ_PRICE
    for key in sorted(PRICES, key=len, reverse=True):      # longest match first (sonnet-5-5 before sonnet-5)
        if model.startswith(key):
            return PRICES[key]
    return DEFAULT_PRICE


def cost_usd(model: str, input_tokens: int, output_tokens: int, cache_write: int = 0, cache_read: int = 0) -> float:
    pin, pout = price_for(model)
    read_mult = next((v for k, v in CACHE_READ.items() if model and model.startswith(k)), 0.1)
    total = (input_tokens * pin + output_tokens * pout + cache_write * pin * 1.25 + cache_read * pin * read_mult)
    return round(total / 1_000_000, 6)


def record(user_id, feature: str, model: str, input_tokens: int, output_tokens: int,
           cache_write: int = 0, cache_read: int = 0, action_id: str = None) -> float:
    c = cost_usd(model, input_tokens, output_tokens, cache_write, cache_read)
    conn = _connect()
    conn.execute("INSERT INTO usage_events (user_id, feature, model, input_tokens, output_tokens, cost_usd, created_at, "
                 "action_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (user_id, feature if feature in FEATURES else "other", model, int(input_tokens + cache_write + cache_read),
                  int(output_tokens), c, _now(), action_id))
    conn.commit()
    conn.close()
    return c


# ---------------------------------------------------------------- periods
def month_start(now: datetime = None) -> datetime:
    now = now or datetime.now()
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def next_month_start(now: datetime = None) -> datetime:
    s = month_start(now)
    return s.replace(year=s.year + 1, month=1) if s.month == 12 else s.replace(month=s.month + 1)


def day_start(now: datetime = None) -> datetime:
    return (now or datetime.now()).replace(hour=0, minute=0, second=0, microsecond=0)


# ---------------------------------------------------------------- totals
def spend_since(since: datetime, user_id: str = None) -> float:
    conn = _connect()
    if user_id:
        r = conn.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM usage_events WHERE user_id=? AND created_at>=?",
                         (user_id, since.isoformat())).fetchone()
    else:
        r = conn.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM usage_events WHERE created_at>=?",
                         (since.isoformat(),)).fetchone()
    conn.close()
    return float(r[0] or 0)


def month_spend(user_id: str) -> float:
    return spend_since(month_start(), user_id)


@system
def today_spend_all() -> float:
    return spend_since(day_start())


def feature_counts(user_id: str, since: datetime) -> dict:
    """How many AI actions of each kind (one action may make several model calls)."""
    conn = _connect()
    rows = conn.execute("SELECT feature, COUNT(DISTINCT COALESCE(action_id, CAST(event_id AS TEXT))), COALESCE(SUM(cost_usd), 0) FROM usage_events "
                        "WHERE user_id=? AND created_at>=? GROUP BY feature", (user_id, since.isoformat())).fetchall()
    conn.close()
    return {r[0]: {"count": int(r[1]), "cost": round(float(r[2]), 4)} for r in rows}


@system
def all_users_month() -> dict:
    """user_id -> {cost, tokens, lessons, quizzes, chats} for the current month (admin page)."""
    since = month_start().isoformat()
    conn = _connect()
    rows = conn.execute("SELECT user_id, feature, COUNT(DISTINCT COALESCE(action_id, CAST(event_id AS TEXT))), COALESCE(SUM(cost_usd), 0), "
                        "COALESCE(SUM(input_tokens + output_tokens), 0) FROM usage_events "
                        "WHERE created_at>=? GROUP BY user_id, feature", (since,)).fetchall()
    conn.close()
    out = {}
    for uid, feat, n, cost, toks in rows:
        u = out.setdefault(uid, {"cost": 0.0, "tokens": 0, "lessons": 0, "quizzes": 0, "chats": 0})
        u["cost"] = round(u["cost"] + float(cost), 4)
        u["tokens"] += int(toks)
        if feat == "lesson":
            u["lessons"] += int(n)
        elif feat == "quiz":
            u["quizzes"] += int(n)
        elif feat == "chat":
            u["chats"] += int(n)
    return out
