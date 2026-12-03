"""
Quick checks that don't need an API key:
database + modules, roadmap logic, note loading, safety rules, short-term memory, SymPy.
Run: python quick_test.py
"""
import os
import sys
import tempfile

# Use a throwaway database so tests never touch your real progress
import memory.long_term_db as db
_tmp = tempfile.mkdtemp()
db.DB_PATH = os.path.join(_tmp, "test.db")
db.PROJECT_ROOT = _tmp
db.DATA_ROOT = _tmp

results = []


def check(name, fn):
    try:
        fn()
        print(f"✅ {name}")
        results.append(True)
    except Exception as e:
        print(f"❌ {name}: {e}")
        results.append(False)


def t_db():
    db.init_db()
    assert db.get_module(db.DEFAULT_MODULE_ID), "sample module not seeded"
    db.set_tutor_setting("quiz_length", "7")
    db.set_tutor_setting("quiz_length", "8")  # upsert
    assert db.get_tutor_settings()["quiz_length"] == "8"


def t_modules():
    from agents.module_builder import parse_topics_text
    from course_map import get_recommended_next_topic, get_course_completion_percent
    topics = parse_topics_text("1. Cells\n- Membranes <- cells\nPhotosynthesis <- cells, membranes, bogus")
    mid = db.create_module("Biology 101", "pass the final", topics, teacher_id="kai")
    assert db.get_module(mid)["teacher_id"] == "kai"
    db.update_module(mid, teacher_id="ada")
    from llm import persona_intro
    assert "Professor Ada" in persona_intro(mid)
    db.get_or_create_student("me", "Me")
    db.set_active_module("me", mid)
    assert get_recommended_next_topic(mid, []) == "cells"
    db.add_completed_topic("me", mid, "Cells")
    p = db.get_learner_profile("me")
    assert p["completed_topics"] == ["cells"], p
    assert get_recommended_next_topic(mid, p["completed_topics"]) == "membranes"
    assert get_course_completion_percent(mid, p["completed_topics"]) == 33
    assert db.get_module_topics(mid)[2]["prerequisites"] == ["cells", "membranes"]


def t_notes():
    from rag.loader import load_module_documents
    from agents.module_builder import save_pasted_notes
    mid = db.create_module("Notes test")
    save_pasted_notes(mid, "lecture 1", "Mitochondria are the powerhouse of the cell. " * 40)
    docs = load_module_documents(db.get_module(mid)["notes_dir"])
    assert docs and docs[0].metadata["source"] == "lecture 1.md"


def t_safety():
    from safety.guard import rule_check
    assert rule_check("Explain recursion") == (True, "")
    assert rule_check("help me prepare for my upcoming exam") == (True, "")
    assert rule_check("give me the answers to my exam tomorrow")[0] is False
    assert rule_check("write my essay on WW2")[0] is False


def t_accounts():
    from memory import accounts as A
    u = A.create_user("Test", "Test@Example.com", "password1")
    assert u["is_admin"] and A.authenticate("test@example.com", "password1")
    assert A.authenticate("test@example.com", "wrong") is None
    tok = A.create_session(u["user_id"])
    assert A.user_for_session(tok)["email"] == "test@example.com"
    A.end_session(tok)
    assert A.user_for_session(tok) is None
    other = A.create_user("Other", "other@example.com", "password2")
    mine = db.create_module("Private", owner_id=u["user_id"])
    assert [m["module_id"] for m in db.list_modules(owner_id=other["user_id"])] == []
    assert db.get_module(mine)["owner_id"] == u["user_id"]


def t_memory():
    from memory.short_term import ShortTermMemory
    m = ShortTermMemory(5)
    m.add_message("user", "Hello")
    assert "Hello" in m.get_context_string()


def t_sympy():
    from tools.sympy_tool import solve_math
    assert "2" in solve_math("x**2 - 4 = 0")


for name, fn in [("Database & settings", t_db), ("Modules & roadmap", t_modules), ("Note loading", t_notes),
                 ("Safety rules", t_safety), ("Accounts & privacy", t_accounts), ("Short-term memory", t_memory), ("SymPy", t_sympy)]:
    check(name, fn)

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
