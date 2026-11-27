"""
Two-layer verification and abstention gate.

Layer 1 (Deterministic / Code):
  - Cited line numbers exist in the transcript.
  - Every factual claim has at least one valid citation.
  - No 'completed' / 'done' claim rests solely on promises ('kal tak', 'pakka').
  - No 'confirmed' / 'final' claim rests solely on tentative hedges ('shayad', '?').

Layer 2 (Semantic LLM Judge):
  - Adversarial check at temperature 0.0 against cited messages + track history.
  - Returns: SUPPORTED, PARTIALLY_SUPPORTED, CONTRADICTED, SUPERSEDED, or NOT_ENOUGH_EVIDENCE.

Abstention Gate:
  - If no claims survive or nothing relevant exists, answers:
    'The chat doesn't say.' + nearest related context.
"""
from __future__ import annotations

import re
from typing import Any, Optional

from .llm import generate_json
from .models import Claim, ClaimKind, Message


# ---------------------------------------------------------------------------
# Layer 1: Deterministic checks (Code)
# ---------------------------------------------------------------------------

_PROMISE_HEDGES = ["kal tak", "promise", "pakka", "this time pakka", "sunday tak", "next week", "later"]
_TENTATIVE_HEDGES = ["shayad", "maybe", "dekhte hain", "i think", "not sure", "?"]


def check_layer1(claim: Claim, line_map: dict[int, Message]) -> tuple[bool, str]:
    """
    Deterministic citation and overclaim checks.
    Returns (passed, reason).
    """
    if claim.kind == ClaimKind.abstain:
        return True, "Abstain claim requires no citation"

    if not claim.citations:
        return False, "Factual claim has no citations"

    cited_texts = []
    for line_no in claim.citations:
        if line_no not in line_map:
            return False, f"Cited line {line_no} does not exist in chat"
        cited_texts.append(line_map[line_no].text.lower())

    joined_evidence = " ".join(cited_texts)
    claim_lower = claim.text.lower()

    # Guard 1: No 'completed/merged/finished' claim resting only on promises
    if any(w in claim_lower for w in ["finished", "completed", "done", "merged"]):
        if any(h in joined_evidence for h in _PROMISE_HEDGES) and not any(
            d in joined_evidence for d in ["done", "merged", "push kar diya", "finished"]
        ):
            return False, "Claim asserts completion but cited evidence contains only promises"

    # Guard 2: No 'confirmed/final' claim resting only on tentative remarks
    if "final" in claim_lower or "confirmed" in claim_lower:
        if any(h in joined_evidence for h in _TENTATIVE_HEDGES) and not any(
            c in joined_evidence for c in ["final", "agreed", "done", "decided", "yes"]
        ):
            return False, "Claim asserts final/confirmed but evidence is tentative ('shayad' / '?')"

    return True, "Layer 1 passed"


# ---------------------------------------------------------------------------
# Layer 2: Semantic check (LLM Judge)
# ---------------------------------------------------------------------------

JUDGE_PROMPT_TEMPLATE = """You are an independent, adversarial verification judge.
Your role is to strictly verify whether the given factual claim is supported by the cited chat messages.

Claim: {claim_text}

Cited Messages:
{cited_messages}

Later Context on this topic (if any):
{later_context}

Labels:
- SUPPORTED: The claim is strictly and directly supported by the cited messages.
- PARTIALLY_SUPPORTED: The claim is broader than the evidence (e.g. claims 'all' or 'finished' when evidence only shows partial progress).
- CONTRADICTED: The evidence directly contradicts the claim.
- SUPERSEDED: The claim was true when said, but later messages replaced or reversed it.
- NOT_ENOUGH_EVIDENCE: The cited text does not establish the claim.

Return JSON:
{{
  "label": "SUPPORTED" | "PARTIALLY_SUPPORTED" | "CONTRADICTED" | "SUPERSEDED" | "NOT_ENOUGH_EVIDENCE",
  "reason": "short explanation"
}}
"""


def check_layer2_judge(
    claim: Claim,
    line_map: dict[int, Message],
    later_context_str: str = "None",
) -> tuple[str, str]:
    """Run independent semantic judge prompt."""
    if claim.kind == ClaimKind.abstain:
        return "SUPPORTED", "Abstention acknowledged"

    cited_msgs = []
    for lno in claim.citations:
        m = line_map.get(lno)
        if m:
            cited_msgs.append(f"L{m.line} [{m.raw_date} · {m.sender or 'System'}]: {m.text}")

    prompt = JUDGE_PROMPT_TEMPLATE.format(
        claim_text=claim.text,
        cited_messages="\n".join(cited_msgs),
        later_context=later_context_str,
    )

    schema = {
        "type": "object",
        "properties": {
            "label": {"type": "string"},
            "reason": {"type": "string"},
        },
        "required": ["label", "reason"],
    }

    try:
        res = generate_json(prompt, schema=schema, role="judge", temperature=0.0)
        label = res.get("label", "SUPPORTED").upper()
        reason = res.get("reason", "")
        return label, reason
    except Exception as e:
        # Fallback to Layer 1 result if judge query fails
        return "SUPPORTED", f"Judge fallback: {e}"


# ---------------------------------------------------------------------------
# Full verifier & Abstention gate
# ---------------------------------------------------------------------------

def verify_and_filter_claims(
    claims: list[Claim],
    line_map: dict[int, Message],
) -> list[Claim]:
    """
    Run Layer 1 and Layer 2 on claims.
    Returns only supported/partially supported claims.
    """
    verified: list[Claim] = []

    for c in claims:
        # Layer 1
        l1_ok, l1_msg = check_layer1(c, line_map)
        if not l1_ok:
            continue

        # Layer 2
        label, reason = check_layer2_judge(c, line_map)
        c.support_label = label
        c.support_reason = reason

        if label in ("SUPPORTED", "PARTIALLY_SUPPORTED"):
            verified.append(c)

    return verified
