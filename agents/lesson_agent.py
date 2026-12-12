"""
Whiteboard lessons.

Claude plans a lesson as a list of steps. Each step has:
  - "title": short heading for the step
  - "say":   what the teacher says out loud (plain spoken English, no symbols)
  - "board": what gets drawn on the blackboard during that step (a list of elements)

Board element types the front end knows how to draw:
  {"type": "heading", "text": "..."}
  {"type": "text",    "text": "markdown, inline math as $x^2$"}
  {"type": "math",    "latex": "E = mc^2"}                         (display equation)
  {"type": "list",    "items": ["...", "..."], "ordered": true}
  {"type": "diagram", "mermaid": "flowchart LR\n A-->B"}           (flowcharts, cycles, timelines)
  {"type": "graph",   "functions": [{"expr": "x^2", "label": "y = x^2"}], "x": [-5, 5]}
  {"type": "code",    "language": "python", "code": "..."}
  {"type": "table",   "headers": ["...", "..."], "rows": [["...", "..."]]}
  {"type": "callout", "variant": "tip" | "warning" | "example" | "key", "text": "..."}
"""
import re
from llm import chat, parse_json, persona_intro
from rag.retriever import retrieve, NO_NOTES
from memory.long_term_db import get_learner_profile, update_last_topic, get_module
from agents.module_builder import module_overview

ELEMENT_TYPES = {"heading", "text", "math", "list", "diagram", "graph", "code", "table", "callout"}
GRAPH_EXPR = re.compile(r"^[0-9x+\-*/^().,\s a-z]*$")
GRAPH_FUNCS = {"sin", "cos", "tan", "sqrt", "log", "ln", "exp", "abs", "pi", "e", "x"}

BOARD_GUIDE = """Board element types (use the ones that fit the subject):
- {"type":"heading","text":"..."}
- {"type":"text","text":"short markdown; inline math as $...$"}
- {"type":"math","latex":"LaTeX for one displayed equation or derivation line"}
- {"type":"list","items":["...","..."],"ordered":false}
- {"type":"diagram","mermaid":"valid Mermaid code: flowchart TD/LR, sequenceDiagram, or timeline. Keep node labels short, no quotes or parentheses inside labels"}
- {"type":"graph","functions":[{"expr":"x^2-4","label":"y = x^2 - 4"}],"x":[-5,5]}  (expr uses x, + - * / ^, sin cos tan sqrt log exp abs, pi)
- {"type":"code","language":"python","code":"..."}
- {"type":"table","headers":["...","..."],"rows":[["...","..."]]}
- {"type":"callout","variant":"tip|warning|example|key","text":"..."}"""


def _notes_for(query: str, module_id: str, top_k: int = 6) -> str:
    chunks = retrieve(query, module_id, top_k=top_k)
    return "" if not chunks or chunks[0] == NO_NOTES else "\n\n".join(chunks)


def _clean_element(el):
    if not isinstance(el, dict) or el.get("type") not in ELEMENT_TYPES:
        return None
    t = el["type"]
    if t in ("heading", "text", "callout") and not str(el.get("text", "")).strip():
        return None
    if t == "math" and not str(el.get("latex", "")).strip():
        return None
    if t == "list":
        items = [str(i) for i in el.get("items", []) if str(i).strip()]
        if not items:
            return None
        el["items"] = items
    if t == "diagram" and not str(el.get("mermaid", "")).strip():
        return None
    if t == "graph":
        funcs = []
        for f in el.get("functions", [])[:4]:
            expr = str(f.get("expr", "")).strip().lower() if isinstance(f, dict) else ""
            words = set(re.findall(r"[a-z]+", expr))
            if expr and GRAPH_EXPR.match(expr) and words <= GRAPH_FUNCS:
                funcs.append({"expr": expr, "label": str(f.get("label") or f"y = {expr}")})
        if not funcs:
            return None
        el["functions"] = funcs
        x = el.get("x") or [-5, 5]
        try:
            el["x"] = [float(x[0]), float(x[1])] if float(x[0]) < float(x[1]) else [-5.0, 5.0]
        except (TypeError, ValueError, IndexError):
            el["x"] = [-5.0, 5.0]
    if t == "code" and not str(el.get("code", "")).strip():
        return None
    if t == "table":
        headers = [str(h) for h in el.get("headers", [])]
        rows = [[str(c) for c in r] for r in el.get("rows", []) if isinstance(r, list)]
        if not headers or not rows:
            return None
        el["headers"], el["rows"] = headers, rows
    return el


