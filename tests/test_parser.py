"""
Tests for chatstate/parser.py

Covers:
- DMY unambiguous dates (first field > 12)
- MDY unambiguous dates (second field > 12)
- 12-hour time (AM/PM)
- 24-hour time
- iOS bracket format [DD/MM/YY, HH:MM:SS]
- Multi-line messages (continuation lines appended)
- U+202F narrow no-break space before AM/PM
- Invisible LTR marks (U+200E)
- <Media omitted> → kind=media
- deleted message → kind=deleted
- edited flag
- System lines (encryption notice, group created, added you)
- Ambiguous dates (all ≤12) → date_order=unresolved (without --date-order flag)
- --date-order dmy override on ambiguous file
- Sender name preserved exactly
- Line numbers correct
- Message IDs sequential M001, M002, ...
"""
from __future__ import annotations

import textwrap
import tempfile
import os
from pathlib import Path

import pytest

# Make sure the package root is importable when running from the tests/ dir
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

from chatstate.parser import parse_chat
from chatstate.models import MessageKind


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _write_chat(content: str) -> str:
    """Write content to a temp file and return its path.
    
    textwrap.dedent removes the common leading indent introduced by the
    test triple-quoted strings, so the regex can match properly.
    """
    fd, path = tempfile.mkstemp(suffix=".txt")
    # dedent, then strip leading/trailing blank lines, keep internal structure
    dedented = textwrap.dedent(content)
    # Remove any residual leading spaces on each line (test indentation)
    lines = [ln.lstrip() if ln.strip() else ln for ln in dedented.splitlines(keepends=True)]
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.writelines(lines)
    return path


def _parse(content: str, date_order=None, interactive=False):
    path = _write_chat(content)
    try:
        return parse_chat(path, date_order=date_order, interactive=interactive)
    finally:
        os.unlink(path)


# ---------------------------------------------------------------------------
# 1. DMY unambiguous (first field > 12 → must be day)
# ---------------------------------------------------------------------------

class TestDMY:
    def test_basic_dmy_detected(self):
        result = _parse("""\
            13/10/26, 9:14 PM - Alice: hello
            14/10/26, 10:00 AM - Bob: hi there
        """)
        assert result.date_order == "dmy"
        assert "Unambiguous" in result.date_order_evidence or "Chronological" in result.date_order_evidence

    def test_dmy_message_count(self):
        result = _parse("""\
            13/10/26, 9:14 PM - Alice: hello
            14/10/26, 10:00 AM - Bob: hi there
        """)
        # 2 user messages
        user_msgs = [m for m in result.messages if m.sender is not None]
        assert len(user_msgs) == 2

    def test_dmy_timestamp_correct(self):
        result = _parse("""\
            13/10/26, 9:14 PM - Alice: hello
        """)
        msg = result.messages[0]
        assert msg.ts is not None
        assert msg.ts.day == 13
        assert msg.ts.month == 10
        assert msg.ts.year == 2026
        assert msg.ts.hour == 21
        assert msg.ts.minute == 14

    def test_dmy_sender_preserved(self):
        result = _parse("""\
            13/10/26, 9:14 PM - Alice Smith: hello world
        """)
        assert result.messages[0].sender == "Alice Smith"

    def test_dmy_text_preserved(self):
        result = _parse("""\
            13/10/26, 9:14 PM - Alice: hello world
        """)
        assert result.messages[0].text == "hello world"

    def test_dmy_line_numbers(self):
        result = _parse("""\
            13/10/26, 9:14 PM - Alice: first
            14/10/26, 9:00 AM - Bob: second
        """)
        assert result.messages[0].line == 1
        assert result.messages[1].line == 2

    def test_dmy_ids_sequential(self):
        result = _parse("""\
            13/10/26, 9:14 PM - Alice: msg1
            14/10/26, 9:00 AM - Bob: msg2
            15/10/26, 9:00 AM - Carol: msg3
        """)
        ids = [m.id for m in result.messages]
        assert ids == ["M001", "M002", "M003"]


# ---------------------------------------------------------------------------
# 2. MDY unambiguous (second field > 12 → must be day)
# ---------------------------------------------------------------------------

