---
name: scheduled-grammar-practice
description: >
  Interactive grammar practice session sourced from the spaced-repetition state
  file rather than a single lesson — selects grammar points scheduled for today
  or overdue for review across all lessons, loading each source lesson/extracted
  file lazily. Generates exercises, grades answers, and writes results back to
  the spaced-repetition state file. Requires an explicit scope keyword in the
  request — "today", "today's topics", "overdue", "due today", "drill overdue
  topics". Does NOT match lesson-code/filename-shaped input (e.g. "practice
  UN5GL14") — that shape belongs to lesson-grammar-practice instead.
---

# Scheduled Grammar Practice Skill

## Trigger

User says any of:
- "practice today's topics" / "practice grammar due today" / "drill today's grammar" → scope = TODAY
- "practice overdue topics" / "practice overdue grammar" / "drill overdue topics" → scope = OVERDUE

This skill only matches when the request contains an explicit scope keyword
("today", "today's topics", "overdue", "due today"). It does not match
lesson-code/filename-shaped input such as "practice UN5GL14" — that shape
belongs to `lesson-grammar-practice`.

---

## Scope resolution

This section runs immediately once scope = TODAY or scope = OVERDUE is
determined from the Trigger. It produces `selected_entries` — a list of
grammar point entries — which the session machinery then consumes exactly
as if they came from a single lesson file.

### Common definitions for both flows

- **Weight** of an entry = its exercise count in this session (`_practice-grammar-common.md` → **Grammar point ID** → Entry weight): 1 for scoped and legacy hand-split entries; for whole-topic entries the `use-cases.py list` count of the linked file (min 1); 1 when `lesson_file` is not under `grammar-index/grammar/`.
- **Sibling group** = entries sharing a non-null `parent_id`, or, for `legacy_split: true` entries, sharing a `lesson_file`. Every other entry is a group of its own. A group's weight = sum of its entries' weights.
- **Grammar point** (for the `M grammar points` count) = one distinct `parent_id`; whole-topic and legacy hand-split entries count one each per key, except that legacy hand-split entries sharing a `lesson_file` count as one.
- Read the top-level `key_aliases` object together with `grammar_points` (treat as `{}` if absent). It is used only to resolve old keys named by the user or by other skills; aliased keys are never drilled themselves (they no longer exist in `grammar_points`).
- **Load-control command.** Every `load-control.py` call in this file runs from the vault root as `python3 .cowork/scripts/load-control.py --state .cowork/progress/grammar-state.json --rules .cowork/progress/load-control-rules.json --today <today_ISO> <mode flags>`. Below it is written `load-control.py <mode flags>`.
- **Duplicate audit** — in both flows, at step 1, run `load-control.py --check-duplicates` (read-only, no stdin).
  - Exit 0 → print nothing.
  - Exit 2 → print `Warning: duplicate grammar-state entries found:` followed by every line the script printed (`DUPLICATE <lesson_file> [...]: key1, key2`), then continue the session. Never block.
  - Any other exit code → print `Warning: duplicate audit failed (exit <code>) — continuing.` and continue.
