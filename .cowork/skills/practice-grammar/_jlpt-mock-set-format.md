---
name: _jlpt-mock-set-format
description: >
  Reference schema for JLPT mock exam set files stored under
  `JLPT-Mock/<level>/sets/`. Defines frontmatter, 問題 section layout,
  answer-key table, per-session item counts, and validation rules.
  Never triggered directly — loaded by `jlpt-mock.md` when creating,
  importing, presenting, or grading a set.
---

# JLPT Mock — Set File Format

Reference file. `jlpt-mock.md` reads this file before it writes a new set
(creation or import sub-flow) and before it validates an existing set.

---

## Location and naming

- Folder: `JLPT-Mock/<level>/sets/` (currently only `JLPT-Mock/N4/sets/`).
- File name: `<set_id>.md`, where `set_id` = `<level>-S<session>-set<NN>`,
  `NN` = two-digit sequence number starting at `01`
  (e.g. `N4-S1-set01.md`, `N4-S2-set03.md`).
- New set number = highest existing `NN` for that level+session + 1.
- `JLPT-Mock/` is listed in `_config.yml` `exclude:` — set files are never
  published to GitHub Pages. Do not save a set if that exclude line is
  missing; tell the user instead.

---

## Frontmatter

```yaml
---
set_id: N4-S2-set01
level: N4
session: 2            # 1 = 言語知識（文字・語彙）, 2 = 言語知識（文法）・読解
source: claude        # claude | user-import
time_limit_min: 55    # S1 = 25, S2 = 55
format_version: 2     # 2 = real-test text style (see Body layout 5); 1 = older sets
---
```

All six keys are required. `time_limit_min` is `25` when `session: 1` and
`55` when `session: 2`. `format_version` is `1` or `2`; every new or imported
set is written as `2`. Version-1 sets stay valid and are presented as stored.

---

## Body layout

1. One H1 per 問題, in order: `# 問題1`, `# 問題2`, … `# 問題N`.
2. Directly under each H1: the official-style Japanese instruction line as a
   blockquote (`> ...`). Use the standard wording listed in the tables below.
3. For 問題 that use a shared passage (S2 問題3–6): the passage comes after
   the instruction line, before its questions. Passages are separated from
   questions by a blank line. S2 問題4 has three passages, each immediately
   followed by its one question.
4. Each question:
   ```
   **<Q>.** <stem>

   1. <option>　2. <option>　3. <option>　4. <option>
   ```
   - `<Q>` is the global question number, running 1…N across the whole set
     (it does not restart per 問題).
   - Exactly 4 options, numbered `1.`–`4.` on a single line, separated by a
     full-width space `　`. Long options (reading questions, 問題5 用法 in S1)
     may instead be listed one per line as `1. …` / `2. …` / `3. …` / `4. …`.
   - The underlined target word (S1 問題1, 2, 4) is written with `<u>…</u>`.
     The blank in fill-in questions is written `（　　）`.
   - S2 問題2 (★ ordering): the stem contains four blanks `＿＿＿` with
     exactly one marked `＿★＿`; the options are the four fragments; the
     answer is the fragment that goes in the ★ slot.
   - S2 問題3 blanks inside the passage are written `（<Q>）`
     (e.g. `（18）`; version-1 sets use `（ 18 ）`), and each question lists
     its 4 options.
5. Text style (format_version 2 — follows the official N4 sample papers):
   - **S1 (文字・語彙), all 問題, and S2 問題1–2** — spaces between words
     (分かち書き), as on the real 文字・語彙 paper. N5+N4 kanji are written in
     kanji wherever a native text would use them; only words whose kanji are
     above N4 are written in kana. (S1 問題1/2 targets follow their own
     purpose: the underlined word is in kanji for 問題1, in kana for 問題2.)
   - **S2 問題3–6 (文章の文法 and 読解)** — normal Japanese text: **no spaces
     between words**, kanji used as a native text would. This applies to the
     instruction lines, passages, notices, question stems and options.
   - **Above-N4 kanji are not replaced by kana in S2 問題3–6.** Write the word
     in kanji with its reading right after it in half-width parentheses, on
     first use in each passage: `部屋(へや)`, `辞書(じしょ)`, `受付(うけつけ)`.
     This stands in for the furigana printed on the real test. Later uses in
     the same passage are plain kanji.
   - No English glosses in passages or questions. If a word is too far above
     N4 to be guessed from kanji + reading, choose a different word.
   - Common words that native texts normally write in kana (わたし in N4
     tests, こと, ところ, ください) stay in kana.
