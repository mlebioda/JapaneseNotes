# Practice-grammar caps 6/3 (new scheduling only)

## Goal
Lower the SRS load caps to DAILY_CAP=6 / WEAK_CAP=3, applied ONLY when new dates are chosen (load-control.py placement after a review, lesson-grammar-practice, jlpt-mock, and the user-invoked `--defer` / `--respread-overdue` tools). A practice session drills exactly what `grammar-state.json` schedules for that day — no session cap, nothing cut, nothing auto-deferred. Holiday cascades move existing review batches whole (shift-only), never split them for caps. The current `grammar-state.json` is not rescheduled.

All decisions below were approved by the user in chat — implement directly, no re-asking (except the optional instructions.md edit in step 7, which needs a yes/no).

Base: build on the CURRENT working tree. The follow-up work from `Plans/practice-grammar-per-use-case-srs-followup-plan.md` is implemented but uncommitted — do not revert or reapply it. No git commands.

## Approach
- Caps stay weighted by exercises (whole-topic unsplit entry = its use-case count; scoped/legacy = 1). Unchanged.
- `load-control.py` placement already does "total + weight ≤ cap, weak + weight ≤ WEAK_CAP" with existing days counted as-is (an existing day at 7 is simply full; nothing is evicted). Only the rules file changes; verify, don't rewrite.
- Days already above 6 (e.g. from the old 10/4 schedule) stay as they are. New weak items may land after the currently full period (~2027-01-12) — accepted by the user.
- The TODAY session cut-off + auto-defer is removed (it was a cap rule applied to existing schedule). Skip-and-defer for undrillable entries stays (not a cap rule).
- holiday-cascade.py goes back to shift-only FIFO: each original day's batch moves whole to the next unblocked day, one batch per day, no cap checks.

## Steps

1. **Rules file** — `.cowork/progress/load-control-rules.json`: `"DAILY_CAP": 10 → 6`, `"WEAK_CAP": 4 → 3`. Nothing else.

2. **load-control.py verification + fallback constants** — `.cowork/scripts/load-control.py`
   - Read `day_fits` (~L388) and `find_placement_date` (~L403): confirm `total + weight ≤ daily_cap` and, for weak, `weak + weight ≤ weak_cap`; existing over-cap days fail `day_fits` (treated as full); no code path evicts or moves existing entries during placement. The "weight > cap may take an empty day" exception stays. Report findings; no logic change expected.
   - Check `--defer` and `--respread-overdue` use the same `day_fits` with the loaded config (they are user-invoked new scheduling → 6/3 is correct).
   - Module-level fallbacks (~L221 `DAILY_CAP = 10`, `WEAK_CAP = 4`) and `Config()` dataclass defaults: update to 6 / 3 so the "rules file missing" fallback matches the source of truth. Update the comments accordingly.
   - Tests: `test_load_control.py` uses `lc.DAILY_CAP` dynamically in most places (fine after the change). Re-check any test that hard-codes 10/4 expectations or relies on `Config()` defaults equalling 10/4 (e.g. the partial-rules test ~L497, fixture at ~L1231 writing `{"DAILY_CAP": 10, "WEAK_CAP": 4, ...}` — keep explicit fixture values; they are independent of the real rules file). Fix only assertions that pinned the old defaults. No test may read the real `.cowork/progress/load-control-rules.json`.

3. **scheduled-grammar-practice.md TODAY flow** — `.cowork/skills/practice-grammar/scheduled-grammar-practice.md` (~L64-75)
   - Rename step 4 "Live weights and cap." → "Live weights."
   - Keep 4.1 (compute live weights) and 4.2 (drift line `<grammar_header>: placed as <placed_weight>, now <live> use cases`) — informational only.
   - Delete 4.3 (live total vs DAILY_CAP), 4.4 (cut-off), 4.5 (auto-`--defer` of leftover groups, "Today's load is X exercises (cap …) — deferring N grammar points.") and the sentence "This guarantees today's session has at most `DAILY_CAP` exercises …".
   - Add one sentence: "The session drills every entry due today, regardless of DAILY_CAP — caps apply only when new dates are placed (load-control.py), never to the size of a session."
   - ~L51 (skip-and-defer bullet): drop "and the cap" from "excluded from … every exercise total and the cap".
   - ~L120 (counts paragraph): remove "minus entries deferred by the TODAY cap".
   - Keep: skip-and-defer for undrillable entries, backlog warning (formula `DAILY_CAP × 5`; update the inline "default 10" to "default 6" → threshold now 30), OVERDUE step 6 "How many exercises? (suggested: <DAILY_CAP>)" and step-7 cut-off (user choice — fine).
   - Grep the file afterwards for any remaining `DAILY_CAP` mention tied to the TODAY session and remove it.

4. **Shared practice docs**
   - `.cowork/skills/practice-grammar/practice-grammar-srs.md` cap table (~L39-40): `DAILY_CAP | 6`, `WEAK_CAP | 3`; add a note under the table: "Caps apply only to new placement (load-control.py after a review, lesson practice, jlpt-mock, `--defer`, `--respread-overdue`). They never limit a session, and existing scheduled days are never re-balanced when caps change — a day already above the cap is just full."
   - `.cowork/skills/practice-grammar/_practice-grammar-common.md`: grep for `DAILY_CAP`, `cap`, "at most" — remove/adjust any claim that a session is capped. If none exists, no edit.
   - `.cowork/skills/practice-grammar/lesson-grammar-practice.md` ~L157 ("so DAILY_CAP / WEAK_CAP apply") — correct as-is (new placement); leave unchanged.
   - jlpt-mock skill: grep for cap wording; it is new placement → leave unless it states numbers 10/4 (then update to 6/3).

