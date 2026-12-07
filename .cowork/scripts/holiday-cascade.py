#!/usr/bin/env python3
"""
Holiday cascade — FIFO-sweep redistribution for grammar-state.json reviews
displaced by newly-added holiday dates.

This is a standalone replacement for the old "load-control.py-via---today-trick"
redistribution mechanism used by manage-holidays.md. That mechanism reused
load-control.py's place_topics()/find_placement_date() logic, which at the
time silently violated DAILY_CAP/WEAK_CAP when its 30-day search window was
saturated (least-crowded-day fallback; since removed). The FIFO sweep keeps
batch order, which per-entry placement does not.

This script reuses read-only helpers from load-control.py via importlib
(load_holidays, load_rules, is_blocked, entry_weight, derive_vault_root,
resolve_holidays_path) so "what counts as a blocked day" and "how much an
entry weighs" stay a single source of truth.

Algorithm — single-pass FIFO sweep, shift-only, no score sorting
-----------------------------------------------------------------
Shift-only by design: moving existing reviews off a holiday is not new
scheduling, so DAILY_CAP/WEAK_CAP are not applied. Each original day's batch
moves whole to the next unblocked day; a batch is never split, even if it
exceeds a cap. (Reverts the cap-aware sweep from
Plans/practice-grammar-per-use-case-srs-plan.md Q9; see
Plans/practice-grammar-caps-6-3-plan.md.)

1. sweep_start = min(--new-dates). This is the ONLY valid source for
   sweep_start. holidays.json has no "added when" metadata, so scanning it
   for the earliest date would incorrectly pull in unrelated holidays added
   in earlier, separate operations. Entries with next_review < sweep_start
   are completely out of scope: never touched, never even inspected for
   blocking purposes.
2. "Blocked" = Saturday (weekday() == 5) OR present in the fully-merged
   holidays.json set (old holidays + all newly-added dates, since
   manage-holidays.md writes holidays.json before invoking this script).
3. Walk forward one calendar day at a time from sweep_start, maintaining a
   single FIFO queue of "batches" (a batch = every grammar-point key
   originally scheduled on one particular day). For each day D in order:
     a. If D has original content (from the pre-mutation snapshot) -> enqueue
        it as one batch at the BACK of the queue. Do this before step b for
        the same D.
     b. If D is NOT blocked AND the queue is non-empty -> pop the batch at
        the FRONT of the queue and assign ALL its keys to D. No cap check,
        no partial batches: one whole batch per unblocked day.
     c. If D is blocked -> no assignment happens on D this step, regardless
        of queue state.
   Every day on/after sweep_start has its own content queued, so each
   unblocked day ends up holding exactly one original batch (existing
   content is never merged or rebalanced). A landing day may therefore
   exceed DAILY_CAP / WEAK_CAP when the batch itself does — intended: caps
   are for new scheduling only (load-control.py). There is no forward
   search window: the sweep continues until the queue is empty, bounded only
   by the 365-day data-anomaly safety cap shared by the day-walk and the
   queue-drain. Entry weight (load-control.py entry_weight: 1 for
   scoped/legacy-split entries, use-case count for whole-topic entries) is
   used only for the placed_weight written to shifted keys.
4. Because this is one single global sweep over the whole timeline (not
   independent per-source-day searches), multiple holiday ranges added in
   the same operation resolve correctly automatically.
5. Only next_review and placed_weight (the entry weight used by the sweep)
   are ever written for a shifted key. Every other field (interval_days,
   ease, streak, last_score, total_reviews, weak_points, lesson_file,
   grammar_header, etc.) is left completely untouched — mirroring
   load-control.py's merge_and_write() guarantee.

Worked example (verified by hand, matches the plan's own trace exactly):
holiday 14-27 Sept 2026 (sweep_start = Sept 14). Original content: Sept 14
(5 items), Sept 16 (2), Sept 20 (4), Sept 28 (6), Sept 29 (some), Sept 30
(some).
  - Sept 14's batch -> lands Sept 28 (first unblocked day the sweep reaches
    with a non-empty queue).
  - Sept 16's batch -> lands Sept 29.
  - Sept 20's batch -> lands Sept 30.
  - Sept 28's *original* content (displaced when the sweep reached Sept 28
    and gave that slot to Sept 14's batch) -> lands Oct 1.
  - Sept 29's original content -> lands Oct 2.
  - Sept 30's original content -> Oct 3 is a Saturday (blocked, skipped) ->
    lands Oct 4.

Interface:
  --state PATH: path to grammar-state.json (default: .cowork/progress/grammar-state.json)
  --rules PATH: path to load-control-rules.json (default: .cowork/progress/load-control-rules.json)
  --new-dates DATES: required, comma-separated ISO dates added in THIS
    add-holiday operation. sweep_start = min(new_dates).
  --dry-run: print intended shifts without writing the state file.
  --vault-root PATH: vault root for resolving lesson_file when weighting
    entries (default: parent of the .cowork/ dir containing --state).

No --holidays flag: the holidays file path is derived from --rules's
holidays_file key via load_rules(), matching load-control.py's own pattern.
Relative --rules / holidays_file paths are resolved with load-control.py
resolve_holidays_path(): holidays_file against the vault root; --rules at
CWD first, then against the vault root.
No stdin input: this script operates on every entry in grammar-state.json
directly, not a per-session topic list.

stdout: one summary line per shifted key ("<key>: <old> -> <new> (sweep)"),
plus a final "N topic(s) shifted." (or "0 topic(s) shifted -- no
collisions.").
Exit 0 on success, 1 on error (malformed state file, 365-day safety bound
exceeded, etc. — errors to stderr).
"""

