"""
WhatsApp chat export parser.

Handles:
  - Dash style:    DD/MM/YY, H:MM AM - Sender: text
  - iOS bracket:   [DD/MM/YY, HH:MM:SS] Sender: text
  - 12-hour and 24-hour time
  - 2-digit and 4-digit years
  - U+202F (narrow no-break space) before AM/PM
  - Invisible LTR marks (U+200E)
  - Multi-line messages (continuation lines appended to previous)
  - System lines (no sender)
  - <Media omitted>, deleted, edited markers
  - Date-order resolution ladder (DMY vs MDY)

Returns a ParseResult with all messages, the detected date order, and
the "as of" timestamp (last message in the file).
"""
from __future__ import annotations

import hashlib
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

from .models import Message, MessageKind, ParseResult


# ---------------------------------------------------------------------------
# Regex patterns
# ---------------------------------------------------------------------------

# Strip invisible unicode characters that WhatsApp sometimes inserts
_STRIP_RE = re.compile(r"[\u200e\u200f\u202a-\u202e\ufeff]")

# U+202F (narrow no-break space) normalised to regular space before AM/PM
_NBSP_RE = re.compile(r"\u202f", re.IGNORECASE)

# Dash style:  DD/MM/YY, H:MM AM/PM - Sender: text
#              DD/MM/YY, HH:MM:SS AM/PM - Sender: text   (older exports)
_DASH_TS_RE = re.compile(
    r"^(\d{1,2}/\d{1,2}/\d{2,4}),\s+"          # date group
    r"(\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M)?)"  # time group (12h or 24h)
    r"\s+-\s+"                                   # separator
    r"(.*?):\s+(.*)",                            # sender: text
    re.IGNORECASE,
)

# System message in dash style (no sender colon pattern)
_DASH_SYS_RE = re.compile(
    r"^(\d{1,2}/\d{1,2}/\d{2,4}),\s+"
    r"(\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M)?)"
    r"\s+-\s+(.*)",
    re.IGNORECASE,
)

# iOS bracket style: [DD/MM/YY, HH:MM:SS] Sender: text
_IOS_MSG_RE = re.compile(
    r"^\[(\d{1,2}/\d{1,2}/\d{2,4}),\s+"
    r"(\d{1,2}:\d{2}:\d{2}(?:\s*[AP]M)?)\]\s+"
    r"(.*?):\s+(.*)",
    re.IGNORECASE,
)

# iOS system message
_IOS_SYS_RE = re.compile(
    r"^\[(\d{1,2}/\d{1,2}/\d{2,4}),\s+"
    r"(\d{1,2}:\d{2}:\d{2}(?:\s*[AP]M)?)\]\s+(.*)",
    re.IGNORECASE,
)

_MEDIA_RE = re.compile(r"<media omitted>", re.IGNORECASE)
_DELETED_RE = re.compile(r"this message was deleted", re.IGNORECASE)
_EDITED_RE = re.compile(r"<this message was edited>", re.IGNORECASE)

# System-line keywords (messages without a sender, e.g. encryption notice)
_SYSTEM_KEYWORDS = [
    "messages and calls are end-to-end encrypted",
    "created group",
    "added you",
    "changed the subject",
    "changed this group",
    "left",
    "removed",
    "you were added",
    "security code changed",
]


def _is_system_text(text: str) -> bool:
    lower = text.lower()
    return any(kw in lower for kw in _SYSTEM_KEYWORDS)


def _clean(line: str) -> str:
    line = _STRIP_RE.sub("", line)
    line = _NBSP_RE.sub(" ", line)
    return line.rstrip()


# ---------------------------------------------------------------------------
# Date / time parsing
# ---------------------------------------------------------------------------

