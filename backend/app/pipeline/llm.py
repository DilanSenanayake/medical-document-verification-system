"""Thin LLM wrapper — Groq via OpenAI-compatible API."""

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


class LLMError(RuntimeError):
    pass


def chat_completion(system: str, user: str, *, temperature: float = 0.2) -> str:
    """Return assistant text content from Groq."""
    if not settings.GROQ_API_KEY:
        raise LLMError("No LLM API key configured. Set GROQ_API_KEY in .env")
    return _openai_compatible_chat(
        api_key=settings.GROQ_API_KEY,
        base_url=GROQ_BASE_URL,
        model=settings.GROQ_MODEL or GROQ_MODEL,
        system=system,
        user=user,
        temperature=temperature,
        provider="Groq",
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
