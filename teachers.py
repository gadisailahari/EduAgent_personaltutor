"""
Teacher personalities. Each module picks one; you can switch any time in My modules.
"""

TEACHERS = {
    "mia": {
        "name": "Ms. Mia",
        "emoji": "🌱",
        "tagline": "Friendly & simple: everyday analogies, great for beginners",
        "style": "warm, patient and encouraging; uses plain language, everyday analogies and small steps; "
                 "never assumes prior knowledge",
    },
    "ada": {
        "name": "Professor Ada",
        "emoji": "📐",
        "tagline": "Structured & rigorous: definitions, step-by-step reasoning",
        "style": "precise and well-organised; starts from definitions, builds ideas step by step, "
                 "states assumptions and uses correct terminology",
    },
    "socrates": {
        "name": "Socrates",
        "emoji": "🏛️",
        "tagline": "Asks you questions so you figure it out yourself",
        "style": "Socratic: guides with short questions before giving answers, checks the learner's reasoning, "
                 "and only explains fully once the learner has tried",
    },
    "max": {
        "name": "Coach Max",
        "emoji": "⚡",
        "tagline": "Energetic & practice-heavy: short bursts, lots of drills",
        "style": "energetic and motivating; keeps explanations short and punchy, then moves quickly to "
                 "practice problems and quick drills",
    },
    "kai": {
        "name": "Dr. Kai",
        "emoji": "🎯",
        "tagline": "Exam-focused: key points, common traps, what gets marks",
        "style": "concise and exam-oriented; highlights must-know points, common mistakes and exam traps, "
                 "and shows how answers are marked",
    },
}

DEFAULT_TEACHER = "mia"


def get_teacher(teacher_id: str) -> dict:
    t = TEACHERS.get(teacher_id) or TEACHERS[DEFAULT_TEACHER]
    return {"id": teacher_id if teacher_id in TEACHERS else DEFAULT_TEACHER, **t}


def teacher_label(teacher_id: str) -> str:
    t = get_teacher(teacher_id)
    return f"{t['emoji']} {t['name']}: {t['tagline']}"