def _parse_time(time_str: str, date_str: str, year_base: int = 2000) -> Optional[tuple]:
    """Try to parse a combined date+time string into component parts.
    date_str is 'DD/MM/YY' or 'MM/DD/YY' (or 4-digit year), already split.
    time_str is e.g. '8:45 PM' or '20:45' or '8:45:30 PM'.
    Returns (p0, p1, year, hour, minute, second) tuple or None on failure.
    """
    time_str = time_str.strip()
    date_parts = date_str.strip().split("/")
    if len(date_parts) != 3:
        return None

    try:
        p0, p1, p2 = int(date_parts[0]), int(date_parts[1]), int(date_parts[2])
    except ValueError:
        return None
    # Normalise 2-digit year
    year = p2 if p2 >= 100 else year_base + p2

    # Time
    is_12h = bool(re.search(r"[AP]M", time_str, re.IGNORECASE))
    if is_12h:
        fmt_candidates = ["%I:%M %p", "%I:%M:%S %p"]
    else:
        fmt_candidates = ["%H:%M", "%H:%M:%S"]

    parsed_time = None
    for fmt in fmt_candidates:
        try:
            parsed_time = datetime.strptime(time_str.upper().strip(), fmt)
            break
        except ValueError:
            continue
    if parsed_time is None:
        return None

    hour, minute, second = parsed_time.hour, parsed_time.minute, parsed_time.second
    return (p0, p1, year, hour, minute, second)


def _make_dt(parts: tuple, day: int, month: int) -> Optional[datetime]:
    """Build a datetime from the parsed time tuple + explicit day/month."""
    p0, p1, year, hour, minute, second = parts  # type: ignore[misc]
    try:
        return datetime(year, month, day, hour, minute, second)
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Date-order resolution ladder
# ---------------------------------------------------------------------------

def _resolve_date_order(
    raw_records: list[tuple[str, str]],  # [(date_str, time_str), ...]
    cli_order: Optional[str],
    interactive: bool,
) -> tuple[str, str]:
    """
    Returns (date_order, evidence_string).
    date_order is 'dmy', 'mdy', or 'unresolved'.

    Resolution ladder:
    1. Unambiguous numbers (first > 12 => DMY, second > 12 => MDY)
    2. Chronological consistency
    3. CLI --date-order flag
    4. Interactive prompt (TTY only)
    5. Unresolved
    """
    dmy_votes = 0
    mdy_votes = 0
    inconsistent = False

    for date_str, _ in raw_records:
        parts = date_str.split("/")
        if len(parts) != 3:
            continue
        try:
            a, b = int(parts[0]), int(parts[1])
        except ValueError:
            continue
        if a > 12 and b <= 12:
            dmy_votes += 1
        elif b > 12 and a <= 12:
            mdy_votes += 1
        elif a > 12 and b > 12:
            inconsistent = True

    if inconsistent:
        return "unresolved", "File contains dates where both fields > 12 — format is inconsistent"

    if dmy_votes > 0 and mdy_votes == 0:
        return "dmy", f"Unambiguous: {dmy_votes} date(s) have first field > 12 (must be day)"
    if mdy_votes > 0 and dmy_votes == 0:
        return "mdy", f"Unambiguous: {mdy_votes} date(s) have second field > 12 (must be day)"

    # Rule 2: chronological consistency
    if raw_records:
        dmy_bad = _count_backwards(raw_records, "dmy")
        mdy_bad = _count_backwards(raw_records, "mdy")
        if dmy_bad == 0 and mdy_bad > 0:
            return "dmy", f"Chronological: DMY reading has 0 backwards jumps vs {mdy_bad} for MDY"
        if mdy_bad == 0 and dmy_bad > 0:
            return "mdy", f"Chronological: MDY reading has 0 backwards jumps vs {dmy_bad} for DMY"
        if dmy_bad < mdy_bad and dmy_bad == 0:
            return "dmy", f"Chronological: DMY reading is monotone ({dmy_bad} backwards)"
        if mdy_bad < dmy_bad and mdy_bad == 0:
            return "mdy", f"Chronological: MDY reading is monotone ({mdy_bad} backwards)"

    # Rule 3: CLI flag
    if cli_order in ("dmy", "mdy"):
        return cli_order, f"Explicit --date-order {cli_order} flag"

    # Rule 4: interactive
    if interactive and sys.stdin.isatty():
        resp = input("Date order unclear. Enter 'dmy' or 'mdy' (or press Enter to skip): ").strip().lower()
        if resp in ("dmy", "mdy"):
            return resp, "User input at interactive prompt"

    # Rule 5: unresolved
    return "unresolved", (
        "Could not determine date order: all dates are ≤12 in both fields and "
        "both readings are equally consistent. Use --date-order dmy|mdy to override."
    )


