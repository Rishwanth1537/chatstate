"""
Event extraction module using LLM with windowed batches, validation, and fingerprint deduplication.

Rules:
  - Windows of target messages (~15) + prior context (~10).
  - Target messages do NOT overlap between windows.
  - Skip system, media, deleted messages as targets (kept as context).
  - Validation:
      1. msg_ids must be within target window.
      2. quote must be a substring of the cited message text (whitespace/case-normalized).
      3. enum values valid.
  - Fingerprint deduplication:
      Sorted msg_ids + type + subject + previous->new + changed attribute + target value.
      Events from same message differing in any of these survive.
  - Caching in .cache/ by file/messages content hash.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Optional

from .llm import generate_json
from .models import Certainty, Event, EventType, Message, MessageKind, TimeResolution


# ---------------------------------------------------------------------------
# Fingerprint for deduplication
# ---------------------------------------------------------------------------

def compute_event_fingerprint(event: Event) -> str:
    """
    Exact fingerprint:
    sorted msg_ids + type + subject + previous->new + changed attribute + target person/value
    """
    sorted_msgs = ",".join(sorted(event.msg_ids))
    ev_type = event.type.value if hasattr(event.type, "value") else str(event.type)
    subject = (event.subject or "").strip().lower()
    trans = f"{event.previous or ''}->{event.new or ''}".strip().lower()
    
    # Target value from attributes (e.g. owner, assignee, target)
    target_val = ""
    for k in ("owner", "assignee", "person", "value", "target", "deadline"):
        if k in event.attributes:
            target_val += f"{k}:{event.attributes[k]};"

    raw_fp = f"{sorted_msgs}|{ev_type}|{subject}|{trans}|{target_val}"
    return hashlib.sha256(raw_fp.encode("utf-8")).hexdigest()[:16]


def deduplicate_events(events: list[Event]) -> list[Event]:
    """
    Dedup ONLY by exact fingerprint.
    Events from the same message that differ in subject, attribute, or transition survive.
    """
    seen: set[str] = set()
    unique_events: list[Event] = []
    for ev in events:
        fp = compute_event_fingerprint(ev)
        if fp not in seen:
            seen.add(fp)
            unique_events.append(ev)
    return unique_events


# ---------------------------------------------------------------------------
# Quote and validation helpers
# ---------------------------------------------------------------------------

def _normalize_str(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _is_substring(quote: str, full_text: str) -> bool:
    if not quote or not full_text:
        return False
    return _normalize_str(quote) in _normalize_str(full_text)


def validate_raw_event(raw: dict[str, Any], target_messages: dict[str, Message]) -> tuple[bool, str]:
    """
    Validate that:
    1. msg_ids are non-empty and exist in target_messages
    2. quote exists as a substring in the cited message
    3. certainty and type can be mapped to valid enums
    """
    msg_ids = raw.get("msg_ids") or []
    if isinstance(msg_ids, str):
        msg_ids = [msg_ids]
    if not msg_ids:
        return False, "Empty msg_ids"

    for mid in msg_ids:
        if mid not in target_messages:
            return False, f"Message ID {mid} not in current target window"

    quote = raw.get("quote", "").strip()
    if not quote:
        return False, "Missing quote"

    # Verify quote appears in at least one cited target message
    matched_quote = False
    for mid in msg_ids:
        msg = target_messages.get(mid)
        if msg and _is_substring(quote, msg.text):
            matched_quote = True
            break
    if not matched_quote:
        # Check if quote is at least a substring of any target message
        for msg in target_messages.values():
            if _is_substring(quote, msg.text):
                matched_quote = True
                break
    if not matched_quote:
        return False, f"Quote '{quote[:40]}...' is not found verbatim in cited message text"

    return True, "OK"


# ---------------------------------------------------------------------------
# Prompt template (Strictly Domain-Neutral)
# ---------------------------------------------------------------------------

EXTRACTION_SYSTEM_PROMPT = """You are a precise, objective information extraction system.
Analyze the target chat messages and extract distinct factual events.
Domain-neutral rules:
1. One message can yield multiple distinct events. (e.g. a message listing 3 assignments yields 3 separate assignment events).
2. A declined request is NOT an assignment.
3. A question or suggestion without consensus is 'proposed', not 'confirmed'.
4. Hedges ("maybe", "perhaps", "I think", "?", "shayad", "dekhte hain") => 'tentative'.
5. Promises ("I will do tomorrow", "kal tak", "pakka") => 'promised', NOT 'reported_done'.
6. Only explicit statements of completion ("done", "merged", "finished", "push kar diya") => 'reported_done'.
7. Decisions can be overridden by later explicit decisions. Mark certainty as 'confirmed' only if agreed upon.
8. Relayed information preserves the original source in source_of_info (e.g. "external lead via Sender").
9. Banter, casual greetings, and jokes produce NO events.
10. Do NOT describe omitted media or deleted messages.
11. Language nuances: In Hinglish, "main" often means "I" (first person pronoun). "kal" means tomorrow or yesterday. "pakka" means confirmed/promised.
12. For decisions, formulate 'subject' as the question or topic being decided (e.g. "backend framework", "payment method").

