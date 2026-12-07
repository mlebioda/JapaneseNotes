#!/usr/bin/env python3
"""
Tests for use-cases.py — deterministic use-case extraction.

Run: python3 test_use_cases.py
"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_script_dir = Path(__file__).parent
_spec = importlib.util.spec_from_file_location("use_cases", _script_dir / "use-cases.py")
uc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(uc)

SCRIPT = str(_script_dir / "use-cases.py")

STRUCTURE_2 = """---
title: test
pattern: "## 9. not a heading in frontmatter"
---

# を particle

> gloss

## 1. Object marker

### Structure
N を V

## 2. Departure point

Body two.

```
## 3. inside fence
```

## Notes

Note text.

## Register

Neutral.
"""

STRUCTURE_1 = """# Some pattern

> gloss

## Structure

### Verb
- V dict

### Noun
- N の

## Examples

- 例
"""


def write(text):
    f = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8")
    f.write(text)
    f.close()
    return Path(f.name)


class TestListUseCases(unittest.TestCase):

    def test_structure_2_sections(self):
        p = write(STRUCTURE_2)
        res = uc.list_use_cases(p)
        self.assertEqual([r["label"] for r in res], ["Object marker", "Departure point"])
        self.assertEqual(res[0]["use_case_id"], "object-marker")
        self.assertEqual(res[0]["anchor"], {"type": "h2-numbered", "text": "Object marker"})

    def test_structure_1_single_null(self):
        p = write(STRUCTURE_1)
        res = uc.list_use_cases(p)
        self.assertEqual(res, [{"use_case_id": None, "label": None, "anchor": None}])
        self.assertEqual(uc.count_use_cases(p), 1)

    def test_numbering_stripped(self):
        p = write("# X\n\n## 12. Twelve things\n")
        self.assertEqual(uc.list_use_cases(p)[0]["label"], "Twelve things")

    def test_japanese_label(self):
        p = write("# X\n\n## 1. いただく — kenjougo, receiver's viewpoint\n## 2. くださる\n")
        res = uc.list_use_cases(p)
        self.assertEqual(res[0]["use_case_id"], "いただく-kenjougo-receiver-s-viewpoint")
        self.assertEqual(res[1]["use_case_id"], "くださる")

    def test_slug_collision(self):
        p = write("# X\n\n## 1. Same\n## 2. same\n## 3. SAME!\n")
        ids = [r["use_case_id"] for r in uc.list_use_cases(p)]
        self.assertEqual(ids, ["same", "same-2", "same-3"])

    def test_renumbered_sections_keep_id(self):
        a = uc.list_use_cases(write("# X\n\n## 1. Alpha\n## 2. Beta\n"))
        b = uc.list_use_cases(write("# X\n\n## 1. Zero\n## 2. Beta\n## 3. Alpha\n"))
        ids_b = {r["label"]: r["use_case_id"] for r in b}
        for r in a:
            self.assertEqual(ids_b[r["label"]], r["use_case_id"])

    def test_fullwidth_and_whitespace_normalised(self):
        p = write("# X\n\n## 1.   Ｆｕｌｌ   width\tlabel  \n")
        res = uc.list_use_cases(p)
        self.assertEqual(res[0]["label"], "Full width label")
        self.assertEqual(res[0]["use_case_id"], "full-width-label")

    def test_fence_and_frontmatter_ignored(self):
        res = uc.list_use_cases(write(STRUCTURE_2))
        self.assertEqual(len(res), 2)


class TestSlug(unittest.TestCase):

    def test_slug_rules(self):
        self.assertEqual(uc.slug("  Both A and B "), "both-a-and-b")
        self.assertEqual(uc.slug("Total affirmation or denial (with interrogative)"),
                         "total-affirmation-or-denial-with-interrogative")
        self.assertEqual(uc.slug("Ｖて形"), "vて形")


class TestResolveSection(unittest.TestCase):

    def test_resolves_body_to_next_h2(self):
        p = write(STRUCTURE_2)
        body = uc.resolve_section(p, "Object marker")
        self.assertIn("N を V", body)
        self.assertNotIn("Departure", body)

    def test_resolves_with_number_and_spacing_differences(self):
        p = write(STRUCTURE_2)
        self.assertIsNotNone(uc.resolve_section(p, "  7.  Departure   point "))

    def test_fullwidth_anchor(self):
        p = write("# X\n\n## 1. Full width\nbody\n")
        self.assertEqual(uc.resolve_section(p, "Ｆｕｌｌ width"), "body")

    def test_section_runs_to_next_h2_across_fence(self):
        body = uc.resolve_section(write(STRUCTURE_2), "Departure point")
        self.assertIn("## 3. inside fence", body)
        self.assertNotIn("Note text", body)

    def test_unresolved_returns_none(self):
        self.assertIsNone(uc.resolve_section(write(STRUCTURE_2), "Nonexistent"))

    def test_last_section_runs_to_eof(self):
        self.assertEqual(uc.resolve_section(write(STRUCTURE_2), "Register"), "Neutral.")


class TestCLI(unittest.TestCase):

    def run_cli(self, *args):
        return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True)

    def test_list_json(self):
        r = self.run_cli("list", str(write(STRUCTURE_2)))
        self.assertEqual(r.returncode, 0)
        self.assertEqual(len(json.loads(r.stdout)), 2)

    def test_section_ok(self):
        r = self.run_cli("section", str(write(STRUCTURE_2)), "--anchor", "Object marker")
        self.assertEqual(r.returncode, 0)
        self.assertIn("N を V", r.stdout)

    def test_section_unresolved_exit_2(self):
        r = self.run_cli("section", str(write(STRUCTURE_2)), "--anchor", "Nope")
        self.assertEqual(r.returncode, 2)

    def test_missing_file_exit_1(self):
        r = self.run_cli("list", "/nonexistent/file.md")
        self.assertEqual(r.returncode, 1)


CONTAINER_ONLY = """---
lesson: X
---

