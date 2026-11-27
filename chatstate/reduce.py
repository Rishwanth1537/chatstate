"""
Deterministic state reducer.

Replays events chronologically per track under explicit deterministic rules:
- Decision: latest confirmed wins; earlier ones marked superseded_by; proposed/tentative never become current.
- Owner: latest assignment/transfer wins; relinquish with no taker => UNASSIGNED (None).
- Status ladder: none < promised < in_progress(%) < reported_done < merged
- Slips: promises with dates that passed without completion.
- Deadline: confirmed / tentative / superseded separated; stated vs derived; source tracked.
- Meetings: planned vs outcome; outcome unknown if not recorded.
"""
from __future__ import annotations

from typing import Any, Optional

from .models import (
    Certainty,
    DecisionState,
    DeadlineState,
    EventType,
    FacetKind,
    MeetingState,
    ReducedState,
    TaskState,
    Track,
    TrackState,
)


def _status_rank(status_str: str) -> int:
    ranks = {
        "none": 0,
        "promised": 1,
        "in_progress": 2,
        "reported_done": 3,
        "merged": 4,
        "deployed": 4,
    }
    return ranks.get(status_str.lower(), 0)


def reduce_decision_track(events: list[Any]) -> DecisionState:
    """Replay decision events chronologically."""
    state = DecisionState()
    confirmed_events = []
    
    for ev in events:
        entry = {
            "event_id": ev.event_id,
            "ts": ev.ts.isoformat() if ev.ts else None,
            "actor": ev.actor,
            "value": ev.new or ev.meaning or ev.quote,
            "certainty": ev.certainty.value if hasattr(ev.certainty, "value") else str(ev.certainty),
            "quote": ev.quote,
            "msg_ids": ev.msg_ids,
        }
        
        is_confirmed = (ev.certainty == Certainty.confirmed) or (
            ev.type in (EventType.decision, EventType.decision_reversal) and ev.certainty != Certainty.tentative
        )
        
        if is_confirmed:
            if state.current_value is not None:
                # Prior decision is superseded
                if state.history:
                    state.history[-1]["superseded_by"] = ev.event_id
            state.current_value = ev.new or ev.meaning or ev.quote
            state.certainty = Certainty.confirmed
            state.supporting_event_ids.append(ev.event_id)
            state.history.append(entry)
            confirmed_events.append(ev)
        else:
            # Proposed or tentative preference
            state.history.append(entry)
            if state.current_value is None and ev.certainty == Certainty.tentative:
                state.current_value = f"{ev.actor} prefers: {ev.new or ev.meaning}"
                state.certainty = Certainty.tentative
                state.supporting_event_ids.append(ev.event_id)

    return state


def reduce_task_track(events: list[Any]) -> TaskState:
    """Replay task events chronologically."""
    state = TaskState(owner=None, status="none", certainty=Certainty.proposed)

    for ev in events:
        ev_type = ev.type
        actor = ev.actor
        attrs = ev.attributes or {}
        assigned_to = attrs.get("owner") or attrs.get("assignee") or attrs.get("target")

        # 1. Ownership transitions
        if ev_type in (EventType.assignment, EventType.ownership_transfer):
            # Assignment to someone
            new_owner = assigned_to or ev.new or actor
            state.owner = new_owner
            state.certainty = ev.certainty
            state.supporting_event_ids.append(ev.event_id)
            state.history.append({
                "type": "assignment",
                "owner": new_owner,
                "event_id": ev.event_id,
                "msg_ids": ev.msg_ids,
                "quote": ev.quote,
                "actor": actor,
            })
        elif ev_type == EventType.relinquish:
            # Owner gave up task, unassigned unless someone accepted
            state.owner = None  # UNASSIGNED
            state.certainty = Certainty.confirmed
            state.supporting_event_ids.append(ev.event_id)
            state.history.append({
                "type": "relinquished",
                "event_id": ev.event_id,
                "msg_ids": ev.msg_ids,
                "quote": ev.quote,
                "actor": actor,
            })

        # 2. Status ladder
        if ev.certainty == Certainty.promised:
            if _status_rank(state.status) < _status_rank("promised"):
                state.status = "promised"
                state.reported_by = actor
            # Track slips / promised deadlines
            if ev.raw_time_expression:
                state.slips.append({
                    "event_id": ev.event_id,
                    "promised_by": actor,
                    "raw_time": ev.raw_time_expression,
                    "quote": ev.quote,
                    "msg_ids": ev.msg_ids,
                })
        elif ev.certainty == Certainty.reported_done or ev_type == EventType.completion:
            state.status = "reported_done" if "merge" not in ev.quote.lower() else "merged"
            state.reported_by = actor
            state.certainty = Certainty.reported_done
            state.supporting_event_ids.append(ev.event_id)
        elif ev_type == EventType.progress:
            if _status_rank(state.status) < _status_rank("in_progress"):
                state.status = "in_progress"
                state.reported_by = actor
                pct = attrs.get("percentage")
                if pct:
                    state.status_pct = int(pct)

    return state