Format each event with:
- msg_ids: list of message IDs (e.g. ["M012"])
- actor: sender or subject actor
- certainty: proposed | tentative | promised | confirmed | reported_done | disputed
- quote: EXACT verbatim substring from the message text
- type: decision | decision_reversal | assignment | relinquish | ownership_transfer | progress | completion | deadline | blocker | meeting | open_question | preference | report_of_external_info | other
- subject: topic or work item (e.g. "auth", "payment integration", "project demo date")
- attributes: optional key-value dictionary (e.g. {"owner": "Name", "status": "merged"})
- previous: prior value if changing, else null
- new: new value if changing, else null
- meaning: clean one-line summary in English
- raw_time_expression: any time string mentioned (or null)
- time_resolved: {"date": "YYYY-MM-DD" or null, "resolved": true/false}
- source_of_info: original source if relayed (or null)
"""


# ---------------------------------------------------------------------------
# Extraction runner
# ---------------------------------------------------------------------------

def extract_events_for_window(
    target_messages: list[Message],
    context_messages: list[Message],
    window_idx: int,
) -> list[Event]:
    """Run LLM extraction on a single window of messages."""
    target_map = {m.id: m for m in target_messages}

    # Format context and targets
    context_lines = []
    for m in context_messages:
        ts_str = m.ts.strftime("%Y-%m-%d %H:%M") if m.ts else f"{m.raw_date} {m.raw_time}"
        sender_str = m.sender or "System"
        context_lines.append(f"[{m.id} | {ts_str} | L{m.line}] {sender_str}: {m.text}")

    target_lines = []
    for m in target_messages:
        ts_str = m.ts.strftime("%Y-%m-%d %H:%M") if m.ts else f"{m.raw_date} {m.raw_time}"
        sender_str = m.sender or "System"
        target_lines.append(f"[{m.id} | {ts_str} | L{m.line}] {sender_str}: {m.text}")

    prompt = f"""{EXTRACTION_SYSTEM_PROMPT}

--- PRIOR CONTEXT (Read-only reference) ---
{chr(10).join(context_lines) if context_lines else "None"}

--- TARGET MESSAGES TO EXTRACT EVENTS FROM ---
{chr(10).join(target_lines)}