5. **holiday-cascade.py → shift-only** — `.cowork/scripts/holiday-cascade.py`
   - Algorithm step 3b: if D is not blocked and the queue is non-empty, pop the FRONT batch and assign ALL its keys to D. No `day_fits` call, no partial batches. One batch per unblocked day.
   - Remove the `day_fits` import/usage (keep `load_holidays`, `load_rules`, `is_blocked`, `entry_weight`, `derive_vault_root` as still needed). `load_rules` remains for `BLOCKED_WEEKDAY`/`holidays_file`.
   - Keep: `placed_weight` write for shifted keys (= `entry_weight`, harmless), vault-root resolution of `holidays_file`, 365-day safety guard, `--dry-run`, only `next_review` (+`placed_weight`) changed.
   - Docstring: replace the "cap-aware (weighted)" section and the Q9 note with: "Shift-only by design: moving existing reviews off a holiday is not new scheduling, so DAILY_CAP/WEAK_CAP are not applied. Each original day's batch moves whole to the next unblocked day; a batch is never split, even if it exceeds a cap. (Reverts the cap-aware sweep from Plans/practice-grammar-per-use-case-srs-plan.md Q9; see Plans/practice-grammar-caps-6-3-plan.md.)" Note that a landing day may exceed caps because existing content is not merged/rebalanced — with one batch per day and every on/after-sweep_start day's content itself queued, each day ends up with exactly one original batch.

6. **holiday-cascade tests** — `.cowork/scripts/test_holiday_cascade.py`
   - `TestCapAwareCascade` (~L544): remove `test_never_creates_over_cap_day`, `test_oversized_batch_split_across_days`, `test_weak_cap_respected`. Replace with class `TestShiftOnlyIgnoresCaps`:
     - `test_batch_never_split_even_if_over_cap` — a holiday day holding a batch of weight > DAILY_CAP (and weak > WEAK_CAP) moves whole to the next unblocked day.
     - `test_cap_change_does_not_reshuffle_future_days` — with rules DAILY_CAP=6/WEAK_CAP=3 and a future day (after the holiday) already at 7+, a cascade leaves that day's content together (it only moves as a whole batch if pushed by the queue; with no collision upstream it is untouched); also a run with no collisions is a no-op even when days are over cap.
   - Tests write their own rules fixture (temp file) — never the real rules file. Keep existing `TestBatchAtomicity`, FIFO, Saturday, vault-root and safety tests; adjust any that assumed splitting.

7. **Docs**
   - `.cowork/progress/README.md` (~L107-112): "default 10" → "default 6", "default 4" → "default 3"; add: "Caps apply only to new placement by load-control.py (`--defer` and `--respread-overdue` included). Sessions drill everything due; `holiday-cascade.py` shifts whole batches and ignores caps; days already above the cap are left as they are (full for new placement)." Replace "`holiday-cascade.py` … use the same weights" so it only says `ics-export.py` uses the weights (and cascade writes `placed_weight`).
   - `.cowork/skills/manage-holidays.md` L31 table row: "cap-aware (weighted DAILY_CAP / WEAK_CAP, unbounded forward)" → "shift-only: each day's batch moves whole to the next unblocked day, never split, caps not applied". L97 paragraph: replace the cap-aware sentences with the shift-only description (one batch per unblocked day, a batch is never split, may exceed caps; caps are only for new scheduling).
   - `.cowork/instructions.md` L93: current text "`DAILY_CAP`/`WEAK_CAP` are a daily exercise budget (entry weight = exercise count)" does NOT explicitly claim a session cap → default: no change. Optional exact edit, apply only if the user says yes when asked: replace with "`DAILY_CAP`/`WEAK_CAP` cap new scheduling only (entry weight = exercise count); a session drills everything due that day."

8. **Verification (state read-only)**
   - `md5sum .cowork/progress/grammar-state.json` before and after all steps — must match.
   - `cd .cowork/scripts && python3 -m unittest test_*.py` — all pass (pytest not installed).
   - Placement demo on a scratch copy (scratchpad dir, never the real state): copy grammar-state.json + rules + holidays, point `--rules`/paths at the copies (or call `find_placement_date` via importlib with a config of 6/3) and show a new entry skips days with total ≥ 6 and a weak entry skips days where weak + 1 > 3; print the chosen date and the skipped days' counts.
   - Holiday cascade demo on a scratch copy: add a holiday on a day with a batch > 6, run `holiday-cascade.py --dry-run` (or on the scratch copy) and show the batch moves whole to the next unblocked day, every day receives exactly one original batch, none split.
   - Grep `.cowork/` for `10 |`, "default 10", "at most `DAILY_CAP`", "cap-aware" to catch stale wording.

## Risks
- Lowering caps pushes new weak items far out (past ~2027-01-12) while days already hold 7–10 from the old schedule — accepted by the user.
- Removing TODAY auto-defer means heavy days (up to 10+) are drilled in full — intended.
- Shift-only cascade can create over-cap days after a holiday — intended (existing reviews, not new scheduling).
- Test fixtures must stay independent of the real rules file, or the 10→6 change will break unrelated tests.
- No lesson files, `TARGET DECK`, `# Summary` or `<!--ID:-->` lines are touched. `grammar-state.json` must not be written.
- Working tree contains uncommitted follow-up work — do not run git; the user commits.
