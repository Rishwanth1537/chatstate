"""
Unit tests for deterministic reducer (chatstate/reduce.py).
Tests are run entirely on hand-crafted event lists without any LLM calls.
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).parent.parent))

from chatstate.models import Certainty, Event, EventType, TimeResolution
from chatstate.reduce import reduce_decision_track, reduce_deadline_track, reduce_task_track


def _ev(
    event_id: str,
    ev_type: EventType,
    certainty: Certainty,
    quote: str,
    actor: str = "Alice",
    subject: str = "item",
    new: str | None = None,
    previous: str | None = None,
    attributes: dict | None = None,
    raw_time: str | None = None,
    source_of_info: str | None = None,
) -> Event:
    return Event(
        event_id=event_id,
        msg_ids=["M001"],
        ts=datetime(2026, 10, 10, 12, 0),
        actor=actor,
        certainty=certainty,
        quote=quote,
        type=ev_type,
        subject=subject,
        new=new,
        previous=previous,
        attributes=attributes or {},
        raw_time_expression=raw_time,
        source_of_info=source_of_info,
        meaning=quote,
        time_resolved=TimeResolution(),
    )


def test_decision_superseded():
    """
    Decision rule: Later confirmed decision supersedes earlier confirmed decision.
    Earlier decision is preserved in history with 'superseded_by' set.
    """
    ev1 = _ev(
        event_id="E001",
        ev_type=EventType.decision,
        certainty=Certainty.confirmed,
        quote="final decision: UPI QR manual",
        new="UPI QR manual",
    )
    ev2 = _ev(
        event_id="E002",
        ev_type=EventType.decision_reversal,
        certainty=Certainty.confirmed,
        quote="Razorpay test mode final. QR wala scrap.",
        new="Razorpay test mode",
        previous="UPI QR manual",
    )

    state = reduce_decision_track([ev1, ev2])
    assert state.current_value == "Razorpay test mode"
    assert state.certainty == Certainty.confirmed
    assert len(state.history) == 2
    assert state.history[0].get("superseded_by") == "E002"


def test_ownership_transfer():
    """
    Task rule: Latest assignment/transfer sets owner.
    """
    ev1 = _ev(
        event_id="E001",
        ev_type=EventType.assignment,
        certainty=Certainty.confirmed,
        quote="Rohan - auth",
        attributes={"owner": "Rohan"},
    )
    ev2 = _ev(
        event_id="E002",
        ev_type=EventType.ownership_transfer,
        certainty=Certainty.confirmed,
        quote="auth bhi le leta hoon",
        attributes={"owner": "Kabir"},
    )

    state = reduce_task_track([ev1, ev2])
    assert state.owner == "Kabir"
    assert state.certainty == Certainty.confirmed


def test_relinquish_yields_unassigned():
    """
    Task rule: If an owner relinquishes a task and nobody accepts, owner is UNASSIGNED (None).
    """
    ev1 = _ev(
        event_id="E001",
        ev_type=EventType.assignment,
        certainty=Certainty.confirmed,
        quote="Kabir - search",
        attributes={"owner": "Kabir"},
    )
    ev2 = _ev(
        event_id="E002",
        ev_type=EventType.relinquish,
        certainty=Certainty.confirmed,
        quote="search koi aur le lo please",
        actor="Kabir",
    )

    state = reduce_task_track([ev1, ev2])
    assert state.owner is None  # UNASSIGNED


def test_promise_stays_promised_never_done():
    """
    Status rule: A promise never counts as completed. Status stays 'promised'.
    """
    ev1 = _ev(
        event_id="E001",
        ev_type=EventType.progress,
        certainty=Certainty.promised,
        quote="tests kal raat tak kar dunga",
        raw_time="kal raat tak",
    )

    state = reduce_task_track([ev1])
    assert state.status == "promised"
    assert len(state.slips) == 1
    assert state.slips[0]["raw_time"] == "kal raat tak"


def test_tentative_deadline_superseded_by_stated():
    """
    Deadline rule: Confirmed stated date supersedes earlier tentative date.
    """
    ev1 = _ev(
        event_id="E001",
        ev_type=EventType.deadline,
        certainty=Certainty.tentative,
        quote="report ka deadline 24 Nov? haan shayad",
        new="24 Nov",
    )
    ev2 = _ev(
        event_id="E002",
        ev_type=EventType.deadline,
        certainty=Certainty.confirmed,
        quote="toh report 23 Nov, yes",
        new="23 Nov",
        actor="Meera",
    )

    state = reduce_deadline_track([ev1, ev2])
    assert state.confirmed_date == "23 Nov"
    assert state.source == "Meera"
    assert len(state.history) == 2