import argparse
import importlib.util
import json
import sys
from collections import defaultdict, deque
from datetime import date, timedelta
from pathlib import Path

# --- Import read-only helpers from load-control.py ---
# Same importlib.util pattern already used by test_load_control.py to import
# a hyphenated-filename script.
_script_dir = Path(__file__).parent
_spec = importlib.util.spec_from_file_location(
    "load_control", _script_dir / "load-control.py"
)
lc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lc)

MAX_SWEEP_DAYS = 365  # Shared bound for both the day-walk and the queue-drain.


class CascadeSafetyError(Exception):
    """Raised when the FIFO queue does not empty within MAX_SWEEP_DAYS."""


def parse_new_dates(raw: str) -> list:
    """
    Parse a comma-separated string of ISO dates into a sorted list of date
    objects. Exits 1 on any unparseable token or if the result is empty.
    """
    dates = []
    for token in raw.split(","):
        token = token.strip()
        if not token:
            continue
        try:
            dates.append(date.fromisoformat(token))
        except ValueError:
            print(
                f"Error: invalid date in --new-dates: {token!r}",
                file=sys.stderr,
            )
            sys.exit(1)

    if not dates:
        print("Error: --new-dates must contain at least one ISO date", file=sys.stderr)
        sys.exit(1)

    return sorted(dates)


def build_snapshot(grammar_points: dict, sweep_start: date) -> dict:
    """
    Build {date: [keys]} for every grammar_points entry whose next_review
    is on or after sweep_start.

    Entries with a missing or unparseable next_review are skipped — same
    try/except-continue pattern as load-control.py's build_day_counts().
    Entries with next_review strictly before sweep_start are out of scope
    and excluded here (they are never enqueued, never touched).
    """
    snapshot = defaultdict(list)
    for key, entry in grammar_points.items():
        nr = entry.get("next_review", "")
        if not nr:
            continue
        try:
            d = date.fromisoformat(nr)
        except (ValueError, TypeError):
            continue
        if d < sweep_start:
            continue
        snapshot[d].append(key)
    return dict(snapshot)


def run_sweep(snapshot: dict, sweep_start: date, config, grammar_points=None) -> tuple:
    """
    Run the single-pass, shift-only FIFO sweep starting at sweep_start:
    one whole batch per unblocked day, never split, caps not applied.

    grammar_points is accepted for interface compatibility and is not used
    by the sweep itself (weights are only needed for placed_weight, which
    main() writes).

    Returns (assignments, originals):
      - assignments: {key: new_date} for every key that was ever popped off
        the queue (including keys whose new_date equals their original date
        — see case where a day's own content is enqueued and immediately
        dequeued the same day because the queue was empty).
      - originals: {key: original_date} for every key present in snapshot.

    Raises CascadeSafetyError if the queue is still non-empty MAX_SWEEP_DAYS
    past sweep_start.
    """
    originals = {}
    for d, keys in snapshot.items():
        for key in keys:
            originals[key] = d

    if not snapshot:
        return {}, originals

    last_content_date = max(snapshot.keys())

    queue = deque()
    assignments = {}

    d = sweep_start
    offset = 0
    while True:
        if offset > MAX_SWEEP_DAYS:
            pending = sum(len(batch) for batch in queue)
            raise CascadeSafetyError(
                f"Safety bound exceeded: {pending} item(s) still queued "
                f"{MAX_SWEEP_DAYS} days past sweep_start {sweep_start.isoformat()}"
            )

        # (a) Enqueue today's original content, if any, before dequeuing.
        if d in snapshot:
            queue.append(list(snapshot[d]))

        # (b) / (c) Assign the whole front batch only if today is not
        # blocked. Shift-only: no cap check, a batch is never split.
        if queue and not lc.is_blocked(d, config):
            for key in queue.popleft():
                assignments[key] = d

        # Stop once the queue is empty and no more original content can
        # ever appear (we've reached/passed the last day with content).
        if not queue and d >= last_content_date:
            break

        d += timedelta(days=1)
        offset += 1

    return assignments, originals


