#!/usr/bin/env python3
"""
Load control for lesson-grammar-practice / scheduled-grammar-practice SRS date placement.

Prevents review pile-ups by spreading entries across days after SM-2 computes
review dates. Used by every scope (lesson, TODAY, OVERDUE) and by the
one-time --respread-overdue backlog spread.

Caps count EXERCISES, not entries. Each entry carries a weight
(entry_weight): 1 for scoped entries (use_case_id set) and legacy hand-split
entries (legacy_split: true); for whole-topic entries the use-case count of the
linked grammar-index/grammar/ file (min 1); 1 for anything else. A day accepts
an entry only if total + weight <= DAILY_CAP (and, for weak entries,
weak + weight <= WEAK_CAP). The search runs forward with no window limit —
the cap is never exceeded. Exception: an entry heavier than the cap may be
placed on an otherwise empty day.

Interface (normal mode):
  - stdin: JSON array of fully computed topic updates from the current session.
    Each element may carry:
      "retires": ["<key>", …] — deleted after the merge; refused if a retired
        key is also an input key, is missing from the state, or has no
        survivor (retire_survivors: children, else same-parent_id siblings,
        else same-lesson_file legacy_split siblings). key_aliases values
        pointing at a retired key are rewritten (see merge_and_write).
      "aliases": ["<old key>", …] — key_aliases[<old key>] = item key, in the
        same write (validate_payload_aliases).
      "also_lessons": [...] — copied on new entries, unioned on existing ones.
    New keys pass the duplicate guard (check_new_entry_conflicts).
    Input keys' own old slots are excluded from the day counts.
    Every placed entry gets placed_weight = the weight used for placement.
  - --state PATH: path to grammar-state.json (default: .cowork/progress/grammar-state.json)
  - --rules PATH: path to load-control-rules.json (relative: CWD first, then
    the vault root). A relative holidays_file is resolved against the vault root.
  - --today DATE: override today's date (ISO format, for testing)
  - --vault-root PATH: vault root for resolving lesson_file (default: the
    parent of the .cowork/ directory that contains --state)
  - stdout: placement summary (+ "alias <old> → <new>", "retired <key> → N children")
  - exit 0 on success, 1 on error (RetireError, DuplicateError, AliasError,
    PlacementError, bad input — errors to stderr, nothing written)

Spread mode (reusable recovery tool after missed days):
  --respread-overdue [--dry-run]
    Re-places every entry with next_review < today, most overdue first
    (ties by key), from tomorrow onward, honouring weighted DAILY_CAP /
    WEAK_CAP, Saturdays and holidays. Changes ONLY next_review (+
    placed_weight). --dry-run prints the per-day table and writes nothing.
    No stdin.

Defer mode:
  --defer [--dry-run]
    stdin: JSON array of keys (priority order; resolved via key_aliases;
    unknown keys warned and skipped; all unknown -> exit 1). Their own slots
    are excluded, then each is placed from tomorrow onward under the caps.
    Writes ONLY next_review and placed_weight — never SM-2 fields. Prints
    "deferred <key>: <old> → <new>".

Audit mode:
  --check-duplicates
    Read-only. Prints one "DUPLICATE <lesson_file> [<label>]: k1, k2" line
    per group (find_duplicates). Exit 0 clean, 2 duplicates found. No stdin.

--respread-overdue, --defer and --check-duplicates are mutually exclusive.
"""

import argparse
import importlib.util
import json
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path


# --- Config ---
@dataclass
class Config:
    """Bundle of load-control parameters. Defaults match the module constants and
    the shipped rules file (fallback when the rules file is missing)."""
    daily_cap: int = 6             # Caps apply to new placement only, never to session size
    weak_cap: int = 3
    blocked_weekday: int = 5       # Saturday (Monday=0)
    search_window: int = 30        # Kept for rules-file compatibility; the search is now unbounded.
    holidays: set[date] = field(default_factory=set)
    holidays_file: str = ".cowork/progress/holidays.json"
    vault_root: Path | None = None  # None -> every entry weighs 1


