# Practice Grammar — Per-Use-Case SRS Entries (burnout fix)

**Date:** 2026-12-07
**Source:** REVIEWER_BRIEF (reviewer analysis) + user decisions Q1–Q13, backlog spread, deletion of vault-root `practice-grammar.md` (all confirmed by user)
**Status:** ready for implementation

> **Supersedes** the decision "SM-2 tracking stays one score per grammar point, not per use case" in `Plans/practice-grammar-exercise-quality-plan.md` (L19) and the "no upper cap on exercises per grammar point" rule. From this plan on, each use case of a grammar point has its own `grammar-state.json` entry with its own SM-2 state and `next_review`.

## Goal

Scheduled sessions of ~7 topics currently produce ~20 exercises: exercise generation is "one exercise per use case, no maximum", while `DAILY_CAP` (10) / `WEAK_CAP` (4) count *topics*, not exercises. The result is burnout. This plan makes each use case its own SRS entry, so one entry ≈ one exercise and `DAILY_CAP=10` / `WEAK_CAP=4` become a real per-day exercise budget. It also spreads the current backlog (239 due, 232 overdue, about 296 exercises) over future days, so daily use is never overwhelming.

## Approach

- **Entry model.** Child key = `<parent_key>::<use_case_id>`. New write-once identity fields: `use_case_id`, `use_case_label`, `anchor {type, text}`, `parent_id`. Points with one use case keep one entry under their existing key and have no `use_case_id`.
- **Deterministic use-case extraction.** A new helper, `.cowork/scripts/use-cases.py`, finds use cases. For files in `grammar-index/grammar/`, each Structure 2 `^## \d+\. (.+)$` section is a use case. Anything else is a single use case. Structure 1 word-type sub-groups stay one entry (Q10).
- **Lazy migration.** A legacy entry that covers a whole topic (no `use_case_id`) and has 2 or more use cases is drilled across all its use cases at its next review. It is then retired and replaced by per-use-case children. The children inherit the parent's SM-2 state, and each child's own score is applied on top (Q13).
- **One-time eager migration (script) for two cases only:**
  - Cross-lesson duplicates get merged (Q3).
  - Legacy hand-split groups get marked and mapped 1:1 to anchors (Q10).
  - Everything else migrates lazily.
- **Load control counts exercises.** Scoped entries weigh 1. Legacy entries that cover a whole topic weigh their use-case count (Q5). This weighting applies to `load-control.py`, `holiday-cascade.py` (now cap-aware, Q9), the OVERDUE prompt (Q4), `ics-export.py` summaries and the one-time backlog spread.
- **Trade-off.** Siblings of the same topic may land on the same day (defaults kept). Lazy migration means the cap is still approximate while legacy entries remain, so legacy entries are weighted by their use-case count rather than undercounted.

## Definitions (single source of truth — copy into `_practice-grammar-common.md` "Grammar point ID" section)

| Term | Definition |
|---|---|
| Whole-topic entry | Entry without `use_case_id` and without `legacy_split`. Drilled with one exercise per use case. If it has 2 or more use cases, it is split lazily after the drill. |
| Scoped entry | Entry with `use_case_id`. Gets exactly 1 exercise, built only from the anchored part of the linked file. |
| Legacy hand-split entry | Entry with `legacy_split: true` (set by the migration script). Never expanded or split. Gets 1 exercise focused on its `grammar_header`. If it was mapped to an anchor, it is a scoped entry too. |
| `use_case_id` | `slug(label)`, where `label` = heading text with the `N. ` prefix stripped. Slug: NFKC, lowercase, every run of characters that are not `\w` (Unicode) becomes `-`, trimmed. On a collision inside one file, append `-2`, `-3`, … Because the number is stripped, renumbering sections does not change identity. |
| `anchor` | `{type: "h2-numbered", text: "<heading text without N. prefix>"}`. The types `"lesson-h3"` and `"structure-bullet"` are reserved for legacy 1:1 mapping only. No new splitting is ever done from lesson bodies (Q10). |
| `parent_id` | The retired parent's key. Siblings share it. |
| Entry weight | 1 for scoped and legacy hand-split entries. For whole-topic entries, the use-case count of the linked file (minimum 1). Entries whose `lesson_file` is not in `grammar-index/grammar/` weigh 1. |
| Anchor resolution | Match `## ` headings after stripping `^\d+\.\s*` and normalising whitespace (NFKC, collapse spaces). The section body runs to the next `## ` heading. |

## Steps

### Phase 1 — Helper scripts

