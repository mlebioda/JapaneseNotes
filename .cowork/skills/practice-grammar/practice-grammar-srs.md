---
name: practice-grammar-srs
description: >
  Sub-skill for practice-grammar. Handles SM-2 state persistence (per-use-case
  entries, lazy split of whole-topic entries with retire/inherit) and .ics
  calendar file generation. Loaded once at session end (or on "stop" early exit).
  Study Mode exercises are excluded — only self-evaluation scores from main batch exercises.
---

# Practice Grammar — Persistence and Calendar Sync

Entry kinds, key scheme, identity fields, `legacy_split`, `also_lessons` and
`key_aliases` are defined in `_practice-grammar-common.md` → **Grammar point
ID**. This file uses those terms without redefining them.

## Context required (passed by lesson-grammar-practice.md or scheduled-grammar-practice.md via _practice-grammar-common.md)

- `session_scores`: dict keyed by **entry key** →
    `{score, weak_points[], grammar_header, lesson_file}` plus, when present:
    - `use_case_id`, `use_case_label`, `anchor`, `parent_id` — identity fields for an entry that does not exist yet (new child)
    - `use_case_scores`: `{<use_case_id>: {score, weak_points[], use_case_label, anchor}}` — only for a whole-topic entry with 2 or more use cases (triggers the **Split algorithm**)
    - `exercise_scores`: list of per-exercise scores — only when an entry got more than 1 exercise and is not split
- `session_grammar_ids`: ordered list of entry keys practiced this session
- `today`: ISO date (YYYY-MM-DD)
- `scope`: "lesson" | "TODAY" | "OVERDUE" — every scope uses the same two-step write (Step A, then `load-control.py` in Step B). The lesson scope no longer writes `next_review` directly (Q2), so caps apply to it too.

---

## Persistence

**Batch sessions:** accumulate all self-scores and weak_points across batches in memory during the session. Write grammar-state.json once — after the last batch completes, or immediately when the user types "stop". Only entries with collected self-scores are written; entries in batches never started are not written. Study Mode exercises are excluded from grammar-state.json — only self-evaluation scores from the main session exercises are written.

### Load control constants

Constants are defined in `.cowork/progress/load-control-rules.json` (single source of truth). The Python script reads this file at startup. Current defaults:

| Constant | Default | Meaning |
|---|---|---|
| DAILY_CAP | 6 | Max entries on any single day (≈ exercises; whole-topic legacy entries weigh their use-case count) |
| WEAK_CAP | 3 | Max entries with evaluation score 1 or 2 on any single day (same weighting) |
| BLOCKED_WEEKDAY | 5 (Saturday) | No reviews placed on this weekday (Monday=0) |
| SEARCH_WINDOW | 30 | Legacy key, unused — the placement search runs forward with no limit and never exceeds a cap |
| holidays_file | .cowork/progress/holidays.json | Path to holiday dates list |

Additionally, dates listed in the holidays file are blocked identically to Saturdays.

Caps apply only to new placement (load-control.py after a review, lesson practice, jlpt-mock, `--defer`, `--respread-overdue`). They never limit a session, and existing scheduled days are never re-balanced when caps change — a day already above the cap is just full.

### SM-2 update (per entry)

Read the file (create with `{"grammar_points": {}}` if missing). For each entry key in `session_scores`:

- **Score used:**
  - Entry got exactly 1 exercise → that exercise's score.
  - Entry got more than 1 exercise and is **not** split (`exercise_scores` present; in practice almost never) → the **minimum** of `exercise_scores`.
  - Merged minimal-pair exercise (one exercise covering two entries) → the single score applies to **both** entries.
  - Whole-topic entry with `use_case_scores` → do not score the parent; follow the **Split algorithm** below.
- If no prior entry: create one with defaults — `interval_days: 1`, `ease: 2.5`, `streak: 0`, `total_reviews: 0`, plus the identity fields from `session_scores`.
- Identity fields (`lesson_file`, `grammar_header`, `use_case_id`, `use_case_label`, `anchor`, `parent_id`) are written **only** when the entry is created. For an existing entry they are left untouched, regardless of what `session_scores` supplies.
- Apply the algorithm based on the score:

| Score | interval_days update                         | ease update        | streak          |
|-------|----------------------------------------------|--------------------|-----------------|
| 1     | reset to 1                                   | `ease - 0.2` (min 1.3) | reset to 0  |
| 2     | `max(1, round(interval * 1.2))`              | `ease - 0.15` (min 1.3) | +1          |
| 3     | `max(1, round(interval * ease))`             | unchanged          | +1              |
| 4     | `max(1, round(interval * ease * 1.3))`       | `ease + 0.15`      | +1              |

