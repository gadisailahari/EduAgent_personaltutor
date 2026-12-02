from typing import TypedDict, Optional
from langgraph.graph import StateGraph, END
from agents.coordinator import classify_intent, resolve_topic
from agents.concept_quiz_agent import explain_concept, generate_quiz, solve_problem, clean_topic
from agents.feedback_agent import generate_progress_report
from agents.module_builder import module_overview
from memory.long_term_db import get_learner_profile, get_tutor_settings
from safety.guard import is_safe
from course_map import get_off_topic_redirect_message, get_course_summary, get_recommended_next_topic
from llm import chat, persona_intro


class AgentState(TypedDict, total=False):
    student_id: str
    module_id: str
    message: str
    intent: str
    response: str
    quiz_data: Optional[dict]
    profile: dict
    chat_history: str
    safe: bool
    safety_message: str
    off_topic: bool
    resolved_topic: str


def safety_node(state: AgentState) -> AgentState:
    safe, msg = is_safe(state["message"])
    print(f"[SAFETY] safe={safe}")
    return {**state, "safe": safe, "safety_message": msg}


def coordinator_node(state: AgentState) -> AgentState:
    module_id = state.get("module_id")
    intent = classify_intent(state["message"], state.get("chat_history", ""), module_id)
    profile = get_learner_profile(state["student_id"], module_id)

    resolved, off_topic = "", False
    if intent in ("EXPLAIN", "QUIZ", "SOLVE"):
        r = resolve_topic(state["message"], module_id, state.get("chat_history", ""), profile.get("last_topic", ""))
        if r == "off_topic":
            off_topic = intent == "QUIZ"  # only quizzes are kept on-roadmap; explanations are always allowed
        elif r != "unknown":
            resolved = r

    print(f"[COORDINATOR] intent={intent} resolved={resolved!r} off_topic={off_topic}")
    return {**state, "intent": intent, "profile": profile, "off_topic": off_topic, "resolved_topic": resolved}


def concept_node(state: AgentState) -> AgentState:
    response = explain_concept(state["message"], state["profile"], state.get("chat_history", ""),
                               state["student_id"], state.get("module_id"), state.get("resolved_topic", ""))
    return {**state, "response": response}


def quiz_node(state: AgentState) -> AgentState:
    profile = state["profile"]
    module_id = state.get("module_id")
    topic = (state.get("resolved_topic")
             or clean_topic(state["message"])
             or profile.get("last_topic")
             or get_recommended_next_topic(module_id, profile.get("completed_topics", []))
             or "")
    if not topic:
        return {**state, "response": "Which topic should I quiz you on?", "quiz_data": None}

    try:
        n = int(get_tutor_settings().get("quiz_length", 5))
    except ValueError:
        n = 5
    quiz_data = generate_quiz(topic, profile, module_id, num_questions=n)
    if quiz_data.get("questions"):
        response = (f"Here's a {len(quiz_data['questions'])}-question quiz on **{quiz_data['topic']}**. "
                    f"Answer below and hit **Submit**.")
    else:
        response = f"I couldn't build a quiz on **{topic}** just now. Try again, or rephrase the topic."
        quiz_data = None
    return {**state, "response": response, "quiz_data": quiz_data}


def solve_node(state: AgentState) -> AgentState:
    response = solve_problem(state["message"], state["profile"], state.get("chat_history", ""), state.get("module_id"))
    return {**state, "response": response}


def memory_node(state: AgentState) -> AgentState:
    profile = state["profile"]
    module_id = state.get("module_id")
    s = get_course_summary(module_id, profile.get("completed_topics", []), profile.get("weak_topics", []))
    structured = (
        f"**📘 Module:** {s['course_name']}\n\n"
        f"**📊 Completion:** {s['completion_percent']}% ({s['completed_count']}/{s['total_topics']} topics)\n\n"
        f"**✅ Passed:** {', '.join(s['completed_topics']) or 'none yet'}\n\n"
        f"**⚠️ Needs work:** {', '.join(s['weak_topics']) or 'none'}\n\n"
        f"**📚 Remaining:** {', '.join(s['remaining_topics']) or 'nothing, module complete!'}\n\n"
        f"**➡️ Next up:** {s['recommended_next_topic'] or 'review your weak topics'}"
    )
    report = generate_progress_report(state["student_id"], module_id)
    return {**state, "response": structured + "\n\n**💡 Feedback:** " + report}


def general_node(state: AgentState) -> AgentState:
    prompt = f"""{module_overview(state.get('module_id'))}

Recent chat:
{state.get('chat_history', '')}

Learner: {state['message']}"""
    try:
        response = chat(prompt, max_tokens=400, temperature=0.7,
                        system=persona_intro(state.get('module_id')) + " Keep replies brief and steer gently back to studying.")
    except Exception as e:
        response = f"Sorry, I couldn't reach the language model: {e}"
    return {**state, "response": response}


def safety_response_node(state: AgentState) -> AgentState:
    return {**state, "response": state["safety_message"]}


def off_topic_response_node(state: AgentState) -> AgentState:
    return {**state, "response": get_off_topic_redirect_message(state.get("module_id"))}


def route_by_intent(state: AgentState) -> str:
    if state.get("off_topic"):
        return "off_topic_response"
    return {"EXPLAIN": "concept", "QUIZ": "quiz", "SOLVE": "solve",
            "FEEDBACK": "concept", "MEMORY": "memory"}.get(state.get("intent", "GENERAL"), "general")


def build_workflow():
    wf = StateGraph(AgentState)
    nodes = {"safety": safety_node, "coordinator": coordinator_node, "concept": concept_node,
             "quiz": quiz_node, "solve": solve_node, "memory": memory_node, "general": general_node,
             "safety_response": safety_response_node, "off_topic_response": off_topic_response_node}
    for name, fn in nodes.items():
        wf.add_node(name, fn)

    wf.set_entry_point("safety")
    wf.add_conditional_edges("safety", lambda s: "safe" if s["safe"] else "unsafe",
                             {"safe": "coordinator", "unsafe": "safety_response"})
    targets = ["concept", "quiz", "solve", "memory", "general", "off_topic_response"]
    wf.add_conditional_edges("coordinator", route_by_intent, {t: t for t in targets})
    for t in targets + ["safety_response"]:
        wf.add_edge(t, END)
    return wf.compile()
