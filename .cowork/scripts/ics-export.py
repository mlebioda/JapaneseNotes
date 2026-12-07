#!/usr/bin/env python3
"""
ICS calendar export for Japanese grammar reviews.

Two modes:
  session — reads grammar point keys from stdin, exports those points' next_review dates
  full    — exports all future review dates + holiday events

Per event: SUMMARY "Japanese Grammar Review — N exercise(s)" where N is the sum
of entry weights (load-control.py entry_weight: 1 per scoped/legacy-split
entry, use-case count for whole-topic entries); DESCRIPTION has one line per
entry, "<grammar_header> — <use_case_label>" (or grammar_header alone).

Usage:
  echo '["key-A","key-B"]' | python3 ics-export.py --mode session --state state.json --output out.ics
  python3 ics-export.py --mode full --state state.json --holidays holidays.json --output out.ics --today 2026-06-19
"""

import argparse
import importlib.util
import json
import sys
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

# entry_weight() comes from load-control.py (single source of truth for
# exercise weights). Imported via importlib because of the hyphenated name.
_script_dir = Path(__file__).parent
_lc_spec = importlib.util.spec_from_file_location("load_control", _script_dir / "load-control.py")
_lc = importlib.util.module_from_spec(_lc_spec)
_lc_spec.loader.exec_module(_lc)


def entry_label(key: str, entry: dict) -> str:
    """DESCRIPTION line for one entry: '<grammar_header> — <use_case_label>'
    or just grammar_header (falls back to the key) when there is no label."""
    header = entry.get("grammar_header", key)
    label = entry.get("use_case_label")
    return f"{header} — {label}" if label else header


def summary_text(n_exercises: int) -> str:
    """SUMMARY text with singular/plural exercise count."""
    noun = "exercise" if n_exercises == 1 else "exercises"
    return f"Japanese Grammar Review — {n_exercises} {noun}"


# ---------------------------------------------------------------------------
# RFC 5545 line folding
# ---------------------------------------------------------------------------

def fold(line: str) -> str:
    """RFC 5545 line folding: max 75 octets per line, SPACE continuation prefix.

    Encodes the line as UTF-8, splits at 75-octet boundaries (first line) and
    74-octet boundaries (continuation lines, reserving 1 octet for the SPACE
    prefix), ensuring no multi-byte character is split mid-sequence.
    """
    encoded = line.encode("utf-8")
    if len(encoded) <= 75:
        return line

    parts = []
    # First line: up to 75 octets
    first_limit = 75
    cut = first_limit
    # Don't split in the middle of a multi-byte UTF-8 character
    while cut > 0 and (encoded[cut] & 0xC0) == 0x80:
        cut -= 1
    parts.append(encoded[:cut].decode("utf-8", errors="ignore"))
    remaining = encoded[cut:]

    # Continuation lines: SPACE prefix (1 octet) + up to 74 octets of content
    cont_limit = 74
    while len(remaining) > 0:
        cut = min(cont_limit, len(remaining))
        if cut < len(remaining):
            while cut > 0 and (remaining[cut] & 0xC0) == 0x80:
                cut -= 1
        chunk = remaining[:cut].decode("utf-8", errors="ignore")
        parts.append(" " + chunk)
        remaining = remaining[cut:]

    return "\r\n".join(parts)


# ---------------------------------------------------------------------------
# VEVENT / VCALENDAR builders
# ---------------------------------------------------------------------------

def build_vevent(dtstart: str, dtend: str, summary: str, description: str, uid: str) -> list:
    """Build ICS content lines for one VEVENT block.

    Args:
        dtstart: YYYYMMDD date string
        dtend: YYYYMMDD date string (typically dtstart + 1 day)
        summary: event summary text
        description: event description (literal \\n for ICS line breaks)
        uid: unique identifier for the event

    Returns:
        List of unfolded ICS content lines.
    """
    return [
        "BEGIN:VEVENT",
        f"DTSTART;VALUE=DATE:{dtstart}",
        f"DTEND;VALUE=DATE:{dtend}",
        f"SUMMARY:{summary}",
        f"DESCRIPTION:{description}",
        f"UID:{uid}",
        "END:VEVENT",
    ]


def build_vcalendar(events: list) -> list:
    """Wrap VEVENT line-lists in a VCALENDAR header/footer.

    Args:
        events: list of VEVENT line-lists (each from build_vevent)

    Returns:
        Flat list of ICS content lines for the complete calendar.
    """
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Japanese Grammar Review//EN",
        "CALSCALE:GREGORIAN",
    ]
    for event in events:
        lines.extend(event)
    lines.append("END:VCALENDAR")
    return lines


