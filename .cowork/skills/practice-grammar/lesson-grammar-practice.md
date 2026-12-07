---
name: lesson-grammar-practice
description: >
  Interactive grammar practice session driven by a single lesson file, identified
  by an explicit lesson code (e.g. `UN5GL14`) or lesson filename. Extracts grammar
  points from the 文法 section, walks each one through Study Mode's per-topic
  explanation loop, collects a self-evaluation score per topic, and writes
  results to the spaced-repetition state file. Requires a lesson-code/filename shape in the
  request — phrasing like "let's practice UN5GL14", "practice <lesson>", "exercise
  <lesson>", "drill grammar in <lesson>". Does NOT match date/scope phrasing
  ("today", "today's topics", "overdue", "due", "scheduled") — that shape belongs
  to scheduled-grammar-practice instead.
---

# Lesson Grammar Practice Skill

## Trigger

User says any of:
- "Let's practice UN5GL14" / "Let's practice <filename>"
- "practice <lesson>"
- "exercise <lesson>"
- "drill grammar in <lesson>"

If user references a lesson by code only (e.g. `UN5GL14`), find the file
under `JPLessons/Udemy/N<level>/Grammar/` — match by prefix, ignore trailing
description in filename.

This skill only matches when the request names a specific lesson (a code
like `UN5GL14` or an explicit filename). It does not match scope/date
phrasing such as "today's topics" or "overdue" — that shape belongs to
`scheduled-grammar-practice`.

---

## Workflow

1. **Resolve the lesson file** — by code or filename (see Trigger above).
2. Load `.cowork/skills/practice-grammar/_practice-grammar-common.md`. Call its **Loading a
   lesson file slice** routine on the resolved file path.
3. Parse fresh via the common file's **Parsing → Grammar topics**
   (heading-role classification, loads `_heading-roles.md`) and **Parsing →
   Vocab pool**. This trigger never has pre-selected entries — every grammar
   point in the lesson is discovered fresh via heading-role classification.
   There is no entry-lookup-by-search step and no Migration note here; both
   only apply to the scheduled trigger's pre-selected `grammar-state.json`
   entries. This fresh parse also captures `extracted_file_path` per point
   (via the common file's **Extracted-file linkage (fresh-discovery
   detection)** subsection, including its container-file guard) — used only
   when building `session_scores` for persistence in step 7 below; it has no
   effect on Study Mode's explanation content, which continues to read only
   the lesson body exactly as today. A point's extracted linkage may silently fall back
   to plain lesson-file linking if the container guard rejects it — this is
   expected and requires no user-facing message.
   **Use-case source.** For each point with `extracted_file_path` set, run
   `python3 .cowork/scripts/use-cases.py list "<extracted_file_path>"` and
   keep the returned `[{use_case_id, label, anchor}]` on the point. A result
   with `use_case_id: null` means one use case. A point without an
   extracted file has exactly one use case — the lesson body is never
   split.
   **Tracked-state lookup.** Load `.cowork/progress/grammar-state.json`
   (`grammar_points` and `key_aliases`; treat as empty if missing).
   **Duplicate audit:** run `python3 .cowork/scripts/load-control.py --state .cowork/progress/grammar-state.json --check-duplicates`
   (read-only). Exit 0 → print nothing. Exit 2 → print
   `Warning: duplicate grammar-state entries found:` followed by every line
   the script printed, and continue (never block). Any other exit code →
   print `Warning: duplicate audit failed (exit <code>) — continuing.` and
   continue. For each
   point, compute its topic key `<lesson-code>::<slug>` (common file →
   **Grammar point ID**); if the key is in `key_aliases`, use the alias
   target instead. Classify the point by the first matching row:

   | State | Condition |
   |---|---|
   | children | one or more entries whose key starts with `<topic key>::` or whose `parent_id` equals the topic key |
   | legacy | one or more entries with `legacy_split: true` whose `lesson_file` equals the point's `extracted_file_path` |
   | whole-topic | an entry exists under the topic key |
   | same-file | extracted-file points only (`extracted_file_path` set): one or more entries of any kind (whole-topic, child, or legacy) whose `lesson_file` equals `extracted_file_path`, under a different topic key — the point was already tracked from another lesson |
   | new | none of the above |

   A point without `extracted_file_path` can never be `same-file`.