1. **Create `.cowork/scripts/use-cases.py`**, plus `.cowork/scripts/test_use_cases.py`.
   - `use-cases.py list <file>` prints a JSON list `[{use_case_id, label, anchor}]`. If the file has no Structure 2 numbered sections, it returns a single element with `use_case_id: null`.
   - `use-cases.py section <file> --anchor "<text>"` prints the section body. It exits with code 2 if the anchor does not resolve.
   - Export `list_use_cases(path)`, `resolve_section(path, anchor_text)` and `slug(label)` so other scripts can import them through `importlib` (same pattern `holiday-cascade.py` uses).
   - Tests: Structure 1 vs Structure 2, numbering stripped, Japanese labels, slug collision, renumbered sections keep the same id, unresolved anchor, whitespace and full-width normalisation.

2. **Update `.cowork/scripts/load-control.py`**, plus tests in `test_load_control.py`.
   - **a. Whitelist.** Add `use_case_id`, `use_case_label`, `anchor`, `parent_id`, `legacy_split` and `also_lessons` to the new-entry whitelist in `merge_and_write` (~L359–365). Also add an **identity backfill**: on an existing entry, set an identity field only when it is absent. Never overwrite one that is present. This is needed for legacy 1:1 anchor mapping.
   - **b. Retire.** Each input topic may carry `"retires": ["<key>", …]`. After all topics are merged, delete each listed key. Refuse (exit 1, write nothing) if:
     - a retired key is also an input key, or
     - a retired key is missing from the state, or
     - none of its declared children (keys that start with `<retired>::`, or that list it as `parent_id`) are present after the merge.

     Print `retired <key> → <n> children`. While placing, `build_day_counts` must ignore keys that are about to be retired.
   - **c. Weighted counts (Q5).** Add `entry_weight(key, entry, grammar_points, vault_root)`. It uses `use-cases.py` via `importlib` and caches results per file.
     - `build_day_counts` and `place_topics` add the weight instead of 1. The weak count also adds the weight.
     - A day is valid only if `total + weight <= daily_cap`, and for weak topics also `weak + weight <= weak_cap`.
     - Exception: if `weight > daily_cap`, the topic may go on an otherwise empty day.

     Add `--vault-root`, defaulting to the parent of `.cowork/` derived from `--state`.
   - **d. No over-cap fallback.** Replace the "least-crowded day in window" fallback with a forward search beyond `search_window` until a day under the cap is found. This is a hard cap, which the backlog spread requires.
   - **e. One-time spread mode:** `--respread-overdue [--dry-run]`.
     - Selects every entry with `next_review < today`, sorted most overdue first, ties broken by key.
     - Places each one from tomorrow onward using the weighted counts, `DAILY_CAP`, `WEAK_CAP` (weak = `last_score` in 1 or 2), Saturdays and `holidays.json`.
     - Changes **only** `next_review`. It never touches ease, interval, streak, total_reviews, score, last_score or weak_points.
     - `--dry-run` prints per-day weighted totals (date, entries, exercises, weak) and the last placement date, and writes nothing.
   - **Tests:** whitelist and backfill, retire success and each refusal case, weighting (legacy 3-use-case entry fills 3 slots), weak weighting, hard cap with no fallback, spread dry-run has no file change, spread changes only `next_review`, spread puts at most 10 weighted per day, spread skips Saturdays and holidays.

3. **Update `.cowork/scripts/ics-export.py`**, plus tests in `test_ics_export.py`.
   - In both `session` and `full` modes:
     - The DESCRIPTION line per entry is `<grammar_header> — <use_case_label>`, or just `grammar_header` when there is no label.
     - SUMMARY is `Japanese grammar review — N exercise(s)`, where N = sum of entry weights (import `entry_weight` from `load-control.py` via `importlib`).
   - Session mode keeps silently skipping missing keys, but the skills must now pass child keys (see Step 6).
   - Tests: labels, weighted N, singular and plural.

4. **Update `.cowork/scripts/holiday-cascade.py`**, plus tests in `test_holiday_cascade.py` (Q9).
   - The FIFO sweep now respects `DAILY_CAP` and `WEAK_CAP` with weighted counts: when moving an entry forward, skip days at cap and keep going with no window limit.
   - Update the module docstring, which currently states "no caps" by design, to describe the new rule.
   - Tests: a cascade never creates an over-cap day, and weak cap is respected.