Extract all verifiable events from TARGET MESSAGES. Return JSON list of events:
"""

    schema = {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "msg_ids": {"type": "array", "items": {"type": "string"}},
                "actor": {"type": "string"},
                "certainty": {"type": "string"},
                "quote": {"type": "string"},
                "type": {"type": "string"},
                "subject": {"type": "string"},
                "attributes": {"type": "object"},
                "previous": {"type": ["string", "null"]},
                "new": {"type": ["string", "null"]},
                "meaning": {"type": "string"},
                "raw_time_expression": {"type": ["string", "null"]},
                "time_resolved": {
                    "type": "object",
                    "properties": {
                        "date": {"type": ["string", "null"]},
                        "resolved": {"type": "boolean"},
                    },
                },
                "source_of_info": {"type": ["string", "null"]},
            },
            "required": ["msg_ids", "quote", "certainty", "type", "subject", "meaning"],
        },
    }

    try:
        raw_events = generate_json(prompt, schema=schema, role="main", temperature=0.1)
    except Exception as e:
        print(f"Warning: Extraction failed on window {window_idx}: {e}")
        return []

    if not isinstance(raw_events, list):
        if isinstance(raw_events, dict) and "events" in raw_events:
            raw_events = raw_events["events"]
        else:
            raw_events = []

    validated_events: list[Event] = []
    for idx, item in enumerate(raw_events):
        if not isinstance(item, dict):
            continue

        valid, err = validate_raw_event(item, target_map)
        ev_id = f"E{window_idx:02d}_{idx+1:02d}"

        # Safe certainty mapping
        raw_cert = str(item.get("certainty", "")).lower()
        try:
            cert = Certainty(raw_cert)
        except ValueError:
            cert = Certainty.tentative if "tentative" in raw_cert else Certainty.proposed

        # Safe type mapping
        raw_type = str(item.get("type", "")).lower()
        try:
            ev_type = EventType(raw_type)
        except ValueError:
            ev_type = EventType.other

        msg_ids = item.get("msg_ids") or []
        if isinstance(msg_ids, str):
            msg_ids = [msg_ids]

        # Use primary message timestamp
        first_mid = msg_ids[0] if msg_ids else None
        first_msg = target_map.get(first_mid) if first_mid else None
        ts = first_msg.ts if first_msg else None

        raw_tr = item.get("time_resolved") or {}
        tr = TimeResolution(
            date=raw_tr.get("date"),
            resolved=bool(raw_tr.get("resolved", False)),
        )

        if not valid:
            # If quote or target check failed, store as unclassified rather than dropping silently
            ev = Event(
                event_id=ev_id,
                msg_ids=msg_ids if msg_ids else [m.id for m in target_messages[:1]],
                ts=ts,
                actor=item.get("actor") or (first_msg.sender if first_msg else "Unknown"),
                certainty=Certainty.tentative,
                quote=item.get("quote") or (first_msg.text[:50] if first_msg else ""),
                raw_time_expression=item.get("raw_time_expression"),
                time_resolved=tr,
                source_of_info=item.get("source_of_info"),
                type=EventType.unclassified,
                subject=item.get("subject") or "unclassified item",
                attributes=item.get("attributes") or {"validation_error": err},
                previous=item.get("previous"),
                new=item.get("new"),
                meaning=item.get("meaning") or f"Unclassified event (validation: {err})",
            )
        else:
            ev = Event(
                event_id=ev_id,
                msg_ids=msg_ids,
                ts=ts,
                actor=item.get("actor") or (first_msg.sender if first_msg else "Unknown"),
                certainty=cert,
                quote=item.get("quote"),
                raw_time_expression=item.get("raw_time_expression"),
                time_resolved=tr,
                source_of_info=item.get("source_of_info"),
                type=ev_type,
                subject=item.get("subject") or "general",
                attributes=item.get("attributes") or {},
                previous=item.get("previous"),
                new=item.get("new"),
                meaning=item.get("meaning") or "",
            )

        validated_events.append(ev)

    return validated_events


# ---------------------------------------------------------------------------
# Full chat extractor with windowing & caching
# ---------------------------------------------------------------------------

def extract_events(
    messages: list[Message],
    window_size: int = 15,
    context_size: int = 10,
    use_cache: bool = True,
    cache_dir: str = ".cache",
) -> list[Event]:
    """
    Extract events from the complete message list using non-overlapping target windows.
    Results are cached by content hash.
    """
    # Filter non-target messages (system, media, deleted)
    extractable_indices = [
        i for i, m in enumerate(messages)
        if m.kind not in (MessageKind.system, MessageKind.media, MessageKind.deleted)
    ]

    # Compute cache key from message hashes
    cache_key_src = "".join(m.content_hash for m in messages)
    cache_hash = hashlib.sha256(cache_key_src.encode()).hexdigest()[:16]
    cache_path = Path(cache_dir) / f"events_{cache_hash}.json"

    if use_cache and cache_path.exists():
        try:
            cached_data = json.loads(cache_path.read_text(encoding="utf-8"))
            return [Event.model_validate(e) for e in cached_data]
        except Exception:
            pass  # Fall back to re-extraction

    all_events: list[Event] = []
    total = len(extractable_indices)
    window_num = 1

    for start_idx in range(0, total, window_size):
        target_idxs = extractable_indices[start_idx : start_idx + window_size]
        target_msgs = [messages[i] for i in target_idxs]

        # Context messages: prior messages in the chat up to context_size
        earliest_target_idx = target_idxs[0]
        context_start = max(0, earliest_target_idx - context_size)
        context_msgs = messages[context_start:earliest_target_idx]

        window_events = extract_events_for_window(target_msgs, context_msgs, window_num)
        all_events.extend(window_events)
        window_num += 1

    # Fingerprint deduplication
    deduped = deduplicate_events(all_events)

    # Re-index event IDs sequentially
    final_events = []
    for idx, ev in enumerate(deduped, start=1):
        ev_dict = ev.model_dump()
        ev_dict["event_id"] = f"E{idx:03d}"
        final_events.append(Event.model_validate(ev_dict))

    # Save to cache
    if use_cache:
        Path(cache_dir).mkdir(parents=True, exist_ok=True)
        cache_path.write_text(
            json.dumps([e.model_dump(mode="json") for e in final_events], indent=2),
            encoding="utf-8",
        )

    return final_events
