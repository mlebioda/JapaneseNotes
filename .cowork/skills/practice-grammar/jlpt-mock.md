---
name: jlpt-mock
description: >
  Runs a JLPT mock exam for ONE session at a time — Session 1
  (言語知識：文字・語彙, 25 min) or Session 2 (言語知識：文法・読解, 55 min) —
  from stored set files in `JLPT-Mock/<level>/sets/`. Grades answers, prints
  per-問題 results, maps questions to `grammar-state.json` topics, collects
  one self-evaluation per mapped topic, updates SM-2 fields (with an
  early-review rule) via the unchanged `load-control.py` / `ics-export.py`
  scripts, writes a results file, and offers a Study mode for weak points.
  Also creates new sets ("create mock set") and imports user-supplied sets
  ("import mock set"). Listening (聴解) is out of scope. Trigger: "jlpt mock",
  "mock exam", "jlpt mock session 1/2", "create mock set", "import mock set".
---

# JLPT Mock Skill

Self-contained skill. It does **not** load or modify any other practice-grammar
skill. It re-states the SM-2 table locally and only *calls* the existing
scripts `.cowork/scripts/load-control.py` and `.cowork/scripts/ics-export.py`.
Set file schema: `.cowork/skills/practice-grammar/_jlpt-mock-set-format.md`
(read it before creating, importing, or validating a set).

All shell commands below run from the vault root.
`today` = the current date as ISO `YYYY-MM-DD`. `level` = `N4` (the only level
with a folder today; if the user names another level and
`JLPT-Mock/<level>/sets/` does not exist, reply
`No sets for <level> yet — say "create mock set <level> session <1|2>" to make one.`
and stop).

---

## Trigger

User says any of:
- "jlpt mock" / "mock exam" / "jlpt mock exam" → main flow, ask session
- "jlpt mock session 1" / "mock exam session 1" / "/jlpt-mock 1" → main flow, session = 1
- "jlpt mock session 2" / "mock exam session 2" / "/jlpt-mock 2" → main flow, session = 2
- "jlpt mock <set_id>" (e.g. "jlpt mock N4-S2-set01") → main flow, that set (session taken from the set)
- "create mock set" [session 1|2] → **Set creation sub-flow**
- "import mock set" [session 1|2] → **Import sub-flow**

