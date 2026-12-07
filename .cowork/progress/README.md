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
      "also_lessons":    ["<lesson-code>", ...],                        // merged duplicate survivors only
      "last_reviewed":   "YYYY-MM-DD",
      "next_review":     "YYYY-MM-DD",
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
    "<old key>": "<survivor key>"      // keys removed by the cross-lesson duplicate merge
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
- **`also_lessons`**: a lesson listed here counts as covered by the entry.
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
is 2–4; a score of 1 still resets to 1. Children created by a split inherit
the parent's history and never get this rule.

`next_review` is never `last_reviewed + interval_days` directly: the candidate
date `today + max(1, interval_days)` is passed to `load-control.py`, which
moves it forward to the first day that is not a Saturday or holiday and has
room under the caps.

## Entry weight and caps

Caps are a **daily exercise budget**. Each entry has a weight (its exercise
count):

- 1 for scoped and legacy hand-split entries;
- for whole-topic entries, the number of numbered `## N. …` use-case sections
  in the linked `grammar-index/grammar/` file (minimum 1);
- 1 for entries whose `lesson_file` is not under `grammar-index/grammar/`.

A day accepts an entry only if `total + weight ≤ DAILY_CAP` (default 10)
and, for weak entries (`last_score` 1 or 2), `weak + weight ≤ WEAK_CAP`
(default 4). An entry heavier than the cap may take an otherwise empty day.
The forward search is unbounded, so caps are never exceeded.
`holiday-cascade.py` and `ics-export.py` (SUMMARY `N exercise(s)`) use the
same weights. `load-control.py --respread-overdue [--dry-run]` is the
one-time backlog spread that re-places every overdue entry under these caps,
changing only `next_review`.
