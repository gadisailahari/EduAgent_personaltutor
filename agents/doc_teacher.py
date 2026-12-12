"""
The Free plan's teacher: teaches straight from the learner's own documents, with no AI and no tokens.

  doc_topics(module_id)          topic list from the document's headings
  doc_lesson(module_id, topic)   a blackboard lesson made of the matching sections, read aloud by the browser
  doc_quiz(module_id, topic, n)  fill-in-the-blank questions made from sentences in the notes

Matching a topic to the right part of the notes uses the local search index (a small embedding model that
runs on the server), so nothing is sent to an AI service.
"""
import os
import random
import re
from collections import Counter

from rag.loader import read_file_text, SUPPORTED_EXTENSIONS
from memory.long_term_db import get_module, update_last_topic

STOP = set("""a about above after again against all also am an and any are as at be because been before being below
between both but by can could did do does doing down during each either else ever every few for from further had has
have having he her here hers herself him himself his how however i if in into is it its itself just let like made make
many may me might more most much must my myself no nor not now of off often on once one only or other others our ours
ourselves out over own per rather same say says she should since so some such than that the their theirs them
themselves then there these they this those though through thus to too under until up upon us use used uses using
very via was we well were what when where whether which while who whom whose why will with within without would yet
you your yours yourself yourselves first second new also two three get gets got way ways thing things example called
something someone many much etc e.g i.e""".split())
MAX_STEPS = 10


# ---------------------------------------------------------------- reading the documents
def _documents(module_id: str) -> list:
    """[(filename, text)] for every note file in the module."""
    m = get_module(module_id)
    if not m or not os.path.isdir(m["notes_dir"]):
        return []
    out = []
    for name in sorted(os.listdir(m["notes_dir"])):
        if name.lower().endswith(SUPPORTED_EXTENSIONS):
            try:
                text = read_file_text(os.path.join(m["notes_dir"], name)) or ""
            except Exception as e:
                print(f"[doc_teacher] can't read {name}: {e}")
                continue
            if text.strip():
                out.append((name, text))
    return out


def has_documents(module_id: str) -> bool:
    return bool(_documents(module_id))


def _is_heading(line: str, nxt: str) -> bool:
    s = line.strip()
    if re.match(r"^#{1,4}\s+\S", s):
        return True
    if not s or len(s) > 70 or s.endswith((".", ",", ";", "?", ":")) and not s.endswith(":") or len(s.split()) > 9:
        return False
    if re.match(r"^(\d+(\.\d+)*[.)]?|chapter \d+|unit \d+|section \d+)\s+\S", s, re.I):
        return True
    words = s.rstrip(":").split()
    title_case = sum(w[:1].isupper() for w in words) >= max(1, len(words) - 1)
    return title_case and bool(nxt.strip()) and len(nxt.strip()) > len(s)


def _clean_heading(s: str) -> str:
    s = re.sub(r"^#{1,4}\s+", "", s.strip()).rstrip(":").strip()
    return re.sub(r"\*\*|__", "", s)


def sections(module_id: str) -> list:
    """[{"heading", "text", "source"}] in document order."""
    out = []
    for name, text in _documents(module_id):
        lines = text.replace("\r", "").split("\n")
        title = re.sub(r"[_-]+", " ", os.path.splitext(name)[0]).strip().title()
        cur = {"heading": title, "lines": [], "source": name}
        for i, line in enumerate(lines):
            nxt = next((l for l in lines[i + 1:i + 4] if l.strip()), "")
            if _is_heading(line, nxt) and not line.strip().startswith(("-", "*", "•", "```")):
                if any(l.strip() for l in cur["lines"]):
                    out.append(cur)
                cur = {"heading": _clean_heading(line), "lines": [], "source": name}
            else:
                cur["lines"].append(line)
        if any(l.strip() for l in cur["lines"]):
            out.append(cur)
    for s in out:
        s["text"] = "\n".join(s.pop("lines")).strip()
    # split very long sections (e.g. a PDF without headings) into parts
    final = []
    for s in out:
        paras = [p for p in re.split(r"\n\s*\n", s["text"]) if p.strip()]
        if len(s["text"]) <= 3500 or len(paras) < 2:
            final.append(s)
            continue
        part, size, n = [], 0, 1
        for p in paras:
            part.append(p); size += len(p)
            if size > 2500:
                final.append({"heading": f"{s['heading']} (part {n})", "text": "\n\n".join(part), "source": s["source"]})
                part, size, n = [], 0, n + 1
        if part:
            final.append({"heading": f"{s['heading']} (part {n})" if n > 1 else s["heading"],
                          "text": "\n\n".join(part), "source": s["source"]})
    return final


