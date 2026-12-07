# JLPT Mock — Mock Exam Skill (N4, Sessions 1 & 2)

## Goal
A new self-contained skill, `jlpt-mock`, that runs a JLPT mock exam for **one** session at a time — Session 1 (言語知識：文字・語彙) or Session 2 (言語知識：文法・読解), never both. Questions come from stored mock sets in the vault. Claude grades the answers, prints results, maps questions to `grammar-state.json` topics where the mapping is reasonable, collects **one** self-evaluation per mapped topic, updates SM-2 dates for those topics, and offers a Study mode for weak points. Listening is out of scope.

## Approach
- **New skill only.** `.cowork/skills/practice-grammar/jlpt-mock.md` + a set-format reference `.cowork/skills/practice-grammar/_jlpt-mock-set-format.md`. **No existing skill is modified** (lesson-grammar-practice, scheduled-grammar-practice, _practice-grammar-common, practice-grammar-srs, practice-grammar-study-mode stay untouched). The skill re-implements the SM-2 table locally and only *calls* the existing scripts `load-control.py` and `ics-export.py` unchanged.
- **Stored sets, not live generation.** One file per set with questions + answer key + topic mapping, fixed and verified at creation time. Gives a stable answer key, retakes, and progress tracking.
- **Storage outside the published site.** `JPLessons/` is published to GitHub Pages (`_config.yml` does not exclude it). Sets (which may include user-imported official workbook questions — copyrighted) and results go to a new top-level folder `JLPT-Mock/`, added to `_config.yml` `exclude:`.
- **One evaluation per session.** Self-eval happens once, right after grading, and only for topics that exist in `grammar-state.json`. Study mode never asks for scores and never writes state.
- Trade-off: SM-2 logic is duplicated from `practice-grammar-srs.md` instead of shared — accepted, because the user explicitly does not want existing skills changed; the early-review rule differs anyway.

---

## Folder layout

```
JLPT-Mock/
  N4/
    sets/      N4-S1-set01.md, N4-S2-set01.md, ...
    results/   N4-S1-set01-<YYYYMMDDTHHMMSS>.md, ...
```

Completed sets are derived from `results/` (a set is "done" if any result file references its `set_id`). No extra state file.

## Set file format (`_jlpt-mock-set-format.md`)

Frontmatter:
```yaml
set_id: N4-S2-set01
level: N4
session: 2            # 1 = 文字・語彙, 2 = 文法・読解
source: claude        # claude | user-import
time_limit_min: 55    # S1 = 25, S2 = 55
format_version: 1
```

Body:
- `# 問題1` … `# 問題N` — each with the official-style instruction line (Japanese), then numbered questions with 4 options (`1・2・3・4`). S2 問題2 uses the ★ ordering format. S2 問題4–6 contain original passages (短文 ~100–200字, 中文 ~450字, 情報検索 notice ~400字).
- `# Answer key` (**never shown to the user before grading**) — one row per question:

| Q | 問題 | answer | category | tests | mapped_ids |
|---|---|---|---|---|---|
| 1 | 1 | 3 | kanji | kanji reading: 楽しい | — |
| 14 | 1 | 2 | grammar | 〜ことにした (decision) | UN4GLx::kotoni-suru |

- `category` ∈ `kanji` | `vocabulary` | `grammar` | `reading`.
- `tests` = short label of what the question actually tests (always filled).
- `mapped_ids` = zero or more `grammar-state.json` keys; filled only when the mapping is reasonable. One question may map to several topics. Never force a mapping.

Item counts (current format, ~approximate as in the real test):
- **S1 (25 min, 28 Q):** 問題1 漢字読み 7 · 問題2 表記 5 · 問題3 文脈規定 8 · 問題4 言い換え類義 4 · 問題5 用法 4
- **S2 (55 min, 29 Q):** 問題1 文法形式の判断 13 · 問題2 文の組み立て 4 · 問題3 文章の文法 4 · 問題4 短文 3 · 問題5 中文 3 · 問題6 情報検索 2

---

## Steps