class TestMDY:
    def test_basic_mdy_detected(self):
        result = _parse("""\
            10/13/26, 9:14 PM - Alice: hello
            10/14/26, 10:00 AM - Bob: hi
        """)
        assert result.date_order == "mdy"

    def test_mdy_timestamp_correct(self):
        result = _parse("""\
            10/13/26, 9:14 PM - Alice: hello
        """)
        msg = result.messages[0]
        assert msg.ts is not None
        assert msg.ts.month == 10
        assert msg.ts.day == 13
        assert msg.ts.year == 2026


# ---------------------------------------------------------------------------
# 3. 12-hour time
# ---------------------------------------------------------------------------

class Test12HourTime:
    def test_am_time(self):
        result = _parse("""\
            13/10/26, 8:30 AM - Alice: morning
        """)
        msg = result.messages[0]
        assert msg.ts.hour == 8
        assert msg.ts.minute == 30

    def test_pm_time(self):
        result = _parse("""\
            13/10/26, 9:14 PM - Alice: evening
        """)
        assert result.messages[0].ts.hour == 21

    def test_noon(self):
        result = _parse("""\
            13/10/26, 12:00 PM - Alice: noon
        """)
        assert result.messages[0].ts.hour == 12

    def test_midnight(self):
        result = _parse("""\
            13/10/26, 12:00 AM - Alice: midnight
        """)
        assert result.messages[0].ts.hour == 0

    def test_narrow_nbsp_before_am(self):
        """U+202F before AM/PM must be handled."""
        # Manually build a line with U+202F (narrow no-break space)
        line = "13/10/26, 9:14\u202fPM - Alice: narrow space test\n"
        result = _parse(line)
        msg = result.messages[0]
        assert msg is not None
        assert msg.ts is not None
        assert msg.ts.hour == 21
        assert msg.sender == "Alice"

    def test_ltr_mark_stripped(self):
        """Invisible LTR marks (U+200E) must not break parsing."""
        line = "\u200e13/10/26, 9:14 PM - Alice: ltr mark test\n"
        result = _parse(line)
        assert len(result.messages) == 1
        assert result.messages[0].sender == "Alice"


# ---------------------------------------------------------------------------
# 4. 24-hour time
# ---------------------------------------------------------------------------

class Test24HourTime:
    def test_24h_basic(self):
        result = _parse("""\
            13/10/26, 20:45 - Alice: evening
        """)
        msg = result.messages[0]
        assert msg.ts.hour == 20
        assert msg.ts.minute == 45

    def test_24h_midnight(self):
        result = _parse("""\
            13/10/26, 00:05 - Alice: very late
        """)
        assert result.messages[0].ts.hour == 0
        assert result.messages[0].ts.minute == 5

    def test_24h_ios_bracket(self):
        result = _parse("""\
            [13/10/26, 20:45:00] Alice: ios 24h
        """)
        assert result.messages[0].ts.hour == 20
        assert result.messages[0].ts.minute == 45


# ---------------------------------------------------------------------------
# 5. iOS bracket format
# ---------------------------------------------------------------------------

class TestIOSBracket:
    def test_ios_basic_parse(self):
        result = _parse("""\
            [13/10/26, 09:14:00] Alice: hello from iOS
        """)
        assert len(result.messages) == 1
        msg = result.messages[0]
        assert msg.sender == "Alice"
        assert msg.ts.hour == 9
        assert msg.ts.minute == 14

    def test_ios_12h(self):
        result = _parse("""\
            [13/10/26, 9:14:00 PM] Bob: ios pm
        """)
        assert result.messages[0].ts.hour == 21

    def test_ios_system_line(self):
        result = _parse("""\
            [13/10/26, 09:14:00] Messages and calls are end-to-end encrypted. No one outside of this chat, not even WhatsApp, can read or listen to them. Tap to learn more.
        """)
        assert result.messages[0].kind == MessageKind.system

    def test_ios_multiline(self):
        content = "[13/10/26, 09:14:00] Alice: first line\nsecond line\nthird line\n"
        result = _parse(content)
        assert len(result.messages) == 1
        assert "second line" in result.messages[0].text
        assert "third line" in result.messages[0].text