4. **Confirm topic list.** Print the full numbered list of grammar headers
   discovered in step 3, with each point's use cases nested under it when
   it has 2 or more (see this skill's own **Session header and footer**
   below for the exact format) — the whole list, no subset selection. Ask
   the user to confirm before proceeding. On cancel, end the session with no
   writes (no `grammar-state.json` changes, no `.ics` file).
5. **Study Mode, every topic, in order.** On confirmation, load
   `.cowork/skills/practice-grammar/practice-grammar-study-mode.md` and
   enter directly at its **Step 2** (`2a` explanation → `2b` choice prompt →
   `2c` branch, including the optional `2d` Practice sub-loop exactly as it
   works today) for every topic from step 3, in lesson order, treated as
   already "selected." That file's own **Step 1** (topic-selection prompt)
   is never shown and never executed for this trigger — this skill supplies
   the full topic list directly instead. Pass the same context Study Mode
   already expects: `batch_topics` (the step-3 topic list), `user_answers:
   {}` (always empty for this trigger — Study Mode's existing
   answer-retrieval fallback in `2a` already handles an empty/missing answer
   with no change needed there), `vocab_pool` (the step-3 vocab pool).
   Before entering Study Mode, load `.cowork/progress/grammar-state.json`
   (create-as-empty if missing) to pick up prior `weak_points` per grammar
   point and pass those along too — this load was previously done by
   `scheduled-grammar-practice.md`'s Batch-loop mechanics, which this trigger
   no longer invokes at all, so this step performs it directly. If the user stops/ends
   mid-loop, end the session immediately — nothing is written, since no
   self-eval scores exist yet.