The skill never matches lesson-code input ("practice UN5GL14" →
`lesson-grammar-practice`) or today/overdue phrasing ("practice today's
topics" → `scheduled-grammar-practice`), and "practice reading <passage>"
stays with `reading-jlpt`.

---

## Step 1 — Session choice

If the trigger did not fix the session, ask exactly:

```
Session 1 (文字・語彙, 25 min) or Session 2 (文法・読解, 55 min)?
```

Accept `1`, `2`, `session 1`, `session 2`, `文字・語彙`, `文法・読解`.
Any other reply → ask once more with the same prompt; if still unclear,
print `Session not recognised — mock cancelled.` and stop.
Never offer or run both sessions in one mock. If the user asks for both,
reply `One session per mock — which one first?` and re-ask the prompt above.

---

## Step 2 — Set selection

1. List `JLPT-Mock/<level>/sets/<level>-S<session>-set*.md`.
2. Build `used_set_ids`: for every file in `JLPT-Mock/<level>/results/`, read
   its frontmatter `set_id` value. A set is **used** if its `set_id` appears
   at least once.
3. If the user named a set (`<set_id>`), use it even if it is used (= retake).
   If the named file does not exist: `Set <set_id> not found.` + list the
   available set ids for that session, then stop.
4. Otherwise pick the unused set with the lowest `NN`.
5. If every set for the session is used (or none exist), ask:
   ```
   All <level> Session <session> sets are done. Create new set / Retake a set?
   ```
   - "Create new set" → run **Set creation sub-flow**, then continue to Step 3 with the new set.
   - "Retake a set" → list the set ids with their last result date (latest
     result file timestamp per set) and ask `Which set?`; continue with the
     chosen set.
6. Print `Using <set_id> (<new | retake>).`

---

## Set creation sub-flow

Triggered by "create mock set" or by "Create new set" in Step 2.

1. Read `_jlpt-mock-set-format.md`. Determine session (ask the Step 1 prompt if
   unknown) and the new `set_id` (highest existing `NN` + 1, two digits).
2. Confirm `_config.yml` `exclude:` contains `JLPT-Mock/`. If it does not,
   print `JLPT-Mock/ is not excluded from the Jekyll build — add it to _config.yml exclude: before saving sets.`
   and stop without saving.
3. Read `.cowork/progress/grammar-state.json` (read-only) and
   `JLPT-N4-Grammar-List.md`. For S2, choose grammar points for 問題1–3 so
   that at least 12 of the 21 grammar questions test a topic that has a
   `grammar-state.json` key, and no two questions in 問題1 test the same topic.
4. Write every question with exactly the counts, instruction lines, and
   layout in the format file. All content is original — never copy questions
   from official JLPT workbooks or other published material. Vocabulary,
   kanji, and grammar stay within N5+N4.
5. **Self-verification pass** — for each question, in order, check and fix:
   a. Exactly one option is correct; each distractor is grammatical-but-wrong
      in context, or a real word with a wrong reading/meaning/usage.
   b. The correct answer does not depend on knowledge above N4.
   c. For ★ questions: the full correct sentence uses all 4 fragments once,
      and only one ordering is grammatical.
   d. For reading questions: the answer is stated or directly inferable from
      one place in the passage; each distractor contradicts or is absent from
      the passage.
   Then build the answer key and re-read every question a second time against
   the key.
6. **Mapping** — fill `mapped_ids` only when the question's tested point is
   the topic of that key (e.g. a question testing 〜ことにした maps to
   `UN4GL7::vdict-koto-ni-suru`). Prefer the **scoped child key**
   (`<parent>::<use_case_id>`) whose `use_case_label` is the tested use case;
   use the whole-topic key only when the point has no children.
   Vocabulary/kanji/reading questions usually get `—`. Then run the programmatic `mapped_ids` check from the format file
   and remove any key it reports missing.
7. Run all **Validation rules** from the format file (counts, 4 options,
   one-row-per-question key, answer spread 15–35% per position). Fix and
   re-check until all pass.
8. Save to `JLPT-Mock/<level>/sets/<set_id>.md`. Print
   `Saved <set_id> — <N> questions, <M> mapped to grammar-state.json topics.`
   Never print the answer key.

---

## Import sub-flow

Triggered by "import mock set".

1. Ask: `Paste the questions (text or screenshots) and, if you have it, the answer key.`
2. Determine session from the content (文字・語彙 sections → 1; 文法/読解 → 2);
   if unclear, ask the Step 1 prompt.
3. Transcribe into the format: frontmatter with `source: user-import`, next
   free `set_id`, 問題 sections with the user's instruction lines (or the
   standard ones if missing), questions renumbered 1…N globally.
4. Answer key: if the user supplied one, use it. For every question without a
   supplied answer, solve it and mark the row's `tests` label with the suffix
   ` (key: solved by Claude)`. If a supplied answer looks wrong to you, keep
   the supplied answer and print one line `Q<n>: supplied key says <a>, I would choose <b> — kept <a>.`
5. Mapping and validation as in Set creation steps 6–7 (count differences
   from the standard table are allowed for imports — print the note and continue).
6. Check the `_config.yml` exclude as in Set creation step 2, then save. The
   imported set is never published because `JLPT-Mock/` is excluded.
7. Ask `Start this set now? (yes / no)` — "yes" → Step 3 with this set;
   "no" → stop.

---

## Step 3 — Mock presentation

