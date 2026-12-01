from llm import chat
from memory.long_term_db import get_module, normalize_topic
from course_map import get_topic_names

VALID_INTENTS = ["EXPLAIN", "QUIZ", "SOLVE", "FEEDBACK", "MEMORY", "GENERAL"]

INTENT_PROMPT = """You are an intent classifier for a personal study tutor.

The learner is currently studying the module: {module_name}

Classify the learner's message into EXACTLY ONE of these intents:
- EXPLAIN: wants to learn or understand a concept, or asks a "what/why/how" question about the subject
- QUIZ: wants a quiz, practice questions, flashcards, or to test themselves
- SOLVE: wants a specific problem (math, coding, worked exercise) solved step by step
- FEEDBACK: submitted their own answer or work for evaluation
- MEMORY: asks about progress, weak areas, past sessions, or what to study next
- GENERAL: greeting, small talk, or study advice not about a specific concept

Rules:
- "yes", "sure", "okay", "go ahead" right after the tutor offered a quiz -> QUIZ
- "what am I weak at", "show my progress", "what should I study next", "how am I doing" -> MEMORY

Reply with ONLY the intent word.

Recent chat:
{chat_history}

Learner message:
{message}

Intent:"""


def classify_intent(message: str, chat_history: str = "", module_id: str = None) -> str:
    module = get_module(module_id)
    try:
        intent = chat(INTENT_PROMPT.format(
            module_name=module["name"] if module else "(none selected)",
            message=message,
            chat_history=chat_history or "No recent chat."),
            max_tokens=10, temperature=0).upper().strip(" .")
        return intent if intent in VALID_INTENTS else "GENERAL"
    except Exception as e:
        print(f"Intent classification error: {e}")
        return "GENERAL"


def resolve_topic(message: str, module_id: str, chat_history: str = "", last_topic: str = "") -> str:
    """
    Map the learner's message to one topic on the module roadmap.
    Returns: an exact roadmap topic, "off_topic", or "unknown".
    """
    topics = get_topic_names(module_id)
    if not topics:
        return "unknown"
    module = get_module(module_id)

    prompt = f"""You map a learner's message to a topic in their study module.

Module: {module['name']}
{('Module goal: ' + module['description']) if module['description'] else ''}

Roadmap topics (exact names):
{chr(10).join('- ' + t for t in topics)}

Recent chat:
{chat_history or "No recent chat"}

Last studied topic: {last_topic or "None"}

Learner message:
{message}

Instructions:
1. If the message is about one roadmap topic (or a sub-idea that clearly belongs to it), return that topic name exactly.
2. If the message says "this", "that", "it", "yes please", "quiz me on this", return the last studied topic if it is on the roadmap.
3. If the message is about a subject clearly outside this module, return OFF_TOPIC.
4. Otherwise return UNKNOWN.

Reply with only the topic name, OFF_TOPIC, or UNKNOWN."""

    try:
        result = normalize_topic(chat(prompt, max_tokens=30, temperature=0))
    except Exception as e:
        print(f"Topic resolver error: {e}")
        return "unknown"

    if result in topics:
        return result
    if result in ("off_topic", "off topic"):
        return "off_topic"
    # tolerate small formatting drift ("- loops", "Topic: loops")
    for t in topics:
        if t in result:
            return t
    return "unknown"


# Backward-compatible name used by older code
def resolve_topic_with_groq(message: str, chat_history: str = "", last_topic: str = "", module_id: str = None) -> str:
    return resolve_topic(message, module_id, chat_history, last_topic)
