# Per-use-case SRS — follow-up fixes

Follow-up to `Plans/practice-grammar-per-use-case-srs-plan.md` (implemented in 23f104c, 99365c4, 84f0818, d97161e). Source: reviewer brief, 14 findings. Decisions already made in the original plan (key scheme, weights, DAILY_CAP = 10, first-review rule, retires semantics, legacy anchoring) are not reopened here.

## Goal
Fix the defects found after the per-use-case SRS rollout so that: re-splits and legacy groups work, aliases survive later splits, new lessons cannot recreate cross-lesson duplicates, and, above all, **a daily session never has more than DAILY_CAP (10) exercises**, even when a file is restructured after placement or an entry can never be drilled.

## Approach
Script fixes come first, each with unittest coverage (`cd .cowork/scripts && python3 -m unittest test_*.py`; pytest is not installed). One new reusable `load-control.py --defer` mode moves entries forward without touching SM-2 fields. It serves two cases: TODAY-flow overflow (finding 2) and entries that are always skipped (finding 8). For finding 8 the user chose option C: keep `UN4GL14::teineigo-polite-expressions` and narrow the container-file guard to pure containers. The entry needs no data change. After that the skill texts are updated, then docs/plans, and last a data task that waits for the user's answer.

Decision for finding 11 (Step A / Step B not atomic): the simpler safe option is **document recovery, do not restructure**. Step A's SM-2 values are correct even if Step B fails. Only `next_review` is stale. Recovery is therefore "fix the input and re-run Step B with the same JSON". Restoring the file through git is the fallback for abandoning the session, and only with user permission (project rule: no git without permission).

Decision for finding 2 drift detection: drift can only be shown if the placement-time weight is known. `load-control.py` will store a new field `placed_weight` (int) on each entry it places (Step B, `--respread-overdue`, `--defer`, holiday-cascade moves). Entries without `placed_weight` (all current ones) print no drift line, but they are still capped by live weight.

User answers (approved): Q1, TODAY overflow defers automatically with no prompt, and every move is printed. Q2, add the `placed_weight` field. Q3, the same-file aliases go inside the Step B input, so the write stays atomic (step 7c). New approved item: duplicate prevention is enforced in the scripts, not only in skill text (steps 7d and 7e).

## Steps

### Phase 1 — Scripts + tests (`.cowork/scripts/`)

1. **Re-split retire check (finding 1)**, `load-control.py:526-529` (`merge_and_write` retire loop) + `children_of` (:460-466).
   Add `retire_survivors(key, retired_entry, merged)`, which returns the surviving keys:
   - `children_of(key, merged)` if non-empty;
   - else, if `retired_entry.parent_id` is set: other keys in `merged` with the same `parent_id`;
   - else, if `retired_entry.legacy_split` is true: other keys with `legacy_split: true` and the same `lesson_file` (finding 5).
   Raise `RetireError` only if this returns an empty list. The summary line `retired K → N children` uses this count. The pre-merge entry must be captured before deletion.
   Tests (`test_load_control.py`): (a) re-split `P::old-a` retired, new children `P::x`, `P::y` with `parent_id=P` → succeeds, `P::old-a` deleted; (b) same, but no sibling present → RetireError, file unchanged; (c) legacy re-split: retired `UNXGLn::stem::a` (legacy, `parent_id` null), new `UNXGLn::stem::b` with same `lesson_file` + `legacy_split` → succeeds.

2. **Alias rewrite on retire (finding 3, data-level)**, `load-control.py` `merge_and_write`, retire handling.
   For each retired key R, rewrite every `state_data["key_aliases"]` value equal to R as follows:
   - R has `parent_id` p → value becomes p (the group parent key; resolution then expands to all children of p).
   - R is a top-level parent (it has children by `children_of`) → value unchanged (R itself is the parent key; resolution expands to its children).
   - R is legacy (no `parent_id`) → value becomes the first key, in sorted order, of the input topics whose `retires` contains R.
   Add a summary line `alias <old> → <new>` for every rewrite. Also add an alias `R → <same target>` when R had no alias, so that references to the retired key keep resolving. Exception: top-level parents, where R is the expansion key and is not deleted from resolution logic.
   Tests: alias pointing at a retired child is rewritten to the parent id; alias pointing at a retired top-level parent is unchanged; legacy retire rewrites to the first new key; the write is atomic with the merge (RetireError → aliases unchanged on disk).