def load_rules(path) -> Config:
    """
    Read a load-control-rules JSON file and return a Config instance.

    Args:
        path: str or Path to the JSON rules file.

    Returns:
        Config with values from the file (falling back to Config() defaults
        for any missing key).

    On FileNotFoundError: prints warning to stderr, returns Config().
    On json.JSONDecodeError: prints error to stderr, sys.exit(1).
    """
    path = Path(path)
    defaults = Config()

    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        print(
            f"Warning: rules file not found: {path} — using defaults",
            file=sys.stderr,
        )
        return defaults
    except json.JSONDecodeError as e:
        print(
            f"Error: malformed rules file {path}: {e}",
            file=sys.stderr,
        )
        sys.exit(1)

    # Expected keys and their required types
    _int_keys = {
        "DAILY_CAP": "daily_cap",
        "WEAK_CAP": "weak_cap",
        "BLOCKED_WEEKDAY": "blocked_weekday",
        "SEARCH_WINDOW": "search_window",
    }
    _str_keys = {
        "holidays_file": "holidays_file",
    }

    kwargs = {}

    for json_key, attr_name in _int_keys.items():
        if json_key in data:
            val = data[json_key]
            if not isinstance(val, int) or isinstance(val, bool):
                print(
                    f"Warning: rules key '{json_key}' should be int, "
                    f"got {type(val).__name__} — using default",
                    file=sys.stderr,
                )
            else:
                kwargs[attr_name] = val

    for json_key, attr_name in _str_keys.items():
        if json_key in data:
            val = data[json_key]
            if not isinstance(val, str):
                print(
                    f"Warning: rules key '{json_key}' should be str, "
                    f"got {type(val).__name__} — using default",
                    file=sys.stderr,
                )
            else:
                kwargs[attr_name] = val

    return Config(**kwargs)


def load_holidays(path) -> set:
    """
    Read a holidays JSON file and return a set of date objects.

    Args:
        path: str or Path to a JSON file containing an array of ISO date
              strings, e.g. ["2026-07-04", "2026-12-25"].

    Returns:
        set[date] of parsed holiday dates.

    On FileNotFoundError: returns empty set (no holidays configured yet).
    On json.JSONDecodeError: prints warning to stderr, returns empty set.
    Invalid individual entries: skipped with warning to stderr.
    """
    path = Path(path)
    holidays: set[date] = set()

    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return holidays
    except json.JSONDecodeError as e:
        print(
            f"Warning: malformed holidays file {path}: {e} — using empty set",
            file=sys.stderr,
        )
        return holidays

    if not isinstance(data, list):
        print(
            f"Warning: holidays file {path} should contain a JSON array, "
            f"got {type(data).__name__} — using empty set",
            file=sys.stderr,
        )
        return holidays

    for i, entry in enumerate(data):
        if not isinstance(entry, str):
            print(
                f"Warning: holidays entry at index {i} should be a string, "
                f"got {type(entry).__name__} — skipping",
                file=sys.stderr,
            )
            continue
        try:
            holidays.add(date.fromisoformat(entry))
        except ValueError:
            print(
                f"Warning: holidays entry at index {i} is not a valid ISO date: "
                f"{entry!r} — skipping",
                file=sys.stderr,
            )

    return holidays


# --- Constants ---
DAILY_CAP = 6        # Max weighted exercises placed on a day (new placement only; fallback for the rules file)
WEAK_CAP = 3         # Max weighted weak (score 1 or 2) exercises placed on a day (new placement only)
BLOCKED_WEEKDAY = 5  # Saturday (Monday=0, Saturday=5)
SEARCH_WINDOW = 30   # Legacy; the placement search is unbounded (hard cap)
MAX_SEARCH_DAYS = 3650  # Safety bound against infinite loops (10 years)

# Fields copied from input when an entry is created for the first time.
NEW_ENTRY_FIELDS = (
    "lesson_file", "grammar_header", "last_reviewed", "score",
    "interval_days", "ease", "streak", "total_reviews",
    "weak_points", "last_score",
    "use_case_id", "use_case_label", "anchor", "parent_id",
    "legacy_split", "also_lessons",
)

# Write-once identity fields: on an existing entry they are set only when
# absent (backfill), never overwritten.
IDENTITY_BACKFILL_FIELDS = (
    "lesson_file", "grammar_header",
    "use_case_id", "use_case_label", "anchor", "parent_id",
)

GRAMMAR_DIR_PREFIX = "grammar-index/grammar/"


class RetireError(Exception):
    """A "retires" request failed a safety check — nothing is written."""


class PlacementError(Exception):
    """No valid day found within MAX_SEARCH_DAYS."""


class DuplicateError(Exception):
    """A new entry would duplicate a live entry — nothing is written."""


class AliasError(Exception):
    """A per-item "aliases" request failed validation — nothing is written."""


# --- Path resolution ---
def resolve_holidays_path(holidays_file, vault_root=None, prefer_cwd=False) -> Path:
    """
    Resolve a (possibly relative) path from the rules file.

    - Absolute paths are returned unchanged.
    - Relative paths are joined to vault_root when it is not None; without a
      vault_root they are left relative (resolved against CWD).
    - prefer_cwd=True (used for --rules): a relative path that exists at CWD
      is kept as is (backward compatibility); only when it is missing at CWD
      is it joined to vault_root.
    """
    p = Path(holidays_file)
    if p.is_absolute() or vault_root is None:
        return p
    if prefer_cwd and p.exists():
        return p
    return Path(vault_root) / p


# --- Entry weight ---
_uc_module = None
_weight_cache: dict = {}
_warned_files: set = set()