1. Read the set file. Validate frontmatter `session` matches the chosen session.
2. **Re-validate `mapped_ids`** against the current `grammar-state.json`
   (read-only; read `grammar_points` and the top-level `key_aliases`, `{}` if
   absent). Resolve every id of every question, in this order, and keep the
   resolved keys in memory for this run only:
   1. **Existing key** — the id is a key in `grammar_points` → resolved to itself. Stop.
   2. **Alias** — if the id is in `key_aliases`, set id := `key_aliases[id]`. Do **not** stop here — continue with step 3 using the new id.
   3. **Present after alias** — the (possibly aliased) id is a key in `grammar_points` → resolved to it. Stop.
   4. **Retired parent** — entries whose `parent_id == id` or whose key starts with `id::` exist → resolved to those children, filtered by the **Q8 label rule**: normalise the question's `tests` label and each child's `use_case_label` (NFKC, casefold, collapse whitespace, strip a trailing ` (key: solved by Claude)`); keep only the children whose label equals the `tests` label or is contained in it (or contains it). If none match, keep all children.
   Worked example: alias `A → P` exists (A was merged into P), and P was later split into `P::x` (label "X use") and `P::y` (label "Y use"). An id `A` resolves: step 1 misses, step 2 sets id := `P`, step 3 misses (P is retired), step 4 finds `P::x` and `P::y`; a question whose `tests` label is "X use" scores only `P::x`, a question whose label matches neither scores both. Retiring a split child (`load-control.py`) rewrites aliases pointing at it to the group's `parent_id`, so they resolve the same way.
   Drop an id only if steps 1–4 all fail, and print one line per dropped id:
   `Note: Q<n> mapping <key> no longer exists in grammar-state.json — treated as not mapped.`
   For ids resolved through step 2 or step 4 (any id that did not resolve at step 1), print `Note: Q<n> mapping <id> → <resolved key(s)>.`
   Never block the mock and never edit the set file for this (e.g. sets
   N4-S2-set01/02 keep working after `UN4GL7::vdict-koto-ni-suru` is split).
3. Print the header:
   ```
   Mock: <set_id> — Session <X>, <N> questions, time limit <T> min. Reply with all answers in one message (e.g. 1-3 2-1 …).
   ```
4. Print every 問題 section of the set (instruction lines, passages,
   questions, options) exactly as stored, in one message. Do **not** print the
   frontmatter or anything from `# Answer key` onward.
5. Wait for the user's answers.

**Answer parsing.** Accept `Q-A` pairs separated by spaces, commas, or
newlines (`1-3 2-1`, `1:3, 2:1`, `1.3`), or a bare sequence of N digits
(`3124…`, position = question number). Ignore pairs with Q outside 1…N or
A outside 1–4 and list them in one line `Ignored: <pairs>`. A question with
no valid answer = unanswered = wrong. If the user sends fewer answers than N,
grade what was sent (do not ask again).

---

## Step 4 — Grading & results

Compare each answer to the key. Print, in one message:

### 4a. Score table

```
Results — <set_id> (Session <X>)

| 問題 | Type | Score |
|---|---|---|
| 1 | 漢字読み | 5/7 |
| … | … | … |
| Total | | <raw>/<N> (<pct>%) |
```

`pct` = round(raw / N × 100). Type names come from the format file tables.

### 4b. Pass indicator (one line)

- `pct` ≥ 50 → `Indicator: on track (≥50%) — estimate only, JLPT uses scaled scores.`
- 32 ≤ `pct` < 50 → `Indicator: borderline (above the ~32% sectional minimum, below ~50% overall pass level) — estimate only, JLPT uses scaled scores.`
- `pct` < 32 → `Indicator: below the ~32% sectional minimum (38/120) — estimate only, JLPT uses scaled scores.`

Context (do not print): the real N4 pass mark is 90/180 overall; the
言語知識・読解 section minimum is 38/120. One mock session covers about half
of that section, so the percentages are a rough guide only.

### 4c. Wrong answers

For each wrong or unanswered question, in question order:

