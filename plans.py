"""
Plans and limits. All numbers can be changed with Railway variables, no code change needed.

  PLAN_FREE_USD       monthly AI allowance on the Free plan  (default $0.50 ≈ 8 lessons)
  PLAN_PRO_USD        monthly AI allowance on the Pro plan   (default $5.00 ≈ 80 lessons)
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


PLANS = {
    "free": {"name": "Free", "monthly_usd": _env_float("PLAN_FREE_USD", 0.50)},
    "pro": {"name": "Pro", "monthly_usd": _env_float("PLAN_PRO_USD", 5.00)},
    "unlimited": {"name": "Unlimited", "monthly_usd": None},
}
DAILY_BUDGET_USD = _env_float("DAILY_BUDGET_USD", 10.0)
BURST_LIMIT = int(_env_float("BURST_LIMIT", 20))
BURST_WINDOW = 600
TYPICAL_LESSON_USD = 0.06      # used only to show "≈ N lessons left"

_recent = defaultdict(deque)   # user_id -> times of recent AI actions


class LimitReached(Exception):
    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def allowance(user: dict):
    """Monthly allowance in USD, or None for unlimited."""
    if user.get("is_admin"):
        return None
    return PLANS.get(user.get("plan") or "free", PLANS["free"])["monthly_usd"]


def check(user: dict):
    """Raise LimitReached if this user may not start another AI action right now."""
    if usage.today_spend_all() >= DAILY_BUDGET_USD:
        raise LimitReached("EduAgent has reached today's AI limit. Please try again tomorrow.", "daily_cap")
    limit = allowance(user)
    if limit is not None and usage.month_spend(user["user_id"]) >= limit:
        nxt = usage.next_month_start()
        reset = f"{nxt:%B} {nxt.day}"
        raise LimitReached(f"You've used this month's AI allowance on the {PLANS.get(user.get('plan'), PLANS['free'])['name']} "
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
        "plan": plan, "plan_name": "Admin (unlimited)" if user.get("is_admin") else PLANS.get(plan, PLANS["free"])["name"],
        "spent_usd": round(spent, 4), "limit_usd": limit,
        "percent": None if not limit else min(100, round(spent / limit * 100)),
        "lessons_left": None if limit is None else max(0, int((limit - spent) / TYPICAL_LESSON_USD)),
        "resets_on": usage.next_month_start().date().isoformat(),
        "this_month": {k: v["count"] for k, v in counts.items()},
    }