def _use_cases_module():
    """Import use-cases.py (hyphenated filename) once via importlib."""
    global _uc_module
    if _uc_module is None:
        spec = importlib.util.spec_from_file_location(
            "use_cases", Path(__file__).parent / "use-cases.py"
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _uc_module = mod
    return _uc_module


def entry_weight(key, entry, grammar_points=None, vault_root=None) -> int:
    """
    Exercise weight of one entry.

    - 1 if the entry has use_case_id (scoped) or legacy_split: true.
    - 1 if lesson_file is not under grammar-index/grammar/ or vault_root is None.
    - Otherwise the use-case count of the linked file (min 1), cached per file.
      A missing/unreadable file falls back to 1 with a one-time warning.

    `key` and `grammar_points` are accepted for interface stability (callers
    pass them); the weight depends only on the entry and the linked file.
    """
    if not isinstance(entry, dict):
        return 1
    if entry.get("use_case_id") or entry.get("legacy_split"):
        return 1
    lesson_file = entry.get("lesson_file") or ""
    if vault_root is None or not lesson_file.startswith(GRAMMAR_DIR_PREFIX):
        return 1
    path = Path(vault_root) / lesson_file
    cache_key = str(path)
    if cache_key in _weight_cache:
        return _weight_cache[cache_key]
    try:
        n = max(1, _use_cases_module().count_use_cases(path))
    except OSError:
        if cache_key not in _warned_files:
            _warned_files.add(cache_key)
            print(
                f"Warning: cannot read {lesson_file} for {key} — weight 1",
                file=sys.stderr,
            )
        n = 1
    _weight_cache[cache_key] = n
    return n


def derive_vault_root(state_path) -> Path | None:
    """Parent of the nearest ancestor directory named '.cowork', else None."""
    p = Path(state_path).resolve()
    for parent in p.parents:
        if parent.name == ".cowork":
            return parent.parent
    return None


def is_blocked(d: date, config: Config | None = None) -> bool:
    """Return True if reviews should not be placed on this day."""
    if config is None:
        config = Config()
    return d.weekday() == config.blocked_weekday or d in config.holidays


def build_day_counts(
    grammar_points: dict,
    today: date,
    config: Config | None = None,
    exclude: set | None = None,
) -> dict:
    """
    Build {date_str: {"total": N, "weak": N}} from existing next_review dates
    in grammar-state.json that are >= today. Counts are weighted
    (entry_weight). Keys in `exclude` (e.g. about to be retired) are ignored.
    Weak = last_score 1 or 2.
    """
    if config is None:
        config = Config()
    exclude = exclude or set()
    counts = defaultdict(lambda: {"total": 0, "weak": 0})
    for key, entry in grammar_points.items():
        if key in exclude:
            continue
        nr = entry.get("next_review", "")
        if not nr:
            continue
        try:
            review_date = date.fromisoformat(nr)
        except (ValueError, TypeError):
            continue
        if review_date >= today:
            w = entry_weight(key, entry, grammar_points, config.vault_root)
            counts[nr]["total"] += w
            if entry.get("last_score") in (1, 2):
                counts[nr]["weak"] += w
    return counts


def day_fits(counts: dict, is_weak: bool, weight: int, config: Config) -> bool:
    """True if a day with `counts` can take an entry of `weight`."""
    total, weak = counts["total"], counts["weak"]
    fits_total = total + weight <= config.daily_cap or (
        weight > config.daily_cap and total == 0
    )
    if not fits_total:
        return False
    if not is_weak:
        return True
    return weak + weight <= config.weak_cap or (
        weight > config.weak_cap and weak == 0
    )


def find_placement_date(
    candidate: date,
    is_weak: bool,
    day_counts: dict,
    today: date,
    config: Config | None = None,
    weight: int = 1,
) -> tuple:
    """
    Search from candidate forward (no window limit) for the first day that is
    not blocked and can take `weight` more exercises without exceeding
    DAILY_CAP (and WEAK_CAP for weak entries).

    Returns (placed_date, shifted_from_original: bool).
    Raises PlacementError after MAX_SEARCH_DAYS (safety bound only).
    """
    if config is None:
        config = Config()

    for offset in range(MAX_SEARCH_DAYS):
        d = candidate + timedelta(days=offset)
        if is_blocked(d, config):
            continue
        counts = day_counts.get(d.isoformat(), {"total": 0, "weak": 0})
        if day_fits(counts, is_weak, weight, config):
            return d, d != candidate

    raise PlacementError(
        f"No day under cap within {MAX_SEARCH_DAYS} days of {candidate.isoformat()}"
    )


def _add_to_counts(day_counts: dict, d: date, weight: int, is_weak: bool) -> None:
    d_str = d.isoformat()
    if d_str not in day_counts:
        day_counts[d_str] = {"total": 0, "weak": 0}
    day_counts[d_str]["total"] += weight
    if is_weak:
        day_counts[d_str]["weak"] += weight


def _effective_entry(topic: dict, grammar_points: dict) -> dict:
    """Stored entry overlaid on the input topic (stored values win)."""
    merged = dict(topic)
    merged.update(grammar_points.get(topic.get("key"), {}))
    return merged


def collect_retires(topics: list) -> list:
    """Ordered, de-duplicated list of keys named in any topic's "retires"."""
    out = []
    for t in topics:
        for k in t.get("retires", []) or []:
            if k not in out:
                out.append(k)
    return out


def place_topics(
    topics: list,
    grammar_points: dict,
    today: date,
    config: Config | None = None,
) -> list:
    """
    Place all session topics onto review dates respecting weighted caps.

    Returns list of (topic_dict, placed_date, raw_date_or_None, weight) tuples.
    `weight` is the entry weight used for placement (stored as placed_weight).

    Keys about to be retired AND the input keys themselves are excluded from
    the existing day counts (an input key's old slot is being replaced).
    """
    if config is None:
        config = Config()

    retiring = set(collect_retires(topics))
    exclude = retiring | {t["key"] for t in topics}
    day_counts = build_day_counts(grammar_points, today, config, exclude=exclude)

    # Weak topics placed first: score 1 -> 2 -> 3 -> 4
    sorted_topics = sorted(topics, key=lambda t: t.get("score", 3))

    results = []
    for topic in sorted_topics:
        interval = topic.get("interval_days", 1)
        score = topic.get("score", 3)
        is_weak = score in (1, 2)
        weight = entry_weight(
            topic.get("key"), _effective_entry(topic, grammar_points),
            grammar_points, config.vault_root,
        )

        # Minimum is tomorrow — never place on today
        candidate = today + timedelta(days=max(1, interval))

        placed_date, shifted = find_placement_date(
            candidate, is_weak, day_counts, today, config, weight
        )
        _add_to_counts(day_counts, placed_date, weight, is_weak)
        results.append((topic, placed_date, candidate if shifted else None, weight))

    return results


def validate_retires_pre(topics: list, grammar_points: dict) -> list:
    """Pre-merge checks. Returns retired keys or raises RetireError."""
    retires = collect_retires(topics)
    input_keys = {t["key"] for t in topics}
    for k in retires:
        if k in input_keys:
            raise RetireError(f"retired key {k!r} is also an input key")
        if k not in grammar_points:
            raise RetireError(f"retired key {k!r} not found in state")
    return retires


def children_of(parent_key: str, grammar_points: dict) -> list:
    """Keys that start with '<parent>::' or list the parent as parent_id."""
    prefix = parent_key + "::"
    return [
        k for k, e in grammar_points.items()
        if k != parent_key and (k.startswith(prefix) or e.get("parent_id") == parent_key)
    ]


def retire_survivors(key: str, retired_entry: dict, merged: dict, exclude=None) -> list:
    """
    Keys that survive the retirement of `key` (pre-merge entry `retired_entry`).

    1. children_of(key, merged) if non-empty (split of a whole-topic parent);
    2. else, if retired_entry.parent_id is set: other keys in `merged` with
       the same parent_id (re-split of a child);
    3. else, if retired_entry.legacy_split: other legacy_split keys with the
       same lesson_file (re-split inside a legacy hand-split group).
    Keys in `exclude` (e.g. every key retired in this call) never count.
    An empty list means the retirement must be refused (RetireError).
    """
    exclude = set(exclude or ()) | {key}
    kids = [k for k in children_of(key, merged) if k not in exclude]
    if kids:
        return kids
    pid = retired_entry.get("parent_id")
    if pid:
        return [k for k, e in merged.items()
                if k not in exclude and e.get("parent_id") == pid]
    if retired_entry.get("legacy_split"):
        lf = retired_entry.get("lesson_file")
        return [k for k, e in merged.items()
                if k not in exclude and e.get("legacy_split")
                and e.get("lesson_file") == lf]
    return []


def validate_payload_aliases(topics: list, grammar_points: dict, aliases: dict) -> list:
    """
    Validate the optional per-item "aliases" lists of a Step B payload.

    Each listed alias source S becomes key_aliases[S] = item["key"]. Refused
    (AliasError) when S is not a non-empty string, `aliases` is not a list,
    S is a live key in grammar_points, S is an input key of the same call,
    S is already aliased to a different target, or S is listed twice with
    different targets. S already aliased to the same target is a no-op.

    Returns the list of (source, target) pairs to write (no-ops excluded).
    """
    input_keys = {t["key"] for t in topics}
    pending = {}
    for t in topics:
        if "aliases" not in t:
            continue
        lst = t["aliases"]
        if not isinstance(lst, list):
            raise AliasError(f"'aliases' of {t['key']!r} must be a list")
        for src in lst:
            if not isinstance(src, str) or not src.strip():
                raise AliasError(f"'aliases' of {t['key']!r} must contain non-empty strings")
            target = t["key"]
            if src in grammar_points:
                raise AliasError(f"alias source {src!r} is a live key in the state")
            if src in input_keys:
                raise AliasError(f"alias source {src!r} is an input key of this call")
            existing = aliases.get(src)
            if existing is not None and existing != target:
                raise AliasError(
                    f"alias source {src!r} already points at {existing!r}, not {target!r}")
            if src in pending and pending[src] != target:
                raise AliasError(
                    f"alias source {src!r} listed for both {pending[src]!r} and {target!r}")
            if existing == target:
                continue
            pending[src] = target
    return list(pending.items())


def _is_whole(entry: dict) -> bool:
    return not entry.get("use_case_id") and not entry.get("legacy_split")


def _is_scoped(entry: dict) -> bool:
    return bool(entry.get("use_case_id"))


def check_new_entry_conflicts(topics: list, grammar_points: dict, aliases: dict,
                              retiring) -> list:
    """
    Duplicate guard for NEW entries (input keys not yet in grammar_points).

    Invariant: one (lesson_file, use_case_id) = one live entry, except for
    legacy_split entries. A new key is refused when:
      - a live entry (not retired in this call) or an earlier new key of the
        same input has the same lesson_file and the same use_case_id;
      - it is whole-topic and the file has live scoped entries, or it is
        scoped and the file has a live whole-topic entry;
      - it is an alias source in key_aliases (it would shadow the alias).
    Exempt: new keys with legacy_split: true; entries retired in this call
    (split / re-split). Existing keys (re-scored) are never checked.

    Returns a list of error messages (empty = OK).
    """
    retiring = set(retiring or ())
    live = [(k, e) for k, e in grammar_points.items() if k not in retiring]
    errors = []
    for t in topics:
        key = t["key"]
        if key in grammar_points:
            continue
        if key in aliases:
            errors.append(
                f"new key {key!r} is an alias source in key_aliases (→ {aliases[key]!r})")
            continue
        if t.get("legacy_split"):
            live.append((key, t))
            continue
        lf = t.get("lesson_file")
        if not lf:
            live.append((key, t))
            continue
        uc = t.get("use_case_id") or None
        for k, e in live:
            if e.get("lesson_file") != lf:
                continue
            if (e.get("use_case_id") or None) == uc:
                errors.append(
                    f"new key {key!r} duplicates existing {k!r} "
                    f"({lf}, use_case_id={uc})")
                break
            if _is_whole(t) and _is_scoped(e):
                errors.append(
                    f"new whole-topic key {key!r} conflicts with scoped entry {k!r} ({lf})")
                break
            if _is_scoped(t) and _is_whole(e):
                errors.append(
                    f"new scoped key {key!r} conflicts with whole-topic entry {k!r} ({lf})")
                break
        live.append((key, t))
    return errors


def find_duplicates(grammar_points: dict) -> list:
    """
    Read-only audit. Returns [(lesson_file, label, [keys])] where label is the
    use_case_id, "whole" (use_case_id null) or "whole/scoped mix".

    - Groups live entries by (lesson_file, use_case_id); a group of >= 2 is a
      duplicate unless every member has legacy_split: true.
    - Per lesson_file: whole-topic entries (no use_case_id, not legacy)
      coexisting with scoped entries (use_case_id set) form a mix group.
    Entries without lesson_file are ignored.
    """
    by_uc = defaultdict(list)
    by_file = defaultdict(list)
    for k, e in grammar_points.items():
        lf = e.get("lesson_file")
        if not lf:
            continue
        by_uc[(lf, e.get("use_case_id") or None)].append(k)
        by_file[lf].append(k)
    groups = []
    for (lf, uc), keys in sorted(by_uc.items(), key=lambda x: (x[0][0], x[0][1] or "")):
        if len(keys) < 2:
            continue
        if all(grammar_points[k].get("legacy_split") for k in keys):
            continue
        groups.append((lf, uc or "whole", sorted(keys)))
    for lf in sorted(by_file):
        keys = by_file[lf]
        whole = [k for k in keys if _is_whole(grammar_points[k])]
        scoped = [k for k in keys if _is_scoped(grammar_points[k])]
        if whole and scoped:
            groups.append((lf, "whole/scoped mix", sorted(whole + scoped)))
    return groups


def format_duplicates(groups: list) -> list:
    return [f"DUPLICATE {lf} [{label}]: {', '.join(keys)}" for lf, label, keys in groups]


def merge_and_write(
    results: list,
    grammar_points: dict,
    state_path: Path,
    state_data: dict,
    config: Config | None = None,
) -> list:
    """
    Merge placed topics into grammar_points, apply "retires" and "aliases",
    and write — all in ONE write, or nothing.

    - New entry: copy NEW_ENTRY_FIELDS from input; placed_weight = weight.
    - Existing entry: never SM-2 fields; identity fields backfilled only when
      absent (IDENTITY_BACKFILL_FIELDS), never overwritten; also_lessons is
      unioned (existing order kept, new codes appended).
    - next_review = placed date; placed_weight = placement weight.
    - Duplicate guard (check_new_entry_conflicts) -> DuplicateError.
    - Per-item "aliases" (validate_payload_aliases) -> AliasError.
    - Retires: each retired key must have >= 1 survivor (retire_survivors),
      else RetireError. key_aliases values pointing at a retired key are
      rewritten (child -> parent_id; top-level parent unchanged; legacy ->
      first input key, sorted, that retires it), and the retired key gets an
      alias to the same target when it has none (not for top-level parents).
    Any error is raised before the write: NOTHING is written.

    Returns list of summary lines.
    """
    if config is None:
        config = Config()

    topics = [r[0] for r in results]
    retires = validate_retires_pre(topics, grammar_points)
    aliases_in = state_data.get("key_aliases") or {}
    errors = check_new_entry_conflicts(topics, grammar_points, aliases_in, retires)
    if errors:
        raise DuplicateError("; ".join(errors))
    new_aliases = validate_payload_aliases(topics, grammar_points, aliases_in)

    merged = {k: dict(v) for k, v in grammar_points.items()}
    aliases = dict(aliases_in)
    summary_lines = []

    for topic, placed_date, raw_date, weight in results:
        key = topic["key"]
        if key in merged:
            entry = merged[key]
            for fld in IDENTITY_BACKFILL_FIELDS:
                if fld not in entry and fld in topic:
                    entry[fld] = topic[fld]
            if topic.get("also_lessons"):
                cur = list(entry.get("also_lessons") or [])
                for code in topic["also_lessons"]:
                    if code not in cur:
                        cur.append(code)
                entry["also_lessons"] = cur
        else:
            entry = {fld: topic[fld] for fld in NEW_ENTRY_FIELDS if fld in topic}

        entry["next_review"] = placed_date.isoformat()
        entry["placed_weight"] = weight
        merged[key] = entry

        if raw_date is not None:
            if raw_date.weekday() == config.blocked_weekday:
                reason = ", Saturday"
            elif raw_date in config.holidays:
                reason = ", holiday"
            else:
                reason = ""
            summary_lines.append(
                f"{key}: {placed_date.isoformat()} "
                f"(shifted from {raw_date.isoformat()}{reason})"
            )
        else:
            summary_lines.append(
                f"{key}: {placed_date.isoformat()} (no shift)"
            )

    for src, target in new_aliases:
        aliases[src] = target
        summary_lines.append(f"alias {src} → {target}")

    retire_set = set(retires)
    survivors = {}
    for k in retires:
        kids = retire_survivors(k, grammar_points[k], merged, exclude=retire_set)
        if not kids:
            raise RetireError(f"retired key {k!r} has no children present after merge")
        survivors[k] = kids

    for k in retires:
        pre = grammar_points[k]
        is_top_parent = bool([c for c in children_of(k, merged) if c not in retire_set])
        if pre.get("parent_id"):
            target = pre["parent_id"]
        elif is_top_parent:
            target = k
        else:
            target = sorted(t["key"] for t in topics if k in (t.get("retires") or []))[0]
        if target != k:
            for src in sorted(aliases):
                if aliases[src] == k:
                    if src == target:  # would become a self-reference
                        del aliases[src]
                        summary_lines.append(f"alias {src} removed (self-reference)")
                        continue
                    aliases[src] = target
                    summary_lines.append(f"alias {src} → {target}")
            if k not in aliases:
                aliases[k] = target
                summary_lines.append(f"alias {k} → {target}")
        del merged[k]
        summary_lines.append(f"retired {k} → {len(survivors[k])} children")

    grammar_points.clear()
    grammar_points.update(merged)
    state_data["grammar_points"] = grammar_points
    if aliases or "key_aliases" in state_data:
        state_data["key_aliases"] = aliases

    write_state(state_path, state_data)
    return summary_lines


def write_state(state_path: Path, state_data: dict) -> None:
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state_data, f, ensure_ascii=False, indent=2)
        f.write("\n")