def _clean_steps(raw) -> list:
    steps = raw.get("steps", []) if isinstance(raw, dict) else raw
    out = []
    for s in steps if isinstance(steps, list) else []:
        if not isinstance(s, dict):
            continue
        board = [e for e in (_clean_element(x) for x in s.get("board", [])) if e]
        say = str(s.get("say", "")).strip()
        if not say and not board:
            continue
        out.append({"title": str(s.get("title", "")).strip() or "Step", "say": say, "board": board})
    return out


MODE_PLANS = {
    "glimpse": ("3 to 5 steps. This is a quick revision for a learner short on time: the key idea in one line, the essential definitions or formulas, the most common exam trap, then a two-line recap and ONE quick check question. No long stories or history.", 2500),
    "focused": ("5 to 7 steps. Exam-focused: cover only what is likely to be examined, one worked exam-style example, a common mistake to avoid, then a short recap and ONE check question.", 4500),
    "standard": ("6 to 10 steps that build on each other:\n1. Hook: why this matters, with a concrete everyday example.\n2. Core ideas, one per step, each with something drawn on the board.\n3. At least one fully worked example (show each line of working on the board).\n4. A common mistake to avoid.\n5. Final step: a short recap, then ONE check question for the learner (put the question in a \"key\" callout).", 7000),
    "deep": ("8 to 12 steps for a learner who wants deep understanding: the intuition and why it works, where the idea comes from, two worked examples of increasing difficulty, connections to related topics, an edge case, a common misconception, then a recap and ONE thought-provoking check question (in a \"key\" callout).", 9000),
}


def build_lesson(module_id: str, topic: str, student_id: str, request: str = "", mode: str = "standard") -> dict:
    """Plan a full blackboard lesson on `topic` (or on the learner's own request, e.g. a homework problem)."""
    profile = get_learner_profile(student_id, module_id)
    level = profile.get("level", "beginner")
    weak = profile.get("weak_topics", [])
    subject = request.strip() or topic
    notes = _notes_for(subject, module_id)

    plan_text, max_tokens = MODE_PLANS.get(mode, MODE_PLANS["standard"])
    prompt = f"""{persona_intro(module_id)}

{module_overview(module_id)}
Learner level: {level}
{f"Topics the learner finds hard: {', '.join(weak)}" if weak else ""}

You are teaching a live lesson on a blackboard. You speak while you draw.
Lesson subject: {subject}

The learner's own notes (teach FROM these when relevant; use their wording and examples):
{notes or "(no matching notes: teach from your own knowledge)"}

Plan the lesson as {plan_text}

Rules:
- "say" is what you speak aloud: natural, conversational, 2 to 5 sentences, in your teaching style.
  Never put LaTeX, markdown or code symbols in "say"; read equations the way a person would say them.
- "board" holds 1 to 4 elements per step. Boards are concise: key words, equations, diagrams, not paragraphs.
- Use math elements for equations, graph elements for functions, diagram elements for processes/cycles/relationships,
  code elements for programming, table elements for comparisons. Pick what suits the subject.
- If the subject is a specific problem (e.g. homework), solve it step by step and explain each move.

{BOARD_GUIDE}

Return ONLY JSON:
{{"title": "lesson title", "steps": [{{"title": "...", "say": "...", "board": [ ...elements... ]}}]}}"""

    raw = parse_json(chat(prompt, max_tokens=max_tokens))
    steps = _clean_steps(raw)
    if not steps:
        raise ValueError("The lesson came back empty. Please try again.")
    title = (raw.get("title") if isinstance(raw, dict) else None) or subject
    update_last_topic(student_id, module_id, topic or subject[:60])
    return {"title": str(title), "topic": topic or subject, "steps": steps, "used_notes": bool(notes), "depth": mode}


def answer_in_lesson(module_id: str, lesson_title: str, steps_so_far: list, question: str) -> list:
    """The learner interrupted. Reply with 1-3 extra blackboard steps."""
    recap = "\n".join(f"- {s.get('title', '')}: {s.get('say', '')[:200]}" for s in steps_so_far[-6:])
    notes = _notes_for(f"{lesson_title} {question}", module_id, top_k=3)
    prompt = f"""{persona_intro(module_id)}

You are in the middle of a blackboard lesson: "{lesson_title}".
What you've covered so far:
{recap or "(just started)"}

Relevant notes:
{notes or "(none)"}

The learner interrupts: "{question}"

Answer them on the blackboard in 1 to 3 short steps (same format as the lesson), then hand back to the lesson.
If they ask for another example, give a new worked example. If they ask you to explain differently, use a
different angle or analogy than before. Keep "say" conversational with no symbols.

{BOARD_GUIDE}

Return ONLY JSON: {{"steps": [{{"title": "...", "say": "...", "board": [ ... ]}}]}}"""
    steps = _clean_steps(parse_json(chat(prompt, max_tokens=3000)))
    if not steps:
        raise ValueError("I couldn't answer that on the board. Try rephrasing.")
    return steps