# Container

> gloss

## Sub-topics

- [A](/JapaneseNotes/grammar-index/grammar/a) · N4
- [B](/JapaneseNotes/grammar-index/grammar/b) · N4

## See also

- [T](/JapaneseNotes/grammar-index/t)
"""

SUB_PLUS_STRUCTURE = """# Point

## Structure
X

## Sub-topics

- [A](/x/a)
"""

SUB_PLUS_NUMBERED = """# Point

## 1. First use

body

## 2. Second use

body

## Sub-topics

- [A](/x/a)
"""

# Modelled on grammar-index/grammar/teineigo-polite-expressions.md
TEINEIGO_LIKE = """---
lesson: UN4GL14
pattern: 丁寧語（ていねいご) - Polite expressions
register: tiered
---

# 丁寧語（ていねいご) - Polite expressions

> Neutral polite register

## Structure

| Form | Function |
| ---- | -------- |
| ます | Polite verb ending |

## Examples

昨日(きのう)… - I was thanked yesterday.

## Use Cases

Used with strangers.

## Register
Register: tiered

## Sub-topics

- [ございます - polite arimasu、desu](/JapaneseNotes/grammar-index/grammar/gozaimasu-polite-arimasu-desu) · N4

## See also

- [Speech Registers](/JapaneseNotes/grammar-index/speech-registers)
"""


class TestPureContainer(unittest.TestCase):

    def test_sub_topics_only_is_container(self):
        self.assertTrue(uc.is_pure_container(write(CONTAINER_ONLY)))

    def test_sub_topics_plus_structure_not_container_weight_1(self):
        p = write(SUB_PLUS_STRUCTURE)
        self.assertFalse(uc.is_pure_container(p))
        self.assertEqual(uc.count_use_cases(p), 1)

    def test_sub_topics_plus_numbered_not_container(self):
        p = write(SUB_PLUS_NUMBERED)
        self.assertFalse(uc.is_pure_container(p))
        self.assertEqual(uc.count_use_cases(p), 2)
        self.assertEqual([u["use_case_id"] for u in uc.list_use_cases(p)],
                         ["first-use", "second-use"])

    def test_teineigo_like_not_container_weight_1(self):
        p = write(TEINEIGO_LIKE)
        self.assertFalse(uc.is_pure_container(p))
        self.assertEqual(uc.count_use_cases(p), 1)
        self.assertIsNone(uc.list_use_cases(p)[0]["use_case_id"])

    def test_no_sub_topics_not_container(self):
        self.assertFalse(uc.is_pure_container(write("# P\n\n## See also\n- x\n")))

    def test_cli_container(self):
        r = subprocess.run([sys.executable, SCRIPT, "container", write(CONTAINER_ONLY)],
                           capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "true"))
        r = subprocess.run([sys.executable, SCRIPT, "container", write(TEINEIGO_LIKE)],
                           capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "false"))



if __name__ == "__main__":
    unittest.main()