# --- One-time backlog spread ---
def respread_overdue(grammar_points: dict, today: date, config: Config | None = None) -> tuple:
    """
    Compute new next_review dates for every entry with next_review < today.

    Order: most overdue first, ties by key. Placement starts tomorrow and uses
    weighted day counts (existing future load included), DAILY_CAP, WEAK_CAP
    (weak = last_score 1 or 2), Saturdays and holidays.

    Returns (moves, per_day):
      moves:   list of (key, old_next_review_str, new_date, weight)
               (weight is written as placed_weight)
      per_day: {date_str: {"entries", "exercises", "weak", "day_total"}}
               for every day that received at least one spread entry.
    Does not mutate grammar_points.
    """
    if config is None:
        config = Config()

    overdue = []
    for key, entry in grammar_points.items():
        nr = entry.get("next_review", "")
        try:
            d = date.fromisoformat(nr)
        except (ValueError, TypeError):
            continue
        if d < today:
            overdue.append((d, key))
    overdue.sort()

    day_counts = build_day_counts(grammar_points, today, config)
    start = today + timedelta(days=1)
    moves = []
    per_day = {}
    for old, key in overdue:
        entry = grammar_points[key]
        weight = entry_weight(key, entry, grammar_points, config.vault_root)
        is_weak = entry.get("last_score") in (1, 2)
        placed, _ = find_placement_date(start, is_weak, day_counts, today, config, weight)
        _add_to_counts(day_counts, placed, weight, is_weak)
        moves.append((key, old.isoformat(), placed, weight))
        row = per_day.setdefault(
            placed.isoformat(), {"entries": 0, "exercises": 0, "weak": 0, "day_total": 0}
        )
        row["entries"] += 1
        row["exercises"] += weight
        if is_weak:
            row["weak"] += weight
    for d_str, row in per_day.items():
        row["day_total"] = day_counts[d_str]["total"]
        row["day_weak"] = day_counts[d_str]["weak"]
    return moves, per_day


