"""
Provider-agnostic LLM wrapper.

Supported providers (selected by LLM_PROVIDER env var):
  - gemini   : Google Gemini via google-genai SDK  (default)
  - anthropic: Anthropic Claude

For the claim judge, JUDGE_PROVIDER / JUDGE_MODEL can be set separately.
If only one API key is present, both roles use the same provider.
If no key is set, the wrapper raises a clear error.

Env vars (read once at import, with defaults):
  LLM_PROVIDER      gemini | anthropic     (default: gemini)
  LLM_MODEL         model name             (default: gemini-2.0-flash)
  JUDGE_PROVIDER    gemini | anthropic     (default: same as LLM_PROVIDER)
  JUDGE_MODEL       model name             (default: same as LLM_MODEL)
  GEMINI_API_KEY
  ANTHROPIC_API_KEY
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Optional, Type

from pydantic import BaseModel


# ---------------------------------------------------------------------------
# Config — read from env once
# ---------------------------------------------------------------------------

def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default).strip()


LLM_PROVIDER: str = _env("LLM_PROVIDER", "gemini")
LLM_MODEL: str = _env("LLM_MODEL", "gemini-2.0-flash")
JUDGE_PROVIDER: str = _env("JUDGE_PROVIDER") or LLM_PROVIDER
JUDGE_MODEL: str = _env("JUDGE_MODEL") or LLM_MODEL


# ---------------------------------------------------------------------------
# Gemini client
# ---------------------------------------------------------------------------

def _gemini_client():
    """Return a configured google.genai.Client."""
    try:
        import google.genai as genai  # type: ignore
    except ImportError as e:
        raise ImportError("google-genai package not installed. Run: pip install google-genai") from e
    api_key = _env("GEMINI_API_KEY")
    if not api_key:
        raise EnvironmentError(
            "GEMINI_API_KEY is not set. Add it to your .env file."
        )
    return genai.Client(api_key=api_key)


def _gemini_generate_text(prompt: str, model: str, temperature: float = 0.2) -> str:
    client = _gemini_client()
    response = client.models.generate_content(
        model=model,
        contents=prompt,
        config={"temperature": temperature},
    )
    return response.text or ""


def _gemini_generate_json(
    prompt: str,
    schema: dict[str, Any],
    model: str,
    temperature: float = 0.1,
) -> Any:
    """
    Ask Gemini to return JSON matching the given JSON Schema dict.
    Falls back to parsing the text response if structured output fails.
    """
    client = _gemini_client()
    # Build a prompt that asks for JSON
    full_prompt = (
        prompt
        + "\n\nReturn ONLY valid JSON that matches this schema. No markdown fences, no explanation:\n"
        + json.dumps(schema, indent=2)
    )
    response = client.models.generate_content(
        model=model,
        contents=full_prompt,
        config={"temperature": temperature},
    )
    raw = (response.text or "").strip()
    return _extract_json(raw)


# ---------------------------------------------------------------------------
# Anthropic client
# ---------------------------------------------------------------------------

def _anthropic_generate_text(prompt: str, model: str, temperature: float = 0.2) -> str:
    try:
        import anthropic  # type: ignore
    except ImportError as e:
        raise ImportError("anthropic package not installed. Run: pip install anthropic") from e
    api_key = _env("ANTHROPIC_API_KEY")
    if not api_key:
        raise EnvironmentError("ANTHROPIC_API_KEY is not set.")
    client = anthropic.Anthropic(api_key=api_key)
    message = client.messages.create(
        model=model,
        max_tokens=4096,
        temperature=temperature,
        messages=[{"role": "user", "content": prompt}],
    )
    return message.content[0].text if message.content else ""


def _anthropic_generate_json(
    prompt: str,
    schema: dict[str, Any],
    model: str,
    temperature: float = 0.1,
) -> Any:
    full_prompt = (
        prompt
        + "\n\nReturn ONLY valid JSON matching this schema. No markdown fences:\n"
        + json.dumps(schema, indent=2)
    )
    raw = _anthropic_generate_text(full_prompt, model=model, temperature=temperature)
    return _extract_json(raw)


# ---------------------------------------------------------------------------
# JSON extraction helper
# ---------------------------------------------------------------------------

def _extract_json(raw: str) -> Any:
    """Strip markdown fences and parse JSON. Raises ValueError on failure."""
    # Remove ```json ... ``` or ``` ... ``` wrappers
    cleaned = re.sub(r"^```(?:json)?\s*", "", raw.strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned.strip())
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise ValueError(f"LLM did not return valid JSON.\nRaw:\n{raw[:500]}\nError: {e}") from e


# ---------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------

def generate_text(
    prompt: str,
    *,
    role: str = "main",   # "main" or "judge"
    temperature: float = 0.2,
) -> str:
    """Generate a free-text response."""
    provider = JUDGE_PROVIDER if role == "judge" else LLM_PROVIDER
    model = JUDGE_MODEL if role == "judge" else LLM_MODEL

    if provider == "gemini":
        return _gemini_generate_text(prompt, model=model, temperature=temperature)
    elif provider == "anthropic":
        return _anthropic_generate_text(prompt, model=model, temperature=temperature)
    else:
        raise ValueError(f"Unknown LLM_PROVIDER: {provider!r}. Use 'gemini' or 'anthropic'.")


def generate_json(
    prompt: str,
    schema: dict[str, Any],
    *,
    role: str = "main",
    temperature: float = 0.1,
) -> Any:
    """Generate a response and parse it as JSON matching schema."""
    provider = JUDGE_PROVIDER if role == "judge" else LLM_PROVIDER
    model = JUDGE_MODEL if role == "judge" else LLM_MODEL

    if provider == "gemini":
        return _gemini_generate_json(prompt, schema=schema, model=model, temperature=temperature)
    elif provider == "anthropic":
        return _anthropic_generate_json(prompt, schema=schema, model=model, temperature=temperature)
    else:
        raise ValueError(f"Unknown LLM_PROVIDER: {provider!r}. Use 'gemini' or 'anthropic'.")


def get_provider_info() -> dict[str, str]:
    """Return provider/model config (no secrets)."""
    return {
        "llm_provider": LLM_PROVIDER,
        "llm_model": LLM_MODEL,
        "judge_provider": JUDGE_PROVIDER,
        "judge_model": JUDGE_MODEL,
    }
