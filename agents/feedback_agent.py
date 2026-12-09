from llm import chat, parse_json, persona_intro
from course_map import get_course_summary
from memory.long_term_db import (
    get_learner_profile, get_module, update_weak_topics, update_strong_topics,
    remove_weak_topic, remove_strong_topic, save_quiz_attempt, add_completed_topic,
)

PASS_MARK = 0.7


def _is_correct(student_answer: str, correct_answer: str) -> bool:
    a, b = (student_answer or "").strip().lower(), (correct_answer or "").strip().lower()
    if a == b:
        return True
    # same option letter ("b. ...")
    return len(a) > 1 and len(b) > 1 and a[:2] == b[:2] and a[1] in ".)"


def _batch_feedback(topic: str, items: list, module_id: str = None) -> list:
    """One LLM call for all questions. Falls back to the stored explanation."""
    listing = "\n\n".join(
        f"Q{i+1}: {it['question']}\nLearner answered: {it['student']}\nCorrect: {it['correct_answer']}\n"
        f"Result: {'CORRECT' if it['correct'] else 'WRONG'}\nExplanation: {it['explanation']}"
        for i, it in enumerate(items))
    prompt = f"""{persona_intro(module_id)}
The learner just took a quiz on "{topic}". Give feedback for each question (2-3 sentences each).
- Correct: confirm briefly and reinforce the key idea.
- Wrong: say what was off, explain the right idea plainly, and encourage them.

{listing}

Return ONLY a JSON array of {len(items)} strings, one per question, in order."""
    try:
        data = parse_json(chat(prompt, max_tokens=180 * len(items) + 100, temperature=0.5))
        if isinstance(data, list) and len(data) == len(items):
            return [str(x) for x in data]
    except Exception as e:
        print(f"Feedback error: {e}")
    return [("Correct! " if it["correct"] else f"The answer is {it['correct_answer']}. ") + it["explanation"]
            for it in items]


def evaluate_quiz_results(student_id: str, module_id: str, topic: str, questions: list, student_answers: list,
                          use_ai: bool = True) -> dict:
    items, mistakes, score = [], [], 0
    for q, ans in zip(questions, student_answers):
        ok = _is_correct(ans, q.get("answer", ""))
        score += ok
        if not ok:
            mistakes.append(q.get("question", ""))
        items.append({"question": q.get("question", ""), "student": ans, "correct_answer": q.get("answer", ""),
                      "explanation": q.get("explanation", ""), "correct": ok})

    if use_ai:
        feedback = _batch_feedback(topic, items, module_id) if items else []
    else:   # Free plan: no AI, use the explanation stored with each question
        feedback = [("Correct! " if it["correct"] else f"The answer is {it['correct_answer']}. ") + it["explanation"]
                    for it in items]
    save_quiz_attempt(student_id, module_id, topic, score, len(questions), mistakes)

    if questions:
        if score >= len(questions) * PASS_MARK:
            remove_weak_topic(student_id, module_id, topic)
            update_strong_topics(student_id, module_id, topic)
            add_completed_topic(student_id, module_id, topic)
        else:
            remove_strong_topic(student_id, module_id, topic)
            update_weak_topics(student_id, module_id, topic)

    return {
        "score": score,
        "total": len(questions),
        "percentage": round(score / len(questions) * 100) if questions else 0,
        "feedback_items": [{"question": it["question"], "correct": it["correct"], "feedback": fb,
                            "correct_answer": it["correct_answer"]} for it, fb in zip(items, feedback)],
    }


def generate_progress_report(student_id: str, module_id: str = None) -> str:
    profile = get_learner_profile(student_id, module_id)
    if not profile:
        return "No learning data yet. Start a session to track your progress!"
    module = get_module(profile.get("module_id"))
    summary = get_course_summary(profile.get("module_id"), profile["completed_topics"], profile["weak_topics"])
    prompt = f"""{persona_intro(profile.get('module_id'))} Write a short, personal progress note for {profile.get('name', 'the learner')}.

Module: {module['name'] if module else 'none'}
Completion: {summary['completion_percent']}% ({summary['completed_count']}/{summary['total_topics']} topics passed with 70%+)
Strong topics: {', '.join(profile['strong_topics']) or 'none yet'}
Weak topics: {', '.join(profile['weak_topics']) or 'none yet'}
Last topic: {profile.get('last_topic') or 'n/a'}
Recent quizzes: {profile['recent_quiz_attempts']}
Suggested next topic: {summary['recommended_next_topic'] or 'review weak topics'}

In 3-4 sentences: name a real strength, the most useful thing to improve, and a concrete next step.
Be warm and honest; progress is gradual."""
    try:
        return chat(prompt, max_tokens=300, temperature=0.7)
    except Exception as e:
        return f"(Couldn't write the progress note right now: {e})"