def _count_backwards(records: list[tuple[str, str]], order: str) -> int:
    """Count adjacent pairs that go backwards in time under the given order."""
    timestamps: list[Optional[datetime]] = []
    for date_str, time_str in records:
        t = _parse_time(time_str, date_str)
        if t is None:
            timestamps.append(None)
            continue
        p0, p1, year, h, m, s = t  # type: ignore[misc]
        if order == "dmy":
            day, month = p0, p1
        else:
            day, month = p1, p0
        dt = _make_dt((p0, p1, year, h, m, s), day, month)
        timestamps.append(dt)

    backwards = 0
    prev = None
    for ts in timestamps:
        if ts is None:
            continue
        if prev is not None and ts < prev:
            backwards += 1
        prev = ts
    return backwards


# ---------------------------------------------------------------------------
# Main parser
# ---------------------------------------------------------------------------

def _hash_message(raw_date: str, raw_time: str, sender: Optional[str], text: str) -> str:
    blob = f"{raw_date}|{raw_time}|{sender or ''}|{text}"
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def parse_chat(
    path: str | Path,
    date_order: Optional[str] = None,
    interactive: bool = True,
) -> ParseResult:
    """
    Parse a WhatsApp chat export.

    Args:
        path: path to the .txt file
        date_order: 'dmy', 'mdy', or None (auto-detect)
        interactive: if True and running in a TTY, may prompt the user

    Returns:
        ParseResult
    """
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()

    # First pass: collect all (date_str, time_str) pairs for date-order detection
    raw_ts_records: list[tuple[str, str]] = []
    # Raw parsed rows before date resolution
    raw_rows: list[dict] = []
    warnings: list[str] = []

    msg_counter = 0
    current_msg: Optional[dict] = None

    for lineno, raw_line in enumerate(lines, start=1):
        line = _clean(raw_line)
        if not line:
            continue

        matched = False

        # Try dash-style message
        m = _DASH_TS_RE.match(line)
        if m:
            date_str, time_str, sender, body = m.group(1), m.group(2), m.group(3), m.group(4)
            raw_ts_records.append((date_str, time_str))
            if current_msg:
                raw_rows.append(current_msg)
            msg_counter += 1
            current_msg = {
                "lineno": lineno,
                "date_str": date_str,
                "time_str": time_str,
                "sender": sender.strip(),
                "text": body.strip(),
                "is_system": False,
            }
            matched = True

        if not matched:
            # Dash-style system line
            m = _DASH_SYS_RE.match(line)
            if m:
                date_str, time_str, body = m.group(1), m.group(2), m.group(3)
                # Distinguish system lines from user messages without colon
                if _is_system_text(body) or ":" not in body.split("-")[-1]:
                    raw_ts_records.append((date_str, time_str))
                    if current_msg:
                        raw_rows.append(current_msg)
                    msg_counter += 1
                    current_msg = {
                        "lineno": lineno,
                        "date_str": date_str,
                        "time_str": time_str,
                        "sender": None,
                        "text": body.strip(),
                        "is_system": True,
                    }
                    matched = True

        if not matched:
            # iOS bracket message
            m = _IOS_MSG_RE.match(line)
            if m:
                date_str, time_str, sender, body = m.group(1), m.group(2), m.group(3), m.group(4)
                raw_ts_records.append((date_str, time_str))
                if current_msg:
                    raw_rows.append(current_msg)
                msg_counter += 1
                current_msg = {
                    "lineno": lineno,
                    "date_str": date_str,
                    "time_str": time_str,
                    "sender": sender.strip(),
                    "text": body.strip(),
                    "is_system": False,
                }
                matched = True

        if not matched:
            # iOS bracket system line
            m = _IOS_SYS_RE.match(line)
            if m:
                date_str, time_str, body = m.group(1), m.group(2), m.group(3)
                raw_ts_records.append((date_str, time_str))
                if current_msg:
                    raw_rows.append(current_msg)
                msg_counter += 1
                current_msg = {
                    "lineno": lineno,
                    "date_str": date_str,
                    "time_str": time_str,
                    "sender": None,
                    "text": body.strip(),
                    "is_system": True,
                }
                matched = True

        if not matched:
            # Continuation line — append to previous message
            if current_msg is not None:
                current_msg["text"] = current_msg["text"] + "\n" + line
            else:
                warnings.append(f"L{lineno}: Orphaned continuation line (no message started yet): {line[:60]!r}")

    if current_msg:
        raw_rows.append(current_msg)

    # Resolve date order
    detected_order, evidence = _resolve_date_order(
        raw_ts_records,
        cli_order=date_order,
        interactive=interactive,
    )

    # Second pass: build Message objects
    messages: list[Message] = []
    first_ts: Optional[datetime] = None
    last_ts: Optional[datetime] = None

    for idx, row in enumerate(raw_rows, start=1):
        msg_id = f"M{idx:03d}"
        date_str = row["date_str"]
        time_str = row["time_str"]

        # Parse datetime if order is resolved
        ts: Optional[datetime] = None
        if detected_order in ("dmy", "mdy"):
            parsed_parts = _parse_time(time_str, date_str)
            if parsed_parts is not None:
                p0, p1, year, h, m_min, s = parsed_parts  # type: ignore[misc]
                if detected_order == "dmy":
                    day, month = p0, p1
                else:
                    day, month = p1, p0
                ts = _make_dt((p0, p1, year, h, m_min, s), day, month)
                if ts is None:
                    warnings.append(
                        f"L{row['lineno']}: Could not build datetime for {date_str} {time_str}"
                    )
            else:
                warnings.append(
                    f"L{row['lineno']}: Could not parse time '{time_str}'"
                )

        if ts:
            if first_ts is None:
                first_ts = ts
            last_ts = ts

        # Classify kind and flags
        text = row["text"]
        flags: list[str] = []
        kind: MessageKind

        if row["is_system"]:
            kind = MessageKind.system
        elif _DELETED_RE.search(text):
            kind = MessageKind.deleted
        elif _MEDIA_RE.search(text):
            kind = MessageKind.media
        else:
            kind = MessageKind.text
            if _EDITED_RE.search(text):
                flags.append("edited")
                # Remove the marker from the displayed text
                text = _EDITED_RE.sub("", text).strip()

        sender = row.get("sender")
        content_hash = _hash_message(date_str, time_str, sender, row["text"])

        messages.append(Message(
            id=msg_id,
            line=row["lineno"],
            ts=ts,
            raw_date=date_str,
            raw_time=time_str,
            sender=sender,
            text=text,
            kind=kind,
            flags=flags,
            content_hash=content_hash,
        ))

    # Build as_of label (Windows-compatible: strip leading zeros manually)
    as_of_label = ""
    if last_ts:
        day = str(last_ts.day)
        hour = last_ts.strftime("%I").lstrip("0") or "12"
        ampm = last_ts.strftime("%p").lower()
        as_of_label = last_ts.strftime(f"{day} %b %Y, {hour}:%M {ampm}")
    elif raw_rows:
        last_row = raw_rows[-1]
        as_of_label = f"{last_row['date_str']} {last_row['time_str']} (date order unresolved)"

    return ParseResult(
        messages=messages,
        date_order=detected_order,
        date_order_evidence=evidence,
        first_ts=first_ts,
        last_ts=last_ts,
        as_of_label=as_of_label,
        warnings=warnings,
    )