```
✗ Q<n> (問題<m>) — <tests label>
  You: <chosen option number + text, or "no answer">
  OK:  <correct option number + text>
  <why the correct option is right — one sentence>
  <why the chosen option does not fit — one sentence, format: "you chose X (meaning/use) but the sentence requires Y (meaning/use)">
```

For reading questions, the "why" lines cite the passage sentence that decides
the answer. Correct answers are listed in one line:
`✓ Correct: Q1, Q2, Q5, …`. Plain Japanese only in You/OK lines (no furigana).

### 4d. Summary

```
Strong points:
  ✓ <grammar_header>                         [mapped: <grammar_header>]
  ✓ 問題<m> <type> <score>                    [not mapped: 問題<m> <type>]

Weak points:
  ✗ <grammar_header> (Q<n>, Q<n>)            [mapped: <grammar_header>]
  ✗ <tests label> (Q<n>)                     [not mapped: <tests label>]
```

- **Mapped topic** = every distinct **resolved** key from the re-validated
  `mapped_ids`. Print scoped keys as `<grammar_header> — <use_case_label>`.
  A mapped topic is a Strong point if all its questions are correct, otherwise
  a Weak point (listing its wrong question numbers). `<grammar_header>` comes
  from `grammar-state.json`.
- **Not-mapped Strong points:** one line per 問題 section with ≥ 75% correct.
- **Not-mapped Weak points:** one line per wrong question whose `mapped_ids`
  is `—` (label = its `tests` value).
- A wrong question that has mapped_ids appears only under its mapped topic(s).

### 4e. Review recommendation

Count wrong answers per `category` (kanji / vocabulary / grammar / reading)
and the error rate = wrong / questions in that category. Print:

```
Review next: <category> (<wrong>/<total> wrong), <category> (<wrong>/<total> wrong)
```

listing every category with error rate ≥ 25%, highest rate first (ties:
kanji, vocabulary, grammar, reading). Add one concrete suggestion per listed
category: kanji → "Study mode: kanji tips for <up to 3 missed kanji>";
vocabulary → "Study mode: <up to 3 missed words>"; grammar → "Study mode:
<up to 3 weak grammar topics>"; reading → "re-read the passage paragraphs
cited above, then try `practice reading` with an N4 passage". If no category
reaches 25%: `Review next: nothing urgent — every category ≥ 75%. Next step: the next unused set.`

### 4f. Disputes

After the results, the user may write `dispute Q<n>` (any time before the
self-evaluation scores are submitted). Then:
1. Re-solve Q<n> from scratch, ignoring the stored key, and show the reasoning.
2. If the stored key is correct: `Key stands — <one-sentence reason>.` Grading unchanged.
3. If the stored key is wrong (or a second option is also correct): fix the
   set file in place — change only that row's `answer` (and, if two options
   were correct, rewrite the weaker distractor in the question so exactly one
   is correct) — print `Fixed Q<n> in <set_id>: answer <old> → <new>.`, then
   regrade the whole mock and re-print 4a–4e before continuing to Step 5.
A dispute after self-evaluation was submitted: answer the question but do not
regrade or rewrite state; fix the set file only if the key is wrong.

---

## Step 5 — Self-evaluation (once per session)

Runs once, immediately after Step 4 (and any disputes).

1. `eval_topics` = every distinct **resolved** key (Step 3.2) with at least
   one question in this set. A question mapped to a retired parent counts
   for exactly the children the Q8 label rule kept. jlpt-mock never splits
   an entry: a whole-topic entry is scored as it is.
2. If `eval_topics` is empty: print
   `No questions in this set map to grammar-state.json topics — no self-evaluation needed.`
   and go to Step 6 (results file only).
3. For each topic compute the suggested score from its questions:
   - all wrong → `1`
   - some right, some wrong → `2`
   - all right and tested by 1 question → `3`
   - all right and tested by ≥ 2 questions → `4`
