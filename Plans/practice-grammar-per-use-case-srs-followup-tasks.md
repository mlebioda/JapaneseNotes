# Per-use-case SRS — follow-up fixes — Tasks

Plan: `Plans/practice-grammar-per-use-case-srs-followup-plan.md`. Test command: `cd .cowork/scripts && python3 -m unittest test_*.py`.

## Phase 1 — Scripts + tests
- [x] (1) `load-control.py`: `retire_survivors()`, which accepts parent_id siblings and legacy same-`lesson_file` siblings; tests a/b/c
- [x] (2) `load-control.py`: rewrite `key_aliases` values pointing at retired keys (child → parent_id; top-level parent unchanged; legacy → first new key) and add alias for retired key; tests
- [x] (3) `load-control.py:421`: exclude input keys from day counts; test
- [x] (4) Store `placed_weight` on placement (Step B, respread, holiday-cascade); update all `place_topics` unpackers; tests
- [x] (5) New `--defer` mode (stdin keys, alias-aware, next_review + placed_weight only, `--dry-run`); fix `--dry-run` guard; tests
- [x] (6) `ics-export.py` `load_session_entries`: resolve aliases, stderr warning per missing key; docstring; tests
- [x] (7) Resolve `holidays_file` against vault root in `load-control.py` and `holiday-cascade.py`; tests
- [x] (7b) `use-cases.py`: `is_pure_container()` + `container` subcommand; Sub-topics section ignored by use-case counting; tests incl. teineigo-like fixture
- [x] (7c) Step B payload: per-item `"aliases"` list → `key_aliases` in the same atomic write; validation (live key / input key / conflicting alias refused); tests
- [x] (7d) Duplicate guard in `merge_and_write` (`check_new_entry_conflicts`, `DuplicateError` → exit 1): same file + use_case, whole/scoped mix, alias-source key; exemptions retired-in-call + legacy; tests
- [x] (7e) `--check-duplicates` read-only audit (exit 0 clean / 2 dupes, legacy-only groups ignored); tests on current-like fixture; run once read-only on the real state and report
- [x] (13-prep) Check whether `merge_and_write` can union `also_lessons` on existing entries; if not, add it and a test
- [x] (8) Run all suites; all green

## Phase 2 — Skills
- [x] (9) `scheduled-grammar-practice.md` TODAY flow: live weights, drift lines, cap cut-off, auto `--defer` of leftovers
- [x] (9b) `_practice-grammar-common.md:50-53, 204-219` (+ `scheduled-grammar-practice.md:107`): container guard skips only pure containers; drillable files exclude `## Sub-topics` from `body_text`
- [x] (10) `scheduled-grammar-practice.md`: warned-skip entries → `--defer`, excluded from counts/backlog/cap; amend :94; :188 teineigo example stays valid (add Sub-topics-excluded note)
- [x] (11) `scheduled-grammar-practice.md:42`: backlog warning offers `--respread-overdue` (dry-run → confirm → run)
- [x] (12) `jlpt-mock.md:159-164` + `_jlpt-mock-set-format.md:206-211`: alias first, then retired-parent resolution with Q8 rule; worked example
- [x] (13) `lesson-grammar-practice.md:67-72`: add `same-file` row before `new` (score existing, append `also_lessons`, alias via Step B item `aliases`, never written by the skill directly)
- [x] (13b) Both practice skills: run `--check-duplicates` at session start, warn (don't block) on exit 2; document `DuplicateError` and alias-validation exit-1 recovery in `practice-grammar-srs.md`
- [x] (14) `_practice-grammar-common.md:88-103, 157-166`: sibling-group definition (parent_id or legacy same lesson_file); legacy new-child key `<lesson-code>::<file-stem>::<use_case_id>`; no `null::` keys
- [x] (15) `practice-grammar-srs.md:67`: delete permanent split-child exemption; verify jlpt-mock :356, :395 consistent
- [x] (16) `practice-grammar-srs.md:134`: Step A/B recovery text (re-run Step B only; git restore only with permission)

## Phase 3 — Docs and plans
- [x] (17) Original plan: add "Accepted deviations" (finding 6 auto-split)
- [x] (18) Original tasks file: tick Phase 4 boxes with refs 23f104c / 99365c4 / 84f0818 / d97161e
- [x] (19) `.cowork/progress/README.md`: `--respread-overdue` as recovery tool, `--defer`, `placed_weight`, alias-rewrite-on-retire, Step B `aliases` field, duplicate invariant + legacy exemption, `--check-duplicates`
- [x] (20) Confirm `.cowork/instructions.md` needs no change; confirm `.claude/commands/practice-grammar/*` stubs unaffected (no new skill → no new stub)

## Phase 4 — Verification (no user gate; option C chosen)
- [x] (21) Read-only: `use-cases.py container` on `grammar-index/grammar/teineigo-polite-expressions.md` → `false`; weight as expected; entry not skipped under the new guard; `grammar-state.json` unchanged