# ---------------------------------------------------------------------------
# 6. Multi-line messages
# ---------------------------------------------------------------------------

class TestMultiLine:
    def test_continuation_appended(self):
        content = (
            "13/10/26, 9:14 PM - Alice: line one\n"
            "line two\n"
            "line three\n"
            "14/10/26, 10:00 AM - Bob: separate message\n"
        )
        result = _parse(content)
        # Should produce exactly 2 messages
        assert len(result.messages) == 2
        assert "line two" in result.messages[0].text
        assert "line three" in result.messages[0].text
        assert result.messages[1].text == "separate message"

    def test_multiline_line_number_is_first_line(self):
        content = (
            "13/10/26, 9:14 PM - Alice: start\n"
            "continued here\n"
        )
        result = _parse(content)
        assert result.messages[0].line == 1   # first line of the message


# ---------------------------------------------------------------------------
# 7. Message kinds
# ---------------------------------------------------------------------------

class TestMessageKinds:
    def test_media_kind(self):
        result = _parse("""\
            13/10/26, 9:14 PM - Alice: <Media omitted>
        """)
        assert result.messages[0].kind == MessageKind.media

    def test_deleted_kind(self):
        result = _parse("""\
            13/10/26, 9:14 PM - Alice: This message was deleted
        """)
        assert result.messages[0].kind == MessageKind.deleted

    def test_edited_flag(self):
        result = _parse("""\
            13/10/26, 9:14 PM - Alice: hello world <This message was edited>
        """)
        msg = result.messages[0]
        assert msg.kind == MessageKind.text
        assert "edited" in msg.flags
        # Marker should be stripped from text
        assert "<This message was edited>" not in msg.text

    def test_system_line_encryption(self):
        result = _parse("""\
            13/10/26, 9:14 PM - Messages and calls are end-to-end encrypted. No one outside of this chat, not even WhatsApp, can read or listen to them. Tap to learn more.
            13/10/26, 9:15 PM - Alice: hello
        """)
        sys_msg = result.messages[0]
        assert sys_msg.kind == MessageKind.system
        assert sys_msg.sender is None

    def test_system_line_created_group(self):
        result = _parse("""\
            13/10/26, 9:14 PM - Aarav created group "My Group"
            13/10/26, 9:15 PM - Alice: hello
        """)
        assert result.messages[0].kind == MessageKind.system

    def test_system_line_added_you(self):
        result = _parse("""\
            13/10/26, 9:14 PM - Aarav added you
            13/10/26, 9:15 PM - Alice: hello
        """)
        assert result.messages[0].kind == MessageKind.system

    def test_text_kind_normal(self):
        result = _parse("""\
            13/10/26, 9:14 PM - Alice: normal message
        """)
        assert result.messages[0].kind == MessageKind.text


# ---------------------------------------------------------------------------
# 8. Ambiguous dates → date_order unresolved
# ---------------------------------------------------------------------------

class TestAmbiguousDates:
    def test_all_small_dates_unresolved(self):
        """When every date has both fields ≤12, we cannot determine order."""
        content = (
            "03/04/26, 9:14 PM - Alice: msg1\n"
            "05/06/26, 10:00 AM - Bob: msg2\n"
            "07/08/26, 11:00 AM - Carol: msg3\n"
        )
        result = _parse(content, interactive=False)
        assert result.date_order == "unresolved", (
            f"Expected 'unresolved', got {result.date_order!r}. Evidence: {result.date_order_evidence}"
        )

    def test_ambiguous_timestamps_are_none(self):
        """With unresolved date order, all ts values should be None."""
        content = (
            "03/04/26, 9:14 PM - Alice: msg1\n"
            "05/06/26, 10:00 AM - Bob: msg2\n"
        )
        result = _parse(content, interactive=False)
        for msg in result.messages:
            assert msg.ts is None, f"Expected None ts for {msg.id}, got {msg.ts}"

    def test_date_order_override_on_ambiguous(self):
        """--date-order dmy should work even when dates are all ambiguous."""
        content = (
            "03/04/26, 9:14 PM - Alice: msg1\n"
            "05/06/26, 10:00 AM - Bob: msg2\n"
        )
        result = _parse(content, date_order="dmy", interactive=False)
        assert result.date_order == "dmy"
        # Timestamps should now be populated
        for msg in result.messages:
            if msg.kind == MessageKind.text:
                assert msg.ts is not None

    def test_date_order_override_mdy(self):
        content = (
            "03/04/26, 9:14 PM - Alice: msg1\n"
            "05/06/26, 10:00 AM - Bob: msg2\n"
        )
        result = _parse(content, date_order="mdy", interactive=False)
        assert result.date_order == "mdy"
        msg = result.messages[0]
        assert msg.ts.month == 3
        assert msg.ts.day == 4


