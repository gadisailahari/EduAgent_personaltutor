import re
from llm import chat, parse_json, persona_intro
from rag.retriever import retrieve, NO_NOTES
from tools.wikipedia_tool import search_wikipedia
from tools.sympy_tool import solve_math
from memory.long_term_db import update_last_topic
from agents.module_builder import module_overview

VAGUE_PHRASES = {"yes", "yes please", "sure", "okay", "ok", "go ahead", "my learning", "that", "this", "it"}

_PREFIXES = [
    "i would like to have a practice quiz on ", "i would like to have a quiz on ", "i would like a quiz on ",
    "i would like to have a ", "i would like a ", "i would like ", "i want to have a quiz on ",
    "i want a quiz on ", "i want to learn about ", "i want to learn ", "i want to ", "i want ",
    "can you please ", "could you please ", "can you ", "could you ", "please ", "would you ",
    "give me a quiz on ", "give me 3 practice questions on ", "give me practice questions on ",
    "practice questions on ", "practice questions for ", "quiz me on ", "test me on ", "quiz me ", "test me ",
    "explain ", "teach me about ", "teach me ", "what is ", "what are ", "help me understand ",
    "tell me about ", "on ",
]
_ENDINGS = ["then give me 3 practice questions", "then give me practice questions",
            "give me 3 practice questions", "give me practice questions", "to me"]