def doc_topics(module_id: str, limit: int = 15) -> list:
    """Topics for the roadmap, taken from the document's headings (no AI)."""
    seen, topics = set(), []
    for s in sections(module_id):
        name = re.sub(r"\s*\(part \d+\)$", "", s["heading"]).strip()
        if name.lower() not in seen and 2 <= len(name) <= 70:
            seen.add(name.lower())
            topics.append({"topic": name, "prerequisites": [topics[-1]["topic"]] if topics else []})
        if len(topics) >= limit:
            break
    return topics


# ---------------------------------------------------------------- finding the right part of the notes
def _words(s):
    return [w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in STOP and len(w) > 2]


def _match(module_id: str, topic: str, k: int = 3) -> list:
    secs = sections(module_id)
    if not secs:
        return []
    t = topic.strip().lower()
    exact = [s for s in secs if re.sub(r"\s*\(part \d+\)$", "", s["heading"]).lower() == t]
    if exact:
        return exact
    # local semantic search: compare the topic with each section using the small embedding model on this
    # server (no AI service, no tokens)
    try:
        import numpy as np
        from rag.embedder import embed_text
        q = np.asarray(embed_text(topic), dtype="float32").reshape(-1)
        scores = []
        for s in secs:
            v = np.asarray(embed_text(s["heading"] + ". " + s["text"][:600]), dtype="float32").reshape(-1)
            kw = len(set(_words(topic)) & set(_words(s["heading"])))
            scores.append(float(q @ v / ((np.linalg.norm(q) * np.linalg.norm(v)) or 1)) + 0.1 * kw)
        order = sorted(range(len(secs)), key=lambda i: -scores[i])
        best = scores[order[0]]
        if best > 0.15:
            return [secs[i] for i in order[:k] if scores[i] >= best - 0.04]
    except Exception as e:
        print(f"[doc_teacher] search fell back to keywords: {e}")
    tw = set(_words(topic))
    ranked = sorted(secs, key=lambda s: -(3 * len(tw & set(_words(s["heading"]))) + len(tw & set(_words(s["text"])))))
    best = [s for s in ranked[:k] if tw & set(_words(s["heading"] + " " + s["text"]))]
    return best or secs[:1]


# ---------------------------------------------------------------- lessons
def _sentences(text: str) -> list:
    text = re.sub(r"\s+", " ", text).strip()
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])", text) if len(s.strip()) > 2]


def _plain(s: str) -> str:
    """Text for the voice: no markdown symbols."""
    s = re.sub(r"`([^`]*)`", r"\1", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"[*_#>|]+", "", s)
    return re.sub(r"\s+", " ", s).strip()


DEFINITION = re.compile(r"^(?:an?\s+|the\s+)?([A-Za-z][\w\s()-]{1,40}?)\s+(?:is|are|means|refers to|is called|is defined as)\s+",
                        re.I)


def _blocks(text: str) -> list:
    """Split section text into paragraphs, bullet lists, code blocks and tables."""
    blocks, buf, kind = [], [], None
    in_code = False
    for line in text.split("\n"):
        st = line.strip()
        if st.startswith("```"):
            if in_code:
                blocks.append(("code", "\n".join(buf))); buf, kind, in_code = [], None, False
            else:
                if buf:
                    blocks.append((kind, "\n".join(buf)))
                buf, kind, in_code = [], "code", True
            continue
        if in_code:
            buf.append(line); continue
        k = "list" if re.match(r"^([-*•]|\d+[.)])\s+", st) else "table" if st.startswith("|") else "para" if st else None
        if k != kind or k is None:
            if buf and kind:
                blocks.append((kind, "\n".join(buf)))
            buf, kind = [], k
        if k:
            buf.append(st)
    if buf and kind:
        blocks.append((kind, "\n".join(buf)))
    return blocks