6. Last section: `# Answer key`. It is **never shown to the user before
   grading**.

---

## Answer key table

```
# Answer key

| Q | 問題 | answer | category | tests | mapped_ids |
|---|---|---|---|---|---|
| 1 | 1 | 3 | kanji | kanji reading: 楽しい | — |
| 14 | 1 | 2 | grammar | 〜ことにした (decision) | UN4GL7::vdict-koto-ni-suru |
```

- One row per question, `Q` = 1…N, no gaps, no duplicates.
- `問題` = the 問題 number the question belongs to.
- `answer` = `1`, `2`, `3` or `4`.
- `category` ∈ `kanji` | `vocabulary` | `grammar` | `reading`.
- `tests` = short label of what the question actually tests. Never empty.
- `mapped_ids` = `—` (em dash) or one or more `grammar-state.json` keys
  separated by `, `. Fill only when the question genuinely tests that topic;
  never force a mapping. One question may map to several keys. Keys may be
  topic keys (`UN4GL7::vdict-koto-ni-suru`) or scoped child keys
  (`<parent>::<use_case_id>`, e.g. `UN4GL7::wo::object-marker`); prefer the
  child key when the point has children.

Optional: a `# Explanations` section (after the questions, before
`# Answer key`) is **not** used — explanations are generated at grading time.

---

## Item counts (format_version 1 and 2)

### Session 1 — 言語知識（文字・語彙）, 25 min, 28 questions

| 問題 | Type | Count | category | Standard instruction line |
|---|---|---|---|---|
| 1 | 漢字読み | 7 | kanji | ＿＿＿の ことばは ひらがなで どう かきますか。1・2・3・4から いちばん いい ものを ひとつ えらんで ください。 |
| 2 | 表記 | 5 | kanji | ＿＿＿の ことばは どう かきますか。1・2・3・4から いちばん いい ものを ひとつ えらんで ください。 |
| 3 | 文脈規定 | 8 | vocabulary | （　　）に なにを いれますか。1・2・3・4から いちばん いい ものを ひとつ えらんで ください。 |
| 4 | 言い換え類義 | 4 | vocabulary | ＿＿＿の ぶんと だいたい おなじ いみの ぶんが あります。1・2・3・4から いちばん いい ものを ひとつ えらんで ください。 |
| 5 | 用法 | 4 | vocabulary | つぎの ことばの つかいかたで いちばん いい ものを 1・2・3・4から ひとつ えらんで ください。 |

### Session 2 — 言語知識（文法）・読解, 55 min, 29 questions

| 問題 | Type | Count | category | Standard instruction line |
|---|---|---|---|---|
| 1 | 文法形式の判断 | 13 | grammar | （　　）に 何を 入れますか。1・2・3・4から いちばん いい ものを 一つ えらんで ください。 |
| 2 | 文の組み立て | 4 | grammar | ＿★＿に 入る ものは どれですか。1・2・3・4から いちばん いい ものを 一つ えらんで ください。 |
| 3 | 文章の文法 | 4 | grammar | （18）から（21）に何を入れますか。文章の意味を考えて、１・２・３・４から、いちばんいいものを一つえらんでください。 |
| 4 | 内容理解（短文） | 3 | reading | つぎの（１）から（３）の文章を読んで、質問に答えてください。答えは、１・２・３・４から、いちばんいいものを一つえらんでください。 |
| 5 | 内容理解（中文） | 3 | reading | つぎの文章を読んで、質問に答えてください。答えは、１・２・３・４から、いちばんいいものを一つえらんでください。 |
| 6 | 情報検索 | 2 | reading | つぎの「ごあんない」を見て、下の質問に答えてください。答えは、１・２・３・４から、いちばんいいものを一つえらんでください。 |

In the S2 問題3 instruction line, replace `18`/`21` with the set's actual
first and last question numbers of 問題3. In the 問題6 line, replace
「ごあんない」 with the notice's own type (「お知らせ」 etc.).