# --- Defer (move forward without touching SM-2) ---
def resolve_key(key: str, grammar_points: dict, aliases: dict):
    """Direct key, else its key_aliases target if that is live, else None."""
    if key in grammar_points:
        return key
    target = (aliases or {}).get(key)
    if target is not None and target in grammar_points:
        return target
    return None


def defer_keys(keys: list, grammar_points: dict, today: date,
               config: Config | None = None, aliases: dict | None = None) -> list:
    """
    Move the given entries forward from tomorrow, in input order (the caller
    passes them in priority order), under weighted DAILY_CAP / WEAK_CAP,
    Saturdays and holidays. The entries' own current slots are excluded from
    the day counts (an entry already on tomorrow can stay there if it fits).

    Keys are resolved through key_aliases; unknown keys print a stderr
    warning and are skipped; duplicates (after resolution) are placed once.

    Returns [(key, old_next_review_str, new_date, weight)]. Does not mutate
    grammar_points. Callers write ONLY next_review and placed_weight — SM-2
    fields are never touched.
    """
    if config is None:
        config = Config()
    resolved = []
    for k in keys:
        r = resolve_key(k, grammar_points, aliases or {})
        if r is None:
            print(f"Warning: key not found in state: {k} — skipped", file=sys.stderr)
            continue
        if r not in resolved:
            resolved.append(r)
    day_counts = build_day_counts(grammar_points, today, config, exclude=set(resolved))
    start = today + timedelta(days=1)
    moves = []
    for key in resolved:
        entry = grammar_points[key]
        weight = entry_weight(key, entry, grammar_points, config.vault_root)
        is_weak = entry.get("last_score", entry.get("score")) in (1, 2)
        placed, _ = find_placement_date(start, is_weak, day_counts, today, config, weight)
        _add_to_counts(day_counts, placed, weight, is_weak)
        moves.append((key, entry.get("next_review", ""), placed, weight))
    return moves