def _table(raw: str):
    rows = [[c.strip() for c in r.strip().strip("|").split("|")] for r in raw.split("\n")
            if r.strip() and not re.match(r"^\|?[\s:|-]+\|?$", r.strip())]
    if len(rows) < 2:
        return None
    return {"type": "table", "headers": rows[0], "rows": rows[1:12]}


def _section_steps(sec: dict) -> list:
    steps, cur_board, cur_say = [], [], []

    def flush(title):
        if cur_board:
            steps.append({"title": title, "say": " ".join(cur_say)[:900] or title, "board": list(cur_board)})
        cur_board.clear(); cur_say.clear()

    title = sec["heading"]
    for kind, raw in _blocks(sec["text"]):
        if kind == "code":
            cur_board.append({"type": "code", "language": "", "code": raw[:1500]})
            cur_say.append("Here is the example from your notes. Take a moment to read it line by line.")
        elif kind == "table":
            t = _table(raw)
            if t:
                cur_board.append(t); cur_say.append("Your notes summarise this in a table.")
        elif kind == "list":
            items = [re.sub(r"^([-*•]|\d+[.)])\s+", "", l) for l in raw.split("\n")][:8]
            cur_board.append({"type": "list", "items": items, "ordered": bool(re.match(r"^\d", raw))})
            cur_say.append("The key points are: " + "; ".join(_plain(i) for i in items[:6]) + ".")
        else:
            sents = _sentences(raw)
            for i in range(0, len(sents), 3):
                chunk = sents[i:i + 3]
                d = next((s for s in chunk if DEFINITION.match(s)), None)
                if d:
                    cur_board.append({"type": "callout", "variant": "key", "text": d})
                rest = [s for s in chunk if s != d]
                if rest:
                    cur_board.append({"type": "text", "text": " ".join(rest)})
                cur_say.append(" ".join(_plain(s) for s in chunk))
                if len(cur_board) >= 3:
                    flush(title)
        if len(cur_board) >= 3:
            flush(title)
    flush(title)
    for i, s in enumerate(steps):
        if i:
            s["title"] = f"{title} ({i + 1})"
        s["board"] = ([{"type": "heading", "text": s["title"]}] if i == 0 else []) + s["board"]
    return steps


def _glimpse_steps(sec: dict) -> list:
    """Quick revision from the notes: definitions, key points and each paragraph's first sentence only."""
    keys, points = [], []
    for kind, raw in _blocks(sec["text"]):
        if kind == "list":
            points += [re.sub(r"^([-*•]|\d+[.)])\s+", "", l) for l in raw.split("\n")][:4]
        elif kind == "para":
            sents = _sentences(raw)
            keys += [s for s in sents if DEFINITION.match(s)][:2]
            if sents and sents[0] not in keys:
                points.append(sents[0])
    board = [{"type": "heading", "text": sec["heading"]}]
    if keys:
        board.append({"type": "callout", "variant": "key", "text": " ".join(keys[:2])})
    if points:
        board.append({"type": "list", "items": points[:5], "ordered": False})
    say = " ".join(_plain(x) for x in (keys[:2] + points[:3])) or sec["heading"]
    return [{"title": sec["heading"], "say": say[:700], "board": board}]


