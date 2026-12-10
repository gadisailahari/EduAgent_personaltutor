"""
Plans and limits. All numbers can be changed with Railway variables, no code change needed.

  Free      teaches only from the learner's own documents. No AI, no tokens.
  Plus      AI teaching with Mia                      PLAN_PLUS_USD     (default $1.25 of AI a month ≈ 20 lessons)
  Pro       AI teaching with all 5 teachers           PLAN_PRO_USD      (default $3.00 ≈ 50 lessons)
  Premium   all 5 teachers, the biggest allowance     PLAN_PREMIUM_USD  (default $7.00 ≈ 115 lessons)

  Prices shown on the plans page: PRICE_PLUS / PRICE_PRO / PRICE_PREMIUM (default $4.99 / $9.99 / $19.99)
  and yearly: PRICE_PLUS_YEARLY / PRICE_PRO_YEARLY / PRICE_PREMIUM_YEARLY (default 10x monthly = 2 months free)
  FREE_AI_TRIAL     AI lessons with Mia every Free account gets once (default 3)
  REFERRAL_BONUS    extra AI lessons for both people when a friend joins with your link (default 3)
  DAILY_BUDGET_USD    safety cap on total AI spend per day, all users together (default $10)
  BURST_LIMIT         max AI actions per person in 10 minutes (default 20)

Admins (the first account) are never limited by their plan, only by the daily cap.
"""
import os
import time
from collections import defaultdict, deque
from datetime import datetime

from memory import usage


def _env_float(name, default):
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


ALL_TEACHERS = None    # means "every teacher"

PLANS = {
    "free": {"name": "Free", "price": "$0", "price_yearly": "$0", "monthly_usd": 0.0, "ai": False, "teachers": [],
             "blurb": "Learn from your own documents",
             "features": ["Lessons built straight from your notes, PDFs and docs", "Read aloud on the blackboard",
                          "Fill-in-the-blank quizzes from your material", "Progress tracking", "No AI used"]},
    "plus": {"name": "Plus", "price": os.environ.get("PRICE_PLUS", "$4.99"), "price_yearly": os.environ.get("PRICE_PLUS_YEARLY", "$49.90"), "monthly_usd": _env_float("PLAN_PLUS_USD", 1.25),
             "ai": True, "teachers": ["mia"], "blurb": "AI lessons with Mia",
             "features": ["Everything in Free", "AI teacher: Mia (friendly)", "Ask questions mid-lesson",
                          "Chat, AI quizzes and feedback", "Photo notes"]},
    "pro": {"name": "Pro", "price": os.environ.get("PRICE_PRO", "$9.99"), "price_yearly": os.environ.get("PRICE_PRO_YEARLY", "$99.90"), "monthly_usd": _env_float("PLAN_PRO_USD", 3.00),
            "ai": True, "teachers": ALL_TEACHERS, "blurb": "All 5 AI teachers",
            "features": ["Everything in Plus", "All 5 teachers: Mia, Ada, Socrates, Max, Kai", "More lessons each month"]},
    "premium": {"name": "Premium", "price": os.environ.get("PRICE_PREMIUM", "$19.99"), "price_yearly": os.environ.get("PRICE_PREMIUM_YEARLY", "$199.90"),
                "monthly_usd": _env_float("PLAN_PREMIUM_USD", 7.00), "ai": True, "teachers": ALL_TEACHERS,
                "blurb": "All teachers, the most lessons",
                "features": ["Everything in Pro", "The biggest monthly allowance", "Best for exam season"]},
    "unlimited": {"name": "Unlimited", "price": "", "price_yearly": "", "monthly_usd": None, "ai": True, "teachers": ALL_TEACHERS,
                  "blurb": "Set by the admin", "features": [], "hidden": True},
}
PUBLIC_PLANS = ["free", "plus", "pro", "premium"]
FREE_AI_TRIAL = int(_env_float("FREE_AI_TRIAL", 3))       # AI lessons with Mia every Free account gets once
REFERRAL_BONUS = int(_env_float("REFERRAL_BONUS", 3))     # extra AI lessons for both people when a friend joins
TRIAL_FEATURES = {"lesson", "lesson_ask"}
DAILY_BUDGET_USD = _env_float("DAILY_BUDGET_USD", 10.0)
BURST_LIMIT = int(_env_float("BURST_LIMIT", 20))
BURST_WINDOW = 600
TYPICAL_LESSON_USD = 0.06      # used only to show "≈ N lessons left"

_recent = defaultdict(deque)   # user_id -> times of recent AI actions


class LimitReached(Exception):
    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def plan_of(user: dict) -> dict:
    return PLANS.get(user.get("plan") or "free", PLANS["free"])