1. **Create `JLPT-Mock/N4/sets/` and `JLPT-Mock/N4/results/`.**
2. **Edit `_config.yml`** — add `JLPT-Mock/` to `exclude:` so sets/results are never published. *(requires user permission)*
3. **Create `.cowork/skills/practice-grammar/_jlpt-mock-set-format.md`** — the schema above, item counts, validation rules (4 options per Q, exactly one correct answer, answer key complete, mapped_ids must exist in `grammar-state.json` at creation time, vocabulary/kanji within N4 range).
4. **Create `.cowork/skills/practice-grammar/jlpt-mock.md`** with these sections:

   **4.1 Trigger** — "jlpt mock", "mock exam", "jlpt mock session 1/2", "create mock set", "import mock set". Does not match lesson-code or today/overdue phrasing (no overlap with existing practice skills).

   **4.2 Session choice** — ask: `Session 1 (文字・語彙, 25 min) or Session 2 (文法・読解, 55 min)?` Never offer both.

   **4.3 Set selection** — list unused sets for that session; pick the lowest-numbered unused one (user may name a specific set, including a retake). If none unused → offer `Create new set / Retake a set`.

   **4.4 Set creation sub-flow** ("create mock set" or when none left) — Claude writes an original set in the format, then self-verifies every question (one unambiguous correct answer, distractors plausible but wrong, N4 level), builds the answer key, maps to `grammar-state.json` keys conservatively, saves to `sets/`. Grammar items should favour topics from `grammar-state.json` and `JLPT-N4-Grammar-List.md` so mapping is meaningful.

   **4.5 Import sub-flow** ("import mock set") — user pastes questions (text or screenshot) and optionally an answer key; Claude formats into the schema (`source: user-import`), solves/uses the key, maps, saves. Imported sets are never published (step 2).

   **4.6 Mock presentation** — re-validate `mapped_ids` against current `grammar-state.json` (drop missing ids with a note, never block). Print header `Mock: <set_id> — Session X, N questions, time limit T min. Reply with all answers in one message (e.g. 1-3 2-1 …).` Show the whole session at once, without the answer key. Wait for answers. Accept partial answers; unanswered = wrong.

   **4.7 Grading & results** — compare to the key. Print:
   - score per 問題 and total (`raw x/N`, %), plus a rough indicator: real pass needs ~50% overall and the Vocab/Grammar/Reading section minimum is 38/120 (~32%); one session ≈ half that section, so label it "estimate only — JLPT uses scaled scores".
   - for each wrong answer: correct option, why it is right, why the chosen one does not fit (format from `_practice-grammar-common.md` grading feedback, re-stated locally).
   - **Summary:** Strong points / Weak points, each item tagged `[mapped: <grammar_header>]` or `[not mapped: <tests label>]`.
   - **Review recommendation:** what to review next — vocabulary / kanji / grammar (/ reading), based on where errors cluster.

   **4.8 Self-evaluation (once per session)** — only for topics whose `mapped_ids` exist in `grammar-state.json`. Aggregate per topic across all its questions. Suggest a score (all its questions wrong → 1, mixed → 2, all right → 3–4), user confirms or overrides (1–4) in one message. Not-mapped items get only "good / needs practice" feedback — no score asked.

   **4.9 Persistence (immediately after self-eval, before Study mode)** — for each evaluated topic:
   - **Base interval (early-review rule):** if `next_review` > today (reviewed early) → `base = max(1, min(interval_days, today − last_reviewed))`; otherwise `base = interval_days`. If `last_reviewed` missing → `base = interval_days`.
   - Apply the SM-2 table (same values as `practice-grammar-srs.md`, re-stated locally, using `base` in place of `interval`): score 1 → interval 1, ease −0.2 (min 1.3), streak 0; score 2 → `max(1, round(base*1.2))`, ease −0.15 (min 1.3), streak +1; score 3 → `max(1, round(base*ease))`, streak +1; score 4 → `max(1, round(base*ease*1.3))`, ease +0.15, streak +1. First-review rule identical to srs (streak 0 and score ≥ 2 → interval 4).
   - **Step A:** write SM-2 fields (`interval_days`, `ease`, `streak`, `total_reviews+1`, `last_reviewed = today`, `last_score`, `score`, `weak_points` merged — union, dedup, keep 5) to `grammar-state.json`; never write `lesson_file`/`grammar_header` (entries already exist; no new entries are ever created by this skill); do not write `next_review`.
   - **Step B:** pipe `[{key, lesson_file, grammar_header, interval_days, score}]` to `python3 .cowork/scripts/load-control.py --state .cowork/progress/grammar-state.json --rules .cowork/progress/load-control-rules.json --today <today>` (unchanged script) for date placement.
   - **Calendar:** `python3 .cowork/scripts/ics-export.py --mode session ...` → `japanese-grammar-review-<ts>.ics` at vault root (already-approved root exception).
   - **Results file:** `JLPT-Mock/N4/results/<set_id>-<ts>.md` — frontmatter (set_id, session, date, raw score, %), per-問題 table, user answers vs key, strong/weak lists (mapped / not mapped), self-eval scores + new `next_review` dates, review recommendation.
   - If no topic was mapped: skip Steps A/B and .ics, still write the results file.

   **4.10 Study mode** — prompt `Study mode / Finish`. If Study mode: list weak points (mapped and not mapped), user picks which. Per type:
   - **Grammar:** explanation of the topic + exercises. If the topic is in `grammar-state.json`, build the explanation/exercises from its vault file (`lesson_file`); otherwise from Claude's own knowledge.
   - **Vocabulary:** definition, comparison with similar/confusable words, memorisation tips + exercises.
   - **Kanji:** memorisation tips only; if `Caligraphy/Kanji/<kanji>.md` exists, use its mnemonics/readings.
   - Exercises are graded with feedback. **No self-evaluation, no writes to `grammar-state.json`, no .ics.** Offer to add missed words via `add-word-to-deck` (that skill runs unchanged, only if user agrees).
   - After each topic: `Next topic / Finish`.

   **4.11 Early exit** — "stop"/"end" before grading → nothing written. After grading but before self-eval → write results file only. After persistence → just end.

   **4.12 Never touch** — lesson files under `JPLessons/` (read-only), `<!--ID:-->`, `TARGET DECK`, `# Summary`; never create new `grammar-state.json` entries; never modify `lesson_file`/`grammar_header`; never show the answer key before grading; no git operations without permission.