6. **Return control after the last topic; collect self-eval.** When Step 2's
   loop reaches "Continue" on the last topic (which
   `practice-grammar-study-mode.md`'s own `2c` text says would "proceed to
   Step 3"), control returns here instead — that file's own **Step 3**
   (batch/"Next batch/Finish" routing) is never entered for this trigger.
   Once control returns: print the topic list again (same nested format as
   step 4). Ask for self-eval scores (see this skill's own **Session header
   and footer** below for the exact prompt format), 1–4 scale (1=fail,
   2=hard, 3=good, 4=easy — same scale/meaning as the exercise self-scoring
   in `_practice-grammar-common.md`). No weak_points are collected in this
   step — always `[]` for this trigger's entries. Accepted replies (Q1):
   - **Default — one score per topic:** bare numbers in order, one per
     topic (e.g. `3 4 2`). Each topic's score is copied to all of its
     use-case entries.
   - **Per-use-case on the topic line:** one line per topic, `<topic number>: <scores>`,
     where `<scores>` is either one number (copied to all use cases) or
     exactly K space-separated numbers for a topic with K use cases, in the
     nested order (e.g. `2: 3 4 2`). Every topic must have a line.
   - **Expanded:** reply `expand` → print every use case as its own
     numbered line (`<topic>.<n> <grammar_header> — <label>`; topics with
     one use case get one line) and ask for one score per line in order,
     bare numbers.
   Invalid or out-of-range reply (wrong count, a value outside 1–4) →
   re-prompt once → if still invalid, cancel without writing.
7. **Persist.** Build `session_scores` per point according to its step-3
   state (identity fields: `lesson_file` per the "Per-point `lesson_file`
   source" rule in `scheduled-grammar-practice.md`'s **Persistence and
   Calendar sync**; `grammar_header` = the lesson heading):

   | Point state | Use cases | `session_scores` entries |
   |---|---|---|
   | new | 1 | one entry under the topic key: `{score, weak_points: [], grammar_header, lesson_file}` |
   | new | K ≥ 2 | K new children, key `<topic key>::<use_case_id>`, each `{score: <its use-case score>, weak_points: [], grammar_header, lesson_file, use_case_id, use_case_label, anchor, parent_id: <topic key>}`. Children are created directly with the first-review rules (`practice-grammar-srs.md`); **no parent entry is created**. |
   | whole-topic | 1 | the existing entry under the topic key, `{score, …}` |
   | whole-topic | K ≥ 2 | the topic key with `use_case_scores` → split with retire/inherit (`practice-grammar-srs.md` → **Split algorithm**) |
   | children | any | each existing child scored as a scoped entry with the score of its `use_case_id`; a use case with no child yet → apply the common file's Q6 warning (`New use case '<label>' found in <file> — create entry? (y/n)`), on `y` add a new child with that use case's score and first-review rules |
   | legacy | any | each `legacy_split` entry of that file gets one score: the score of its `use_case_id` if it has one, otherwise the topic score (or, with per-use-case scores given, the lowest of them). No new entry is created. |
   | same-file | any | the matched entries are scored **as if they were this point's entries**, using the row of their own kind above (scoped children → the score of their `use_case_id`, Q6 for a use case with no child; whole-topic entry → `score` for 1 use case, `use_case_scores` + split for K ≥ 2; legacy entries → the legacy rule). **No new entry is created** under this lesson's topic key. Extra Step B fields: (1) every matched entry's item gets `"also_lessons": ["<lesson-code>"]` unless that code is already the entry key's own prefix (`load-control.py` appends it to the existing list, deduplicated); (2) the would-be topic key `<lesson-code>::<slug>` goes into the `"aliases"` list of exactly one item: the matched whole-topic entry's item when it is still an input key (not split this session), otherwise the first matched key in session order. The skill never writes `key_aliases` itself — it is part of the single Step B write. |

   **Duplicate-guard backstop.** If Step B exits 1 with a `DuplicateError`
   (a point was classified `new` but its file is already tracked), print the
   message, re-classify that point as `same-file` against the existing key
   the message names, apply `practice-grammar-srs.md` Step A to those
   re-classified existing entries only (they were not in the first Step A,
   so nothing is applied twice), then re-run Step B with the corrected
   payload (`practice-grammar-srs.md` → **Recovery after exit 1**).

   Call `.cowork/skills/practice-grammar/practice-grammar-srs.md` directly
   with `scope="lesson"`. Persistence goes through `load-control.py` like the
   scheduled scopes (Q2) — there is no direct `today + interval_days`
   write, so DAILY_CAP / WEAK_CAP apply. Then run `ics-export.py --mode
   session` with exactly the keys written (child keys after a split, never a
   retired parent key).

Don't skip any step. Start practicing immediately after the user triggers
the skill.

---

## Session header and footer

**Topic-list-confirm format** (Workflow step 4 and, reprinted, step 6):

```
<lesson-code> — N grammar points (E use-case entries):
  1. <grammar_header_1>
  2. <grammar_header_2>
     a. <use_case_label_1>
     b. <use_case_label_2>
  ...

Study all topics? (yes / cancel)
```

Use-case lines (`a.`, `b.`, …) appear only under points with 2 or more use
cases. `E` = total number of entries the session will write (1 per
single-use-case point, K per K-use-case point).

**Self-eval-scores prompt format** (Workflow step 6, after the reprinted
topic list above):

```
Score each topic 1–4 (1=fail, 2=hard, 3=good, 4=easy). Reply with the N scores in order, e.g. `3 4 2` — the topic score is used for all its use cases.
Per-use-case scores: one line per topic, e.g. `2: 3 4` — or reply `expand` to score each use case on its own line.
```

**Session-complete footer** (Workflow step 7, after persistence):

```
Session complete — <lesson-code> (N grammar points, E entries written)
```

This one-line footer fully replaces the old Solid/Needs-practice breakdown
for this trigger — no per-point classification is shown.

---

## Study Mode

This skill enters `.cowork/skills/practice-grammar/practice-grammar-study-mode.md`
directly at its **Step 2**, per Workflow step 5 above — bypassing that
file's Step 1 (topic-selection prompt) entirely and never reaching its
Step 3 (batch/"Next batch/Finish" routing). See Workflow step 5 for the
exact invocation contract (topics passed, context, mid-loop stop behavior).

---

## Persistence

Call `.cowork/skills/practice-grammar/scheduled-grammar-practice.md`'s **Persistence and
Calendar sync** directive with `scope="lesson"`. For this trigger, this is
invoked from Workflow step 7 — after Study Mode and the post-study
self-eval — not before Study Mode as in the old flow.

---

## Never touch

- Lesson files under `JPLessons/` (read-only — never write)
- `<!--ID: -->` lines anywhere
- `TARGET DECK` lines
- Do not run `git push` or any remote git operation
- See `.cowork/skills/practice-grammar/_practice-grammar-common.md`'s own Never-touch list for
  the full shared rule set (this skill loads that file for everything else)