5. **Create `.cowork/scripts/migrate-grammar-state.py`**, a one-time migration with `--dry-run`, plus `test_migrate_grammar_state.py`.
   - **a. Cross-lesson duplicate merge (Q3).** A group is 2 or more keys sharing one `lesson_file` with **different** lesson-code prefixes. Today these are `mada` (UN4GL6/UN5GL11), `shiru` (UN5GL8/UN5GL10) and `contrastive-ga` (UN5GL8::but-ga / UN5GL14::ga-contrast-topic).
     - **Survivor:** the more mature entry, meaning higher `interval_days`, then higher `total_reviews`, then lower lesson code. The survivor keeps its key and its ease, interval_days, streak, score and last_score.
     - `weak_points` = ordered union. `total_reviews` = sum. `last_reviewed` = latest. `next_review` = earliest.
     - `also_lessons` = the lesson codes of the merged-away keys.
     - Delete the losers and record `key_aliases[<loser>] = <survivor>` in a new **top-level** `key_aliases` object in `grammar-state.json`. `load-control.py` already preserves top-level keys; verify this in a test.
   - **b. Legacy hand-split groups (Q10).** A group is 2 or more keys sharing one `lesson_file` with the **same** lesson-code prefix. Today these are `joshi-mo` ×4, `noru-oriru` ×2, `deru` ×2, `te-itadaku/kudasaru` ×2, `ikoukei` ×3, `tara` ×3, `tsumori` ×2 and `yotei` ×2.
     - Set `legacy_split: true` and `parent_id: null` on each entry.
     - If a normalised `grammar_header` matches exactly one numbered section label from `use-cases.py`, also set `use_case_id`, `use_case_label` and `anchor`, which makes the entry scoped. Otherwise leave it unanchored.
   - Dry run prints every group, the chosen survivor and the merged fields, plus the anchor mapping result per entry (matched / unmatched).
   - The script never changes `next_review` (except via the merge rule above), never splits whole-topic entries and never deletes anything except merge losers.

### Phase 2 — Skills (`.cowork/skills/practice-grammar/`)

6. **`_practice-grammar-common.md`**
   - **"Grammar point ID" (~L185):** replace with the Definitions table above, the key scheme and the write-once identity fields. Explain `key_aliases`, `also_lessons` and `legacy_split`.
   - **Loaders (scope dispatch):**
     - Whole-topic entries: body = whole file.
     - Scoped entries: body = `use-cases.py section <file> --anchor <anchor.text>`. `## Notes`, `## Register` and `## Often confused with` from the same file are loaded as **background context only** (Q11).
     - Unresolved anchor: warn, use the whole topic for this session only, and still record the score against the scoped entry. If **every** sibling in the session fails to resolve, offer a re-split: run `use-cases.py list`, show the new set and, after confirmation, retire the old children into new ones that inherit their SM-2 state (each new child inherits from the old child with the same `use_case_id`, otherwise from the most mature old sibling).
   - **Use-case extraction:**
     - For whole-topic entries, run `use-cases.py list`.
     - For scoped entries, never re-extract for splitting purposes. Only compare the sibling set: a new `use_case_id` not among the existing siblings triggers the **Q6 warning**: "New use case '<label>' found in <file> — create entry? (y/n)". On yes, create a fresh child (first-review rules).
     - For single-use-case whole-topic entries, run it each review. If the file now has 2 or more numbered sections, apply the Q6 warning, and after confirmation split with retire/inherit.
   - **Exercise generation (~L96, ~L199):** replace "one per use case, no maximum".
     - Scoped and legacy hand-split entries get exactly 1 exercise. Weak-point bias applies to that entry's own `weak_points`.
     - Whole-topic entries get one exercise per use case.
     - Sibling use cases may serve as Type 2 distractors for a scoped entry (Q12).

7. **`practice-grammar-srs.md`**
   - **Step A:** rewrite for the new key scheme and identity fields.
   - **Split algorithm (Q13):** when a whole-topic entry with 2 or more use cases is reviewed:
     1. Collect one score per use case.
     2. Build each child: copy the parent's `ease`, `interval_days`, `streak`, `total_reviews` and `weak_points`; set `parent_id` and the identity fields; apply the child's own score with standard SM-2. Because the copied streak is above 0, the first-review rule (interval 4) does **not** fire.
     3. Write the children in one `load-control.py` call where the first child carries `"retires": ["<parent_key>"]`.
     4. Run `ics-export.py --mode session` with the **child** keys.
   - Whole-topic entries with a single use case are **not** split; they stay as they are.
   - **L61 min-score rule:** now applies only when an entry got more than 1 exercise and was not split (in practice almost never). Rename `session_scores.min_score` to `score`.
   - **Cap table:** "topics" becomes "entries (≈ exercises; whole-topic legacy entries weigh their use-case count)".
   - **Merged minimal pair:** a single score applies to both entries.

