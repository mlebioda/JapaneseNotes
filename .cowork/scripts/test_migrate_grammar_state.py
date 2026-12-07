#!/usr/bin/env python3
"""
Tests for migrate-grammar-state.py.

Run: python3 test_migrate_grammar_state.py
"""

import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_script_dir = Path(__file__).parent
_spec = importlib.util.spec_from_file_location("migrate", _script_dir / "migrate-grammar-state.py")
mg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mg)

SCRIPT = str(_script_dir / "migrate-grammar-state.py")

FAVOR = (
    "# Vて形 + いただく・くださる\n\n"
    "## 1. いただく — kenjougo, receiver's viewpoint\nx\n\n"
    "## 2. くださる — sonkeigo, benefactor's viewpoint\ny\n"
)
NORU = "# 乗る・降りる\n\n## 1. 乗る - get on\na\n\n## 2. 降りる - get off\nb\n"
PLAIN = "# たら\n\n## Structure\n- verb\n- i-adj\n"


def entry(lf, header, iv=10, tr=3, nr="2026-11-01", lr="2026-10-01", weak=None, **kw):
    e = {
        "lesson_file": lf, "grammar_header": header, "last_reviewed": lr,
        "next_review": nr, "interval_days": iv, "ease": 2.5, "streak": 2,
        "total_reviews": tr, "last_score": 3, "weak_points": weak or [], "score": 3,
    }
    e.update(kw)
    return e


def make_state():
    return {
        "grammar_points": {
            "UN4GL6::mada": entry("grammar-index/grammar/mada.md", "まだ", iv=88, tr=6,
                                  nr="2026-11-19", lr="2026-08-01", weak=["a", "b"], ease=2.8),
            "UN5GL11::mada": entry("grammar-index/grammar/mada.md", "まだ", iv=64, tr=4,
                                   nr="2026-12-24", lr="2026-10-21", weak=["b", "c"]),
            "UN4GL13::te-itadaku": entry("grammar-index/grammar/favor.md",
                                         "Vて形＋いただく (favor received, kenjougo)"),
            "UN4GL13::te-kudasaru": entry("grammar-index/grammar/favor.md",
                                          "Vて形＋くださる (favor given, sonkeigo)"),
            "UN5GL6::noru-a": entry("grammar-index/grammar/noru.md", "乗る・降りる (に for boarding)"),
            "UN5GL6::noru-b": entry("grammar-index/grammar/noru.md", "乗る・降りる (から for alighting)"),
            "UN4GL5::tara-verb": entry("grammar-index/grammar/tara.md", "たら — verb"),
            "UN4GL5::tara-i-adj": entry("grammar-index/grammar/tara.md", "たら — i-adj"),
            "UN1GL1::single": entry("grammar-index/grammar/single.md", "Single", nr="2026-10-10"),
        }
    }


def make_vault():
    root = Path(tempfile.mkdtemp())
    (root / ".cowork" / "progress").mkdir(parents=True)
    g = root / "grammar-index" / "grammar"
    g.mkdir(parents=True)
    (g / "favor.md").write_text(FAVOR, encoding="utf-8")
    (g / "noru.md").write_text(NORU, encoding="utf-8")
    (g / "tara.md").write_text(PLAIN, encoding="utf-8")
    (g / "mada.md").write_text(PLAIN, encoding="utf-8")
    return root


class TestDuplicateMerge(unittest.TestCase):

    def setUp(self):
        self.root = make_vault()
        self.state = make_state()
        mg.migrate(self.state, self.root)
        self.gp = self.state["grammar_points"]

    def test_survivor_and_alias(self):
        self.assertIn("UN4GL6::mada", self.gp)
        self.assertNotIn("UN5GL11::mada", self.gp)
        self.assertEqual(self.state["key_aliases"], {"UN5GL11::mada": "UN4GL6::mada"})

    def test_merged_fields(self):
        e = self.gp["UN4GL6::mada"]
        self.assertEqual(e["interval_days"], 88)
        self.assertEqual(e["ease"], 2.8)
        self.assertEqual(e["total_reviews"], 10)
        self.assertEqual(e["weak_points"], ["a", "b", "c"])
        self.assertEqual(e["last_reviewed"], "2026-10-21")
        self.assertEqual(e["next_review"], "2026-11-19")
        self.assertEqual(e["also_lessons"], ["UN5GL11"])

    def test_survivor_tie_breaks(self):
        gp = {
            "UN5GL9::x": entry("f", "X", iv=10, tr=5),
            "UN4GL2::x": entry("f", "X", iv=10, tr=5),
            "UN3GL1::x": entry("f", "X", iv=10, tr=4),
        }
        self.assertEqual(mg.choose_survivor(list(gp), gp), "UN4GL2::x")
        gp["UN5GL9::x"]["total_reviews"] = 9
        self.assertEqual(mg.choose_survivor(list(gp), gp), "UN5GL9::x")

    def test_natural_lesson_code_order(self):
        gp = {"UN5GL10::x": entry("f", "X"), "UN5GL9::x": entry("f", "X")}
        self.assertEqual(mg.choose_survivor(list(gp), gp), "UN5GL9::x")