def doc_lesson(module_id: str, topic: str, student_id: str, mode: str = "standard") -> dict:
    secs = _match(module_id, topic)
    if not secs:
        raise ValueError("No documents yet. Add your notes in the Material tab and I'll teach from them.")
    base = re.sub(r"\s*\(part \d+\)$", "", secs[0]["heading"])
    if base.lower() == topic.strip().lower():
        topic = base                     # use the document's own capitalisation
    steps = []
    for s in secs:
        steps += _glimpse_steps(s) if mode == "glimpse" else _section_steps(s)
    steps = steps[:MAX_STEPS - 1] or [{"title": topic, "say": "This part of your notes is very short.",
                                       "board": [{"type": "text", "text": secs[0]["text"][:800]}]}]
    heads = list(dict.fromkeys(re.sub(r"\s*\(\d+\)$", "", s["title"]) for s in steps))
    steps.insert(0, {"title": "Today's lesson", "say": f"Let's study {topic} from your own notes. "
                     f"I'll go through it piece by piece. Pause me any time.",
                     "board": [{"type": "heading", "text": topic},
                               {"type": "list", "items": heads[:6], "ordered": True},
                               {"type": "callout", "variant": "tip",
                                "text": f"From your notes: {', '.join(sorted({s['source'] for s in secs}))}"}]})
    steps.append({"title": "Recap", "say": "That's the section. Take the quiz to check what stuck.",
                  "board": [{"type": "heading", "text": "Recap"},
                            {"type": "list", "items": heads[:6], "ordered": False},
                            {"type": "callout", "variant": "key", "text": "Take the quiz to lock it in."}]})
    update_last_topic(student_id, module_id, topic[:60])
    return {"title": topic, "topic": topic, "steps": steps, "used_notes": True, "mode": "notes", "depth": mode}


# ---------------------------------------------------------------- quizzes
def _key_terms(text: str) -> list:
    terms = Counter()
    for m in re.finditer(r"\*\*([^*]{2,40})\*\*", text):
        terms[m.group(1).strip()] += 5
    for s in _sentences(text):
        d = DEFINITION.match(_plain(s))
        if d and 1 <= len(d.group(1).split()) <= 4:
            terms[d.group(1).strip()] += 4
    for m in re.finditer(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+|[A-Z]{2,6})\b", text):
        terms[m.group(1)] += 1
    for w, c in Counter(_words(text)).items():
        if len(w) >= 6 and c >= 2:
            terms[w] += c * 0.5
    return [t for t, _ in terms.most_common(60) if t.lower() not in STOP]


def doc_quiz(module_id: str, topic: str, n: int = 5) -> dict:
    secs = _match(module_id, topic) if topic else sections(module_id)
    text = "\n\n".join(s["text"] for s in secs)
    all_text = "\n\n".join(s["text"] for s in sections(module_id))
    terms = _key_terms(text) or _key_terms(all_text)
    pool = list(dict.fromkeys(terms + _key_terms(all_text)))
    rnd = random.Random()
    questions, used = [], set()
    sents = [_plain(s) for s in _sentences(re.sub(r"```.*?```", " ", text, flags=re.S))]
    sents = [s for s in sents if 6 <= len(s.split()) <= 40]
    rnd.shuffle(sents)
    for s in sents:
        if len(questions) >= n:
            break
        term = next((t for t in terms if t not in used and re.search(rf"\b{re.escape(t)}\b", s, re.I)), None)
        if not term:
            continue
        others = [t for t in pool if t.lower() != term.lower() and not re.search(rf"\b{re.escape(t)}\b", s, re.I)]
        same_kind = [t for t in others if (t[:1].isupper()) == (term[:1].isupper())] or others
        if len(same_kind) < 3:
            continue
        opts = rnd.sample(same_kind[:15], 3) + [term]
        rnd.shuffle(opts)
        labels = [f"{'ABCD'[i]}. {o}" for i, o in enumerate(opts)]
        blank = re.sub(rf"\b{re.escape(term)}\b", "_____", s, count=1, flags=re.I)
        questions.append({"question": f"Fill in the blank: {blank}", "options": labels,
                          "answer": labels[opts.index(term)], "explanation": f"From your notes: \"{s}\""})
        used.add(term)
    if len(questions) < 2:
        raise ValueError("There isn't enough text in your notes on this topic to make a quiz. Add more material.")
    return {"topic": topic, "questions": questions, "mode": "notes"}
