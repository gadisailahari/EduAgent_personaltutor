"""
Shared LLM helper. Every agent calls `chat()`, so the AI provider is set in one place.

Provider (chosen automatically from your .env / Railway variables):
  - Claude (Anthropic)  if ANTHROPIC_API_KEY is set   <- recommended
  - Groq                if only GROQ_API_KEY is set
  Force one with LLM_PROVIDER=claude or LLM_PROVIDER=groq.

Claude models (override with env vars):
  CLAUDE_MODEL       main tutoring model    (default: claude-sonnet-5-5)
  CLAUDE_FAST_MODEL  quick checks: intent, topic matching, safety (default: claude-haiku-5-5)
"""
import os
import json
from dotenv import load_dotenv

load_dotenv()


def _provider() -> str:
    forced = os.environ.get("LLM_PROVIDER", "").strip().lower()
    if forced in ("claude", "anthropic"):
        return "claude"
    if forced == "groq":
        return "groq"
    return "claude" if os.environ.get("ANTHROPIC_API_KEY") else "groq"


PROVIDER = _provider()
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5")
CLAUDE_FAST_MODEL = os.environ.get("CLAUDE_FAST_MODEL", "claude-haiku-5-5")
GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
MODEL = CLAUDE_MODEL if PROVIDER == "claude" else GROQ_MODEL

_clients = {}


def get_client():
    if PROVIDER not in _clients:
        if PROVIDER == "claude":
            import anthropic
            _clients[PROVIDER] = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
        else:
            from groq import Groq
            _clients[PROVIDER] = Groq(api_key=os.environ.get("GROQ_API_KEY"))
    return _clients[PROVIDER]


def _thinking_off(model: str):
    """Tutor replies don't need up-front thinking; turning it off keeps them fast and cheap.
    Thinking tokens would otherwise count against max_tokens."""
    if "haiku" in model:
        return {"type": "disabled"}
    if "sonnet-5" in model:
        return {"type": "between_tools"}  # Sonnet 5.x rejects "disabled"
    return None


def _claude_chat(prompt: str, max_tokens: int, system: str, fast: bool) -> str:
    import anthropic
    model = CLAUDE_FAST_MODEL if fast else CLAUDE_MODEL
    extra = {"output_config": {"effort": "low" if fast else "medium"}}
    thinking = _thinking_off(model)
    if thinking:
        extra["thinking"] = thinking
    kwargs = dict(model=model, max_tokens=max(max_tokens, 16),
                  messages=[{"role": "user", "content": prompt}])
    if system:
        kwargs["system"] = system
    # temperature is deliberately not sent: the latest Claude models reject non-default values.
    try:
        msg = get_client().messages.create(**kwargs, extra_body=extra)
    except anthropic.BadRequestError:
        # e.g. a custom CLAUDE_MODEL that doesn't accept these thinking/effort settings
        msg = get_client().messages.create(**kwargs)
    return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip()


def chat(prompt: str, max_tokens: int = 700, temperature: float = 0.7, system: str = None,
         fast: bool = None) -> str:
    """Send one prompt to the LLM and return the text reply.
    fast=True uses the quick model (Claude only); by default short replies (<=50 tokens) are 'fast'."""
    if fast is None:
        fast = max_tokens <= 50
    if PROVIDER == "claude":
        return _claude_chat(prompt, max_tokens, system, fast)

    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    response = get_client().chat.completions.create(
        model=GROQ_MODEL, messages=messages, max_tokens=max_tokens, temperature=temperature)
    return (response.choices[0].message.content or "").strip()


def image_to_text(image_bytes: bytes, media_type: str, instruction: str, max_tokens: int = 3000) -> str:
    """Read a photo/screenshot with Claude's vision (Claude only)."""
    if PROVIDER != "claude":
        raise RuntimeError("Reading photos needs a Claude key (ANTHROPIC_API_KEY).")
    import base64
    import anthropic
    content = [
        {"type": "image", "source": {"type": "base64", "media_type": media_type,
                                     "data": base64.standard_b64encode(image_bytes).decode()}},
        {"type": "text", "text": instruction},
    ]
    kwargs = dict(model=CLAUDE_MODEL, max_tokens=max_tokens, messages=[{"role": "user", "content": content}])
    extra = {"output_config": {"effort": "medium"}}
    if _thinking_off(CLAUDE_MODEL):
        extra["thinking"] = _thinking_off(CLAUDE_MODEL)
    try:
        msg = get_client().messages.create(**kwargs, extra_body=extra)
    except anthropic.BadRequestError:
        msg = get_client().messages.create(**kwargs)
    return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip()


def ai_ready() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("GROQ_API_KEY"))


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


def persona_intro(module_id: str = None) -> str:
    """'You are <teacher>, ...' line for the module's chosen teacher."""
    from memory.long_term_db import get_module
    from teachers import get_teacher, DEFAULT_TEACHER
    module = get_module(module_id) if module_id else None
    t = get_teacher(module["teacher_id"] if module else DEFAULT_TEACHER)
    return f"You are {t['name']}, a personal study tutor. Your teaching style: {t['style']}."
