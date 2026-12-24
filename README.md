# 🎓 EduAgent

**An AI tutor that turns your own notes into spoken, step-by-step whiteboard lessons.**

### [▶ Try it live](https://tutor-production-813c0a94.up.railway.app)

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C)
![Claude](https://img.shields.io/badge/Claude-D97757)
![FAISS](https://img.shields.io/badge/FAISS-0467DF)
![React](https://img.shields.io/badge/React-20232A?logo=react&logoColor=61DAFB)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)

## Architecture

```mermaid
flowchart TD
    N["📚 Your material<br/>PDFs, photos, YouTube, Google Docs"] --> V[("Searchable notes<br/>FAISS")]
    U["👤 Student<br/>goal, level, deadline"] --> P["Planner<br/>picks teacher and lesson depth"]
    P --> L["Lesson agent<br/>spoken whiteboard lesson"]
    V --> L
    U --> S{"Safety check"}
    S --> C["Coordinator<br/>understands the question"]
    C --> E["Explain"]
    C --> Q["Quiz"]
    C --> M["Solve math"]
    V --> E
    V --> Q
    Q --> K["Coach<br/>adjusts the study plan"]
    K --> P

    classDef user fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef ai fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
    classDef data fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef rule fill:#dcfce7,stroke:#16a34a,color:#14532d
    class U user
    class L,C,E,Q,M ai
    class N,V data
    class P,K,S rule
```

## What it does

- **Teaches from your notes** so lessons stay grounded in your own course material
- **Draws and speaks each lesson**, and lets you interrupt with questions
- **Plans your study time** based on your deadline, goal and level
- **Quizzes you and adapts** when a topic needs more work

## Engineering highlights

| Decision | Why it matters |
|---|---|
| Specialist agents, routed with LangGraph | Each question goes to the agent built for it |
| Small model for routing, larger model for teaching | Keeps responses fast and costs down |
| Rule-based planner and coach | Free to run, predictable and easy to explain |
| Every AI call is metered per user | Spending limits hold across every feature |
| A free plan built without AI calls | Can be offered at no inference cost |

📄 **[Full features, setup and deployment](docs/DETAILS.md)**