3. **Exclude input keys from day counts (finding 9)**, `load-control.py:421`.
   `exclude = retiring | {t["key"] for t in topics}`.
   Test: an existing entry K with `next_review` on day D (D full at cap including K), with K as session input and interval landing on D → placed on D (not shifted).

4. **Store `placed_weight` (finding 2 support).**
   `place_topics` returns `(topic, placed_date, raw_date, weight)`. Update all callers/unpackers, including `topics = [t for t, _, _ in results]` at :491. `merge_and_write` sets `entry["placed_weight"] = weight`. `respread_overdue` and holiday-cascade moves also set it, using the weight they already compute. Add `placed_weight` to the schema docs (Phase 3).
   Tests: placement writes `placed_weight`; respread writes it; SM-2 fields untouched.

5. **New `--defer` mode (findings 2 and 8)**, `load-control.py` `main()` + new function `defer_keys(keys, grammar_points, today, config) -> list[(key, old, new)]`.
   - Input: stdin JSON array of keys. Aliases are resolved via `key_aliases`. Unknown keys → stderr warning, skipped. All keys unknown → exit 1.
   - Day counts are built with `exclude=set(keys)`. Each key is placed with `find_placement_date(today + 1 day, is_weak=(score in (1,2)), …, weight=entry_weight(live))`, in input order (the caller passes them in priority order).
   - Writes only `next_review` and `placed_weight`. Never touches SM-2 fields (`interval_days`, `ease`, `streak`, `total_reviews`, `last_score`, `last_reviewed`, `score`, `weak_points`).
   - Prints `deferred K: old → new` per key and supports `--dry-run`. Update the `--dry-run` guard at :664 to accept `--respread-overdue` or `--defer`. `--defer` and `--respread-overdue` are mutually exclusive.
   Tests: SM-2 fields byte-identical after defer; respects cap/Saturday/holiday; dry-run writes nothing; alias resolved; unknown key warns; excluded own slot (deferring an entry already on tomorrow can stay on tomorrow if it fits).

6. **ics-export missing keys (finding 10)**, `ics-export.py:141-165` `load_session_entries`.
   Resolve each key through top-level `key_aliases` first. If it is still missing, print `Warning: key not found in state: <key>` to stderr. Fix the docstring ("silently skipped" → warns). If all keys are missing, keep the current behaviour (empty calendar) and also print the warning.
   Tests (`test_ics_export.py`): missing key → stderr contains warning (capture with `contextlib.redirect_stderr`); alias key → entry exported under target.

