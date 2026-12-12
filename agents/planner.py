"""
Study planner + coach agents.

Planner: from four answers (level, deadline, minutes a day, goal) it chooses
  - the teacher whose style fits best (and what the learner's plan allows),
  - a lesson mode that sets how long and deep each lesson is, and so how many tokens it uses:
      glimpse   quick revision: key ideas, formulas, traps          (short, cheapest)
      focused   exam-relevant content plus practice
      standard  the full lesson
      deep      intuition, origins, several examples, connections   (longest)
  - a day-by-day schedule over the module's topics, and an estimate of the AI lessons it needs.

Coach: after every quiz it looks at the scores and, when the plan no longer fits, suggests a change
(slow down, speed up, go deeper, update level) that the learner can apply with one tap.

Both are rules, not AI calls: planning is free, instant, and every choice comes with a reason.
"""
import math
from datetime import date, datetime, timedelta, timezone

import plans

LEVELS = ("beginner", "intermediate", "advanced")
GOALS = ("pass", "top", "deep")
MODES = {
    "glimpse":  {"name": "Glimpse",   "minutes": 6,  "usd": 0.02,  "max_tokens": 2500,
                 "blurb": "Quick revision: key ideas, formulas and common traps"},
    "focused":  {"name": "Focused",   "minutes": 10, "usd": 0.035, "max_tokens": 4500,
                 "blurb": "Only what's likely to be examined, with practice"},
    "standard": {"name": "Standard",  "minutes": 15, "usd": 0.06,  "max_tokens": 7000,
                 "blurb": "The full lesson with a worked example"},
    "deep":     {"name": "Deep dive", "minutes": 22, "usd": 0.085, "max_tokens": 9000,
                 "blurb": "Intuition, where it comes from, several examples and connections"},
}
MODE_ORDER = ["glimpse", "focused", "standard", "deep"]

# (urgency, goal, level) -> (teacher, mode, why)
RULES = {
    ("urgent", "pass", "beginner"):     ("kai", "focused", "your exam is very soon and the topic is new, so we stick to what's examined and practise it"),
    ("urgent", "pass", "intermediate"): ("kai", "glimpse", "you know the basics and have little time, so a sharp revision of key ideas and traps is best"),
    ("urgent", "pass", "advanced"):     ("kai", "glimpse", "you know this well, so a quick refresher of formulas and common traps is all you need"),
    ("urgent", "top", "beginner"):      ("kai", "focused", "with so little time, exam-focused lessons and practice give you the most marks"),
    ("urgent", "top", "intermediate"):  ("kai", "focused", "exam-focused lessons with practice questions get you to the top grade fastest"),
    ("urgent", "top", "advanced"):      ("kai", "glimpse", "you're strong already, so a fast review of tricky points and traps polishes it off"),
    ("urgent", "deep", "beginner"):     ("kai", "focused", "your deadline comes first: focused lessons now, and you can go deeper after the exam"),
    ("urgent", "deep", "intermediate"): ("kai", "focused", "your deadline comes first: focused lessons now, and you can go deeper after the exam"),
    ("urgent", "deep", "advanced"):     ("kai", "glimpse", "with your deadline this close, a quick review is the best use of your time"),
    ("soon", "pass", "beginner"):       ("max", "focused", "you have a little time to build the basics, and plenty of practice is the surest way to pass"),
    ("soon", "pass", "intermediate"):   ("kai", "focused", "exam-focused lessons fill your gaps without spending time on what you already know"),
    ("soon", "pass", "advanced"):       ("kai", "glimpse", "you're already strong, so short revision lessons keep you sharp until the exam"),
    ("soon", "top", "beginner"):        ("mia", "standard", "you're new to this, so clear step-by-step lessons build a solid base for a top grade"),
    ("soon", "top", "intermediate"):    ("ada", "standard", "structured, rigorous lessons close the gaps that separate a pass from a top grade"),
    ("soon", "top", "advanced"):        ("kai", "focused", "you know the material, so exam technique and tricky questions earn the extra marks"),
    ("soon", "deep", "beginner"):       ("mia", "standard", "friendly full lessons build real understanding from the ground up"),
    ("soon", "deep", "intermediate"):   ("ada", "standard", "structured full lessons connect the ideas you half-know into a complete picture"),
    ("soon", "deep", "advanced"):       ("socrates", "deep", "you're ready to be questioned and to explore why things work, not just how"),
    ("relaxed", "pass", "beginner"):    ("mia", "standard", "with time on your side, friendly full lessons are the most comfortable way in"),
    ("relaxed", "pass", "intermediate"): ("max", "focused", "practice-heavy lessons turn what you know into confident answers"),
    ("relaxed", "pass", "advanced"):    ("max", "focused", "you know it already, so practice keeps it fresh without long lessons"),
    ("relaxed", "top", "beginner"):     ("mia", "standard", "clear step-by-step lessons build the foundations a top grade needs"),
    ("relaxed", "top", "intermediate"): ("ada", "standard", "rigorous, structured lessons take you from good to excellent"),
    ("relaxed", "top", "advanced"):     ("ada", "deep", "deep, rigorous lessons cover the edge cases that top grades depend on"),
    ("relaxed", "deep", "beginner"):    ("mia", "standard", "you want real understanding, so we start with clear full lessons and go deeper as you grow"),
    ("relaxed", "deep", "intermediate"): ("socrates", "deep", "you have time and curiosity, so being questioned and exploring the 'why' builds deep understanding"),
    ("relaxed", "deep", "advanced"):    ("socrates", "deep", "you have time and a strong base, so we explore ideas in depth through questions"),
}