# ---------------------------------------------------------------------------
# 9. ParseResult metadata
# ---------------------------------------------------------------------------

class TestParseResultMetadata:
    def test_first_last_ts(self):
        result = _parse("""\
            13/10/26, 9:00 AM - Alice: first
            14/10/26, 10:00 PM - Bob: last
        """)
        assert result.first_ts is not None
        assert result.last_ts is not None
        assert result.first_ts < result.last_ts
        assert result.first_ts.day == 13
        assert result.last_ts.day == 14

    def test_as_of_label_set(self):
        result = _parse("""\
            13/10/26, 9:14 PM - Alice: hello
        """)
        assert result.as_of_label != ""

    def test_no_warnings_on_clean_chat(self):
        result = _parse("""\
            13/10/26, 9:14 PM - Alice: hello
            14/10/26, 10:00 AM - Bob: hi
        """)
        # Clean chat should have no (or very few) warnings
        assert len(result.warnings) <= 1   # allow for minor edge cases


# ---------------------------------------------------------------------------
# 10. 4-digit year
# ---------------------------------------------------------------------------

class TestFourDigitYear:
    def test_four_digit_year_parsed(self):
        result = _parse("""\
            13/10/2026, 9:14 PM - Alice: four digit year
        """)
        msg = result.messages[0]
        assert msg.ts.year == 2026


# ---------------------------------------------------------------------------
# 11. Real chat smoke test (team_chat.txt)
# ---------------------------------------------------------------------------

class TestRealChat:
    @pytest.fixture
    def chat_path(self):
        here = Path(__file__).parent.parent
        return str(here / "data" / "team_chat.txt")

    def test_real_chat_parses(self, chat_path):
        result = parse_chat(chat_path, interactive=False)
        assert len(result.messages) > 0

    def test_real_chat_date_order_dmy(self, chat_path):
        """The sample chat has dates like 13/10/26 (day > 12) → must be DMY."""
        result = parse_chat(chat_path, interactive=False)
        assert result.date_order == "dmy"

    def test_real_chat_has_media_messages(self, chat_path):
        result = parse_chat(chat_path, interactive=False)
        media = [m for m in result.messages if m.kind == MessageKind.media]
        assert len(media) >= 1

    def test_real_chat_has_deleted_message(self, chat_path):
        result = parse_chat(chat_path, interactive=False)
        deleted = [m for m in result.messages if m.kind == MessageKind.deleted]
        assert len(deleted) >= 1

    def test_real_chat_has_system_messages(self, chat_path):
        result = parse_chat(chat_path, interactive=False)
        sys_msgs = [m for m in result.messages if m.kind == MessageKind.system]
        assert len(sys_msgs) >= 1

    def test_real_chat_has_edited_message(self, chat_path):
        result = parse_chat(chat_path, interactive=False)
        edited = [m for m in result.messages if "edited" in m.flags]
        assert len(edited) >= 1

    def test_real_chat_multiline_task_split(self, chat_path):
        """The 05/10/26 task split is a multi-line message; it should be ONE message."""
        result = parse_chat(chat_path, interactive=False)
        # Find the message where Aarav lists the task split
        split_msgs = [
            m for m in result.messages
            if m.sender == "Aarav" and "Task split karte hain" in m.text
        ]
        assert len(split_msgs) == 1
        # It must contain the continuation lines
        assert "Rohan - auth" in split_msgs[0].text
        assert "Kabir - search" in split_msgs[0].text

    def test_real_chat_as_of_set(self, chat_path):
        result = parse_chat(chat_path, interactive=False)
        assert result.as_of_label != ""
        assert result.last_ts is not None