4. Print one numbered list and ask once:
   ```
   Self-evaluation — confirm or override (1=fail, 2=hard, 3=good, 4=easy):
     1. <grammar_header> — Q<n>✓ Q<n>✗ → suggested 2
     <grammar_header of a parent>
       2. <use_case_label> — Q<n>✓ → suggested 3
       3. <use_case_label> — Q<n>✗ → suggested 1
   Reply "ok" to accept all, or give all scores in order (e.g. 2 3 1).
   ```
   Group the list by parent: entries sharing a `parent_id` are printed
   consecutively under one unnumbered `grammar_header` line; numbering runs
   across the whole list (one number per entry).
5. "ok" → accept suggestions. A list of exactly `len(eval_topics)` integers
   1–4 → use them. Anything else → re-ask once; if still invalid, use the
   suggested scores and print `Using suggested scores.`
6. Not-mapped items get no score — their feedback is only the Strong/Weak
   line from 4d ("good" / "needs practice").
7. `weak_points` per topic = the `tests` labels of its wrong questions
   (empty list if all correct).

---

## Step 6 — Persistence (immediately after self-evaluation, before Study mode)

### 6.0 Rules

- Writes go only to existing `grammar-state.json` entries listed in
  `eval_topics` (resolved keys). Never create a new entry, never split an
  entry, never send `"retires"`. Never write identity fields
  (`lesson_file`, `grammar_header`, `use_case_id`, `use_case_label`,
  `anchor`, `parent_id`). Step A never writes `next_review`.
- If `eval_topics` is empty, skip 6.1–6.3 and only write the results file (6.4).
- `<ts>` = local time at the start of Step 6 as `YYYYMMDDTHHMMSS`
  (`datetime.now().strftime("%Y%m%dT%H%M%S")`). The same `<ts>` is used for
  the `.ics` name (6.3) and the results file name (6.4); an early-exit results
  file uses the time of the exit.

**Early-review base interval** (per topic, from its stored entry):
- `last_reviewed` missing or not a valid date → `base = interval_days`
- else if `next_review` is a valid date and `next_review > today` →
  `base = max(1, min(interval_days, (today − last_reviewed) in days))`
- else → `base = interval_days`

**SM-2 table** (same values as `practice-grammar-srs.md`, with `base` in place
of `interval`; `round` = Python `round()`; ease stored rounded to 2 decimals):

| Score | interval_days | ease | streak |
|---|---|---|---|
| 1 | `1` | `max(1.3, ease − 0.2)` | `0` |
| 2 | `max(1, round(base × 1.2))` | `max(1.3, ease − 0.15)` | `+1` |
| 3 | `max(1, round(base × ease))` (old ease) | unchanged | `+1` |
| 4 | `max(1, round(base × ease × 1.3))` (old ease) | `ease + 0.15` | `+1` |

**First-review rule:** if the stored `streak` was `0` before this update and
score ≥ 2 → `interval_days = 4` (score 1 still → 1).

Other fields: `total_reviews += 1`, `last_reviewed = today`,
`last_score = score`, `score = score`, `weak_points` = stored list + this
session's list, deduplicated (keep the later occurrence), keep the last 5.

### 6.1 Step A — write SM-2 fields

Write the self-evaluation result to a temp file outside the vault, then run
the inline script. `<EVAL_JSON>` = `{"<key>": {"score": <1-4>, "weak_points": ["<tests label>", …]}, …}`.

