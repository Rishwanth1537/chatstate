"""
Pydantic models for the chat state pipeline.
All models are immutable after creation (frozen=True where it matters).
"""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# 1. Parser output
# ---------------------------------------------------------------------------

class MessageKind(str, Enum):
    text = "text"
    system = "system"
    media = "media"
    deleted = "deleted"


class Message(BaseModel):
    id: str                           # M001, M002, ...
    line: int                         # 1-based line number in the original file
    ts: Optional[datetime] = None     # None when date_order is unresolved
    raw_date: str                     # exactly as it appeared, e.g. "02/11/26"
    raw_time: str                     # e.g. "8:45 PM" or "20:45"
    sender: Optional[str] = None      # None for system messages
    text: str
    kind: MessageKind
    flags: list[str] = Field(default_factory=list)   # e.g. ["edited"]
    content_hash: str = ""           # sha256 of (raw_date+raw_time+sender+text)


class ParseResult(BaseModel):
    messages: list[Message]
    date_order: str               # "dmy" | "mdy" | "unresolved"
    date_order_evidence: str      # human-readable explanation of how we decided
    first_ts: Optional[datetime] = None
    last_ts: Optional[datetime] = None
    as_of_label: str = ""         # e.g. "12 Nov 2026, 8:13 PM"
    warnings: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 2. Event extraction output
# ---------------------------------------------------------------------------

class Certainty(str, Enum):
    proposed = "proposed"
    tentative = "tentative"
    promised = "promised"
    confirmed = "confirmed"
    reported_done = "reported_done"
    disputed = "disputed"


class EventType(str, Enum):
    decision = "decision"
    decision_reversal = "decision_reversal"
    assignment = "assignment"
    relinquish = "relinquish"
    ownership_transfer = "ownership_transfer"
    progress = "progress"
    completion = "completion"
    deadline = "deadline"
    blocker = "blocker"
    meeting = "meeting"
    open_question = "open_question"
    preference = "preference"
    report_of_external_info = "report_of_external_info"
    other = "other"
    unclassified = "unclassified"   # used when re-prompt also fails validation


class TimeResolution(BaseModel):
    date: Optional[str] = None      # ISO date string if resolved
    resolved: bool = False


class Event(BaseModel):
    event_id: str                       # E001, E002, ...
    msg_ids: list[str]                  # source message IDs
    ts: Optional[datetime] = None
    actor: Optional[str] = None
    certainty: Certainty
    quote: str                          # verbatim substring from cited message
    raw_time_expression: Optional[str] = None
    time_resolved: TimeResolution = Field(default_factory=TimeResolution)
    source_of_info: Optional[str] = None   # e.g. "relayed by manager"

    # Dynamic payload
    type: EventType
    subject: str                        # e.g. "payment method"
    attributes: dict[str, Any] = Field(default_factory=dict)
    previous: Optional[str] = None
    new: Optional[str] = None
    meaning: str                        # one-line normalised meaning


# ---------------------------------------------------------------------------
# 3. Tracks
# ---------------------------------------------------------------------------

class FacetKind(str, Enum):
    decision = "decision"
    task = "task"
    deadline = "deadline"
    meeting = "meeting"
    other = "other"


class Track(BaseModel):
    track_id: str
    entity: str          # broad topic, e.g. "Payments"
    facet: FacetKind
    label: str           # e.g. "payment method" or "auth integration"
    event_ids: list[str] = Field(default_factory=list)


class Entity(BaseModel):
    name: str
    track_ids: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 4. Reduced state
# ---------------------------------------------------------------------------

class DecisionState(BaseModel):
    current_value: Optional[str] = None
    certainty: Certainty = Certainty.proposed
    supporting_event_ids: list[str] = Field(default_factory=list)
    history: list[dict[str, Any]] = Field(default_factory=list)
    disputed: bool = False


class TaskState(BaseModel):
    owner: Optional[str] = None           # None = UNASSIGNED
    status: str = "none"                  # none/promised/in_progress/reported_done/merged
    status_pct: Optional[int] = None
    certainty: Certainty = Certainty.proposed
    reported_by: Optional[str] = None
    supporting_event_ids: list[str] = Field(default_factory=list)
    history: list[dict[str, Any]] = Field(default_factory=list)
    slips: list[dict[str, Any]] = Field(default_factory=list)   # broken promises


class DeadlineState(BaseModel):
    confirmed_date: Optional[str] = None
    tentative_date: Optional[str] = None
    source: Optional[str] = None          # who stated it
    source_of_info: Optional[str] = None  # if relayed
    stated: bool = True                   # False = derived by system
    history: list[dict[str, Any]] = Field(default_factory=list)
    supporting_event_ids: list[str] = Field(default_factory=list)


class MeetingState(BaseModel):
    planned_time: Optional[str] = None
    planned_location: Optional[str] = None
    outcome_known: bool = False
    outcome: Optional[str] = None
    supporting_event_ids: list[str] = Field(default_factory=list)


class TrackState(BaseModel):
    track_id: str
    facet: FacetKind
    decision: Optional[DecisionState] = None
    task: Optional[TaskState] = None
    deadline: Optional[DeadlineState] = None
    meeting: Optional[MeetingState] = None


class ReducedState(BaseModel):
    as_of: str                          # human-readable last-message date
    track_states: dict[str, TrackState] = Field(default_factory=dict)
    unknowns: list[str] = Field(default_factory=list)
    date_order: str = "dmy"
    warnings: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 5. Q&A
# ---------------------------------------------------------------------------

class ClaimKind(str, Enum):
    current = "current"
    historical = "historical"
    uncertain = "uncertain"
    abstain = "abstain"


class Claim(BaseModel):
    text: str
    citations: list[int]           # line numbers in the original file
    kind: ClaimKind
    support_label: Optional[str] = None   # SUPPORTED / PARTIALLY_SUPPORTED / etc.
    support_reason: Optional[str] = None


class Answer(BaseModel):
    question: str
    claims: list[Claim]
    rendered: str                  # final answer text with inline citations
    abstained: bool = False