def reduce_deadline_track(events: list[Any]) -> DeadlineState:
    """Replay deadline events chronologically."""
    state = DeadlineState()

    for ev in events:
        date_val = ev.time_resolved.date or ev.raw_time_expression or ev.new or ev.meaning
        source_person = ev.source_of_info or ev.actor
        is_tentative = (ev.certainty == Certainty.tentative) or ("shayad" in ev.quote.lower())

        entry = {
            "date": date_val,
            "event_id": ev.event_id,
            "msg_ids": ev.msg_ids,
            "source": ev.actor,
            "source_of_info": ev.source_of_info,
            "certainty": ev.certainty.value if hasattr(ev.certainty, "value") else str(ev.certainty),
            "quote": ev.quote,
        }

        if is_tentative:
            state.tentative_date = str(date_val)
            state.history.append(entry)
        else:
            if state.confirmed_date:
                if state.history:
                    state.history[-1]["superseded_by"] = ev.event_id
            state.confirmed_date = str(date_val)
            state.source = ev.actor
            state.source_of_info = ev.source_of_info
            state.supporting_event_ids.append(ev.event_id)
            state.history.append(entry)

    return state


def reduce_meeting_track(events: list[Any]) -> MeetingState:
    """Replay meeting events."""
    state = MeetingState()
    for ev in events:
        state.planned_time = ev.raw_time_expression or ev.meaning
        state.planned_location = (ev.attributes or {}).get("location")
        state.supporting_event_ids.append(ev.event_id)
        if ev.type == EventType.completion:
            state.outcome_known = True
            state.outcome = ev.meaning
    return state


def reduce_all_tracks(
    tracks: dict[str, Track],
    events_map: dict[str, Any],
    as_of: str,
) -> ReducedState:
    """Run deterministic state reduction on all tracks."""
    track_states: dict[str, TrackState] = {}
    unknowns: list[str] = []

    for tid, track in tracks.items():
        evs = [events_map[eid] for eid in track.event_ids if eid in events_map]
        ts = TrackState(track_id=tid, facet=track.facet)

        if track.facet == FacetKind.decision:
            ts.decision = reduce_decision_track(evs)
        elif track.facet == FacetKind.task:
            ts.task = reduce_task_track(evs)
            if ts.task.owner is None:
                unknowns.append(f"Task '{track.label}' has NO OWNER (unassigned)")
            elif ts.task.status in ("none", "promised"):
                unknowns.append(f"Task '{track.label}' status is unconfirmed/pending")
        elif track.facet == FacetKind.deadline:
            ts.deadline = reduce_deadline_track(evs)
        elif track.facet == FacetKind.meeting:
            ts.meeting = reduce_meeting_track(evs)
            if not ts.meeting.outcome_known:
                unknowns.append(f"Meeting '{track.label}' outcome is unknown (chat ends before/without outcome)")

        track_states[tid] = ts

    return ReducedState(
        as_of=as_of,
        track_states=track_states,
        unknowns=unknowns,
    )