def _urgency(hours_left):
    if hours_left is None:
        return "relaxed"
    if hours_left <= 36:
        return "urgent"
    if hours_left <= 24 * 14:
        return "soon"
    return "relaxed"


def _parse_deadline(deadline):
    if not deadline:
        return None
    try:
        d = datetime.fromisoformat(str(deadline).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def recommend(answers: dict, topics: list, user: dict, teachers: dict, today: str = None, done: list = ()) -> dict:
    """Build a study plan. `answers` = {level, deadline (ISO), minutes, goal}. Nothing is saved here."""
    level = answers.get("level") if answers.get("level") in LEVELS else "beginner"
    goal = answers.get("goal") if answers.get("goal") in GOALS else "pass"
    minutes = max(5, min(240, int(answers.get("minutes") or 30)))
    deadline = _parse_deadline(answers.get("deadline"))
    now = datetime.now(timezone.utc)
    hours_left = None if not deadline else max(0.0, (deadline - now).total_seconds() / 3600)
    urgency = _urgency(hours_left)

    teacher, mode, why = RULES[(urgency, goal, level)]
    reasons = [why[0].upper() + why[1:] + "."]
    # little time each day: keep lessons short enough to finish one in a sitting
    if minutes <= 15 and mode in ("standard", "deep"):
        mode = "focused" if urgency != "relaxed" else "standard"
        reasons.append(f"You have about {minutes} minutes a day, so lessons are kept short enough to finish in one sitting.")
    if minutes <= 15 and mode == "deep":
        mode = "standard"

    # what the learner's plan allows
    best = teacher
    if not plans.teacher_allowed(user, teacher):
        teacher = "mia"
        note = (f"{teachers[best]['name']} is your best match and teaches on the {plans.cheapest_plan_for(best)} plan. "
                f"Until then you'll learn with {teachers['mia']['name']}" +
                ("" if plans.ai_allowed(user) else ", or from your own notes on the Free plan") + ".")
    else:
        note = ""

    # schedule
    today_d = date.fromisoformat(today) if today else now.date()
    m = MODES[mode]
    per_day = max(1, minutes // m["minutes"])
    todo = [t for t in topics if t not in set(done)] or list(topics)
    if hours_left is not None:
        days = max(1, math.ceil(hours_left / 24))
        if urgency == "urgent":
            days = 1
    else:
        days = max(1, math.ceil(len(todo) / per_day)) if todo else 7
    days = min(days, 60)
    review_day = hours_left is not None and days >= 3 and len(todo) > 0
    learn_days = days - 1 if review_day else days
    capacity = learn_days * per_day
    spread = max(1, min(per_day, math.ceil(len(todo) / learn_days))) if todo else per_day   # even pace, no cramming
    schedule, i = [], 0
    for dnum in range(learn_days):
        chunk = todo[i:i + spread]
        i += len(chunk)
        if not chunk:
            break
        schedule.append({"date": (today_d + timedelta(days=dnum)).isoformat(), "kind": "learn", "topics": chunk})
    if review_day:
        schedule.append({"date": (today_d + timedelta(days=days - 1)).isoformat(), "kind": "review",
                         "topics": ["Review weak topics + practice quiz"]})
    overflow = todo[capacity:] if len(todo) > capacity else []
    if overflow:
        reasons.append(f"{len(todo)} topics won't all fit before your deadline at this pace; the first {capacity} are "
                       f"scheduled and the rest are marked 'if time allows'. More minutes a day or Glimpse mode would fit more in.")

    # token estimate
    lessons = min(len(todo), capacity) if todo else per_day * days
    usd = round(lessons * m["usd"], 2)
    s = plans.summary(user)
    if user.get("is_admin"):
        budget = {"fits": True, "text": f"About {lessons} AI lessons (≈ ${usd}). Admins are unlimited."}
    elif not plans.ai_allowed(user):
        left = s.get("trial_left", 0)
        budget = {"fits": True, "text": (f"Your first {min(left, lessons)} lessons use your free AI lessons with Mia; the rest "
                                         f"are taught from your own notes at no cost." if left else
                                         "Lessons are taught from your own notes at no cost.")}
    else:
        left_usd = max(0.0, (s.get("limit_usd") or 0) - (s.get("spent_usd") or 0))
        can = int(left_usd / m["usd"]) if m["usd"] else 0
        budget = {"fits": can >= lessons,
                  "text": (f"About {lessons} {m['name']} lessons. Your allowance covers about {can} this month"
                           + (", so you're well covered." if can >= lessons else
                              ". Choose Glimpse or Focused lessons, or upgrade, to fit them all."))}
    budget.update(lessons=lessons, usd=usd)

    return {
        "answers": {"level": level, "goal": goal, "minutes": minutes,
                    "deadline": deadline.isoformat() if deadline else None},
        "urgency": urgency, "hours_left": None if hours_left is None else round(hours_left, 1),
        "best_teacher": best, "teacher": teacher, "teacher_note": note,
        "mode": mode, "mode_info": {k: v for k, v in m.items() if k != "max_tokens"},
        "per_day": per_day, "schedule": schedule, "overflow": overflow,
        "reasons": reasons, "budget": budget, "tips": [], "scores": [],
        "created_at": now.isoformat(),
    }


def today_entry(plan: dict, today: str):
    """The schedule entry for today (or the next one ahead), plus how far behind the learner is."""
    if not plan or not plan.get("schedule"):
        return None
    upcoming = [e for e in plan["schedule"] if e["date"] >= today]
    return upcoming[0] if upcoming else plan["schedule"][-1]


# ---------------------------------------------------------------- coach
def _tip(kind, text, apply):
    return {"id": f"{kind}-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}", "kind": kind, "text": text, "apply": apply}


def coach(plan: dict, topic: str, pct: float, teachers: dict) -> dict:
    """Record a quiz score and, if the plan no longer fits, add one suggestion. Returns the updated plan."""
    plan = dict(plan)
    scores = (plan.get("scores") or []) + [{"topic": topic, "pct": round(pct), "at": datetime.now(timezone.utc).isoformat()}]
    plan["scores"] = scores[-20:]
    tips = [t for t in (plan.get("tips") or []) if not t.get("done")]
    kinds = {t["kind"] for t in tips}
    mode, level = plan.get("mode", "standard"), plan["answers"]["level"]
    recent = [s["pct"] for s in plan["scores"][-3:]]
    idx = MODE_ORDER.index(mode) if mode in MODE_ORDER else 2

    if pct < 50 and "slow_down" not in kinds:
        if idx < 2:
            nxt = MODE_ORDER[idx + 1]
            tips.append(_tip("slow_down", f"That quiz was tough ({round(pct)}%). Switching to {MODES[nxt]['name']} lessons "
                             f"will explain more before testing you.", {"mode": nxt}))
        elif plan.get("teacher") in ("kai", "max", "socrates"):
            tips.append(_tip("slow_down", f"That quiz was tough ({round(pct)}%). {teachers['mia']['name']} explains things "
                             f"more gently, one small step at a time. Want to try her?", {"teacher": "mia"}))
    elif len(recent) == 3 and min(recent) >= 85:
        if level != "advanced" and "level_up" not in kinds:
            new = "intermediate" if level == "beginner" else "advanced"
            tips.append(_tip("level_up", f"Three quizzes in a row at {min(recent)}% or more. You're beyond '{level}': "
                             f"update your level to {new} and re-plan?", {"level": new}))
        elif plan.get("urgency") != "relaxed" and idx >= 2 and "speed_up" not in kinds:
            nxt = MODE_ORDER[idx - 1]
            tips.append(_tip("speed_up", f"You're acing these ({min(recent)}%+). {MODES[nxt]['name']} lessons would cover "
                             f"the rest faster and use fewer AI lessons.", {"mode": nxt}))
        elif plan.get("urgency") == "relaxed" and plan["answers"]["goal"] == "deep" and mode != "deep" and "go_deeper" not in kinds:
            tips.append(_tip("go_deeper", f"You're mastering this ({min(recent)}%+). Ready for Deep dive lessons?",
                             {"mode": "deep"}))
    plan["tips"] = tips[-3:]
    return plan