```bash
cat > /tmp/jlpt-mock-eval.json <<'JSON'
<EVAL_JSON>
JSON
python3 - <today> <<'PY'
import json, sys
from datetime import date
today = date.fromisoformat(sys.argv[1])
path = ".cowork/progress/grammar-state.json"
data = json.load(open(path, encoding="utf-8"))
gp = data["grammar_points"]
ev = json.load(open("/tmp/jlpt-mock-eval.json", encoding="utf-8"))
def d(s):
    try: return date.fromisoformat(s)
    except Exception: return None
payload = []
for key, e in ev.items():
    if key not in gp:
        print(f"SKIP {key}: not in grammar-state.json (no new entries are created)"); continue
    t = gp[key]; s = int(e["score"])
    iv, ease, streak = int(t.get("interval_days", 1)), float(t.get("ease", 2.5)), int(t.get("streak", 0))
    lr, nr = d(t.get("last_reviewed")), d(t.get("next_review"))
    base = max(1, min(iv, (today - lr).days)) if (lr and nr and nr > today) else iv
    if s == 1:   new_iv, new_ease, new_streak = 1, max(1.3, ease - 0.2), 0
    elif s == 2: new_iv, new_ease, new_streak = max(1, round(base * 1.2)), max(1.3, ease - 0.15), streak + 1
    elif s == 3: new_iv, new_ease, new_streak = max(1, round(base * ease)), ease, streak + 1
    else:        new_iv, new_ease, new_streak = max(1, round(base * ease * 1.3)), ease + 0.15, streak + 1
    if streak == 0 and s >= 2: new_iv = 4
    wp = []
    for w in t.get("weak_points", []) + e.get("weak_points", []):
        if w in wp: wp.remove(w)
        wp.append(w)
    t.update(interval_days=new_iv, ease=round(new_ease, 2), streak=new_streak,
             total_reviews=int(t.get("total_reviews", 0)) + 1,
             last_reviewed=today.isoformat(), last_score=s, score=s, weak_points=wp[-5:])
    print(f"{key}: base={base} (stored interval {iv}) score={s} -> interval_days={new_iv} ease={round(new_ease,2)} streak={new_streak}")
    payload.append({"key": key, "lesson_file": t["lesson_file"], "grammar_header": t["grammar_header"],
                    "interval_days": new_iv, "score": s})
with open(path, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2); f.write("\n")
json.dump(payload, open("/tmp/jlpt-mock-loadcontrol.json", "w", encoding="utf-8"), ensure_ascii=False)
PY
```

The script prints one line per topic with `base` and the new interval — keep
these lines for the results file.

### 6.2 Step B — date placement

```bash
python3 .cowork/scripts/load-control.py \
  --state .cowork/progress/grammar-state.json \
  --rules .cowork/progress/load-control-rules.json \
  --today <today> < /tmp/jlpt-mock-loadcontrol.json
```