def ai_allowed(user: dict) -> bool:
    return bool(user.get("is_admin") or plan_of(user)["ai"])


def _email_required() -> bool:
    import emailer
    return emailer.enabled()


def trial_used(user: dict) -> int:
    from datetime import datetime as _dt
    return usage.feature_counts(user["user_id"], _dt(2000, 1, 1)).get("lesson", {}).get("count", 0)


def trial_left(user: dict) -> int:
    if ai_allowed(user):
        return 0
    return max(0, FREE_AI_TRIAL + int(user.get("bonus_lessons") or 0) - trial_used(user))


def needs_verify(user: dict) -> bool:
    return not user.get("is_admin") and not user.get("email_verified") and _email_required()


def ai_now(user: dict, feature: str = None) -> bool:
    """May this person use AI for this feature right now? (paid plan, or Free with trial lessons left)"""
    if ai_allowed(user):
        return True
    return feature in TRIAL_FEATURES and trial_left(user) > 0 and not needs_verify(user)


def teacher_allowed(user: dict, teacher_id: str) -> bool:
    if user.get("is_admin"):
        return True
    t = plan_of(user)["teachers"]
    return t is ALL_TEACHERS or teacher_id in t


def cheapest_plan_for(teacher_id: str) -> str:
    for k in ("plus", "pro", "premium"):
        t = PLANS[k]["teachers"]
        if t is ALL_TEACHERS or teacher_id in t:
            return PLANS[k]["name"]
    return "Pro"


def public_plans() -> list:
    return [{"id": k, **{f: PLANS[k][f] for f in ("name", "price", "price_yearly", "ai", "blurb", "features")},
             "teachers": PLANS[k]["teachers"], "lessons": int((PLANS[k]["monthly_usd"] or 0) / TYPICAL_LESSON_USD)}
            for k in PUBLIC_PLANS]


def allowance(user: dict):
    """Monthly allowance in USD, or None for unlimited."""
    if user.get("is_admin"):
        return None
    base = plan_of(user)["monthly_usd"]
    return None if base is None else base + int(user.get("bonus_lessons") or 0) * TYPICAL_LESSON_USD


def check(user: dict, feature: str = None):
    """Raise LimitReached if this user may not start another AI action right now."""
    if usage.today_spend_all() >= DAILY_BUDGET_USD:
        raise LimitReached("EduAgent has reached today's AI limit. Please try again tomorrow.", "daily_cap")
    if not ai_allowed(user):
        if feature in TRIAL_FEATURES and trial_left(user) > 0 and needs_verify(user):
            raise LimitReached("Confirm your email to unlock your free AI lessons. We sent you a link.", "verify")
        if not ai_now(user, feature):
            raise LimitReached("The Free plan teaches from your documents without AI. AI teachers, chat and questions "
                               "are part of Plus, Pro and Premium.", "upgrade")
        limit = None            # trial lessons are counted, not priced
    else:
        limit = allowance(user)
    if limit is not None and usage.month_spend(user["user_id"]) >= limit:
        nxt = usage.next_month_start()
        reset = f"{nxt:%B} {nxt.day}"
        raise LimitReached(f"You've used this month's AI allowance on the {plan_of(user)['name']} "
                           f"plan. It resets on {reset}. Your lessons, notes and progress are all still here.", "monthly")
    q, now = _recent[user["user_id"]], time.time()
    while q and now - q[0] > BURST_WINDOW:
        q.popleft()
    if len(q) >= BURST_LIMIT and not user.get("is_admin"):
        raise LimitReached("You're going a bit fast! Please wait a few minutes before the next AI request.", "burst")
    q.append(now)


def summary(user: dict) -> dict:
    """What the usage meter shows."""
    spent = usage.month_spend(user["user_id"])
    limit = allowance(user)
    counts = usage.feature_counts(user["user_id"], usage.month_start())
    plan = user.get("plan") or "free"
    return {
        "plan": plan, "plan_name": "Admin (unlimited)" if user.get("is_admin") else plan_of(user)["name"],
        "ai": ai_allowed(user), "teachers": None if user.get("is_admin") else plan_of(user)["teachers"],
        "spent_usd": round(spent, 4), "limit_usd": limit,
        "percent": 0 if not limit else min(100, round(spent / limit * 100)),
        "lessons_left": None if limit is None else max(0, int((limit - spent) / TYPICAL_LESSON_USD)),
        "resets_on": usage.next_month_start().date().isoformat(),
        "this_month": {k: v["count"] for k, v in counts.items()},
        "trial_left": trial_left(user), "trial_total": FREE_AI_TRIAL + int(user.get("bonus_lessons") or 0),
        "needs_verify": needs_verify(user),
    }
