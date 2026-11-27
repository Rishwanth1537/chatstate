"""
Renders the state-of-project markdown view (state.md) and formatted terminal output.

Sections:
1. As of (last message timestamp, message count, warnings, date-order status)
2. Current decisions (with superseded history and evidence)
3. Ownership and status table (task, owner, status, certainty, citations)
4. Deadlines (confirmed, tentative, superseded, source)
5. Open items (unassigned, slipped promises, undecided, unknown)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import FacetKind, ReducedState


def render_citation(event: Any, msg_map: dict[str, Any]) -> str:
    """Format citation: [L<line> · <date> · <sender>]."""
    if not event:
        return ""
    mids = event.msg_ids if hasattr(event, "msg_ids") else event.get("msg_ids", [])
    if not mids:
        return ""
    mid = mids[0]
    msg = msg_map.get(mid)
    if not msg:
        return f"[{mid}]"
    
    date_str = msg.ts.strftime("%d %b") if msg.ts else msg.raw_date
    sender = msg.sender or "System"
    return f"[L{msg.line} · {date_str} · {sender}]"


def build_state_markdown(
    state: ReducedState,
    tracks: dict[str, Any],
    events_map: dict[str, Any],
    msg_map: dict[str, Any],
    message_count: int,
    date_order_status: str,
) -> str:
    """Generate state.md markdown string."""
    lines: list[str] = []

    # 1. As of
    lines.append(f"# Project State View")
    lines.append(f"**As of:** {state.as_of}")
    lines.append(f"**Total Messages:** {message_count} | **Date Order:** {date_order_status.upper()}")
    if state.warnings:
        lines.append(f"**Warnings:** {', '.join(state.warnings)}")
    lines.append("\n---\n")

    # 2. Current decisions
    lines.append("## 1. Current Decisions")
    lines.append("| Topic / Decision | Current Value | Certainty | Superseded History | Citations |")
    lines.append("|---|---|---|---|---|")

    decision_tracks = [t for t in tracks.values() if t.facet == FacetKind.decision]
    if not decision_tracks:
        lines.append("| None recorded | - | - | - | - |")
    for t in decision_tracks:
        ts = state.track_states.get(t.track_id)
        if not ts or not ts.decision or ts.decision.current_value is None:
            continue
        dec = ts.decision
        latest_ev = events_map.get(dec.supporting_event_ids[-1]) if dec.supporting_event_ids else None
        cite = render_citation(latest_ev, msg_map)

        # Superseded history
        sup_list = []
        for h in dec.history[:-1]:
            sup_ev = events_map.get(h["event_id"])
            sup_cite = render_citation(sup_ev, msg_map)
            sup_list.append(f"{h.get('value')} {sup_cite}")
        sup_str = "; ".join(sup_list) if sup_list else "None"

        lines.append(f"| **{t.label}** | {dec.current_value} | {dec.certainty.value} | {sup_str} | {cite} |")
    lines.append("")

    # 3. Ownership and status table
    lines.append("## 2. Ownership & Task Status")
    lines.append("| Task / Work Item | Owner | Status | Certainty | Slipped Promises | Citations |")
    lines.append("|---|---|---|---|---|---|")

    task_tracks = [t for t in tracks.values() if t.facet == FacetKind.task]
    if not task_tracks:
        lines.append("| None recorded | - | - | - | - | - |")
    for t in task_tracks:
        ts = state.track_states.get(t.track_id)
        if not ts or not ts.task:
            continue
        task = ts.task
        owner_str = f"**{task.owner}**" if task.owner else "<span style='color:red;'>**UNASSIGNED**</span>"
        status_str = task.status
        if task.status_pct:
            status_str += f" ({task.status_pct}%)"
        if task.reported_by:
            status_str += f" (rep. by {task.reported_by})"

        latest_ev = events_map.get(task.supporting_event_ids[-1]) if task.supporting_event_ids else None
        cite = render_citation(latest_ev, msg_map)

        slips_str = ", ".join(s["raw_time"] for s in task.slips) if task.slips else "None"
        cert_val = task.certainty.value if hasattr(task.certainty, "value") else str(task.certainty)

        lines.append(f"| **{t.label}** | {owner_str} | {status_str} | {cert_val} | {slips_str} | {cite} |")
    lines.append("")

    # 4. Deadlines
    lines.append("## 3. Deadlines")
    lines.append("| Milestone / Item | Confirmed Date | Tentative Date | Source / Relayed By | Superseded History | Citations |")
    lines.append("|---|---|---|---|---|---|")

    deadline_tracks = [t for t in tracks.values() if t.facet == FacetKind.deadline]
    if not deadline_tracks:
        lines.append("| None recorded | - | - | - | - | - |")
    for t in deadline_tracks:
        ts = state.track_states.get(t.track_id)
        if not ts or not ts.deadline:
            continue
        dl = ts.deadline
        conf_str = dl.confirmed_date or "None"
        tent_str = dl.tentative_date or "None"
        src_str = dl.source_of_info or dl.source or "Unknown"

        latest_ev = events_map.get(dl.supporting_event_ids[-1]) if dl.supporting_event_ids else None
        cite = render_citation(latest_ev, msg_map)

        sup_list = []
        for h in dl.history[:-1]:
            sup_ev = events_map.get(h["event_id"])
            sup_cite = render_citation(sup_ev, msg_map)
            sup_list.append(f"{h.get('date')} {sup_cite}")
        sup_str = "; ".join(sup_list) if sup_list else "None"

        lines.append(f"| **{t.label}** | {conf_str} | {tent_str} | {src_str} | {sup_str} | {cite} |")
    lines.append("")

    # 5. Open items and unknowns
    lines.append("## 4. Open Items & Unknowns")
    if state.unknowns:
        for u in state.unknowns:
            lines.append(f"- ⚠️ {u}")
    else:
        lines.append("- No unresolved open items detected.")
    lines.append("")

    return "\n".join(lines)


def export_state_view(
    state: ReducedState,
    tracks: dict[str, Any],
    events_map: dict[str, Any],
    msg_map: dict[str, Any],
    message_count: int,
    date_order_status: str,
    output_md: str = "state.md",
    output_json: str = "state.json",
) -> str:
    """Save state.md and state.json and return the markdown text."""
    md_content = build_state_markdown(
        state, tracks, events_map, msg_map, message_count, date_order_status
    )
    Path(output_md).write_text(md_content, encoding="utf-8")

    json_data = {
        "as_of": state.as_of,
        "date_order": date_order_status,
        "unknowns": state.unknowns,
        "track_states": {k: v.model_dump(mode="json") for k, v in state.track_states.items()},
    }
    Path(output_json).write_text(json.dumps(json_data, indent=2), encoding="utf-8")

    return md_content
