"""
Track and Entity management.

Entities: Broad thematic domains (e.g. Authentication, Payments, Infrastructure).
Tracks: Thread of events for ONE facet of an entity.
Facets are determined strictly by event type (deterministic):
  - decision: decision, decision_reversal, preference
  - task: assignment, relinquish, ownership_transfer, progress, completion, blocker
  - deadline: deadline
  - meeting: meeting
  - other: open_question, report_of_external_info, other, unclassified
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from .models import Event, EventType, FacetKind, Track


def event_type_to_facet(ev_type: EventType) -> FacetKind:
    """Map event type deterministically to facet."""
    val = ev_type.value if hasattr(ev_type, "value") else str(ev_type)
    if val in ("decision", "decision_reversal", "preference"):
        return FacetKind.decision
    elif val in ("assignment", "relinquish", "ownership_transfer", "progress", "completion", "blocker"):
        return FacetKind.task
    elif val == "deadline":
        return FacetKind.deadline
    elif val == "meeting":
        return FacetKind.meeting
    else:
        return FacetKind.other


def normalize_subject_key(subject: str) -> str:
    """Normalize subject string for track keying without hardcoding domain names."""
    s = re.sub(r"[^\w\s-]", "", subject.strip().lower())
    s = re.sub(r"\s+", "_", s)
    return s[:40] if s else "general"


def build_tracks(events: list[Event]) -> tuple[dict[str, Track], list[Event]]:
    """
    Group events into entity-linked facet tracks.
    Returns (tracks_dict, events_with_track_ids).
    """
    tracks: dict[str, Track] = {}
    grouped_event_ids: dict[str, list[str]] = defaultdict(list)

    for ev in events:
        facet = event_type_to_facet(ev.type)
        raw_subj = ev.subject or "general"
        subj_key = normalize_subject_key(raw_subj)
        
        # Track ID is deterministic: entity_key__facet__sub_item
        track_id = f"{subj_key}__{facet.value}"
        
        if track_id not in tracks:
            tracks[track_id] = Track(
                track_id=track_id,
                entity=raw_subj.title(),
                facet=facet,
                label=raw_subj,
                event_ids=[],
            )
        tracks[track_id].event_ids.append(ev.event_id)

    return tracks, events
