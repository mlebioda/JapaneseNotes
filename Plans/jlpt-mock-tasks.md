# JLPT Mock — Tasks

## Setup
- [x] Create `JLPT-Mock/N4/sets/` and `JLPT-Mock/N4/results/`
- [x] Add `JLPT-Mock/` to `_config.yml` `exclude:` (requires user permission) — must happen before any set file is saved

## Skill files (new only — do NOT modify any existing practice-grammar skill)
- [x] Create `.cowork/skills/practice-grammar/_jlpt-mock-set-format.md` — frontmatter schema, 問題 sections, answer-key table (Q, 問題, answer, category, tests, mapped_ids), S1/S2 item counts, validation rules
- [x] Create `.cowork/skills/practice-grammar/jlpt-mock.md`:
  - [x] Trigger (jlpt mock / mock exam / create mock set / import mock set), no overlap with existing practice triggers
  - [x] Session choice prompt — S1 or S2, never both
  - [x] Set selection — unused sets derived from `results/`; named set / retake; offer create when none left
  - [x] Set creation sub-flow — original questions, self-verification, conservative mapping to grammar-state.json keys
  - [x] Import sub-flow — format pasted questions (text/screenshot) into schema, `source: user-import`
  - [x] Presentation — re-validate mapped_ids, whole session at once, time limit shown, answer key hidden, `1-3 2-1` answer format
  - [x] Grading — per-問題 + total score, % and "estimate only" pass indicator, wrong-answer explanations
  - [x] Summary — strong/weak points tagged mapped/not mapped + review recommendation (vocabulary/kanji/grammar/reading)
  - [x] "dispute Q<n>" handling — re-check, fix set file, regrade before self-eval
  - [x] Self-eval once per session, only mapped topics, suggested score from results, user confirms/overrides
  - [x] Persistence — early-review base rule, local SM-2 table (same values as srs), Step A field write (no new entries, no identity-field writes), Step B load-control.py (unchanged), ics-export.py session mode, results file
  - [x] Study mode — pick weak points; grammar = explanation + exercises (vault file if in state), vocabulary = definition + comparison + memory tips + exercises, kanji = memory tips (use `Caligraphy/Kanji/<kanji>.md` if present); never writes state; optional add-word-to-deck
  - [x] Early-exit rules and Never-touch list
- [x] Create `.claude/commands/jlpt-mock.md` slash command stub (mirrors `scheduled-grammar-practice.md`)
- [x] Update `.cowork/instructions.md` — skill list entry + `JLPT-Mock/` in directory map (requires user permission)

## Content
- [x] Generate `JLPT-Mock/N4/sets/N4-S1-set01.md` (28 Q) via creation flow and validate against format
- [x] Generate `JLPT-Mock/N4/sets/N4-S2-set01.md` (29 Q, original passages for 問題4–6) and validate

## Verification
- [x] Dry-run one S2 mock end-to-end with a test answer string — scratch replica (state copy + unchanged scripts), real grammar-state.json untouched
- [x] Hand-check early-review interval for one topic with `next_review` in the future
- [x] Confirm grammar-state.json diff touches only SM-2 fields of evaluated topics (no new keys, no identity changes)
- [x] Confirm .ics written and results file created in `JLPT-Mock/N4/results/` — verified in a scratch replica outside the vault (no real .ics / results file written, by instruction; first real run will create them)
- [x] Confirm `JLPT-Mock/` is excluded from the Jekyll build
- [x] Confirm no existing skill file was modified (git diff on `.cowork/skills/practice-grammar/` shows only the two new files)