7. **holidays_file resolution (finding 12)**, `load-control.py:672` and `holiday-cascade.py:305`.
   Add `resolve_holidays_path(config.holidays_file, vault_root)` in load-control: absolute paths are returned unchanged; relative paths are joined to `vault_root` when it is not None, and fall back to CWD otherwise. Compute `vault_root` before loading holidays (swap the two statements) in both scripts. Also apply this to `load_rules` default `--rules` when relative and the file is missing at CWD (same helper; keep CWD first for backward compatibility).
   Tests: run with CWD = tmp dir unrelated to the vault, rules file pointing at relative `.cowork/progress/holidays.json` under a fake vault root → holiday honoured (both scripts' test files).

7b. **Container classification helper (finding 8, user decision C)**, `use-cases.py`.
    Add `is_pure_container(path) -> bool`, and expose it as a CLI subcommand (`use-cases.py container <file>` → prints `true`/`false`).
    A file is a pure container when it has a `## Sub-topics` H2 and none of the following: a `## Structure` H2, a `## Examples` H2, or any numbered `## N.` H2.
    Weight consistency check: `list_use_cases` / `count_use_cases` must ignore the `## Sub-topics` section. Its content is links only, never numbered, so the expected result for `grammar-index/grammar/teineigo-polite-expressions.md` is weight = its own use cases (1 if it has no numbered sections). Assert this in a test. If `_content_lines` would pick anything up from `## Sub-topics`, exclude that section. `load-control.entry_weight` needs no change; confirm this.
    Tests (`test_use_cases.py`): Sub-topics only → pure container; Sub-topics + `## Structure` → not a container, weight 1; Sub-topics + numbered sections → not a container, weight = number of numbered sections; a fixture modelled on the teineigo file → not a container, weight 1.

7c. **Aliases in the Step B payload (finding 4 / Q3)**, `load-control.py` stdin validation in `main()` and `merge_and_write`.
    The payload stays a JSON array. Each item gains an optional field `"aliases": ["<old key>", ...]`. Each listed alias becomes `key_aliases[<old key>] = item["key"]`, written in the same atomic write as the merge.
    Validation happens before any write; on failure exit 1 and write nothing. An alias source is refused if it is:
    - a live key in `grammar_points`;
    - an input key of the same call;
    - already aliased to a *different* target.
    An alias source already aliased to the *same* target is a no-op. `aliases` must be a list of non-empty strings.
    Each alias adds the summary line `alias <old> → <key>`.
    Tests: alias written with the merge; alias source = live key → exit 1, nothing written; conflicting existing alias → refused; same alias again → no-op; a RetireError in the same call leaves `key_aliases` unchanged.

7d. **Duplicate guard (new approved item)**, `load-control.py` `merge_and_write`. All entry creation goes through this function.
    Invariant: one (`lesson_file`, `use_case_id`) = one live entry. Exception: `legacy_split: true` entries. Current intentional groups: ikoukei ×3, tara ×3, tsumori ×2, yotei ×2.
    Before any write, for every input key that does **not** yet exist (a new entry), refuse with exit 1, write nothing, and a message naming the conflicting existing key, when:
    - a live entry (not retired in this call) has the same `lesson_file` and the same `use_case_id`;
    - the new entry is whole-topic (`use_case_id` null, not legacy) and the file already has live scoped entries (`use_case_id` non-null), or the new entry is scoped and the file has a live whole-topic entry;
    - the new key is an alias source in `key_aliases` (it would shadow an alias).
    Exemptions:
    - The conflicting entry is retired in the same call. This covers split and re-split.
    - The new key has `legacy_split: true`.
    Conflicts among new keys in the same input are checked too.
    Implement this as `check_new_entry_conflicts(topics, grammar_points, aliases, retiring) -> list[str]`, which returns error messages. Call it in `merge_and_write` right after `validate_retires_pre` and before any mutation or write. Add a new exception class `DuplicateError`, mapped to exit 1 in `main()`.

7e. **`--check-duplicates` audit (new approved item)**, `load-control.py` `main()` + `find_duplicates(grammar_points) -> list[groups]`.
    The mode is read-only. It groups live entries by (`lesson_file`, `use_case_id`) and by whole-topic/scoped mixing per `lesson_file`. Groups made up only of `legacy_split: true` entries are ignored.
    Output: one line per group (`DUPLICATE <lesson_file> [<use_case_id>|whole/scoped mix]: key1, key2`). Exit 0 if clean, 2 if duplicates are found.
    It is mutually exclusive with `--respread-overdue` and `--defer`, and needs no stdin.
    Tests for 7d and 7e (`test_load_control.py`):
    - creating a duplicate (same file and use case) is refused, the message names the existing key, and the file is unchanged;
    - a whole/scoped mix is refused in both directions;
    - a split (whole-topic parent retired, children created in the same call) is allowed;
    - a re-split is allowed;
    - a new legacy key sharing a file is allowed;
    - creating a key that is an alias source is refused;
    - existing keys re-scored (not new) never trigger the guard;
    - `--check-duplicates` on a fixture modelled on current data (the four legacy groups plus normal entries) → exit 0; after an injected duplicate → exit 2 and the group is printed.
    Also run `--check-duplicates` once against the real `grammar-state.json` as a read-only verification, and report the result.

8. Run all suites: `cd .cowork/scripts && python3 -m unittest test_*.py`. All must pass before Phase 2.

### Phase 2 — Skills (`.cowork/skills/practice-grammar/`)

9. **TODAY cap enforcement (finding 2)**, `scheduled-grammar-practice.md:44-50`.
   After step 3, add a step "Live weights and cap":
   - Compute each entry's live weight (`use-cases.py list`, same as OVERDUE).
   - For each entry with `placed_weight` ≠ live weight, print `<grammar_header>: placed as <placed_weight>, now <live> use cases`.
   - If the live total is at most DAILY_CAP, continue unchanged.
   - If the live total is above DAILY_CAP, form sibling groups (same ordering as step 5) and apply the OVERDUE step-7 cut-off with R = DAILY_CAP, including the first-group-alone exception. Then print `Today's load is X exercises (cap DAILY_CAP) — deferring N grammar points.` and run `load-control.py --defer` on the leftover groups' keys, in group order (dry-run is not needed here; the deferral is automatic, since it never touches SM-2). Echo its output.
   State in the skill that this guarantees ≤ DAILY_CAP except for the single-group exception.

9b. **Container-file guard (finding 8, user decision C)**, `_practice-grammar-common.md:50-53` (load routine) and `:204-219` (lesson-linking guard; it reuses the same check).
    Replace "any `## Sub-topics` → container" with the following rule.
    - A file with `## Sub-topics` is **drillable** if it also has its own `## Structure`, `## Examples`, or numbered `## N.` sections. Its `body_text` **excludes** the `## Sub-topics` section, because sub-topics are drilled through their own entries.
    - Only **pure containers** (sub-topic links only) are skipped. The check is identical to `use-cases.py container`; cite that as the single source.
    Update the `:123` wording if needed, and the edge-case line in `scheduled-grammar-practice.md:107` ("contains `## Sub-topics`" → "is a pure container").
    No data change to `UN4GL14::teineigo-polite-expressions`; it becomes drillable.

10. **Skipped entries (finding 8, behaviour)**, `scheduled-grammar-practice.md` Edge cases (:98-110), step 3 of both flows, backlog warning (:42), count rule (:94).
    - Entries skipped *with a warning* because of a pure container file, a missing lesson/extracted file, or a header with no match or an ambiguous match are collected into `skipped_keys`.
    - At session start (before the backlog warning), run `load-control.py --defer` on `skipped_keys`, in both flows. Print one line per entry: `Skipped and deferred: <key> (<reason>) → <new date> — fix or delete this entry.`
    - These entries are excluded from the backlog count, the overdue count, the exercise totals and the cap.
    - Amend :94: warned-and-skipped entries are now excluded from the counts. Silently-skipped entries stay as they are today.
    - :188 example: `UN4GL14::teineigo-polite-expressions` becomes a valid tiered example again under the step 9b rule. Keep it, and add a short note that its `## Sub-topics` section is excluded from `body_text`.

11. **Backlog recovery (finding 14)**, `scheduled-grammar-practice.md:42`.
    Extend the backlog warning with: `Run load-control.py --respread-overdue to spread the backlog from tomorrow? (dry-run first)`. On "yes": run with `--dry-run`, show the per-day table and the final date, ask for confirmation, then run without `--dry-run`. On "no": continue the session. Note that respread only moves `next_review`.

12. **jlpt-mock alias → split (finding 3)**, `jlpt-mock.md:159-164` and `_jlpt-mock-set-format.md:206-211` `resolves()`.
    The new resolution order:
    1. Direct key present.
    2. If the id is in `key_aliases`, set id := alias target. Do not stop here.
    3. If id is present → resolved.
    4. Otherwise run retired-parent resolution on the id: children with `parent_id == id` or prefix `id::`. Apply the Q8 label rule to pick the child, and fall back to all children.
    Update the pseudocode in `_jlpt-mock-set-format.md` accordingly. Add a worked example: alias `A → P`, where P was later split into `P::x` and `P::y`.

13. **Same-file row (finding 4)**, `lesson-grammar-practice.md:67-72` classification table.
    Insert a row `same-file` before `new`. Condition: any entry (whole-topic, child, or legacy) with `lesson_file == extracted_file_path`, under a different topic key.
    Action:
    - Score those entries as if they were this point's entries (children → per-use-case, whole-topic → whole). Do not create new entries.
    - Pass them to Step B with `also_lessons` += this lesson code (deduplicated; this is a backfill/append, so document that load-control must append, not skip, `also_lessons`). If the current `IDENTITY_BACKFILL_FIELDS` logic cannot append, add an `also_lessons` union rule to `merge_and_write` together with a test in Phase 1. The implementer checks this first.
    - Put the would-be topic key in the Step B input item's `"aliases"` list (step 7c). For a matched group, attach it to the parent key, or to the first matched key when the group has no parent. The skill never writes `key_aliases` itself; it is one atomic write.
    - The duplicate guard (7d) is the backstop. If the skill misclassifies and tries to create a duplicate, Step B exits 1. Show the message, and re-classify as same-file.
    Applies only to the extracted-file flow (lessons without `extracted_file_path` cannot match).

13b. **Duplicate audit at session start (new approved item)**: `scheduled-grammar-practice.md` (both flows, step 1) and `lesson-grammar-practice.md` (tracked-state lookup).
    Run `load-control.py --check-duplicates`. On exit 2, print `Warning: duplicate grammar-state entries found:` followed by the script's lines, and continue the session without blocking. On exit 0, print nothing. On any other exit code, print one warning line and continue.
    Also document in `practice-grammar-srs.md` (Step B section) the two new exit-1 causes, `DuplicateError` and alias validation, together with the recovery: fix the input and re-run Step B only.

14. **Legacy groups (finding 5)**, `_practice-grammar-common.md:88-103` (re-split) and `:157-166` (Q6 new use case).
    Add a "sibling group" definition used everywhere:
    - Entries sharing `parent_id` when it is non-null.
    - Otherwise, entries with `legacy_split: true` that share `lesson_file`.
    New-child key for a legacy group: `<lesson-code>::<file-stem>::<use_case_id>`. Take the lesson code from the existing siblings' key prefix; if they disagree, use the alphabetically first. `<file-stem>` is the `lesson_file` basename without `.md`. Set the fields `legacy_split: true`, `parent_id: null`, `anchor`, `use_case_id`, `use_case_label`.
    Re-split of a legacy child retires it. This relies on Phase 1 step 1(c).
    Never emit a key containing `null::`. Add this as an explicit rule.

15. **First-review rule (finding 7)**, `practice-grammar-srs.md:67`.
    Delete the clause that permanently exempts split children. Keep the exemption at split time only (:80). Then check `jlpt-mock.md:356,395` for consistency. No change is expected there.

16. **Step A/B recovery (finding 11)**, `practice-grammar-srs.md:134`.
    Replace "Exit 1 means nothing was written" with the following:
    - Exit 1 means Step B wrote nothing.
    - Step A's SM-2 updates are already on disk with the old `next_review`.
    - Recovery: show the error, fix the input, and re-run Step B with the same topic JSON. Step A must not be re-run, because that would double-apply SM-2.
    - If the session must be abandoned: ask the user for permission, then `git restore .cowork/progress/grammar-state.json`. Warn that this also discards any uncommitted state changes.

### Phase 3 — Docs and plans

17. `Plans/practice-grammar-per-use-case-srs-plan.md`: add an "Accepted deviations" section. Finding 6: `_practice-grammar-common.md:151-156` auto-splits a single-use-case whole-topic entry whose file gained sections, without the Q6 confirmation; the user accepted this.
18. `Plans/practice-grammar-per-use-case-srs-tasks.md:34-38`: tick the Phase 4 boxes with refs: deletion of `practice-grammar.md` (23f104c), WIP and migration (99365c4), respread (84f0818), manual anchor linking (d97161e). Tick the last box ("run all suites; spot-check TODAY") only if the implementer verifies it. Otherwise leave it with a note.
19. `.cowork/progress/README.md` (around :99): document `--respread-overdue` as a reusable recovery tool after missed days, document `--defer` (purpose, stdin format, SM-2 untouched), add `placed_weight` to the schema, describe the alias-rewrite-on-retire behaviour, the Step B item field `aliases`, the duplicate invariant with its legacy exemption and the current intentional groups (ikoukei, tara, tsumori, yotei), the `DuplicateError` refusal rules, and `--check-duplicates` (exit 0 / 2).
20. `.cowork/instructions.md`: no change needed unless trigger text changes. The implementer confirms.

### Phase 4 — Verification (finding 8; user chose option C: keep the entry, fix the guard; no data change)

21. Read-only check: run `use-cases.py container grammar-index/grammar/teineigo-polite-expressions.md` → `false`, and `use-cases.py list` on the same file → the expected weight. Confirm that `UN4GL14::teineigo-polite-expressions` is no longer skipped under the new guard by tracing the load routine; do not run a session. `grammar-state.json` stays unchanged.

## Risks
- The duplicate guard could refuse a legitimate creation pattern that was not foreseen. Its exemptions (retired in the same call, legacy) cover split, re-split, and legacy groups. Any refusal writes nothing and names the conflicting key, so it fails safe.
- `grammar-state.json` is the only SRS record. Every script write must stay all-or-nothing (RetireError → no write), and all edits to data must follow a permitted WIP commit.
- Changing the `place_topics` return shape breaks unpacking in `holiday-cascade.py` and the tests. Grep for every caller.
- Auto-defer in the TODAY flow changes due dates without a prompt. This is acceptable because SM-2 fields are untouched, and every move is printed.
- Repeated auto-deferral of a permanently broken entry hides it. The skip line tells the user to fix or delete it every time it comes up.
- The alias rewrite changes the meaning of existing jlpt-mock set mappings. Covered by step 12's resolution order.
- None of this touches lesson files, `TARGET DECK`, `# Summary`, or `<!--ID:-->` lines.
