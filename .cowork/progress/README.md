# Progress — grammar practice state

This folder tracks spaced-repetition state for grammar practice. Written by
`lesson-grammar-practice`, `scheduled-grammar-practice` and `jlpt-mock` (via
`practice-grammar-srs` and `.cowork/scripts/load-control.py`), and by
`manage-holidays` (via `.cowork/scripts/holiday-cascade.py`).

## Files

- `grammar-state.json` — single source of truth for which entries are
  tracked, their current ease/interval, and when each is next due. Machine-only.
  No session log files are written; the state file is the only session output
  (plus a `.ics` calendar file at the vault root).
- `load-control-rules.json` — `DAILY_CAP`, `WEAK_CAP`, `BLOCKED_WEEKDAY`,
  `SEARCH_WINDOW` (legacy, unused), `holidays_file`.
- `holidays.json` — ISO dates on which no review is placed (like Saturdays).

## Contract for grammar-state.json

One entry per **use case** of a grammar point. A point with a single use case
has one entry under its topic key.

```
{
  "grammar_points": {
    "<lesson-code>::<slug>[::<use_case_id>]": {
      "lesson_file":     "<relative path to lesson or grammar-index/grammar/ file>",
      "grammar_header":  "<original Japanese heading>",
      "use_case_id":     "<slug of the numbered section label>",        // scoped entries only
      "use_case_label":  "<section heading without the N. prefix>",     // scoped entries only
      "anchor":          {"type": "h2-numbered", "text": "<label>"},   // scoped entries only
      "parent_id":       "<retired parent key>" | null,                 // children; null on legacy_split
      "legacy_split":    true,                                          // pre-existing hand-split groups only
      "also_lessons":    ["<lesson-code>", ...],                        // merged survivors; same-file lessons
      "last_reviewed":   "YYYY-MM-DD",
      "next_review":     "YYYY-MM-DD",
      "placed_weight":   <int>,                                         // weight used at last placement
      "interval_days":   <int>,
      "ease":            <float, default 2.5, floor 1.3>,
      "streak":          <int>,
      "total_reviews":   <int>,
      "last_score":      <1..4>,
      "score":           <1..4>,
      "weak_points":     [<short category strings, most recent 5>]
    }
  },
  "key_aliases": {
    "<old key>": "<target key>"        // merged-away, retired and would-be keys (see below)
  }
}
```

- **Identity fields** (`lesson_file`, `grammar_header`, `use_case_id`,
  `use_case_label`, `anchor`, `parent_id`) are written once at creation and
  never overwritten. `load-control.py` backfills one only when it is absent.
- **Entry kinds:** whole-topic (no `use_case_id`, no `legacy_split`; drilled
  with one exercise per use case and split lazily into children after its
  next review), scoped (`use_case_id` set; exactly 1 exercise), legacy
  hand-split (`legacy_split: true`; 1 exercise, never split).
- **`key_aliases`** (top level): any lookup by an old key resolves through it.
  Sources: the cross-lesson duplicate merge; `load-control.py` retirements
  (see **Alias rewrite on retire**); and the optional `"aliases"` list of a
  Step B input item. Skills never write it directly.
- **`also_lessons`**: a lesson listed here counts as covered by the entry.
  `load-control.py` copies it on new entries and unions it on existing ones
  (existing order kept, new codes appended).
- **`placed_weight`**: the entry weight `load-control.py` used when it last
  placed `next_review` — written by Step B placement, `--respread-overdue`,
  `--defer` and `holiday-cascade.py`. Entries not placed since the field was
  introduced do not have it. The TODAY flow compares it with the live weight
  and prints a drift line when they differ; the cap always uses the live
  weight.
- Skills pass per-session scores to persistence as `session_scores[<key>].score`
  (renamed from `min_score`).
- Full definitions: `.cowork/skills/practice-grammar/_practice-grammar-common.md`
  → **Grammar point ID**.

## SM-2 lite update rules

| Score | interval_days                                | ease                 | streak |
|-------|----------------------------------------------|----------------------|--------|
| 1     | reset to 1                                   | ease - 0.2 (min 1.3) | 0      |
| 2     | max(1, round(interval * 1.2))                | ease - 0.15 (min 1.3)| +1     |
| 3     | max(1, round(interval * ease))               | unchanged            | +1     |
| 4     | max(1, round(interval * ease * 1.3))         | ease + 0.15          | +1     |

First review (streak was 0 before): force `interval_days = 4` when the score
is 2–4; a score of 1 still resets to 1. This applies to every entry,
including split children at their later reviews; the only exemption is the
split itself, where children are scored on the parent's copied history.

`next_review` is never `last_reviewed + interval_days` directly: the candidate
date `today + max(1, interval_days)` is passed to `load-control.py`, which
moves it forward to the first day that is not a Saturday or holiday and has
room under the caps.

## Entry weight and caps

Caps are a **daily exercise budget for new placement**. Each entry has a weight (its exercise
count):

- 1 for scoped and legacy hand-split entries;
- for whole-topic entries, the number of numbered `## N. …` use-case sections
  in the linked `grammar-index/grammar/` file (minimum 1);
- 1 for entries whose `lesson_file` is not under `grammar-index/grammar/`.

