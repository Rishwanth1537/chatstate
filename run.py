"""
CLI entry point for WhatsApp chat analysis.

Usage:
  python run.py --chat path/to/chat.txt
  python run.py --chat path/to/chat.txt --ask "Who owns auth?"
  python run.py --chat path/to/chat.txt --state-only
  python run.py --chat path/to/chat.txt --json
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


def answer_basic_question(
    question: str,
    messages: list,
    events: list,
    as_of: str,
) -> str:
    """Basic answer generator for smallest end-to-end slice citing real lines."""
    # Build a numbered transcript snippet for context
    transcript_lines = []
    for m in messages:
        sender = m.sender or "System"
        ts_str = m.ts.strftime("%d %b %Y, %I:%M %p") if m.ts else f"{m.raw_date} {m.raw_time}"
        transcript_lines.append(f"[L{m.line} · {ts_str} · {sender}]: {m.text}")

    context = "\n".join(transcript_lines)

    prompt = f"""You are a chat analysis assistant answering questions based STRICTLY on this WhatsApp transcript.
All facts are as of {as_of}.
Rules:
1. Every factual statement MUST cite the source line in format: [L<line> · <date> · <sender>].
2. If the chat does not state the answer, reply: "The chat doesn't say."
3. Distinguish promises from completion (e.g. saying "I will do tomorrow" is NOT done).
4. Distinguish earlier decisions from later reversals.
5. Answer in the same language/style as the question (English or Hinglish).

--- TRANSCRIPT ---
{context}

Question: {question}
Answer with line citations:"""

    return generate_text(prompt, role="main", temperature=0.1)


def main():
    parser = argparse.ArgumentParser(description="Analyze WhatsApp team chats with verifiable citations.")
    parser.add_argument("--chat", required=True, help="Path to WhatsApp .txt export file")
    parser.add_argument("--ask", type=str, help="Ask a single question and exit")
    parser.add_argument("--state-only", action="store_true", help="Print only the project state view")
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
    print(f"Parsed {len(parsed.messages)} messages (date order: {parsed.date_order}).", file=sys.stderr)

    # 2. Extract events
    print("Extracting verifiable events...", file=sys.stderr)
    events = extract_events(parsed.messages, use_cache=True)
    print(f"Extracted {len(events)} events (cached in .cache/).", file=sys.stderr)

    # Dump events.json
    events_json_path = Path("events.json")
    events_json_path.write_text(
        json.dumps([e.model_dump(mode="json") for e in events], indent=2),
        encoding="utf-8",
    )

    if args.json:
        out = {
            "as_of": parsed.as_of_label,
            "date_order": parsed.date_order,
            "message_count": len(parsed.messages),
            "events_count": len(events),
            "events": [e.model_dump(mode="json") for e in events],
        }
        print(json.dumps(out, indent=2))
        return

    if args.ask:
        answer = answer_basic_question(args.ask, parsed.messages, events, parsed.as_of_label)
        print(f"\nQuestion: {args.ask}")
        print(f"Answer: {answer}\n")
        return

    # Default output for smallest end-to-end slice
    print(f"\n=== Chat State Overview (As of {parsed.as_of_label}) ===")
    print(f"Total messages: {len(parsed.messages)} | Total events: {len(events)}")
    print(f"Date order: {parsed.date_order} ({parsed.date_order_evidence})")
    print(f"Events dumped to events.json")
    print("To ask questions: python run.py --chat <file> --ask \"<question>\"\n")


if __name__ == "__main__":
    main()
