# Practice Grammar — Per-Use-Case SRS Entries — Tasks

Plan: `Plans/practice-grammar-per-use-case-srs-plan.md`

## Phase 1 — Scripts
- [x] Create `.cowork/scripts/use-cases.py` (`list`, `section --anchor`, exported `list_use_cases`/`resolve_section`/`slug`) + `test_use_cases.py`
- [x] `load-control.py`: extend new-entry whitelist (`use_case_id`, `use_case_label`, `anchor`, `parent_id`, `legacy_split`, `also_lessons`) + identity backfill-if-absent
- [x] `load-control.py`: `"retires"` support with safety refusals; exclude to-be-retired keys from day counts
- [x] `load-control.py`: `entry_weight` + weighted `build_day_counts`/`place_topics` (total and weak); `--vault-root`
- [x] `load-control.py`: remove over-cap fallback (unbounded forward search)
- [x] `load-control.py`: `--respread-overdue [--dry-run]` (only `next_review` changes, per-day preview)
- [x] `test_load_control.py`: tests for all of the above (incl. top-level `key_aliases` preserved)
- [x] `ics-export.py`: DESCRIPTION `header — use_case_label`, SUMMARY `N exercise(s)` (weighted), both modes + tests
- [x] `holiday-cascade.py`: weighted DAILY_CAP/WEAK_CAP, unbounded forward search, docstring update + tests
- [x] Create `.cowork/scripts/migrate-grammar-state.py` (duplicate merge → `key_aliases`/`also_lessons`; legacy hand-split → `legacy_split` + 1:1 anchor mapping; `--dry-run`) + `test_migrate_grammar_state.py`

## Phase 2 — practice-grammar skills
- [x] `_practice-grammar-common.md`: Definitions/Grammar point ID, scope-dispatch loaders, unresolved-anchor fallback + re-split, Q6 new-use-case warning, Q11 background context, exercise-count rules, Q12 sibling distractors
- [x] `practice-grammar-srs.md`: Step A, split/inherit algorithm (Q13) with retire + child-key ICS, single-use-case no-split, min-score rule narrowed, `min_score`→`score`, cap table wording
- [x] `scheduled-grammar-practice.md`: replace sub-groups rule (~L112-131), metadata generation per anchor, backlog warning, OVERDUE exercise prompt + group cut-off (Q4), batch split by group, minimal-pair fix, header/summary (Q7), `score` rename (~L293), edge cases
- [x] `lesson-grammar-practice.md`: extracted-file use-case source, Q1 scoring (topic default / per-use-case), re-run retire/inherit, persistence via load-control (Q2), `score` rename (~L94)
- [x] `practice-grammar-study-mode.md`: `user_answers` by entry key, sibling merge in `batch_topics`, scoped explanations
- [x] `jlpt-mock.md`: mapped_ids resolution (key → alias → children), Q8 label-matched child scoring, eval grouping by parent, scoped keys in set creation, never split/create
- [x] `_jlpt-mock-set-format.md`: accept child keys in validation

## Phase 3 — Other docs
- [x] `.cowork/skills/manage-holidays.md`: labels in listings (~L77, ~L100), cap-aware cascade note
- [x] `.cowork/progress/README.md`: remove stale refs, fix first-review rule, new schema + weighting
- [x] `.cowork/instructions.md`: update lesson/scheduled practice descriptions
- [ ] `lesson-coverage-table.md`: note `also_lessons` in "Covered" definition (on next refresh only)
- [x] Verify `.claude/commands/practice-grammar/*.md` stubs still accurate (no new stub needed)

## Phase 4 — Cleanup and data operations (each needs user permission)
- [x] Delete vault-root `practice-grammar.md` (approved; reconfirm at execution) — done in 23f104c
- [x] Ask permission → git commit WIP snapshot of `grammar-state.json` — done with the migration commit 99365c4
- [x] Run `migrate-grammar-state.py --dry-run` → show user → run → commit (with permission) — 99365c4; manual anchor linking of remaining legacy entries in d97161e
- [x] Run `load-control.py --respread-overdue --dry-run` → show per-day table + final date → user confirms → run → commit (with permission) — 84f0818
- [x] Run all script test suites; spot-check one scheduled session (TODAY) for exercise count ≤ DAILY_CAP — verified 2026-12-07 during the follow-up: 217 tests pass; read-only weighted-load check of the real state shows today = 8 exercises (7 entries), 0 overdue, no future day above 10 (no live session was run)