A day accepts an entry only if `total + weight ≤ DAILY_CAP` (default 6)
and, for weak entries (`last_score` 1 or 2), `weak + weight ≤ WEAK_CAP`
(default 3). An entry heavier than the cap may take an otherwise empty day.
The forward search is unbounded, so new placement never exceeds a cap.

Caps apply only to new placement by load-control.py (`--defer` and
`--respread-overdue` included). Sessions drill everything due;
`holiday-cascade.py` shifts whole batches and ignores caps; days already
above the cap are left as they are (full for new placement).

`ics-export.py` (SUMMARY `N exercise(s)`) uses the same weights;
`holiday-cascade.py` writes them as `placed_weight` on shifted keys.

## load-control.py modes

All modes accept `--state`, `--rules`, `--today`, `--vault-root`. The vault
root defaults to the parent of the `.cowork/` directory containing `--state`.
A relative `holidays_file` (from the rules file) is resolved against the
vault root; a relative `--rules` path is tried at CWD first, then against
the vault root. So the scripts work from any working directory.

- **Normal (Step B)** — stdin: JSON array of session items. Places each on a
  date, writes `next_review` + `placed_weight`, creates new entries,
  backfills absent identity fields, unions `also_lessons`, writes per-item
  `"aliases"`, applies `"retires"`. Every check runs before the single
  write: exit 1 = nothing written. An input key's own old slot is not
  counted against its day.
- **`--respread-overdue [--dry-run]`** (no stdin) — re-places every entry
  with `next_review < today`, most overdue first (ties by key), from
  tomorrow onward under the caps. Changes only `next_review` and
  `placed_weight`; never SM-2 fields. `--dry-run` prints the per-day table
  and the last placement date and writes nothing. A **reusable recovery
  tool** after missed days; the scheduled skill offers it from its backlog
  warning (dry-run → confirm → write).
- **`--defer [--dry-run]`** — stdin: JSON array of keys, in priority order.
  Each key is resolved through `key_aliases`; an unknown key prints a stderr
  warning and is skipped; all keys unknown → exit 1. The given entries' own
  slots are excluded from the day counts, then each is placed from tomorrow
  onward (weak = `last_score` 1 or 2) under the caps, Saturdays and holidays.
  Writes only `next_review` and `placed_weight` — never `interval_days`,
  `ease`, `streak`, `total_reviews`, `last_score`, `last_reviewed`, `score`
  or `weak_points`. Prints `deferred <key>: <old> → <new>` per key.
  Used by the scheduled skill for TODAY-flow overflow (automatic, no prompt)
  and for entries skipped with a warning (container file, missing file,
  header not found / ambiguous).
- **`--check-duplicates`** (read-only, no stdin) — prints
  `DUPLICATE <lesson_file> [<use_case_id>|whole|whole/scoped mix]: key1, key2`
  per duplicate group. Exit 0 = clean, 2 = duplicates found. Run by both
  practice skills at session start (warning only, never blocking).

`--respread-overdue`, `--defer` and `--check-duplicates` are mutually
exclusive; `--dry-run` is valid only with the first two.

## Retire, aliases and the duplicate invariant

- **Retire** (`"retires": [<key>, …]` on an item): the retired key is
  deleted after the merge only if something survives it — its children
  (key prefix `<key>::` or `parent_id == <key>`), else other entries with
  the same `parent_id` (re-split of a child), else, for a `legacy_split`
  entry, other `legacy_split` entries with the same `lesson_file`. Otherwise
  `RetireError`, exit 1, nothing written.
- **Alias rewrite on retire:** every `key_aliases` value equal to a retired
  key R is rewritten — R has `parent_id` p → p (lookup then expands to p's
  children); R is a top-level parent with children → unchanged; R is legacy
  → the first input key (sorted) that retires R. R itself also gets an alias
  to that target when it has none (not for top-level parents). Each rewrite
  prints `alias <old> → <new>`.
- **Step B `"aliases"`:** an item may carry `"aliases": ["<old key>", …]`;
  each becomes `key_aliases[<old key>] = <item key>` in the same write.
  Refused (exit 1, nothing written) when the old key is a live key, an input
  key of the same call, or already aliased to a different target; the same
  target again is a no-op.
- **Duplicate invariant:** one (`lesson_file`, `use_case_id`) = one live
  entry, and a file never mixes a whole-topic entry with scoped entries.
  `load-control.py` refuses a **new** key (`DuplicateError`, exit 1,
  nothing written, the message names the conflicting key) when a live entry
  has the same `lesson_file` + `use_case_id`, when it would mix whole-topic
  and scoped entries of one file (either direction), when it collides with
  another new key of the same input, or when it is an alias source in
  `key_aliases`. Exempt: entries retired in the same call (split, re-split)
  and new `legacy_split` keys. Existing keys being re-scored are never
  checked.
- **Legacy exemption:** `legacy_split` groups may share a `lesson_file`.
  Current intentional groups: `ikoukei` ×3, `tara` ×3, `tsumori` ×2,
  `yotei` ×2 (all `UN4GL5`, unanchored). The anchored legacy groups
  (`joshi-mo`, `noru-oriru`, `deru`, `te-itadaku/kudasaru`) have distinct
  `use_case_id`s, so they satisfy the invariant anyway.