8. **`scheduled-grammar-practice.md`**
   - **~L112–131:** replace the semantic "sub-groups" rule and remove the stale "8 files from UN4GL14" claim. The scope-dispatch rules from common apply.
   - **Metadata-driven generation:** include the `confused_with` test line only if it relates to the anchored use case. Use `register` as is.
   - **Scope resolution:**
     - Load `key_aliases`.
     - **Backlog warning:** if overdue entries > `DAILY_CAP × 5`, print `Backlog: X reviews ≈ Y days at DAILY_CAP — consider pausing new lessons.` (Y = ceil(weighted overdue / DAILY_CAP)).
   - **OVERDUE prompt (Q4):**
     - Print `X overdue entries ≈ Y exercises. How many exercises? (suggested: <DAILY_CAP>)`.
     - Selection: most overdue first. Siblings (same `parent_id`, or same `lesson_file` for `legacy_split`) are kept contiguous as one group with summed weights.
     - At the cut-off, include the whole group if the running total stays within the requested number; otherwise stop before it. Exception: if the very first group alone exceeds the request, include it and say so, so the session is never empty.
   - **Batch split (~L324–329):** keep sibling groups contiguous and split only at group boundaries. "X topics selected" becomes "X exercises (Y grammar points)".
   - **Minimal-pair contrast (~L173–175):** at most one merge per `confused_with` file pair. T decreases by 1. The score applies to both entries. Remove the contradictory "total stays the same" sentence.
   - **Session header and summary (Q7):**
     - Header: `M grammar points, N exercises` (M = distinct `parent_id`, or key for whole-topic/legacy entries).
     - Summary rows: scoped rows are `<grammar_header> — <use_case_label>  score N`, grouped under their parent. Whole-topic rows show their per-use-case scores plus `split into K entries`.
   - **Persistence:** `session_scores` key is renamed `min_score` → `score` (~L293).
   - **Edge cases list:** an unresolved anchor means warn with a whole-topic fallback, not skip.

9. **`lesson-grammar-practice.md`**
   - **Use-case source:** when the point's `extracted_file_path` is set, take use cases and anchors from the extracted file via `use-cases.py`, not from the lesson body. Without an extracted file, the point has a single use case (no lesson-body splitting).
   - **First drill of new points (Q1):** use cases are printed nested under their topic.
     - Default: one self-evaluation score per topic, copied to all its use-case entries.
     - Optional: the user enters per-use-case scores either as a space-separated list on the topic line (e.g. `3 4 2`) or by answering an expanded per-use-case list.
     - Children are created directly with first-review rules. There is no parent entry.
   - **Re-run on already-tracked points:** whole-topic entries with 2 or more use cases go through retire/inherit (Step 7). Scoped children are drilled as scoped entries.
   - **Q2:** lesson-scope persistence now goes through `load-control.py` (no direct `today+4` write), so caps apply. Then run `ics-export.py` with the written keys.
   - Rename `min_score` → `score` (~L94).

10. **`practice-grammar-study-mode.md`**
    - Key `user_answers` by **entry key**, not `grammar_header`.
    - In `batch_topics`, siblings in the same batch merge into one study topic.
    - Scoped explanations cover only the anchored use case, with at most one line about siblings.

11. **`jlpt-mock.md` + `_jlpt-mock-set-format.md`**
    - **`mapped_ids` re-validation (~L156–160):** resolve each id in this order:
      1. existing key;
      2. `key_aliases`;
      3. retired parent, found as children with `parent_id == id` or key prefix `id::`.

      Drop an id only if all three fail. This keeps sets such as N4-S2-set01/02 working (e.g. `UN4GL7::vdict-koto-ni-suru`).
    - **Q8 scoring:** for a parent that resolves to children, score only the child whose `use_case_label` matches the question's `tests` label (normalised). If none matches, score all children.
    - Group `eval_topics` by parent.
    - **Set creation (~L116–120):** prefer scoped child keys.
    - **Set format validation:** accepts child keys (`<parent>::<use_case_id>`).
    - jlpt-mock never splits entries and never creates new ones. Whole-topic entries are scored as they are.

### Phase 3 — Other skills and docs

12. **`.cowork/skills/manage-holidays.md`**
    - Collision and verification listings (~L77, ~L100) show `grammar_header — use_case_label`.
    - Document that the cascade is now cap-aware (Q9).