Passage lengths (S2): 問題3 one passage ~200–300字 containing the 4
blanks; 問題4 three texts of ~100–200字 each, 1 question each; 問題5 one
text of ~400–500字 with 3 questions; 問題6 one notice/table of ~300–400字
with 2 questions. The notice is placed after the instruction line and
before its questions (the real test's "右の ページ" layout does not exist in
markdown, so the instruction line names the notice type instead, e.g.
ごあんない / お知らせ).

---

## Validation rules

A set is valid only if **all** of these hold. `jlpt-mock.md` runs this
check after creating or importing a set and before saving it.

1. Frontmatter has all six keys with legal values (see Frontmatter); new
   and imported sets use `format_version: 2`.
2. 問題 sections exist in order 1…N with exactly the counts in the table for
   that session (S1: 7/5/8/4/4 = 28; S2: 13/4/4/3/3/2 = 29). For
   `source: user-import`, counts may differ from the table — print a
   one-line note listing the differences, then continue.
3. Every question has exactly 4 options numbered 1–4.
4. Every question has exactly one correct option. The setter re-reads each
   question once more after the key is built and confirms that no
   distractor is also acceptable.
5. The answer key has exactly one row per question, `Q` 1…N contiguous, and
   each row's `問題` matches the section the question is in.
6. `answer` ∈ {1,2,3,4}; `category` ∈ the 4 legal values; `tests` non-empty.
7. Every key in `mapped_ids` resolves in `.cowork/progress/grammar-state.json`
   at creation time, using the same order as `jlpt-mock.md` Step 3 step 2:
   (1) an existing key (topic or child `<parent>::<use_case_id>`) resolves;
   (2) otherwise, if it is a `key_aliases` source, replace it with the alias
   target and continue (do not stop at the alias); (3) the resulting key
   exists → resolves; (4) otherwise it resolves if it is a retired parent
   that still has children (`parent_id == key` or key prefix `key::`). This
   covers alias `A → P` where P was later split into `P::x` / `P::y`: `A`
   resolves to P's children. Check programmatically — see below.
   Unresolvable keys are removed before saving.
8. Vocabulary, kanji, and grammar are within N4 scope (N5 + N4). Any word
   above N4 that a passage needs follows Body layout 5: kanji + reading in
   half-width parentheses on first use, e.g. `受付(うけつけ)`, no English.
9. (Claude-generated sets) Correct-answer positions are spread roughly
   evenly: each of 1/2/3/4 is the answer for between 15% and 35% of the
   set's questions.
10. (format_version 2) Text style: S2 問題3–6 contain no word-separating
    spaces (ASCII or full-width) inside passages, stems, or options, and N5+N4
    words are not written in kana where a native text would use kanji.
    Spot-check every passage once after writing it.

### Programmatic mapped_ids check

```bash
python3 - "<set_file>" <<'PY'
import json, re, sys
data = json.load(open(".cowork/progress/grammar-state.json", encoding="utf-8"))
state, aliases = data["grammar_points"], data.get("key_aliases", {})
def resolves(k):
    if k in state:                      # 1. direct key
        return True
    k = aliases.get(k, k)               # 2. alias -> target, keep going
    if k in state:                      # 3. present after alias
        return True
    # 4. retired-parent resolution on the (possibly aliased) id
    return any(c.startswith(k + "::") or e.get("parent_id") == k for c, e in state.items())
text = open(sys.argv[1], encoding="utf-8").read().split("# Answer key", 1)[1]
bad = []
for row in text.splitlines():
    cells = [c.strip() for c in row.strip().strip("|").split("|")]
    if len(cells) == 6 and cells[0].isdigit() and cells[5] != "—":
        bad += [k for k in (x.strip() for x in cells[5].split(",")) if not resolves(k)]
print("missing mapped_ids:", bad or "none")
PY
```

Run from the vault root. Reads only — never writes the state file.

---

## Never touch

- Lesson files under `JPLessons/` (read-only — never write)
- `<!--ID: -->` lines anywhere
- `TARGET DECK` lines
- `.cowork/progress/grammar-state.json` — this reference only ever reads it
- Do not run `git push` or any remote git operation