- **First-review rule:** if the entry's `streak` was 0 before this review, force `interval_days = 4` (score ≥ 2 only; a score-1 first review still resets to 1 per the table). This applies to every entry, split children included. The only exemption is the split itself (**Split algorithm** step 2), where children are scored on the parent's copied history.
- Set `last_reviewed = today`, `last_score = score`, `score = score`, `total_reviews += 1`.
- Merge weak_points: union with existing `weak_points`, deduped, keep most recent 5.
- Never compute `next_review` here — `load-control.py` places it (Step B).

### Split algorithm (Q13) — whole-topic entry with 2 or more use cases

Applies when a whole-topic entry (no `use_case_id`, no `legacy_split`) was drilled with one exercise per use case and `use-cases.py list` returned 2 or more use cases. A whole-topic entry with a single use case is **never** split — it is scored as a normal entry and stays as it is.

1. **Collect** one score (and its weak_points) per use case — `use_case_scores`.
2. **Build each child** (one per use case, key `<parent_key>::<use_case_id>`):
   - Copy from the parent: `ease`, `interval_days`, `streak`, `total_reviews`, `weak_points`, `lesson_file`, `grammar_header`.
   - Set `parent_id = <parent_key>`, `use_case_id`, `use_case_label`, `anchor` (from the `list` output).
   - Apply the child's own score with the SM-2 table above (no first-review rule at the split itself — at later reviews the rule applies normally), then set `last_reviewed`, `last_score`, `score`, `total_reviews += 1`, and merge the child's weak_points into the copied list (dedupe, keep most recent 5).
3. **Write** the children together with the session's other entries in the single Step B `load-control.py` call. Children are **not** written in Step A — they are new keys, so `load-control.py` creates them from the payload (all fields below are copied for new entries). The **first** child element carries `"retires": ["<parent_key>"]`. `load-control.py` then deletes the parent only if at least one child is present after the merge; otherwise it refuses with exit 1 and writes nothing (report the error, no `.ics`; follow **Recovery after exit 1** in Step B).
4. **Calendar:** pass the **child** keys (never the retired parent key) to `ics-export.py --mode session`.

The same mechanism (children + `"retires"`) is used for the re-split offer after an unresolved anchor (`_practice-grammar-common.md` → **Scope dispatch**) and for split-on-re-run in `lesson-grammar-practice.md`.

### Step A — Write SM-2 fields of existing entries

Read `grammar-state.json` (create with `{"grammar_points": {}}` if missing). For each **existing** entry practiced this session (not split parents, not new keys), update only the computed SM-2 fields: `interval_days`, `ease`, `streak`, `total_reviews`, `weak_points`, `last_reviewed`, `last_score`, `score`. Never change identity fields here. Do NOT compute or write `next_review`. Write the file (pretty-printed, 2-space indent). If no existing entry was practiced, skip Step A.

### Step B — Pipe the session's entries to load-control.py

Build one JSON array element per entry to place:

- **Existing entry** (updated in Step A) — minimal element:

```json
{"key": "<entry_key>", "lesson_file": "<lesson_file>", "grammar_header": "<grammar_header>", "interval_days": <computed_interval>, "score": <score>}
```

- **New entry** (split child, first drill of a new point, or new child from a Q6 confirmation) — full element; `load-control.py` copies every field below because the key is new:

```json
{
  "key": "UN4GL7::wo::object-marker",
  "lesson_file": "grammar-index/grammar/wo.md",
  "grammar_header": "を particle",
  "use_case_id": "object-marker",
  "use_case_label": "Object marker",
  "anchor": {"type": "h2-numbered", "text": "Object marker"},
  "parent_id": "UN4GL7::wo",
  "last_reviewed": "<today>",
  "interval_days": 12,
  "ease": 2.5,
  "streak": 3,
  "total_reviews": 4,
  "last_score": 3,
  "score": 3,
  "weak_points": [],
  "retires": ["UN4GL7::wo"]
}
```

  Omit `use_case_id`/`use_case_label`/`anchor`/`parent_id` for a new single-use-case point. `"retires"` appears only on the first child of a split.

- **Optional item fields** (any element):
  - `"also_lessons": ["<lesson-code>", …]` — on an existing entry `load-control.py` appends the codes that are not there yet (union, existing order kept); on a new entry it is copied. Used by `lesson-grammar-practice.md`'s `same-file` row.
  - `"aliases": ["<old key>", …]` — each listed key becomes `key_aliases[<old key>] = <this element's key>` in the same write as the merge. Refused (exit 1, nothing written) if an old key is a live key in `grammar_points`, an input key of the same call, or already aliased to a different target; already aliased to the same target is a no-op. Must be a list of non-empty strings. The skill never writes `key_aliases` itself.