5. **Create `.claude/commands/jlpt-mock.md`** — slash stub mirroring `scheduled-grammar-practice.md`: "Read `.cowork/skills/practice-grammar/jlpt-mock.md` and follow its instructions exactly… Session: $ARGUMENTS".
6. **Update `.cowork/instructions.md`** — add a `practice-grammar/jlpt-mock` entry to the skill list and `JLPT-Mock/` to the directory map. *(requires user permission)*
7. **Create the first sets** — `JLPT-Mock/N4/sets/N4-S1-set01.md` and `N4-S2-set01.md` via the 4.4 creation flow, validated against `_jlpt-mock-set-format.md`.
8. **Dry run** — run one Session 2 mock end-to-end with a test answer string; verify grading, summary tags, early-review computation (spot-check one early topic by hand), load-control placement, .ics, results file. Use `load-control.py` `--dry-run` if available, otherwise commit a WIP snapshot first (with user permission) per vault git rule.

## Risks
- **Copyright / publishing:** imported official workbook questions must never be published — mitigated by step 2 (`_config.yml` exclude). Must be done before any set is saved.
- **Wrong answer keys** in Claude-generated sets → wrong grading and wrong SM-2 input. Mitigated by self-verification at creation; user can say "dispute Q<n>" during results → Claude re-checks and, if wrong, fixes the set file and regrades before self-eval.
- **grammar-state.json integrity:** writes limited to SM-2 fields of existing entries; identity fields untouched; no new entries. Early-review rule can shorten far-future intervals for topics answered wrong (intended).
- **Mapping drift:** stored `mapped_ids` may point to keys renamed/removed later → re-validated at each session start, dropped with a note.
- **Load-control caps:** a mock with many weak mapped topics may push dates forward (WEAK_CAP 4/day) — expected behaviour of the unchanged script.
- No impact on plugin export data (`<!--ID:-->`, `TARGET DECK`, `# Summary`) — skill never writes lesson files.
