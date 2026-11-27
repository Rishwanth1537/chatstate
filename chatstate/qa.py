"""
Question Answering pipeline with atomic claim generation and two-layer verification.

Generates atomic claims, runs Layer 1 & 2 verification, and applies the abstention gate:
'The chat doesn't say.' when information is ungrounded or absent.
"""
from __future__ import annotations

import re
from typing import Any, Optional

from .llm import generate_json, generate_text
from .models import Answer, Claim, ClaimKind, Message
from .verify import verify_and_filter_claims


QA_CLAIM_PROMPT = """You are an objective QA engine analyzing a WhatsApp project group chat.
Answer the user's question by breaking the answer down into atomic claims.

Transcript and reduced project state are provided below.
Rules:
1. Every factual statement MUST be an atomic claim with an exact citation list of line numbers (e.g. citations: [17, 23]).
2. Say 'reported by X', not 'verified done'. A promise (e.g. 'kal tak') is NOT completion.
3. If an earlier decision was superseded, state what it was and what replaced it.
4. If the chat DOES NOT establish the answer, or if an event is unrecorded (e.g. deleted message text, meeting outcome, deployment completion), return a single claim with kind='abstain' and text="The chat doesn't say."
5. Respond in the same language as the question (English or Hinglish).

--- PROJECT STATE VIEW ---
{state_md}

--- CHAT TRANSCRIPT (Numbered lines) ---
{transcript}

Question: {question}

Return JSON with list of claims:
{{
  "claims": [
    {{
      "text": "claim sentence",
      "citations": [line_numbers],
      "kind": "current" | "historical" | "uncertain" | "abstain"
    }}
  ]
}}
"""


def render_answer_from_claims(
    claims: list[Claim],
    line_map: dict[int, Message],
) -> str:
    """Render verified claims into a cohesive, properly formatted response with citations."""
    if not claims or all(c.kind == ClaimKind.abstain for c in claims):
        return "The chat doesn't say."

    rendered_parts: list[str] = []
    for c in claims:
        text = c.text.strip()
        # Add citations if not already formatted inline
        if c.citations and "[" not in text:
            cites = []
            for lno in c.citations:
                m = line_map.get(lno)
                if m:
                    d_str = m.ts.strftime("%d %b") if m.ts else m.raw_date
                    sndr = m.sender or "System"
                    cites.append(f"[L{m.line} · {d_str} · {sndr}]")
                else:
                    cites.append(f"[L{lno}]")
            text = f"{text} {' '.join(cites)}"
        rendered_parts.append(text)

    return " ".join(rendered_parts)


def answer_question_verified(
    question: str,
    messages: list[Message],
    state_md: str,
    as_of: str,
) -> Answer:
    """End-to-end question answering with verification and abstention."""
    line_map = {m.line: m for m in messages}

    transcript_lines = []
    for m in messages:
        sender = m.sender or "System"
        d_str = m.ts.strftime("%d %b %Y, %I:%M %p") if m.ts else f"{m.raw_date} {m.raw_time}"
        transcript_lines.append(f"L{m.line} [{d_str} · {sender}]: {m.text}")
    transcript = "\n".join(transcript_lines)

    prompt = QA_CLAIM_PROMPT.format(
        state_md=state_md,
        transcript=transcript,
        question=question,
    )

    schema = {
        "type": "object",
        "properties": {
            "claims": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                        "citations": {"type": "array", "items": {"type": "integer"}},
                        "kind": {"type": "string"},
                    },
                    "required": ["text", "citations", "kind"],
                },
            }
        },
        "required": ["claims"],
    }

    try:
        data = generate_json(prompt, schema=schema, role="main", temperature=0.1)
        raw_claims = data.get("claims", [])
    except Exception:
        raw_claims = []

    claims: list[Claim] = []
    for c in raw_claims:
        raw_kind = str(c.get("kind", "current")).lower()
        try:
            kind = ClaimKind(raw_kind)
        except ValueError:
            kind = ClaimKind.current

        claims.append(Claim(
            text=c.get("text", ""),
            citations=c.get("citations") or [],
            kind=kind,
        ))

    # Verify claims
    verified_claims = verify_and_filter_claims(claims, line_map)

    # Abstention check
    if not verified_claims:
        rendered = "The chat doesn't say."
        abstained = True
    elif any(c.kind == ClaimKind.abstain for c in verified_claims) and len(verified_claims) == 1:
        rendered = "The chat doesn't say."
        abstained = True
    else:
        rendered = render_answer_from_claims(verified_claims, line_map)
        abstained = "chat doesn't say" in rendered.lower()

    return Answer(
        question=question,
        claims=verified_claims,
        rendered=rendered,
        abstained=abstained,
    )