Run:

```bash
echo '<json_array>' | python3 .cowork/scripts/load-control.py \
  --state .cowork/progress/grammar-state.json \
  --rules .cowork/progress/load-control-rules.json \
  --today <today_ISO>
```

The script places every element on a date (weighted DAILY_CAP / WEAK_CAP, Saturdays and holidays skipped, unbounded forward search), writes `next_review` and `placed_weight`, creates new entries, backfills absent identity fields on existing entries, unions `also_lessons`, writes `"aliases"`, and applies `"retires"` (rewriting `key_aliases` values that point at a retired key). Step A must complete (file written and closed) before Step B runs. The script prints one placement line per key, `alias <old> → <new>` per alias written or rewritten, and `retired <key> → <n> children` per retired key — use them in the session output.

**Exit 1 causes** (Step B wrote nothing in every case; the reason is on stderr):

- `RetireError` — a retired key is an input key, is missing, or has no surviving child/sibling after the merge.
- `DuplicateError` — a **new** key would duplicate a live entry: same `lesson_file` and `use_case_id`, a whole-topic entry next to scoped entries of the same file (either direction), or the new key is an alias source in `key_aliases`. The message names the conflicting existing key. Exempt: entries retired in the same call (split, re-split) and new `legacy_split` keys. Existing keys being re-scored never trigger it.
- Alias validation — an `"aliases"` entry is malformed, is a live key or input key, or conflicts with an existing alias.
- Placement failure, malformed input.

**Recovery after exit 1:**

1. Step A's SM-2 updates are already on disk; only `next_review` is stale (still the old date). Nothing from Step B is on disk.
2. Print the stderr message. Fix the input (e.g. for `DuplicateError` re-classify the point onto the named existing entry; for an alias error drop or correct the alias) and re-run **Step B only**, with the same topic JSON apart from the fix. Never re-run Step A — that would apply SM-2 a second time.
3. Do not write the `.ics` until Step B succeeds.
4. If the session must be abandoned instead: ask the user for permission, then run `git restore .cowork/progress/grammar-state.json`. Warn first that this also discards any other uncommitted changes to the state file.

Keep JSON pretty-printed with 2-space indent so diffs are readable.

No transcript file is written — the state JSON is the only output of a session.

---

## Calendar sync

**Batch sessions:** write the .ics file once, immediately after grammar-state.json is written — whether the session completed normally or the user typed "stop". Only entries with collected self-scores are included.

After every session, write a new timestamped file `japanese-grammar-review-<YYYYMMDDTHHMMSS>.ics` at the vault root. Each session file is self-contained — only the entries practiced this session are included. The user imports the new file after each session; old files are left untouched and do not need to be deleted. This is the only file Claude writes outside `.cowork/progress/`.

**Only include entries practiced in the current session** — not everything in the JSON. After a split, include the **child** keys, never the retired parent key (the script resolves `key_aliases`, then skips a still-missing key with `Warning: key not found in state: <key>` on stderr, so a retired parent key would produce an empty calendar).

Rules (implemented by `ics-export.py`):
- One VEVENT per date (all-day, `DTSTART;VALUE=DATE:YYYYMMDD`, no time zone).
- SUMMARY: `Japanese Grammar Review — N exercise(s)` where N = sum of entry weights (`load-control.py` `entry_weight`), rendered `1 exercise` / `N exercises`.
- DESCRIPTION: one line per entry — `<grammar_header> — <use_case_label>`, or `grammar_header` alone when there is no label.
- PRODID: `-//Japanese Grammar Review//EN`

Run the following shell command (substitute `SESSION_IDS_JSON_ARRAY` with the JSON array of entry keys written this session, child keys after a split). Use `datetime.now().strftime("%Y%m%dT%H%M%S")` for `SESSION_TS` to avoid same-day filename collisions:

```bash
echo '<SESSION_IDS_JSON_ARRAY>' | python3 .cowork/scripts/ics-export.py \
  --mode session \
  --state .cowork/progress/grammar-state.json \
  --output "<VAULT_ROOT>/japanese-grammar-review-<SESSION_TS>.ics"
```

Note: `--today` is not passed in session mode (it is ignored -- session mode exports all requested keys regardless of date). The script prints a summary to stdout (e.g. `Written N event(s) to <path>`) -- use it in the session output.

After running, print a one-line confirmation: `Calendar updated — N event(s) written to japanese-grammar-review-<timestamp>.ics`.

---

## Never touch

- Lesson files under `JPLessons/` (read-only — never write)
- `<!--ID: -->` lines anywhere
- `TARGET DECK` lines
- Do not run `git push` or any remote git operation
