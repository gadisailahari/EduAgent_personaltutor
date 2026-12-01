"""
Course maps for every study module.

Each module has an ordered list of topics with prerequisites (stored in SQLite,
see memory/long_term_db.py). These helpers turn that roadmap + a learner's
progress into "what's left" and "what to study next".

The Python Fundamentals structure below is only the sample module seeded on
first run; your own modules are created from the app.
"""
from memory.long_term_db import get_module, get_module_topics, normalize_topic

SAMPLE_COURSE_NAME = "Python Fundamentals"
SAMPLE_COURSE_STRUCTURE = [
    {"topic": "variables and data types", "prerequisites": []},
    {"topic": "operators", "prerequisites": ["variables and data types"]},
    {"topic": "conditionals", "prerequisites": ["operators"]},
    {"topic": "loops", "prerequisites": ["conditionals"]},
    {"topic": "functions", "prerequisites": ["conditionals"]},
    {"topic": "lists", "prerequisites": ["loops"]},
    {"topic": "dictionaries", "prerequisites": ["lists"]},
    {"topic": "debugging basics", "prerequisites": ["functions"]},
    {"topic": "searching basics", "prerequisites": ["loops", "lists"]},
    {"topic": "sorting basics", "prerequisites": ["loops", "lists"]},
    {"topic": "recursion", "prerequisites": ["functions"]},
    {"topic": "data structures", "prerequisites": ["lists", "dictionaries"]},
]


def get_topic_names(module_id: str) -> list:
    return [t["topic"] for t in get_module_topics(module_id)]


def is_course_topic(module_id: str, topic: str) -> bool:
    return normalize_topic(topic) in get_topic_names(module_id)


def get_remaining_topics(module_id: str, completed_topics: list) -> list:
    done = {normalize_topic(t) for t in completed_topics}
    return [t for t in get_topic_names(module_id) if t not in done]


def get_course_completion_percent(module_id: str, completed_topics: list) -> int:
    topics = get_topic_names(module_id)
    if not topics:
        return 0
    done = {normalize_topic(t) for t in completed_topics} & set(topics)
    return round(len(done) / len(topics) * 100)


def get_recommended_next_topic(module_id: str, completed_topics: list, weak_topics: list = None):
    """First unfinished topic whose prerequisites are done. Weak topics win if no new topic is unlocked."""
    done = {normalize_topic(t) for t in completed_topics}
    for info in get_module_topics(module_id):
        if info["topic"] not in done and all(p in done for p in info["prerequisites"]):
            return info["topic"]
    remaining = get_remaining_topics(module_id, completed_topics)
    if remaining:
        return remaining[0]
    if weak_topics:
        return weak_topics[0]
    return None


def get_topic_prerequisites(module_id: str, topic: str) -> list:
    topic = normalize_topic(topic)
    for info in get_module_topics(module_id):
        if info["topic"] == topic:
            return info["prerequisites"]
    return []


def get_off_topic_redirect_message(module_id: str) -> str:
    module = get_module(module_id)
    name = module["name"] if module else "current"
    topics = get_topic_names(module_id)
    sample = ", ".join(topics[:5]) if topics else "the topics you add to it"
    return (f"That topic isn't on the roadmap for your **{name}** module, so I won't track a quiz on it here. "
            f"I can quiz you on topics like {sample}. You can also add it as a new topic from the "
            f"**Roadmap** panel, or switch to another module in the sidebar.")


def get_course_summary(module_id: str, completed_topics: list, weak_topics: list) -> dict:
    module = get_module(module_id) or {"name": "No module"}
    topics = get_topic_names(module_id)
    remaining = get_remaining_topics(module_id, completed_topics)
    pct = get_course_completion_percent(module_id, completed_topics)
    return {
        "course_name": module["name"],
        "total_topics": len(topics),
        "completed_topics": [t for t in completed_topics if t in topics],
        "completed_count": len(topics) - len(remaining),
        "remaining_topics": remaining,
        "remaining_count": len(remaining),
        "weak_topics": weak_topics,
        "completion_percent": pct,
        "recommended_next_topic": get_recommended_next_topic(module_id, completed_topics, weak_topics),
        "course_complete": bool(topics) and pct == 100,
    }
