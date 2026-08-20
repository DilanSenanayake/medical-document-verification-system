"""Thin LLM wrapper — Groq primary, Anthropic optional fallback. No LangChain."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
# llama-3.3-70b-versatile was retired Aug 2026; Groq recommends gpt-oss-120b
GROQ_MODEL = "openai/gpt-oss-120b"
ANTHROPIC_MODEL = "claude-3-5-haiku-20241022"


class LLMError(RuntimeError):
    pass


def chat_completion(system: str, user: str, *, temperature: float = 0.2) -> str:
    """Return assistant text content from the configured provider."""
    if settings.GROQ_API_KEY:
        return _openai_compatible_chat(
            api_key=settings.GROQ_API_KEY,
            base_url=GROQ_BASE_URL,
            model=settings.GROQ_MODEL or GROQ_MODEL,
            system=system,
            user=user,
            temperature=temperature,
            provider="Groq",
        )
    if settings.ANTHROPIC_API_KEY:
        return _anthropic_chat(system, user, temperature=temperature)
    raise LLMError(
        "No LLM API key configured. Set GROQ_API_KEY (recommended) "
        "or ANTHROPIC_API_KEY in .env"
    )


def _openai_compatible_chat(
    *,
    api_key: str,
    base_url: str | None,
    model: str,
    system: str,
    user: str,
    temperature: float,
    provider: str,
) -> str:
    from openai import OpenAI

    kwargs: dict[str, Any] = {"api_key": api_key}
    if base_url:
        kwargs["base_url"] = base_url

    client = OpenAI(**kwargs)
    resp = client.chat.completions.create(
        model=model,
        temperature=temperature,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    )
    content = resp.choices[0].message.content
    if not content:
        raise LLMError(f"{provider} returned empty content")
    return content.strip()


def _anthropic_chat(system: str, user: str, *, temperature: float) -> str:
    from anthropic import Anthropic

    client = Anthropic(api_key=settings.ANTHROPIC_API_KEY)
    resp = client.messages.create(
        model=ANTHROPIC_MODEL,
        max_tokens=4096,
        temperature=temperature,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    parts = [b.text for b in resp.content if getattr(b, "type", None) == "text"]
    content = "\n".join(parts).strip()
    if not content:
        raise LLMError("Anthropic returned empty content")
    return content


def extract_json_payload(text: str) -> Any:
    """Parse JSON from model output, tolerating optional markdown fences."""
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        for start_char, end_char in (("{", "}"), ("[", "]")):
            start = cleaned.find(start_char)
            end = cleaned.rfind(end_char)
            if start != -1 and end != -1 and end > start:
                try:
                    return json.loads(cleaned[start : end + 1])
                except json.JSONDecodeError:
                    continue
        raise