13. **`.cowork/progress/README.md`**
    - Remove the stale `sessions/` and `repeat-grammar` references.
    - Fix the first-review rule: interval 4, not "force 1".
    - Document the new schema: identity fields, `legacy_split`, `also_lessons`, top-level `key_aliases`, `session_scores.score`.
    - Explain entry weight and caps.

14. **`.cowork/instructions.md`** (wording approved)
    - Update the lesson-grammar-practice and scheduled-grammar-practice descriptions: per-use-case entries, one exercise per entry, caps = daily exercise budget, lesson scope goes through load control.
    - Remove the "Approved exception" wording only if it becomes inaccurate (it should not).

15. **`lesson-coverage-table.md` compatibility.**
    - The "Covered" definition counts a lesson as covered if any key has that lesson-code prefix **or** lists the code in `also_lessons`.
    - Update the definition sentence (L3) on the next refresh only. Do not regenerate the table as part of this plan.

### Phase 4 — Cleanup, migration run, spread

16. **Delete vault-root `practice-grammar.md`** (approved by the user; a stale pre-split copy, split in commit 155b25e). Confirm with the user once more at the moment of deletion, per the project rule.

17. **Snapshot.** Ask the user for permission, then `git commit` the current `grammar-state.json` (and any pending changes) as a WIP snapshot.

18. **Run the migration.** Run `migrate-grammar-state.py --dry-run` and show the output to the user. After confirmation, run it for real. Commit separately (with permission).

19. **One-time backlog spread.** This runs **after** Steps 2 and 18, so legacy whole-topic entries already count by their use-case count (Q5) and duplicate merges are done.
    - Run `load-control.py --respread-overdue --dry-run` and show the per-day table: date, entries, exercises, weak, and the final date.
    - **Hard limit:** at most 10 weighted exercises per day and 4 weak, Saturdays and holidays skipped, most overdue first.
    - Write only after the user confirms. Commit with permission.
    - Expected outcome: about 296 exercises over at least 30 non-Saturday days plus existing future load. The user should see the final date before confirming.

20. **Slash command stubs.** No new user-facing skill is added (only scripts), so no new `.claude/commands/` stub is needed. Verify the existing `.claude/commands/practice-grammar/*.md` stubs still describe their triggers correctly after the edits.

21. **Mark `Plans/practice-grammar-exercise-quality-plan.md` L19 as superseded.** Already done by the planner.

## Accepted deviations

Found after implementation (follow-up review, `Plans/practice-grammar-per-use-case-srs-followup-plan.md`) and accepted by the user as they are:

- **Finding 6 — auto-split without the Q6 confirmation.** Step 6 asks for the Q6 confirmation before splitting a single-use-case whole-topic entry whose file has since gained numbered sections. The implementation (`_practice-grammar-common.md` → **Use case extraction**, whole-topic entry bullet) cannot tell such an entry apart from a legacy multi-use-case entry (no use-case count is stored), so it splits both the same way without a prompt: it prints `<grammar_header>: K use cases — will be split into K entries after this session.`, drills one exercise per use case and splits with retire/inherit. The user accepted this behaviour.

## Risks

- **Data loss in `grammar-state.json`:** retire, merge and spread delete or rewrite entries. Mitigations:
  - git snapshot before each write phase (with permission);
  - dry-run for both migration and spread;
  - `load-control.py` refuses a retire without children present.
- **Silent ICS gaps:** `ics-export.py` skips missing keys, so passing a retired parent key gives an empty calendar. The skills must pass child keys (tested in Step 3).
- **Weighting cost and correctness:** `entry_weight` reads linked files. A missing or renamed file must fall back to weight 1 with a warning, not crash.
- **Cap starvation:** with the hard cap and no fallback, a full future calendar pushes placements far out. The dry-run shows the final date, and the backlog warning surfaces it.
- **Slug stability:** editing a heading's *text* (not its number) changes `use_case_id`. This is handled by the unresolved-anchor warning and re-split flow. Inheritance is preserved via a matching id or the most mature sibling.
- **jlpt-mock stored sets:** these reference old keys. They are covered by alias and parent resolution. Never rewrite set files automatically.
- **Lesson files untouched:** no step edits `JPLessons/`, `TARGET DECK`, `# Summary` or `<!--ID:-->` lines. All changes are in `.cowork/`, the state file, the vault-root skill copy deletion and Plans.
- **Behaviour change of `holiday-cascade.py`:** it was deliberately capless before. Now it is cap-aware with an unbounded forward search, so a cascade can move entries further than before.