Run from the vault root (the rules file's `holidays_file` path is relative).
In this (stdin) mode `load-control.py` always writes `next_review` into the
state file (its `--dry-run` flag exists only for `--respread-overdue`). It prints one line per topic:
`<key>: <YYYY-MM-DD> (no shift)` or `<key>: <date> (shifted from <date>[, Saturday|, holiday])`.

### 6.3 Calendar

```bash
python3 -c 'import json; print(json.dumps(list(json.load(open("/tmp/jlpt-mock-eval.json")).keys())))' \
  | python3 .cowork/scripts/ics-export.py --mode session \
      --state .cowork/progress/grammar-state.json \
      --output "japanese-grammar-review-<ts>.ics"
```

Writes `japanese-grammar-review-<ts>.ics` at the vault root (the vault's
approved root exception for review calendars). Print
`Calendar updated — <n> event(s) written to japanese-grammar-review-<ts>.ics`
using the script's `Written <n> event(s) to …` line.

### 6.4 Results file

Write `JLPT-Mock/<level>/results/<set_id>-<ts>.md`:

```markdown
---
set_id: <set_id>
level: <level>
session: <1|2>
date: <today>
raw_score: <raw>/<N>
percent: <pct>
retake: <true|false>
---

# Score

| 問題 | Type | Score |
|---|---|---|
| … | … | … |
| Total | | <raw>/<N> (<pct>%) |

<pass indicator line from 4b>

# Answers

| Q | 問題 | your answer | key | result | tests |
|---|---|---|---|---|---|
| 1 | 1 | 3 | 3 | ✓ | kanji reading: 楽しい |

# Strong points
<4d strong lines, same tags>

# Weak points
<4d weak lines, same tags>

# Self-evaluation

| key | grammar_header | questions | score | base | interval_days | next_review |
|---|---|---|---|---|---|---|

<"No mapped topics — SM-2 not updated." when eval_topics is empty>

# Review recommendation
<4e lines>
```

`next_review` values come from the load-control output in 6.2. Print
`Results saved to JLPT-Mock/<level>/results/<set_id>-<ts>.md`.

---

## Step 7 — Study mode

Ask:

```
Study mode / Finish
```

"Finish" (or "stop"/"end") → end the session. "Study mode" →

1. List all Weak points from 4d, numbered, each tagged with its type
   (grammar / vocabulary / kanji / reading) taken from the question's
   `category`. Ask `Which ones? (numbers, "all", or "none")`. "none" → end.
2. For each selected item, in the listed order:
   - **Grammar** — if mapped, read the entry's `lesson_file` (read-only; for a
     `JPLessons/` path read only up to the `# Summary` line, locating the
     `grammar_header` heading) and base the explanation on it; otherwise use
     Claude's own knowledge. Print: Structure (bulleted), Meaning, 3 example
     sentences, "Your answer this mock" (the user's option vs the key, one
     sentence why), Common mistakes. Then 4 exercises: 2 fill-in-the-blank
     with 4 options in 問題1 style, 1 ★ ordering item, 1 translate-to-Japanese
     sentence.
   - **Vocabulary** — definition (Japanese + English), comparison with 2–3
     similar or confusable words (including the distractor the user chose, if
     it was a real word) in a small table, one memorisation tip, then 3
     exercises: 2 fill-in-the-blank with 4 options, 1 用法-style "pick the
     correct usage" item.
   - **Kanji** — memorisation tips only (no exercises): look for a file
     matching `Caligraphy/Kanji/<kanji>*.md` (files are named
     `<kanji>-<meaning>.md` or `<kanji> - <meaning>.md`); if one exists, use its
     readings and mnemonics; otherwise give readings, a component-based
     mnemonic, and 2 N4 example words.
   - **Reading** — quote the sentence that decides the answer, explain the key
     word or connector the user missed, no exercises.
   Exercises (grammar, vocabulary) are presented all at once
   (`Study — <item> (<n> exercises). Reply with all answers in one message.`)
   and graded with ✓/✗ + one-line reason each.
3. After a vocabulary or kanji item, if the word is not in the user's decks,
   ask `Add <word> to a deck? (yes / no)` — "yes" → load
   `.cowork/skills/add-word-to-deck.md` and follow it unchanged for that word.
4. After each item: `Next topic / Finish` ("Finish" ends Study mode and the
   session; after the last item just end).

Study mode never asks for self-evaluation scores, never writes
`grammar-state.json`, never runs `load-control.py`, and never writes an `.ics`
or a second results file.

---

## Early exit

- "stop" / "end" before grading (Steps 1–3) → end; nothing is written.
- "stop" / "end" after grading but before self-evaluation scores are
  submitted (Step 4–5) → write only the results file (6.4) with the
  Self-evaluation section replaced by `Not evaluated — session ended early.`;
  do not touch `grammar-state.json`, do not run load-control or ics-export.
- "stop" / "end" after persistence (Step 7) → end; nothing further is written.

---

## Never touch

- Lesson files under `JPLessons/` (read-only — never write)
- `<!--ID: -->` lines anywhere
- `TARGET DECK` lines
- `# Summary` sections
- Never create new `grammar-state.json` entries; never modify `lesson_file`
  or `grammar_header`; write only the SM-2 fields listed in Step 6
- Never show the answer key (or hint at it) before grading
- Never modify other skill files or `.cowork/scripts/*`
- No git operations without the user's permission; never `git push`
