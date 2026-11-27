"""
Provider-agnostic LLM wrapper.

Supported providers (selected by LLM_PROVIDER env var):
  - gemini   : Google Gemini via google-genai SDK  (default)
  - anthropic: Anthropic Claude

The system runs with ONLY ONE provider key set.
If only one key is present (e.g. GEMINI_API_KEY), it handles extraction, QA,
and the claim judge (using a separate prompt at temperature 0.0).

Env vars:
  LLM_PROVIDER      gemini | anthropic     (default: gemini)
  LLM_MODEL         model name             (default: gemini-2.5-flash)
  JUDGE_PROVIDER    gemini | anthropic     (default: same as LLM_PROVIDER)
  JUDGE_MODEL       model name             (default: same as LLM_MODEL)
  GEMINI_API_KEY
  ANTHROPIC_API_KEY
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Optional

import dotenv

# Load .env from current directory or parent directory
dotenv.load_dotenv()
_local_env = Path(__file__).resolve().parent.parent / ".env"
if _local_env.exists():
    dotenv.load_dotenv(dotenv_path=_local_env)


# ---------------------------------------------------------------------------
# Config — read from env with defaults in one place
# ---------------------------------------------------------------------------

def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default).strip()


# Determine primary provider based on available key or explicit setting
_explicit_provider = _env("LLM_PROVIDER")
if _explicit_provider:
    LLM_PROVIDER = _explicit_provider.lower()
elif _env("GEMINI_API_KEY"):
    LLM_PROVIDER = "gemini"
elif _env("ANTHROPIC_API_KEY"):
    LLM_PROVIDER = "anthropic"
else:
    LLM_PROVIDER = "gemini"

# Default models
_default_model = "gemini-2.5-flash" if LLM_PROVIDER == "gemini" else "claude-3-5-haiku-20241022"
LLM_MODEL: str = _env("LLM_MODEL", _default_model)

# Judge configuration
_explicit_judge_provider = _env("JUDGE_PROVIDER")
if _explicit_judge_provider:
    JUDGE_PROVIDER = _explicit_judge_provider.lower()
elif LLM_PROVIDER == "gemini" and _env("ANTHROPIC_API_KEY") and False:
    # Reserved if valid 2nd key present; otherwise same model separate prompt
    JUDGE_PROVIDER = "anthropic"
else:
    JUDGE_PROVIDER = LLM_PROVIDER

JUDGE_MODEL: str = _env("JUDGE_MODEL") or (
    "claude-3-5-haiku-20241022" if JUDGE_PROVIDER == "anthropic" and LLM_PROVIDER != "anthropic"
    else LLM_MODEL
)


# ---------------------------------------------------------------------------
# Gemini implementation
# ---------------------------------------------------------------------------

_gemini_client_instance = None

def _get_gemini_client():
    global _gemini_client_instance
    if _gemini_client_instance is not None:
        return _gemini_client_instance

    try:
        from google import genai
    except ImportError as e:
        raise ImportError("google-genai package not installed. Run: pip install google-genai") from e

    api_key = _env("GEMINI_API_KEY")
    if not api_key:
        raise EnvironmentError("GEMINI_API_KEY is not set. Add it to your .env file.")
    _gemini_client_instance = genai.Client(api_key=api_key)
    return _gemini_client_instance


def _gemini_generate_text(prompt: str, model: str, temperature: float = 0.2, max_retries: int = 3) -> str:
    client = _get_gemini_client()
    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config={"temperature": temperature},
            )
            return (response.text or "").strip()
        except Exception as e:
            err_str = str(e)
            if "503" in err_str or "429" in err_str or "RESOURCE_EXHAUSTED" in err_str:
                if attempt < max_retries - 1:
                    time.sleep(2 ** attempt + 1)
                    continue
            raise e
    return ""


# ---------------------------------------------------------------------------
# Anthropic implementation
# ---------------------------------------------------------------------------

_anthropic_client_instance = None

def _get_anthropic_client():
    global _anthropic_client_instance
    if _anthropic_client_instance is not None:
        return _anthropic_client_instance

    try:
        import anthropic
    except ImportError as e:
        raise ImportError("anthropic package not installed. Run: pip install anthropic") from e

    api_key = _env("ANTHROPIC_API_KEY")
    if not api_key:
        raise EnvironmentError("ANTHROPIC_API_KEY is not set. Add it to your .env file.")
    _anthropic_client_instance = anthropic.Anthropic(api_key=api_key)
    return _anthropic_client_instance


def _anthropic_generate_text(prompt: str, model: str, temperature: float = 0.2) -> str:
    client = _get_anthropic_client()
    message = client.messages.create(
        model=model,
        max_tokens=4096,
        temperature=temperature,
        messages=[{"role": "user", "content": prompt}],
    )
    return message.content[0].text if message.content else ""


# ---------------------------------------------------------------------------
# JSON extraction helper
# ---------------------------------------------------------------------------

def _extract_json(raw: str) -> Any:
    """Extract valid JSON from raw text, removing markdown fences if present."""
    raw = raw.strip()
    if not raw:
        raise ValueError("Empty response from LLM; cannot parse JSON.")

    # Match ```json ... ``` or ``` ... ```
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", raw, re.IGNORECASE)
    if fence_match:
        raw = fence_match.group(1).strip()

    # Sometimes LLM outputs stray text before or after { or [
    start_bracket = raw.find("[")
    start_brace = raw.find("{")

    if start_bracket != -1 and (start_brace == -1 or start_bracket < start_brace):
        end_bracket = raw.rfind("]")
        if end_bracket != -1:
            raw = raw[start_bracket : end_bracket + 1]
    elif start_brace != -1:
        end_brace = raw.rfind("}")
        if end_brace != -1:
            raw = raw[start_brace : end_brace + 1]

    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(f"Failed to parse JSON: {e}\nRaw snippet: {raw[:300]}") from e


# ---------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------

def generate_text(
    prompt: str,
    *,
    role: str = "main",  # "main" | "judge"
    temperature: float = 0.2,
) -> str:
    """Generate free-form text from the configured provider."""
    provider = JUDGE_PROVIDER if role == "judge" else LLM_PROVIDER
    model = JUDGE_MODEL if role == "judge" else LLM_MODEL

    if provider == "gemini":
        return _gemini_generate_text(prompt, model=model, temperature=temperature)
    elif provider == "anthropic":
        return _anthropic_generate_text(prompt, model=model, temperature=temperature)
    else:
        raise ValueError(f"Unsupported LLM_PROVIDER: {provider!r}")


def generate_json(
    prompt: str,
    schema: Optional[dict[str, Any]] = None,
    *,
    role: str = "main",
    temperature: float = 0.1,
    max_retries: int = 2,
) -> Any:
    """Generate JSON matching schema from the configured provider with retry on failure."""
    provider = JUDGE_PROVIDER if role == "judge" else LLM_PROVIDER
    model = JUDGE_MODEL if role == "judge" else LLM_MODEL

    schema_instruction = ""
    if schema:
        schema_instruction = (
            "\nYou MUST return ONLY valid JSON matching this schema. "
            "No markdown explanations or fences outside the JSON:\n"
            + json.dumps(schema, indent=2)
        )

    full_prompt = prompt + schema_instruction

    last_err: Optional[Exception] = None
    for attempt in range(max_retries):
        try:
            if provider == "gemini":
                raw = _gemini_generate_text(full_prompt, model=model, temperature=temperature)
            elif provider == "anthropic":
                raw = _anthropic_generate_text(full_prompt, model=model, temperature=temperature)
            else:
                raise ValueError(f"Unsupported LLM_PROVIDER: {provider!r}")

            return _extract_json(raw)
        except Exception as e:
            last_err = e
            # Re-prompt once with error feedback
            full_prompt = (
                prompt
                + f"\n\nYour previous response failed to parse as valid JSON ({e}). "
                + "Please return ONLY valid raw JSON."
            )

    raise ValueError(f"Failed to obtain valid JSON after {max_retries} attempts: {last_err}")


def get_provider_info() -> dict[str, str]:
    """Return model and provider configuration without secrets."""
    return {
        "llm_provider": LLM_PROVIDER,
        "llm_model": LLM_MODEL,
        "judge_provider": JUDGE_PROVIDER,
        "judge_model": JUDGE_MODEL,
    }
