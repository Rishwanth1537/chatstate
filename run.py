"""
CLI entry point for WhatsApp chat analysis.

Usage:
  python run.py --chat path/to/chat.txt                 # build, print state view, open Q&A
  python run.py --chat path/to/chat.txt --ask "..."     # answer single question with citations
  python run.py --chat path/to/chat.txt --state-only    # print project state view and exit
  python run.py --chat path/to/chat.txt --json          # machine-readable state and events
  python run.py --chat path/to/chat.txt --date-order dmy|mdy
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from chatstate.extract import extract_events
from chatstate.llm import generate_text, get_provider_info
from chatstate.parser import parse_chat
from chatstate.reduce import reduce_all_tracks
from chatstate.tracks import build_tracks
from chatstate.view import export_state_view


def answer_question(
    question: str,
    messages: list,
    state_md: str,
    as_of: str,
) -> str:
    """Answer question with citations, respecting state view and abstention rules."""
    transcript_lines = []
    for m in messages:
        sender = m.sender or "System"
        ts_str = m.ts.strftime("%d %b %Y, %I:%M %p") if m.ts else f"{m.raw_date} {m.raw_time}"
        transcript_lines.append(f"[L{m.line} · {ts_str} · {sender}]: {m.text}")

    context = "\n".join(transcript_lines)

    prompt = f"""You are a precise, objective chat analysis system answering questions based strictly on the WhatsApp group chat transcript and reduced project state view.

Current project status is as of {as_of}.

Rules:
1. Every factual statement MUST include an inline citation in format: [L<line> · <date> · <sender>].
2. If the chat transcript does NOT establish the answer, or if an event is unconfirmed/unknown (e.g. meeting happened?, deployment completed?, deleted message text?), say:
   "The chat doesn't say."
   followed by any relevant nearest historical context.
3. Distinguish promises from completion (e.g. saying "I will do tomorrow" is promised, NOT done).
4. For tasks that were relinquished or unaccepted, report them as unassigned / nobody working on it.
5. If decisions were superseded (e.g. earlier payment decision overridden by later one), explain the current decision and note what it replaced.
6. Answer in the same language as the question (English or Hinglish).

--- CURRENT PROJECT STATE VIEW ---
{state_md}

--- CHAT TRANSCRIPT ---
{context}

Question: {question}
Answer:"""

    return generate_text(prompt, role="main", temperature=0.1)


def main():
    parser = argparse.ArgumentParser(description="Analyze WhatsApp team chats with verifiable citations.")
    parser.add_argument("--chat", required=True, help="Path to WhatsApp .txt export file")
    parser.add_argument("--ask", type=str, help="Ask a single question and exit")
    parser.add_argument("--state-only", action="store_true", help="Print only the project state view and exit")
    parser.add_argument("--json", action="store_true", help="Output state and events as JSON")
    parser.add_argument("--date-order", choices=["dmy", "mdy"], help="Override date order resolution")
    args = parser.parse_args()

    chat_file = Path(args.chat)
    if not chat_file.exists():
        print(f"Error: Chat file not found: {chat_file}", file=sys.stderr)
        sys.exit(1)

    # 1. Parse chat
    print(f"Parsing {chat_file}...", file=sys.stderr)
    parsed = parse_chat(chat_file, date_order=args.date_order)
    msg_map = {m.id: m for m in parsed.messages}

    # 2. Extract events
    print("Extracting verifiable events...", file=sys.stderr)
    events = extract_events(parsed.messages, use_cache=True)
    events_map = {e.event_id: e for e in events}

    # 3. Build tracks & reduce state
    print("Building facet tracks and reducing project state...", file=sys.stderr)
    tracks, _ = build_tracks(events)
    reduced_state = reduce_all_tracks(tracks, events_map, parsed.as_of_label)

    # 4. Generate state view
    state_md = export_state_view(
        reduced_state,
        tracks,
        events_map,
        msg_map,
        len(parsed.messages),
        parsed.date_order,
    )

    # Dump events.json
    Path("events.json").write_text(
        json.dumps([e.model_dump(mode="json") for e in events], indent=2),
        encoding="utf-8",
    )

    if args.json:
        out = {
            "as_of": parsed.as_of_label,
            "date_order": parsed.date_order,
            "message_count": len(parsed.messages),
            "events_count": len(events),
            "unknowns": reduced_state.unknowns,
            "tracks": {k: v.model_dump(mode="json") for k, v in tracks.items()},
            "events": [e.model_dump(mode="json") for e in events],
        }
        print(json.dumps(out, indent=2))
        return

    if args.state_only:
        print(state_md)
        return

    if args.ask:
        answer = answer_question(args.ask, parsed.messages, state_md, parsed.as_of_label)
        print(f"\nQuestion: {args.ask}")
        print(f"Answer: {answer}\n")
        return

    # Default interactive view
    print(state_md)
    print("\n--- Enter questions below (or type 'exit' to quit) ---")
    try:
        while True:
            q = input("\nAsk a question: ").strip()
            if not q or q.lower() in ("exit", "quit", "q"):
                break
            ans = answer_question(q, parsed.messages, state_md, parsed.as_of_label)
            print(f"\nAnswer:\n{ans}")
    except (EOFError, KeyboardInterrupt):
        pass


if __name__ == "__main__":
    main()