# ---------------------------------------------------------------------------
# Data loaders
# ---------------------------------------------------------------------------

def load_session_entries(state_path: str, keys: list, vault_root=None) -> dict:
    """Read grammar-state.json, filter to entries matching keys, group by next_review.

    Each key is resolved through the top-level key_aliases map first (an alias
    key is exported under its target entry). A key that is still missing
    prints "Warning: key not found in state: <key>" to stderr and is skipped
    (the skills must pass child keys after a split — a retired parent key
    yields nothing). If every key is missing the calendar is empty.

    Returns:
        Dict of {date_str: [(description_line, weight), ...]}
    """
    with open(state_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    grammar_points = data.get("grammar_points", {})
    aliases = data.get("key_aliases") or {}
    grouped = {}
    for requested in keys:
        key = requested
        entry = grammar_points.get(key)
        if entry is None and key in aliases:
            key = aliases[key]
            entry = grammar_points.get(key)
        if entry is None:
            print(f"Warning: key not found in state: {requested}", file=sys.stderr)
            continue
        review_date = entry.get("next_review")
        if review_date is None:
            continue
        weight = _lc.entry_weight(key, entry, grammar_points, vault_root)
        grouped.setdefault(review_date, []).append((entry_label(key, entry), weight))
    return grouped


def load_session_points(state_path: str, keys: list) -> dict:
    """Compatibility wrapper: {date_str: [description_line, ...]}."""
    return {
        d: [line for line, _ in items]
        for d, items in load_session_entries(state_path, keys).items()
    }


def load_full_entries(state_path: str, today: str, vault_root=None) -> dict:
    """Read grammar-state.json, filter to next_review >= today, group by date.

    Returns:
        Dict of {date_str: [(description_line, weight), ...]}
    """
    with open(state_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    grammar_points = data.get("grammar_points", {})
    grouped = {}
    for key, entry in grammar_points.items():
        review_date = entry.get("next_review")
        if review_date is None:
            continue
        if review_date < today:
            continue
        weight = _lc.entry_weight(key, entry, grammar_points, vault_root)
        grouped.setdefault(review_date, []).append((entry_label(key, entry), weight))
    return grouped


def load_full_points(state_path: str, today: str) -> dict:
    """Compatibility wrapper: {date_str: [description_line, ...]}."""
    return {
        d: [line for line, _ in items]
        for d, items in load_full_entries(state_path, today).items()
    }


def load_holidays(holidays_path: str, today: str) -> list:
    """Read holidays.json, return sorted list of holiday dates >= today.

    Args:
        holidays_path: path to holidays.json (JSON array of ISO date strings)
        today: ISO date string (YYYY-MM-DD) for the cutoff

    Returns:
        Sorted list of future holiday date strings. Empty list if file missing.
    """
    try:
        with open(holidays_path, "r", encoding="utf-8") as f:
            holidays = json.load(f)
    except FileNotFoundError:
        return []

    return sorted(d for d in holidays if d >= today)


# ---------------------------------------------------------------------------
# ICS file writer
# ---------------------------------------------------------------------------

def write_ics(path: str, lines: list) -> None:
    """Fold each line and write to file with CRLF line endings.

    Args:
        path: output file path
        lines: list of unfolded ICS content lines
    """
    folded_lines = [fold(line) for line in lines]
    content = "\r\n".join(folded_lines) + "\r\n"
    with open(path, "wb") as f:
        f.write(content.encode("utf-8"))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _next_day(yyyymmdd: str) -> str:
    """Return the day after a YYYYMMDD date string, also as YYYYMMDD."""
    d = datetime.strptime(yyyymmdd, "%Y%m%d").date()
    return (d + timedelta(days=1)).strftime("%Y%m%d")


def _iso_to_yyyymmdd(iso_date: str) -> str:
    """Convert YYYY-MM-DD to YYYYMMDD."""
    return iso_date.replace("-", "")


def _uid_fragment() -> str:
    """Return an 8-character UUID fragment."""
    return uuid.uuid4().hex[:8]


# ---------------------------------------------------------------------------
# Main / CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="ICS calendar export for grammar reviews")
    parser.add_argument("--mode", required=True, choices=["session", "full"],
                        help="Export mode: session (stdin keys) or full (all future)")
    parser.add_argument("--state", default=".cowork/progress/grammar-state.json",
                        help="Path to grammar-state.json")
    parser.add_argument("--holidays", default=".cowork/progress/holidays.json",
                        help="Path to holidays.json (full mode only)")
    parser.add_argument("--output", required=True,
                        help="Output .ics file path")
    parser.add_argument("--vault-root", default=None,
                        help="Vault root for resolving lesson_file when weighting entries "
                             "(default: parent of the .cowork/ dir containing --state)")
    parser.add_argument("--today", default=None,
                        help="ISO date for today (YYYY-MM-DD), defaults to actual today. "
                             "Used in full mode only; ignored in session mode.")
    args = parser.parse_args()
    args.vault_root = (
        Path(args.vault_root) if args.vault_root else _lc.derive_vault_root(args.state)
    )

    if args.mode == "session":
        _run_session(args)
    else:
        _run_full(args)


def _run_session(args):
    """Session mode: read keys from stdin, export their review dates."""
    # Read stdin
    stdin_data = sys.stdin.read().strip()
    if not stdin_data:
        print("No keys provided", file=sys.stderr)
        sys.exit(1)

    try:
        keys = json.loads(stdin_data)
    except json.JSONDecodeError as e:
        print(f"Error: malformed JSON on stdin: {e}", file=sys.stderr)
        sys.exit(1)

    if not isinstance(keys, list) or len(keys) == 0:
        print("No keys provided", file=sys.stderr)
        sys.exit(1)

    # Load state — session mode requires valid state
    if not Path(args.state).exists():
        print(f"Error: state file not found: {args.state}", file=sys.stderr)
        sys.exit(1)

    try:
        grouped = load_session_entries(args.state, keys, args.vault_root)
    except (json.JSONDecodeError, KeyError, TypeError) as e:
        print(f"Error: malformed state file: {e}", file=sys.stderr)
        sys.exit(1)

    # Build timestamp for UIDs
    session_ts = datetime.now().strftime("%Y%m%dT%H%M%S")

    # Build events
    events = []
    for review_date, items in sorted(grouped.items()):
        dtstart = _iso_to_yyyymmdd(review_date)
        dtend = _next_day(dtstart)
        summary = summary_text(sum(w for _, w in items))
        description = "\\n".join(line for line, _ in items)
        uid = f"{dtstart}-{session_ts}-{_uid_fragment()}@japanese-notes"
        events.append(build_vevent(dtstart, dtend, summary, description, uid))

    # Build calendar and write
    cal_lines = build_vcalendar(events)
    write_ics(args.output, cal_lines)

    n_events = len(events)
    print(f"Written {n_events} event(s) to {args.output}")


def _run_full(args):
    """Full mode: export all future review dates + holidays."""
    today_str = args.today or date.today().isoformat()

    # Load state — full mode is graceful on missing/malformed state
    grouped = {}
    if not Path(args.state).exists():
        print(f"Warning: state file not found: {args.state}", file=sys.stderr)
    else:
        try:
            grouped = load_full_entries(args.state, today_str, args.vault_root)
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            print(f"Warning: malformed state file, treating as empty: {e}", file=sys.stderr)

    # Build review events
    events = []
    for review_date, items in sorted(grouped.items()):
        dtstart = _iso_to_yyyymmdd(review_date)
        dtend = _next_day(dtstart)
        summary = summary_text(sum(w for _, w in items))
        description = "\\n".join(line for line, _ in items)
        uid = f"{dtstart}-full-export-{_uid_fragment()}@japanese-notes"
        events.append(build_vevent(dtstart, dtend, summary, description, uid))

    # Load holidays — graceful on missing/malformed
    holidays = []
    try:
        holidays = load_holidays(args.holidays, today_str)
    except (json.JSONDecodeError, TypeError) as e:
        print(f"Warning: malformed holidays file, treating as empty: {e}", file=sys.stderr)

    # Build holiday events
    for holiday_date in holidays:
        dtstart = _iso_to_yyyymmdd(holiday_date)
        dtend = _next_day(dtstart)
        summary = "Holiday — No Review"
        description = "Holiday — no grammar reviews scheduled."
        uid = f"{dtstart}-holiday-{_uid_fragment()}@japanese-notes"
        events.append(build_vevent(dtstart, dtend, summary, description, uid))

    # Build calendar and write
    cal_lines = build_vcalendar(events)
    write_ics(args.output, cal_lines)

    n_events = len(events)
    print(f"Written {n_events} event(s) to {args.output}")


if __name__ == "__main__":
    main()