def format_respread(moves: list, per_day: dict) -> list:
    lines = ["date        entries  exercises  weak  day_total  day_weak"]
    for d_str in sorted(per_day):
        r = per_day[d_str]
        lines.append(
            f"{d_str}  {r['entries']:7d}  {r['exercises']:9d}  {r['weak']:4d}"
            f"  {r['day_total']:9d}  {r['day_weak']:8d}"
        )
    total_ex = sum(r["exercises"] for r in per_day.values())
    last = max(per_day) if per_day else "-"
    lines.append(
        f"{len(moves)} overdue entries ({total_ex} exercises) spread over "
        f"{len(per_day)} day(s). Last placement date: {last}"
    )
    return lines


def _read_state(state_path: Path) -> dict:
    if state_path.exists():
        try:
            with open(state_path, encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            print(f"Error reading state file: {e}", file=sys.stderr)
            sys.exit(1)
    return {"grammar_points": {}}


def main():
    parser = argparse.ArgumentParser(
        description="SRS load control — place review dates to prevent pile-ups"
    )
    parser.add_argument(
        "--state",
        default=".cowork/progress/grammar-state.json",
        help="Path to grammar-state.json",
    )
    parser.add_argument(
        "--today",
        default=None,
        help="Override today's date (ISO YYYY-MM-DD format)",
    )
    parser.add_argument(
        "--rules",
        default=".cowork/progress/load-control-rules.json",
        help="Path to load-control-rules.json (default: .cowork/progress/load-control-rules.json; "
             "a relative path missing at CWD is resolved against the vault root)",
    )
    parser.add_argument(
        "--vault-root",
        default=None,
        help="Vault root for resolving lesson_file (default: parent of the .cowork/ dir containing --state)",
    )
    parser.add_argument(
        "--respread-overdue",
        action="store_true",
        help="Spread every overdue entry from tomorrow onward (no stdin)",
    )
    parser.add_argument(
        "--defer",
        action="store_true",
        help="Move the stdin JSON array of keys forward from tomorrow (SM-2 untouched)",
    )
    parser.add_argument(
        "--check-duplicates",
        action="store_true",
        help="Read-only duplicate audit (exit 0 clean, 2 duplicates found; no stdin)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="With --respread-overdue or --defer: print the result, write nothing",
    )
    args = parser.parse_args()

    modes = [args.respread_overdue, args.defer, args.check_duplicates]
    if sum(bool(m) for m in modes) > 1:
        print("Error: --respread-overdue, --defer and --check-duplicates are mutually exclusive",
              file=sys.stderr)
        sys.exit(1)
    if args.dry_run and not (args.respread_overdue or args.defer):
        print("Error: --dry-run is only valid with --respread-overdue or --defer", file=sys.stderr)
        sys.exit(1)

    state_path = Path(args.state)

    if args.check_duplicates:
        state_data = _read_state(state_path)
        groups = find_duplicates(state_data.get("grammar_points", {}))
        for line in format_duplicates(groups):
            print(line)
        sys.exit(2 if groups else 0)

    vault_root = (
        Path(args.vault_root) if args.vault_root else derive_vault_root(state_path)
    )
    config = load_rules(resolve_holidays_path(args.rules, vault_root, prefer_cwd=True))
    config.holidays = load_holidays(resolve_holidays_path(config.holidays_file, vault_root))
    config.vault_root = vault_root

    if args.today:
        try:
            today = date.fromisoformat(args.today)
        except ValueError:
            print(f"Error: invalid date format: {args.today}", file=sys.stderr)
            sys.exit(1)
    else:
        today = date.today()

    if args.respread_overdue:
        state_data = _read_state(state_path)
        grammar_points = state_data.get("grammar_points", {})
        try:
            moves, per_day = respread_overdue(grammar_points, today, config)
        except PlacementError as e:
            print(f"Error: {e}", file=sys.stderr)
            sys.exit(1)
        for line in format_respread(moves, per_day):
            print(line)
        if args.dry_run or not moves:
            sys.exit(0)
        for key, _, new, weight in moves:
            grammar_points[key]["next_review"] = new.isoformat()
            grammar_points[key]["placed_weight"] = weight
        state_data["grammar_points"] = grammar_points
        write_state(state_path, state_data)
        print(f"Written: {len(moves)} next_review value(s) updated.")
        sys.exit(0)

    # Read stdin
    try:
        raw = sys.stdin.read()
        if not raw.strip():
            print("Error: empty input on stdin", file=sys.stderr)
            sys.exit(1)
        topics = json.loads(raw)
        if not isinstance(topics, list):
            print("Error: input must be a JSON array", file=sys.stderr)
            sys.exit(1)
    except json.JSONDecodeError as e:
        print(f"Error: malformed JSON input: {e}", file=sys.stderr)
        sys.exit(1)

    if args.defer:
        if not all(isinstance(k, str) and k for k in topics):
            print("Error: --defer input must be a JSON array of key strings", file=sys.stderr)
            sys.exit(1)
        if not topics:
            print("Nothing to defer.")
            sys.exit(0)
        state_data = _read_state(state_path)
        grammar_points = state_data.get("grammar_points", {})
        try:
            moves = defer_keys(topics, grammar_points, today, config,
                               state_data.get("key_aliases") or {})
        except PlacementError as e:
            print(f"Error: {e}", file=sys.stderr)
            sys.exit(1)
        if not moves:
            print("Error: none of the given keys exist in the state — nothing written",
                  file=sys.stderr)
            sys.exit(1)
        for key, old, new, _ in moves:
            print(f"deferred {key}: {old or '-'} → {new.isoformat()}")
        if args.dry_run:
            sys.exit(0)
        for key, _, new, weight in moves:
            grammar_points[key]["next_review"] = new.isoformat()
            grammar_points[key]["placed_weight"] = weight
        state_data["grammar_points"] = grammar_points
        write_state(state_path, state_data)
        sys.exit(0)

    for i, topic in enumerate(topics):
        if not isinstance(topic, dict) or "key" not in topic:
            print(
                f"Error: topic at index {i} missing 'key' field",
                file=sys.stderr,
            )
            sys.exit(1)

    state_data = _read_state(state_path)
    grammar_points = state_data.get("grammar_points", {})

    try:
        validate_retires_pre(topics, grammar_points)
        validate_payload_aliases(topics, grammar_points, state_data.get("key_aliases") or {})
        results = place_topics(topics, grammar_points, today, config)
        summary_lines = merge_and_write(results, grammar_points, state_path, state_data, config)
    except (RetireError, PlacementError, DuplicateError, AliasError) as e:
        print(f"Error: {e} — nothing written", file=sys.stderr)
        sys.exit(1)

    for line in summary_lines:
        print(line)


if __name__ == "__main__":
    main()
