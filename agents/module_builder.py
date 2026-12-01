"""
Everything needed to set up a study module:
  - save uploaded notes and rebuild the module's search index
  - turn a typed topic list into a roadmap
  - ask the LLM to draft a roadmap from the module name / description / notes
"""
import os
import re
from memory.long_term_db import get_module, get_module_topics, normalize_topic
from rag.loader import SUPPORTED_EXTENSIONS, load_module_documents, read_file_text
from rag.embedder import build_index
from rag import retriever
from llm import chat, parse_json


# ---------------- notes ----------------
def _safe_filename(name: str) -> str:
    base = os.path.basename(name)
    stem, ext = os.path.splitext(base)
    stem = re.sub(r"[^A-Za-z0-9._ -]+", "_", stem).strip() or "notes"
    return f"{stem}{ext.lower()}"


def save_note_files(module_id: str, files: list) -> list:
    """files: list of (filename, bytes). Returns saved filenames (unsupported types skipped)."""
    module = get_module(module_id)
    os.makedirs(module["notes_dir"], exist_ok=True)
    saved = []
    for filename, data in files:
        fname = _safe_filename(filename)
        if not fname.lower().endswith(SUPPORTED_EXTENSIONS):
            continue
        with open(os.path.join(module["notes_dir"], fname), "wb") as f:
            f.write(data)
        saved.append(fname)
    return saved


def save_pasted_notes(module_id: str, title: str, text: str) -> str:
    fname = _safe_filename((title or "pasted notes").strip() + ".md")
    return save_note_files(module_id, [(fname, text.encode("utf-8"))])[0]


def list_note_files(module_id: str) -> list:
    module = get_module(module_id)
    if not module or not os.path.isdir(module["notes_dir"]):
        return []
    return sorted(f for f in os.listdir(module["notes_dir"]) if f.lower().endswith(SUPPORTED_EXTENSIONS))


def delete_note_file(module_id: str, filename: str):
    module = get_module(module_id)
    path = os.path.join(module["notes_dir"], os.path.basename(filename))
    if os.path.isfile(path):
        os.remove(path)


def rebuild_module_index(module_id: str) -> int:
    """Re-read every note file in the module and rebuild its index. Returns number of chunks."""
    module = get_module(module_id)
    docs = load_module_documents(module["notes_dir"])
    build_index(docs, module["index_dir"])
    retriever.invalidate(module_id)
    return len(docs)


def notes_excerpt(module_id: str, max_chars: int = 6000) -> str:
    """Beginning of each note file, used to give the LLM a feel for the material."""
    module = get_module(module_id)
    files = list_note_files(module_id)
    if not files:
        return ""
    per_file = max(800, max_chars // len(files))
    parts = []
    for f in files:
        try:
            text = read_file_text(os.path.join(module["notes_dir"], f))
        except Exception:
            continue
        parts.append(f"--- {f} ---\n{text[:per_file]}")
    return "\n\n".join(parts)[:max_chars]


# ---------------- roadmap text <-> list ----------------
def parse_topics_text(text: str) -> list:
    """
    One topic per line. Optional prerequisites after '<-':
        Cell structure
        Cell membrane <- cell structure
        Photosynthesis <- cell structure, cell membrane
    Leading bullets/numbers are ignored.
    """
    topics = []
    for raw in (text or "").splitlines():
        line = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", raw).strip()
        if not line:
            continue
        if "<-" in line:
            name, prereqs = line.split("<-", 1)
            prereq_list = [p.strip() for p in prereqs.split(",") if p.strip()]
        else:
            name, prereq_list = line, []
        if name.strip():
            topics.append({"topic": name.strip(), "prerequisites": prereq_list})
    return topics


def topics_to_text(topics: list) -> str:
    lines = []
    for t in topics:
        line = t["topic"]
        if t.get("prerequisites"):
            line += " <- " + ", ".join(t["prerequisites"])
        lines.append(line)
    return "\n".join(lines)


# ---------------- AI roadmap ----------------
def generate_roadmap(name: str, description: str = "", notes: str = "", num_topics: int = 10) -> list:
    prompt = f"""You are designing a study roadmap for a learner.

Module: {name}
What the learner wants: {description or "Not specified"}

Excerpts from the learner's own notes (may be empty):
{notes or "(none)"}

Create an ordered list of about {num_topics} topics to learn, from foundations to advanced.
- Topic names must be short (2-6 words), lowercase, and specific.
- If notes are given, cover what the notes cover, using their terminology.
- For each topic, list prerequisites using ONLY topic names that appear earlier in the list.

Return ONLY a JSON array like:
[{{"topic": "first topic", "prerequisites": []}},
 {{"topic": "second topic", "prerequisites": ["first topic"]}}]"""
    data = parse_json(chat(prompt, max_tokens=1200, temperature=0.3))
    topics, seen = [], set()
    for item in data if isinstance(data, list) else []:
        if isinstance(item, str):
            item = {"topic": item, "prerequisites": []}
        t = normalize_topic(item.get("topic"))
        if not t or t in seen:
            continue
        prereqs = [normalize_topic(p) for p in item.get("prerequisites", []) if normalize_topic(p) in seen]
        topics.append({"topic": t, "prerequisites": prereqs})
        seen.add(t)
    return topics


def module_overview(module_id: str) -> str:
    """Short text description of a module for prompts."""
    module = get_module(module_id)
    if not module:
        return "No module selected."
    topics = [t["topic"] for t in get_module_topics(module_id)]
    out = f"Module: {module['name']}"
    if module["description"]:
        out += f"\nGoal: {module['description']}"
    out += f"\nTopics: {', '.join(topics) if topics else '(none yet)'}"
    return out
