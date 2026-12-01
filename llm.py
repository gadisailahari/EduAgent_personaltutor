"""
Shared LLM helper.

All agents call `chat()` instead of creating their own Groq client, so the model
and API key are configured in one place (.env: GROQ_API_KEY, optional GROQ_MODEL).
"""
import os
import json
from dotenv import load_dotenv

load_dotenv()

MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
_client = None


def get_client():
    global _client
    if _client is None:
        from groq import Groq
        _client = Groq(api_key=os.environ.get("GROQ_API_KEY"))
    return _client


def chat(prompt: str, max_tokens: int = 700, temperature: float = 0.7, system: str = None) -> str:
    """Send one prompt to the LLM and return the text reply."""
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    response = get_client().chat.completions.create(
        model=MODEL,
        messages=messages,
        max_tokens=max_tokens,
        temperature=temperature,
    )
    return (response.choices[0].message.content or "").strip()


def parse_json(text: str):
    """Pull a JSON value out of an LLM reply that may be wrapped in ``` fences or prose."""
    content = text.strip()
    if "```json" in content:
        content = content.split("```json", 1)[1].split("```", 1)[0].strip()
    elif "```" in content:
        content = content.split("```", 1)[1].split("```", 1)[0].strip()
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        # Fall back to the outermost [...] or {...} block
        for open_c, close_c in (("[", "]"), ("{", "}")):
            start, end = content.find(open_c), content.rfind(close_c)
            if start != -1 and end > start:
                try:
                    return json.loads(content[start:end + 1])
                except json.JSONDecodeError:
                    continue
        raise


def persona_intro() -> str:
    """'You are <name>, ...' line built from the user's tutor settings."""
    from memory.long_term_db import get_tutor_settings
    s = get_tutor_settings()
    line = f"You are {s['tutor_name']}, a personal study tutor."
    if s.get("teaching_style"):
        line += f" Your teaching style: {s['teaching_style']}."
    return line