def clean_topic(text: str) -> str:
    """Strip request phrasing ('quiz me on ...') to get the bare topic. Keeps symbols like C++."""
    text = (text or "").lower().strip()
    text = re.sub(r"[\"'`?!]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    for _ in range(2):  # "can you please quiz me on X"
        for p in _PREFIXES:
            if text.startswith(p):
                text = text[len(p):].strip()
                break
    for e in _ENDINGS:
        if text.endswith(e):
            text = text[: -len(e)].strip()
            break
    text = re.sub(r"\b(please|now|today|thanks|thank you)$", "", text).strip(" .,")
    return "" if text in VAGUE_PHRASES else text


extract_topic_from_message = clean_topic


def _notes_context(query: str, module_id: str, top_k: int = 4):
    chunks = retrieve(query, module_id, top_k=top_k)
    has_notes = bool(chunks) and chunks[0] != NO_NOTES
    return ("\n\n".join(chunks) if has_notes else ""), has_notes


def explain_concept(message: str, student_profile: dict, chat_history: str,
                    student_id: str = None, module_id: str = None, topic: str = "") -> str:
    query = topic or message
    rag_context, has_notes = _notes_context(f"{query}\n{message}", module_id)

    wiki_info = ""
    if not has_notes:
        wiki_topic = topic or clean_topic(message)
        if wiki_topic and len(wiki_topic.split()) <= 6:
            wiki_info = search_wikipedia(wiki_topic)
            if wiki_info.startswith(("No Wikipedia", "Wikipedia lookup failed")):
                wiki_info = ""

    level = student_profile.get("level", "beginner")
    weak = student_profile.get("weak_topics", [])
    weak_note = f"The learner has struggled with: {', '.join(weak)}. Be extra clear if related." if weak else ""

    prompt = f"""{persona_intro(module_id)}

{module_overview(module_id)}
Learner level: {level}
{weak_note}

Recent chat:
{chat_history}

Learner's own notes (PRIMARY source; prefer their wording and examples):
{rag_context or "(no matching notes for this question)"}

Background (Wikipedia, use only if notes are missing):
{wiki_info or "(none)"}

Learner's question: {message}
{f"Topic: {topic}" if topic else ""}

How to answer:
1. Explain clearly at the {level} level, building from what they already know.
2. If you used their notes, say which file the key idea comes from (e.g. "from your notes in lecture3.pdf").
3. Give 1-2 concrete examples or an analogy.
4. Finish with one quick check-your-understanding question, then offer: "Want me to quiz you on this?"
5. Keep it under 400 words. Use markdown headings/bullets only if they help."""

    response = chat(prompt, max_tokens=900, temperature=0.6)

    if student_id and module_id:
        t = topic or clean_topic(message)
        if t and len(t.split()) <= 4:
            update_last_topic(student_id, module_id, t)
    return response


def _normalize_question(q: dict):
    """Make sure each question has 4 'A. ...' options and an answer that matches one of them."""
    options = [str(o).strip() for o in q.get("options", []) if str(o).strip()]
    if len(options) < 2 or not q.get("question"):
        return None
    letters = "ABCDEFGH"
    fixed = []
    for i, o in enumerate(options):
        fixed.append(o if re.match(r"^[A-H][.)]\s", o) else f"{letters[i]}. {o}")
    answer = str(q.get("answer", "")).strip()
    match = None
    m = re.match(r"^([A-H])(?:[.)]|$)", answer)
    if m:
        match = next((o for o in fixed if o.startswith(m.group(1))), None)
    if not match:
        match = next((o for o in fixed if answer and (answer.lower() in o.lower() or o.lower() in answer.lower())), None)
    if not match:
        return None
    return {"question": q["question"].strip(), "options": fixed, "answer": match,
            "explanation": str(q.get("explanation", "")).strip()}


def generate_quiz(topic: str, student_profile: dict, module_id: str = None, num_questions: int = 5) -> dict:
    topic = clean_topic(topic) or topic
    level = student_profile.get("level", "beginner")
    weak = student_profile.get("weak_topics", [])
    rag_context, has_notes = _notes_context(topic, module_id, top_k=5)
    recent_mistakes = [a for a in student_profile.get("recent_quiz_attempts", []) if a.get("topic") == topic]

    prompt = f"""{persona_intro(module_id)} You are writing a practice quiz.

{module_overview(module_id)}
Quiz topic: {topic}
Learner level: {level}
{f"Weak areas to revisit if related: {', '.join(weak)}" if weak else ""}
{f"Previous attempts on this topic: {recent_mistakes}" if recent_mistakes else ""}

Learner's notes on this topic:
{rag_context or "(none found; use your own knowledge of the topic)"}

Instructions:
1. Write exactly {num_questions} multiple-choice questions about "{topic}".
2. If notes are given, base questions on them. Stay on the topic.
3. Mix recall, understanding, and one or two application questions.
4. Each question: 4 options labeled "A. ", "B. ", "C. ", "D. ", exactly one correct answer, and a 1-2 sentence explanation.
5. The "answer" field must be copied exactly from one of the options.

Return ONLY a JSON array:
[{{"question": "...", "options": ["A. ...", "B. ...", "C. ...", "D. ..."], "answer": "B. ...", "explanation": "..."}}]"""

    raw = ""
    try:
        raw = chat(prompt, max_tokens=300 * num_questions + 300, temperature=0.5)
        data = parse_json(raw)
        questions = [q for q in (_normalize_question(x) for x in data if isinstance(x, dict)) if q]
        return {"questions": questions, "topic": topic}
    except Exception as e:
        return {"questions": [], "topic": topic, "error": str(e), "raw": raw}


def solve_problem(message: str, student_profile: dict, chat_history: str, module_id: str = None) -> str:
    math_keywords = ["derivative", "integral", "solve", "factor", "simplify", "equation", "="]
    math_result = ""
    if any(kw in message.lower() for kw in math_keywords):
        expressions = [w for w in message.split() if any(c.isdigit() or c in "+-*/^()=" for c in w)]
        if expressions:
            math_result = solve_math(" ".join(expressions))
            if math_result.startswith("Could not solve"):
                math_result = ""

    rag_context, _ = _notes_context(message, module_id, top_k=2)

    prompt = f"""{persona_intro(module_id)} You are walking the learner through a problem.

{module_overview(module_id)}
Learner level: {student_profile.get("level", "beginner")}

Recent chat:
{chat_history}

Relevant notes:
{rag_context or "(none)"}

Exact computation from SymPy (trust this if present):
{math_result or "(none)"}

Problem: {message}

Work through it step by step:
1. Say what is being asked.
2. Show each step with a short reason.
3. Check the answer.
4. Point out a common mistake to avoid.
5. End with a similar practice problem for them to try."""

    return chat(prompt, max_tokens=1000, temperature=0.3)