def _entry_weight(key, grammar_points, config) -> int:
    """entry_weight for one key (written as placed_weight); 1 without state."""
    if not grammar_points or key not in grammar_points:
        return 1
    return lc.entry_weight(key, grammar_points[key], grammar_points,
                           getattr(config, "vault_root", None))


def compute_shifts(grammar_points: dict, sweep_start: date, config) -> dict:
    """
    Convenience wrapper: build the snapshot, run the sweep, and return only
    the keys whose next_review actually changed ({key: new_date}).
    """
    snapshot = build_snapshot(grammar_points, sweep_start)
    assignments, originals = run_sweep(snapshot, sweep_start, config, grammar_points)
    return {k: v for k, v in assignments.items() if v != originals[k]}, originals


def main():
    parser = argparse.ArgumentParser(
        description="Holiday cascade — FIFO-sweep redistribution for holiday-blocked SRS reviews"
    )
    parser.add_argument(
        "--state",
        default=".cowork/progress/grammar-state.json",
        help="Path to grammar-state.json",
    )
    parser.add_argument(
        "--rules",
        default=".cowork/progress/load-control-rules.json",
        help="Path to load-control-rules.json",
    )
    parser.add_argument(
        "--new-dates",
        required=True,
        help="Comma-separated ISO dates added in this add-holiday operation",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print intended shifts without writing the state file",
    )
    parser.add_argument(
        "--vault-root",
        default=None,
        help="Vault root for resolving lesson_file when weighting entries",
    )
    args = parser.parse_args()

    new_dates = parse_new_dates(args.new_dates)
    sweep_start = new_dates[0]

    # vault_root first: relative rules / holidays_file paths resolve against it
    # (load-control.py resolve_holidays_path), so CWD need not be the vault.
    vault_root = (
        Path(args.vault_root) if args.vault_root else lc.derive_vault_root(args.state)
    )
    config = lc.load_rules(lc.resolve_holidays_path(args.rules, vault_root, prefer_cwd=True))
    config.holidays = lc.load_holidays(lc.resolve_holidays_path(config.holidays_file, vault_root))
    config.vault_root = vault_root

    state_path = Path(args.state)
    if state_path.exists():
        try:
            with open(state_path, encoding="utf-8") as f:
                state_data = json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            print(f"Error reading state file: {e}", file=sys.stderr)
            sys.exit(1)
    else:
        state_data = {"grammar_points": {}}

    grammar_points = state_data.get("grammar_points", {})

    try:
        shifted, originals = compute_shifts(grammar_points, sweep_start, config)
    except CascadeSafetyError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    if not shifted:
        print("0 topic(s) shifted -- no collisions.")
        sys.exit(0)

    for key in sorted(shifted, key=lambda k: (originals[k], k)):
        new_date = shifted[key]
        print(f"{key}: {originals[key].isoformat()} -> {new_date.isoformat()} (sweep)")
    print(f"{len(shifted)} topic(s) shifted.")

    if args.dry_run:
        sys.exit(0)

    for key, new_date in shifted.items():
        grammar_points[key]["next_review"] = new_date.isoformat()
        grammar_points[key]["placed_weight"] = _entry_weight(key, grammar_points, config)

    state_data["grammar_points"] = grammar_points
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state_data, f, ensure_ascii=False, indent=2)
        f.write("\n")

    sys.exit(0)


if __name__ == "__main__":
    main()