class TestLegacySplit(unittest.TestCase):

    def setUp(self):
        self.root = make_vault()
        self.state = make_state()
        mg.migrate(self.state, self.root)
        self.gp = self.state["grammar_points"]

    def test_marked_and_parent_null(self):
        for k in ("UN4GL5::tara-verb", "UN5GL6::noru-a", "UN4GL13::te-itadaku"):
            self.assertTrue(self.gp[k]["legacy_split"])
            self.assertIn("parent_id", self.gp[k])
            self.assertIsNone(self.gp[k]["parent_id"])

    def test_one_to_one_anchor_matched(self):
        e = self.gp["UN4GL13::te-itadaku"]
        self.assertEqual(e["use_case_label"], "いただく — kenjougo, receiver's viewpoint")
        self.assertEqual(e["anchor"]["type"], "h2-numbered")
        self.assertTrue(e["use_case_id"].startswith("いただく"))
        self.assertIn("use_case_id", self.gp["UN4GL13::te-kudasaru"])

    def test_ambiguous_left_unmatched(self):
        self.assertNotIn("use_case_id", self.gp["UN5GL6::noru-a"])
        self.assertNotIn("use_case_id", self.gp["UN5GL6::noru-b"])

    def test_no_numbered_sections_unmatched(self):
        self.assertNotIn("use_case_id", self.gp["UN4GL5::tara-verb"])

    def test_untouched_fields(self):
        before = make_state()["grammar_points"]
        for k in ("UN4GL5::tara-verb", "UN4GL13::te-itadaku", "UN1GL1::single"):
            for f, v in before[k].items():
                self.assertEqual(self.gp[k][f], v, f"{k}.{f}")
        self.assertNotIn("legacy_split", self.gp["UN1GL1::single"])

    def test_idempotent(self):
        snap = copy.deepcopy(self.state)
        lines = mg.migrate(self.state, self.root)
        self.assertEqual(self.state, snap)
        self.assertEqual(lines, ["No groups found — nothing to migrate."])


class TestMixedGroupSkipped(unittest.TestCase):

    def test_mixed(self):
        state = {"grammar_points": {
            "UN5GL1::a": entry("f.md", "A"), "UN5GL1::b": entry("f.md", "B"),
            "UN4GL1::a": entry("f.md", "A"),
        }}
        snap = copy.deepcopy(state)
        lines = mg.migrate(state, None)
        self.assertTrue(any("SKIPPED" in l for l in lines))
        self.assertEqual(state["grammar_points"], snap["grammar_points"])


class TestCLI(unittest.TestCase):

    def test_dry_run_writes_nothing_then_real_run_writes(self):
        root = make_vault()
        state_path = root / ".cowork" / "progress" / "grammar-state.json"
        state_path.write_text(json.dumps(make_state(), ensure_ascii=False, indent=2), encoding="utf-8")
        before = state_path.read_text(encoding="utf-8")
        r = subprocess.run([sys.executable, SCRIPT, "--state", str(state_path), "--dry-run"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("DRY RUN", r.stdout)
        self.assertIn("survivor: UN4GL6::mada", r.stdout)
        self.assertIn("matched →", r.stdout)
        self.assertIn("unmatched", r.stdout)
        self.assertEqual(state_path.read_text(encoding="utf-8"), before)

        r = subprocess.run([sys.executable, SCRIPT, "--state", str(state_path)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        written = json.loads(state_path.read_text(encoding="utf-8"))
        self.assertEqual(written["key_aliases"], {"UN5GL11::mada": "UN4GL6::mada"})
        self.assertNotIn("UN5GL11::mada", written["grammar_points"])

    def test_bad_state_exit_1(self):
        r = subprocess.run([sys.executable, SCRIPT, "--state", "/nonexistent.json", "--dry-run"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)


if __name__ == "__main__":
    unittest.main()
