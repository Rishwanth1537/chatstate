"""
Tests for fingerprint deduplication in chatstate/extract.py.

Requirements:
- One message yielding 3 same-type events (e.g. 3 assignment events with different subjects/attributes)
  must keep ALL 3 events.
- Identical duplicate events (exact same fingerprint) must be deduplicated to 1.
- Events with same subject but different transitions or attributes must both survive.
"""
from __future__ import annotations

import sys
from pathlib import Path
from datetime import datetime

# Make sure repo root is in python path
sys.path.insert(0, str(Path(__file__).parent.parent))

from chatstate.extract import compute_event_fingerprint, deduplicate_events
from chatstate.models import Certainty, Event, EventType, TimeResolution


def _make_event(
    event_id: str,
    msg_ids: list[str],
    ev_type: EventType,
    subject: str,
    actor: str = "Alice",
    certainty: Certainty = Certainty.confirmed,
    quote: str = "some quote",
    attributes: dict | None = None,
    previous: str | None = None,
    new: str | None = None,
) -> Event:
    return Event(
        event_id=event_id,
        msg_ids=msg_ids,
        ts=datetime(2026, 10, 5, 20, 2),
        actor=actor,
        certainty=certainty,
        quote=quote,
        type=ev_type,
        subject=subject,
        attributes=attributes or {},
        previous=previous,
        new=new,
        meaning=f"{actor} {ev_type.value} on {subject}",
        time_resolved=TimeResolution(),
    )


def test_one_message_three_same_type_events_all_survive():
    """
    Key requirement: One message yielding 3 same-type events (e.g. 3 assignment events)
    must keep all 3!
    Example: Aarav splits tasks in M017:
      - auth assigned to Rohan
      - listings UI assigned to Priya
      - payments assigned to Meera
    """
    ev1 = _make_event(
        event_id="E001",
        msg_ids=["M017"],
        ev_type=EventType.assignment,
        subject="auth",
        actor="Aarav",
        attributes={"owner": "Rohan"},
    )
    ev2 = _make_event(
        event_id="E002",
        msg_ids=["M017"],
        ev_type=EventType.assignment,
        subject="listings UI",
        actor="Aarav",
        attributes={"owner": "Priya"},
    )
    ev3 = _make_event(
        event_id="E003",
        msg_ids=["M017"],
        ev_type=EventType.assignment,
        subject="payments",
        actor="Aarav",
        attributes={"owner": "Meera"},
    )

    events = [ev1, ev2, ev3]
    deduped = deduplicate_events(events)

    assert len(deduped) == 3
    subjects = {e.subject for e in deduped}
    assert subjects == {"auth", "listings UI", "payments"}


def test_exact_duplicate_events_are_deduplicated():
    """
    If an event is duplicated exactly (e.g. from an LLM retry or overlapping call),
    only 1 should survive.
    """
    ev1 = _make_event(
        event_id="E001",
        msg_ids=["M017"],
        ev_type=EventType.assignment,
        subject="auth",
        actor="Aarav",
        attributes={"owner": "Rohan"},
    )
    ev1_dup = _make_event(
        event_id="E002",  # Different event_id, but identical content & fingerprint
        msg_ids=["M017"],
        ev_type=EventType.assignment,
        subject="auth",
        actor="Aarav",
        attributes={"owner": "Rohan"},
    )

    deduped = deduplicate_events([ev1, ev1_dup])
    assert len(deduped) == 1
    assert deduped[0].subject == "auth"


def test_same_subject_different_transitions_survive():
    """
    Two events for the same subject but representing different transitions
    (e.g. decision change: null -> optionA, then optionA -> optionB) must both survive.
    """
    ev1 = _make_event(
        event_id="E010",
        msg_ids=["M020"],
        ev_type=EventType.decision,
        subject="payment method",
        previous=None,
        new="Option A",
    )
    ev2 = _make_event(
        event_id="E011",
        msg_ids=["M071"],
        ev_type=EventType.decision_reversal,
        subject="payment method",
        previous="Option A",
        new="Option B",
    )

    deduped = deduplicate_events([ev1, ev2])
    assert len(deduped) == 2


def test_fingerprint_is_stable_and_order_independent_for_msg_ids():
    """msg_ids sorting ensures fingerprint is order-independent."""
    ev1 = _make_event(
        event_id="E001",
        msg_ids=["M005", "M004"],
        ev_type=EventType.decision,
        subject="framework",
    )
    ev2 = _make_event(
        event_id="E002",
        msg_ids=["M004", "M005"],
        ev_type=EventType.decision,
        subject="framework",
    )

    fp1 = compute_event_fingerprint(ev1)
    fp2 = compute_event_fingerprint(ev2)
    assert fp1 == fp2