- **Skip-and-defer** — in both flows, at step 3, check every filtered entry against the **skipped with a warning line** conditions in **Edge cases** below. These checks read the files they need (lesson slice via the common file's **Loading a lesson file slice**, `use-cases.py container` for extracted files); keep what was read for **Multi-lesson file loading**, so each file is still read at most once.
  - Collect each failing entry's key and reason into `skipped_keys` (filter order). Reason strings: `no lesson_file`, `no grammar_header`, `file not found`, `pure container file`, `header not found`, `ambiguous header`.
  - If `skipped_keys` is non-empty, pipe it as a JSON array of keys to `load-control.py --defer` (no `--dry-run`; it never touches SM-2 fields, only `next_review` and `placed_weight`). For each script line `deferred <key>: <old> → <new>` print `Skipped and deferred: <key> (<reason>) → <new> — fix or delete this entry.`
  - If `--defer` exits 1, print its stderr, then `Skipped (not deferred): <key> (<reason>) — fix or delete this entry.` per key, and continue.
  - Entries in `skipped_keys` are removed from the session and excluded from the backlog count, the overdue count, every exercise total and the cap.
- **Backlog warning** — in both flows, after skip-and-defer, count entries with `next_review < today` (overdue), excluding `skipped_keys`. If that count > `DAILY_CAP × 5` (`DAILY_CAP` from `.cowork/progress/load-control-rules.json`, default 10):
  1. Print `Backlog: X reviews ≈ Y days at DAILY_CAP — consider pausing new lessons.` where X = overdue entry count and Y = ceil(sum of overdue weights / DAILY_CAP).
  2. Ask `Run load-control.py --respread-overdue to spread the backlog from tomorrow? (dry-run first)` and wait.
  3. On "yes": run `load-control.py --respread-overdue --dry-run`, print its per-day table and its `Last placement date:` line, then ask `Write this spread? (y/n)`. On `y`: run `load-control.py --respread-overdue` (no `--dry-run`), print its output, re-read `grammar-state.json` and continue from step 2 of the current flow (in the OVERDUE flow the moved entries are no longer overdue, so step 4 ends the session with its "No overdue" message). On `n`: continue the session unchanged.
  4. On "no": continue the session unchanged.

  Respread changes only `next_review` (and `placed_weight`) — never SM-2 fields. It is a reusable recovery tool after missed days, not a one-time step.

### TODAY flow

1. Read `.cowork/progress/grammar-state.json` (`grammar_points` and `key_aliases`). If missing, treat state as empty. Run the duplicate audit.
2. Filter entries: keep only those where `next_review` is a valid ISO date (YYYY-MM-DD) AND `next_review == today` (exact string equality). Entries where `next_review < today` are NOT included. Entries where `next_review > today` are NOT included.
3. Apply the silent edge-case skips (see **Edge cases** below), then skip-and-defer, then the backlog warning.
4. **Live weights and cap.**
   1. Compute each remaining entry's live weight (Common definitions → Weight; `use-cases.py list` count for whole-topic entries, same as the OVERDUE flow).
   2. For each entry that has a `placed_weight` field whose value ≠ its live weight, print `<grammar_header>: placed as <placed_weight>, now <live> use cases`. Entries without `placed_weight` print nothing.
   3. Live total X = sum of live weights. If X ≤ `DAILY_CAP`, go to step 5.
   4. If X > `DAILY_CAP`: order the entries into sibling groups exactly as in step 6, then apply the OVERDUE step-7 cut-off with R = `DAILY_CAP`: walk the groups in order with a running total, add a whole group while `running total + group weight ≤ DAILY_CAP`, stop at the first group that would exceed it (never split a group, never skip ahead). Exception: if the very first group alone exceeds `DAILY_CAP`, take that group only and print `The first grammar point alone needs W exercises — taking it so the session is not empty.`
   5. Leftover groups = every group not taken. Print `Today's load is X exercises (cap DAILY_CAP) — deferring N grammar points.` (N = grammar points in the leftover groups, Common definitions → Grammar point). Pipe the leftover groups' keys, in group order, as a JSON array to `load-control.py --defer` — automatically, with no prompt and no `--dry-run`. Print every line the script outputs (`deferred <key>: <old> → <new>`). Remove the leftover entries from the session.

   This guarantees today's session has at most `DAILY_CAP` exercises, except when the first sibling group alone exceeds `DAILY_CAP`.
5. If 0 entries remain: print `Nothing is scheduled for today.` and stop.
6. Order the entries so each sibling group is contiguous (keep the state-file order of the group's first entry). Print `X exercises (Y grammar points) scheduled for today.` (X = sum of live weights) and proceed to session.

### OVERDUE flow

1. Read `.cowork/progress/grammar-state.json` (`grammar_points` and `key_aliases`). If missing, treat state as empty. Run the duplicate audit.
2. Filter entries: keep only those where `next_review` is a valid ISO date (YYYY-MM-DD) AND `next_review < today` (strictly less than — NOT <= and NOT ==). Entries where `next_review == today` are NOT included.
3. Apply the silent edge-case skips (see **Edge cases** below), then skip-and-defer, then the backlog warning.
4. If 0 entries remain: print `No overdue grammar points — you're up to date.` and stop.
5. Sort remaining entries by `next_review` ascending (most overdue first), ties by key. Then form sibling groups: a group takes the position of its most overdue member, and all its overdue members follow it contiguously.
6. Print `X overdue entries ≈ Y exercises. How many exercises? (suggested: <DAILY_CAP>)` (X = entry count, Y = sum of weights) and wait for the user reply.
7. Parse user reply R — evaluated in this exact order:
   - R is `"all"` → use every group (no extra message).
   - R is a positive integer ≥ Y → use every group; if R > Y print `Only Y overdue exercises found — using all.`
   - R is a positive integer < Y → walk the groups in order with a running total of weights. Add a whole group while `running total + group weight ≤ R`; stop at the first group that would exceed R (never split a group, never skip ahead to a smaller later group). **Exception:** if the very first group alone exceeds R, take that group only and print `The first grammar point alone needs W exercises — taking it so the session is not empty.`
   - R is invalid (non-integer, negative, zero) → ask once more with the identical prompt. If still invalid: print `Invalid selection — session cancelled.` and stop.
8. Print `Starting session with X exercises (Y grammar points).` and proceed to session.

### Multi-lesson file loading

Once `selected_entries` is resolved:

1. Collect unique `lesson_file` values from `selected_entries`.
2. **Source-type branch** — for each `lesson_file` path, determine its source type before loading. Load lazily in both flows — only read a file on first demand. Each path is read at most once.
   - Path starts with `grammar-index/grammar/` → **extracted-file flow** (2a below).
   - Otherwise → **lesson-file flow** (2b below).

   **2a. Extracted-file flow:**
   - Call `.cowork/skills/practice-grammar/_practice-grammar-common.md`'s **Loading an
     extracted grammar file** routine on this `lesson_file` path. That
     routine performs the whole-file read, frontmatter parse, container-file
     guard (skip with warning only if `use-cases.py container` prints `true`
     — a pure container; a drillable file with `## Sub-topics` is loaded
     without that section), `grammar_header`
     resolution (file H1, with mismatch warning but no skip), and
     `body_text` assembly. The file is read once; each entry pointing at it
     then gets its body via that file's **Scope dispatch** (whole file for
     whole-topic entries, `use-cases.py section … --anchor` for scoped
     entries, with the unresolved-anchor fallback defined there).

   **2b. Lesson-file flow:**
   - Call `.cowork/skills/practice-grammar/_practice-grammar-common.md`'s **Loading a lesson file slice** routine on this `lesson_file` path (the shared `awk '/^# Summary$/{exit}' "$LESSON_FILE"` extraction).
   - For each selected entry, locate `grammar_header` in the loaded slice by searching `# 文法` and `# Vocabulary` sections for a `## Heading` match. Strategy: exact → case-insensitive → whitespace-normalised. If no match, or more than one match (ambiguous): the entry was already put into `skipped_keys` and deferred at Scope resolution step 3 (this same match runs there), so it never reaches this point.
   - **Migration note:** role-based parsing can change the drill-point set for lessons first drilled under older level-based rules. `grammar-state.json` entries whose `grammar_header` no longer matches any heading are skipped with a warning (per the no-match rule immediately above) — when that warning fires, tell the user which entry was orphaned so they can re-practice the lesson or delete the stale entry.
3. Build merged vocab pool — see **Vocabulary base** below for how extracted-file topics contribute. For lesson-file entries the pool is unchanged: union of all `# ごい` + `# ひょうげん` tagged lines from all loaded lesson files (parsed per the common file's Vocab pool base rules). Deduplicate by Japanese form (full kanji+reading string). When the same form appears in multiple lesson files, keep the first occurrence (session-list order).
4. If all lesson/extracted files fail to load: print `Error: no lesson files could be loaded — session cancelled.` and report all warnings. Stop.

**The counts shown to the user are derived solely from `grammar-state.json`** (plus `use-cases.py list` for weights) — the entry count equals the number of entries passing the date filter, minus `skipped_keys` (warned-and-skipped entries, deferred at session start — see **Skip-and-defer**), minus entries deferred by the TODAY cap. Silently-skipped entries are unchanged: their `next_review` is invalid, so they never pass the date filter.

### Edge cases

The following cause an entry to be skipped **silently** (no output):
- `next_review` missing, null, empty, or not a parseable YYYY-MM-DD date.

The following cause an entry to be skipped **with a warning line**. They are checked at step 3 of both flows; every such entry goes into `skipped_keys` and is deferred with `load-control.py --defer` (see **Skip-and-defer** — the `Skipped and deferred: …` line is the warning):
- `lesson_file` missing or empty.
- `grammar_header` missing or empty.
- Lesson/extracted file path not found on disk.
- Lesson-file flow only: `grammar_header` not found in lesson file after all match strategies.
- Lesson-file flow only: `grammar_header` matches more than one heading in the lesson file (ambiguous).
- Extracted-file flow only: the file is a pure container (`python3 .cowork/scripts/use-cases.py container "<file>"` prints `true`) — never drilled. A file with `## Sub-topics` that also has its own `## Structure`, `## Examples` or numbered `## N.` sections is **not** skipped.

The following cause a warning line but do **not** skip the entry (extracted-file flow only):
- The entry's stored `grammar_header` differs from the file's H1 — the H1 is authoritative; continue using it.
- A scoped entry's `anchor.text` does not resolve (`use-cases.py section` exit 2) — warn, use the whole topic for this session, still 1 exercise, score recorded against the scoped entry (see `_practice-grammar-common.md` → **Scope dispatch** → Unresolved anchor, including the re-split offer).

---

## Parsing — scope-only additions

The common file (`_practice-grammar-common.md`) covers Grammar-topics
parsing, Vocab-pool base parsing, and Grammar point ID construction for the
base case. This section covers what only this trigger ever needs, layered on
top of the common file's rules.

### Use cases and exercise count — extracted-file entries

There is no separate semantic sub-group rule. Use cases come only from
`.cowork/scripts/use-cases.py` (Structure 2 numbered `## N. …` sections),
and the body and exercise count of every entry follow the common file's
**Scope dispatch**, **Use case extraction** and **Exercise generation**
rules:

- Scoped entry → 1 exercise from its anchored section.
- Legacy hand-split entry → 1 exercise focused on its `grammar_header`.
- Whole-topic entry → 1 exercise per use case; split after the session when
  there are 2 or more (`practice-grammar-srs.md` → **Split algorithm**).

Structure 1 word-type sub-groups (`### Verb`, `### Noun`, H3 variants,
bullets) are one use case. The use case label never appears in the
exercise prompt.

### Vocabulary base (`Vocabulary/*.md` — extracted-file topics only)

Extracted-file topics have no lesson `# ごい`/`# ひょうげん` pool of their
own (the file itself contains no vocab section). When a session includes at
least one extracted-file topic, supplement the pool from `Vocabulary/*.md`:

- Source: every `.md` file directly under `Vocabulary/` (**top level only**) — skip the `Vocabulary/JLPT-decks/` subdirectory entirely.
- Collect only **plain tag lines** — never lines inside an Anki card-format block.
- **Block-boundary rule (explicit, mechanical)** — real files mix both formats, so apply this test to every `#w`/`#wc`/`#wp` line encountered:
  - A **card block** starts at a tag line whose next non-blank line is a card-field line (e.g. `ほんやく:`, `Przykład:`, `informal:`, `polite:`, `sonkeigo:`, `kenjougo:`, or any other `Label:` line). The block ends at the next `<!--ID:-->` line, **inclusive**, or at the next `---` separator line — whichever comes first. Never read past a card block's closing `<!--ID:-->` line back into plain-line collection; treat it strictly as the block's closing boundary.
  - A **plain usable line** is a `#w`/`#wc`/`#wp` tag line whose next non-blank line is **not** a card-field line — i.e. it is another tag line, a `---` separator, or end of file. Collect these into the pool.
  - Files vary in how the two formats mix: `Interview.md`/`Car.md` separate card blocks with `---`; `Bank-vocabulary.md`/`Post-vocabulary.md`/`Slownictwo-kolejowe.md` interleave plain tag lines directly between card blocks with no `---` separator; a file can also be 100% cards (e.g. `Interview.md`), yielding zero usable lines — that's fine, just move to the next file.
- For each usable line, parse `{japanese, reading, translation, type}` exactly as in the common file's lesson vocab pool, but the parsing must be **tag-position-agnostic**: the lesson-pool format is tag-last (`日本語（よみ）- translation #w`), while real `Vocabulary/*.md` plain lines are tag-first (`#w 日本語（よみ）- translation`). Accept both orders.
- Prefer topically relevant words when drawing from this base for a given extracted-file topic (best-effort judgment — deterministic topic_slug-to-file matching is Phase 2, not implemented here).

**Mixed-session pool merge**: the final pool for a session = union of
(lesson `# ごい`/`# ひょうげん` pools, from lesson-file entries) +
(Vocabulary base, from extracted-file entries). Apply the existing
dedup-by-Japanese-form rule across the merged pool (keep first occurrence,
session-list order). The existing outside-vocab rule (strict N5, used only
when the pool cannot express the grammar point) remains the final fallback
and is unchanged.

---

## Metadata-driven exercise generation (extracted-file topics)

This section applies only to grammar points loaded via the **extracted-file
flow** (Multi-lesson file loading, step 2a above). Their frontmatter fields
(`confused_with`, `register`, `function`, `topic_slug`) unlock additional
exercise-generation options beyond the base rules in
`_practice-grammar-common.md`'s **Exercise generation** section.
Lesson-file topics are unaffected — nothing in this section changes their
behavior.

### confused_with — Type 2 sourcing and minimal-pair contrast

- **On-demand distractor sourcing.** For an extracted-file topic, Type 2 distractors may be drawn from its `confused_with`-linked patterns **even when those patterns are not part of the current session**. Load `grammar-index/grammar/<slug>.md` on demand, read-only, solely to retrieve its pattern name (H1, or frontmatter `pattern` if the H1 is unavailable). This relaxes, for extracted-file topics only, the base Type 2 constraint that confusable forms must come from within the lesson itself.
- **Test-line seeding.** The pre-authored `— test: <question>` line under `## Often confused with` seeds Type 2 / Type 6 prompts — build the discrimination the exercise tests from that contrast question. Wrong-answer feedback quotes or derives from the test line. **Scoped entries:** use a test line only if it is about the anchored use case — i.e. the test line or its counterpart pattern names the use case's label, its key form, or a sentence pattern that appears in the anchored section. Otherwise ignore that test line for this entry (it belongs to a sibling).
- **Broken reference fallback.** If a `confused_with` slug does not resolve to an existing file under `grammar-index/grammar/` (confirmed live example: `o-go-v-masushimasu.md` lists `o-go-v-masukudasai`, but the real file is `o-go-v-masukudasai-respectful-request-form.md`), silently skip that specific pairing and fall back to ordinary Type 2 distractor selection for the topic. Never print a warning for this — it is a data-quality issue in the extract-grammar pipeline's output, outside this skill's control, and must never block or interrupt a session.
- **Minimal-pair contrast exercise.** When both halves of a `confused_with` pair are due in the same session **and land in the same generation batch** (batch-split prompt below — batches are formed at sibling-group boundaries with no `confused_with`-awareness), generate one contrast exercise (built from the pair's test line) that **replaces** one exercise of each of the two entries. Do this at most **once per `confused_with` file pair** per session (if several scoped siblings of the pair are due, pick one entry on each side — the ones whose anchored use case the test line is about, else the first in session order). The session total T decreases by 1 per merge. The self-evaluation score from this one exercise is the score of **both** entries (same score and weak_points for both keys).
  - **Phase-1 batching constraint (known limitation).** If both halves of a pair land in the **same** batch, apply the minimal-pair replacement above. If they land in **different** batches, do **not** attempt a cross-batch merge — treat each topic independently with ordinary Type 2 distractors (using the on-demand lookup above, which works regardless of batching). This gap is fully resolved by Task C's `topic_slug`-based batching (Phase 2, deferred) and is out of scope for Phase 1.
  - **`Exercise N / T` total.** `T` must be computed **after** pair-merging is applied, at session start — the progress indicator (see the common file's Interaction flow section) must reflect the merged (post-replacement) count, not the pre-merge count.

### register — situation matching and transformation flavor

- Exercise situations for an extracted-file topic must match its `register` frontmatter value **and** the prose in its own `## Register` section — never default to a generic "polite" or "formal" flavor without reading that section.
- `register` is file-level and applies as is to every entry of the file, scoped or whole-topic.
- **`register: polite`** — situations should be business/service/customer scenarios. One of the topic's existing use-case exercises may take a **plain ↔ keigo transformation** form (student converts a given plain-register sentence to the keigo pattern, or vice versa) as an **alternative form** — this does not add an exercise, it replaces the form of one that would exist anyway; session length is unchanged.
- **`register: tiered`** (confirmed live examples due day one: `teineigo-polite-expressions.md`, `uchi-soto-in-group-out-group.md`; `teineigo-polite-expressions.md` has a `## Sub-topics` section but is not a pure container, so it is drilled with that section excluded from `body_text`) — do **not** apply the polite-transformation flavor above. Instead, build situations that exercise the register-**selection** logic itself: e.g. the ウチ・ソト (in-group/out-group) boundary decision, or tier-escalation across a formality scale (ます／です → ございます／でございます). Read the pattern's own `## Register` section prose for the specific selection rule to drill — which parties, which contexts trigger which tier — rather than inferring a generic transformation.

### weak_points ↔ confused_with synergy

When a stored `weak_point` string for an extracted-file topic names a
pattern confusion (e.g. `"だけ vs しか"`), look up that topic's
`confused_with` list, load the counterpart file (same on-demand, read-only
rule as above), and build a targeted discrimination drill from its test line
and pattern name — this takes priority over a generic weak-point-biased
exercise for that topic (i.e. it overrides the common file's generic
Weak-point bias rule for extracted-file topics specifically).

---

## Batch-loop mechanics

**Load weak points.** At session start (before generating any exercises),
load `.cowork/progress/grammar-state.json` — if the file does not exist yet,
treat state as empty. Pick up any prior `weak_points` for the session's
grammar points so exercises can stress them.

Run the session as a loop over batches, parameterized by `num_batches` (the
lesson trigger always fixes `num_batches = 1` with no batch-split prompt;
the scheduled trigger resolves `num_batches` via its own batch-split prompt
before calling this loop):

For each batch B (1 to `num_batches`):

a. **Generate exercises for this batch's topics only** (see the common
   file's **Exercise generation** and the Use case extraction subsections
   under **Parsing**). Apply weak_point bias per topic. `N` = total
   exercises across the full session (sum across all batches, fixed after
   the first batch).
b. If `num_batches` > 1: print `Batch B / num_batches` before presenting exercises.
c. Present exercises for this batch (see the common file's **Interaction
   flow**). Collect user answers and self-scores.
d. Record self-scores and weak_points for this batch in memory. Do NOT write grammar-state.json yet.
e. After self-evaluation scores are collected for batch B:

   > **BETWEEN-BATCH GATE — MANDATORY. After collecting self-scores for any batch,
   > ALWAYS present the Study mode / Next batch prompt and wait for user input.
   > NEVER auto-advance to the next batch or to post-session. This is the most
   > important interaction rule in this skill.**

   - If the user asks an off-topic question at either prompt below, answer it and re-present the same prompt.
   - If B < `num_batches` (non-last batch): print `Batch B / num_batches complete.` then ask:
     ```
     Next batch / Study mode
     ```
     - "Next batch" (or equivalent affirmative) → continue to batch B+1.
     - "Study mode" → enter Study Mode for the topics in batch B (see **Study Mode** section). After Study Mode exits, ask again: `Next batch / Finish` (same rules as Step 3 of `practice-grammar-study-mode.md`).
   - If B == `num_batches` (last batch): immediately after self-evaluation scores are collected for this batch, run the session-summary, persistence, and calendar-sync steps unconditionally (write the session summary, persist to `grammar-state.json`, write the calendar `.ics` — see **Session summary** and **Persistence and Calendar sync** sections below). This happens before any prompt is shown; it is no longer gated behind a user choice. Then ask:
     ```
     Study mode / Finish
     ```
     - "Study mode" → enter Study Mode for the topics in the last batch. Session data is already saved at this point — Study Mode is purely supplementary practice. After Study Mode exits, end the session (nothing further to persist).
     - "Finish" (or equivalent affirmative) → end the session immediately.
     - **Guard — "stop"/"end" at this prompt.** If the user types "stop" or "end" in reply to this `Study mode / Finish` prompt, treat it as a no-op alias for "Finish" — end the session immediately. Do **not** re-invoke `practice-grammar-srs.md`, do not rewrite `grammar-state.json`, and do not write a second `.ics` file. This overrides the general Early-exit rule below for this specific prompt only, since persistence for this batch (and the whole session) already happened one step above.
   - **Early exit:** if the user types "stop" or "end" as a standalone message at any other point mid-session (i.e. not in reply to the last-batch `Study mode / Finish` prompt above), load `practice-grammar-srs.md` and write grammar-state.json and .ics for all scores collected so far, print the partial session summary, and end immediately. "stop" is no longer offered as a named option in the between-batch prompt.

Don't skip any step in this loop. Start practicing immediately after the
user triggers the calling skill.

---

## Session summary

**Batch sessions:** print the session summary once — after the last batch
completes, or when the user types "stop". The summary covers only the
grammar points that were actually drilled. Do not print a summary after each
individual batch.

After the last exercise, show a compact summary. SM-2 tracks **per entry**
(one entry per use case), so rows are per entry, grouped under their grammar
point.

```
Session complete — <header> (N exercises across M grammar points)

Solid:
  ✓ Vないで ください                               score 4
  を particle
    ✓ を particle — Object marker                 score 4
    ✓ を particle — Departure point               score 3

Needs practice:
  ✗ 名詞 + 中（ちゅう・じゅう）  scores 4 / 2 / 1 — split into 3 entries — じゅう whole-area reading failed
  ✗ Counter 本 — Counting long objects            score 1 — sound changes (いっぽん, さんぼん)

Next review dates written to grammar-state.json. Calendar file: japanese-grammar-review-<timestamp>.ics written to vault root.
```

`<header>` is supplied by the calling trigger skill — see that skill's own
session-summary footer text for the exact wording it plugs in here.

Rules:
- **Scoped row:** `<grammar_header> — <use_case_label>  score N`. When 2 or more scoped rows of the same `parent_id` are in the same section (Solid or Needs practice), print the `grammar_header` once as a group line and indent the rows under it.
- **Legacy hand-split row:** `<grammar_header>  score N` (no label).
- **Whole-topic row:** `<grammar_header>  scores a / b / c`, one score per use case in file order; if it was split this session, append `— split into K entries`. A single-use-case whole-topic row shows `score N`.
- A row goes to "Needs practice" if any of its scores is 1–2; for a whole-topic row also name the use case that failed.
- `N` in the footer = exercises actually shown (after minimal-pair merges); `M` = grammar points as defined in **Scope resolution** → Common definitions.

---

## Persistence and Calendar sync

For the last batch, this happens immediately upon reaching self-evaluation
completion for that batch — before the `Study mode / Finish` prompt is shown
— not after the user chooses to finish. (For an early "stop"/"end" at any
other point mid-session, this also runs immediately with scores collected so
far.) Read `.cowork/skills/practice-grammar/practice-grammar-srs.md` and follow its
instructions. Pass to it:
- `session_scores`: dict keyed by entry key → `{score, weak_points, grammar_header, lesson_file}`, plus `use_case_scores` for whole-topic entries with 2 or more use cases, and identity fields for new entries (full shape in `practice-grammar-srs.md` → **Context required**)
- `session_grammar_ids`: ordered list of entry keys practiced this session
- `today`: ISO date (YYYY-MM-DD)
- `scope`: one of `"lesson"`, `"TODAY"`, `"OVERDUE"` — set by whichever trigger skill calls this directive (`lesson-grammar-practice.md` always passes `"lesson"`; `scheduled-grammar-practice.md` passes `"TODAY"` or `"OVERDUE"` depending on which flow resolved the session)

**Per-point `lesson_file` source.** For each point in `session_scores`, the
`lesson_file` value passed to `practice-grammar-srs.md` defaults to the
session's resolved lesson file path. If the point's parsed triple carries
`extracted_file_path` (set only by `_practice-grammar-common.md`'s
**Extracted-file linkage (fresh-discovery detection)** subsection —
populated only during `lesson-grammar-practice`'s fresh-discovery parse, and
only when the container-file guard there passed), use `extracted_file_path`
instead. `grammar_header` is unaffected — always the lesson heading text
already parsed, regardless of which `lesson_file` value is used.

Passing a different `lesson_file` for an already-existing entry is safe:
`lesson_file` and `grammar_header` are identity fields written only when a
`grammar-state.json` entry is created for the first time and left untouched
on every later update — enforced at both write sites (see
`practice-grammar-srs.md`'s generic Persistence section and Step A wording,
and `load-control.py`'s `merge_and_write()`).

Study Mode exercises are excluded — only include grammar points that
received self-evaluation scores from the main batch exercises.

---

## Workflow

1. **Resolve scope and `selected_entries`** — see **Scope resolution** above.
2. **Load source files** — see **Multi-lesson file loading** above (extracted-file flow in full; lesson-file flow delegates its awk-slice step to the common file's routine).
3. **Batch-split prompt.** After assembling `selected_entries` (already ordered with sibling groups contiguous — see **Scope resolution**):
   - Ask: "X exercises (Y grammar points) selected. How many batches would you like to split these into?" (X = sum of weights, Y = grammar points). Wait for a positive integer `num_batches`.
   - If `num_batches` == 1 or the user says "none" / "no split": set `num_batches = 1` (no batch headers, no between-batch prompts).
   - If `num_batches` > number of sibling groups: inform the user "Only G grammar-point groups available — running as a single batch." and set `num_batches = 1`.
   - If `num_batches` > 1: split only at sibling-group boundaries, never inside a group. Target per batch = ⌈X / num_batches⌉ exercises. Fill batch 1 with whole groups in order while its weight stays ≤ target (a batch always takes at least one group), then batch 2, and so on; the last batch takes all remaining groups. Do not reorder entries.
   - If the user gives an invalid answer (non-integer, negative, zero): ask once more with the same prompt. If still invalid: set `num_batches = 1`.
4. Load `.cowork/skills/practice-grammar/_practice-grammar-common.md` (for exercise generation, parsing, interaction flow, and grading) and run this file's own **Batch-loop mechanics** (above) with the resolved `num_batches` — this covers loading `weak_points`, exercise generation (via the common file's **Exercise generation** plus this file's **Metadata-driven exercise generation** for extracted-file topics), presentation via the common file's **Interaction flow**, and grading via the common file's **Grading**.
5. On completion, use this skill's own **Session header and footer** (below) plugged into this file's own **Session summary** / batch-prompt formats.
6. Persist via this file's own **Persistence and Calendar sync** directive with `scope="TODAY"` or `scope="OVERDUE"` (matching the resolved scope).

Don't skip any step. Start practicing immediately after the user triggers
the skill.

---

## Session header and footer

For scope sessions (TODAY / OVERDUE), use these header and footer formats —
they plug into the common file's generic batch-prompt layout and Session
summary format in place of a single-lesson variant:

**Session header — Today:**
```
Session: today's topics — M grammar points, N exercises (K lessons). Reply with all answers in one message.
```

**Session header — Overdue:**
```
Session: overdue topics — M grammar points, N exercises (K lessons). Reply with all answers in one message.
```

**Session summary footer — Today:**
```
Session complete — today's topics (N exercises across M grammar points)
```

**Session summary footer — Overdue:**
```
Session complete — overdue topics (N exercises across M grammar points)
```

`K lessons` = count of distinct lesson files successfully loaded. `M` =
count of grammar points (distinct `parent_id`; the key itself for
whole-topic entries; one per `lesson_file` for legacy hand-split groups) for
which at least one exercise will be generated. `N` = total exercises after
minimal-pair merges.

---

## Study Mode

Handled entirely by `.cowork/skills/practice-grammar/_practice-grammar-common.md`'s
**Study Mode** section — see that file for the invocation hookup. No
duplicate content here.

---

## Never touch

- Lesson files under `JPLessons/` (read-only — never write)
- `<!--ID: -->` lines anywhere
- `TARGET DECK` lines
- Do not run `git push` or any remote git operation
- See `.cowork/skills/practice-grammar/_practice-grammar-common.md`'s own Never-touch list for
  the full shared rule set (this skill loads that file for everything else)
