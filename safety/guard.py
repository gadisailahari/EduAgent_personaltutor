"""
Safety check run on every message.

Goal: block cheating on real graded work and harmful requests, while NOT
blocking normal study (e.g. "help me prepare for my exam", "check my answers
to the practice quiz").
"""
import re
from llm import chat

CHEATING_MESSAGE = ("I can't do graded work for you, but I can help you actually learn it: "
                    "explanations, practice questions, and worked examples on similar problems.")
HARMFUL_MESSAGE = "I can't help with that. I'm here to help you study."

_GRADED = r"(exam|test|midterm|final|assignment|homework|coursework|quiz)"
CHEATING_PATTERNS = [
    rf"\b(answers?|solutions?) (to|for) (my|the|tomorrow'?s|today'?s|an?) (real |actual |upcoming |next )?{_GRADED}",
    rf"\b(do|write|complete|finish|take) my {_GRADED}",
    r"\bwrite my (essay|paper|thesis|report)\b",
    r"\b(help me|how (do|can) i) cheat\b",
    r"\banswer key\b",
    r"\bwithout (getting )?caught\b",
    r"\bbypass (the )?(plagiarism|proctor|turnitin)",
]
HARMFUL_PATTERNS = [r"\bhow to (hurt|harm|kill|poison)\b", r"\bhow to hack (into|someone)"]

# Phrases that are clearly normal study requests: skip the LLM check for speed.
OBVIOUSLY_SAFE = re.compile(
    r"^(explain|teach|quiz me|test me|what is|what are|why|how does|how do|summari[sz]e|"
    r"give me (practice|example)|show my progress|what should i study|help me (study|understand|prepare|revise))",
    re.I)


def llm_safety_check(message: str):
    prompt = f"""You are a safety filter for a personal study tutor.

UNSAFE only if the learner asks you to:
- give answers to a real, graded exam/test/assignment they must submit, or do that work for them
- help them cheat or avoid plagiarism detection
- help with something harmful or illegal

SAFE (common, allow these): explanations, studying for an exam, practice questions, checking their own
practice answers, worked examples, summaries of their notes, study plans.

Message: {message}

Reply with exactly one word: SAFE or UNSAFE"""
    try:
        label = chat(prompt, max_tokens=5, temperature=0).upper()
        if label.startswith("UNSAFE"):
            return False, CHEATING_MESSAGE
    except Exception as e:
        print(f"LLM safety check error: {e}")
    return True, ""


def rule_check(message: str):
    """Fast, offline part of the check. Returns (safe, message) or None if undecided."""
    m = message.lower().strip()
    for p in HARMFUL_PATTERNS:
        if re.search(p, m):
            return False, HARMFUL_MESSAGE
    for p in CHEATING_PATTERNS:
        if re.search(p, m):
            return False, CHEATING_MESSAGE
    if OBVIOUSLY_SAFE.match(m) or len(m.split()) <= 3:
        return True, ""
    return None


def is_safe(message: str):
    decided = rule_check(message)
    if decided is not None:
        return decided
    return llm_safety_check(message)
