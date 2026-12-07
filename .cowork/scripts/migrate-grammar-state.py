#!/usr/bin/env python3
"""
One-time grammar-state.json migration for per-use-case SRS entries
(Plans/practice-grammar-per-use-case-srs-plan.md, Step 5).

Only two cases are migrated eagerly; everything else migrates lazily at its
next review (practice-grammar-srs.md split algorithm).

Groups = 2+ entries sharing one `lesson_file`. Entries that already have
`use_case_id`, `parent_id` or `legacy_split` are excluded from grouping
(already-migrated / split children), so re-running is a no-op.

a. Cross-lesson duplicate merge (Q3) — every key in the group has a
   DIFFERENT lesson-code prefix (text before the first "::").
   - Survivor = highest interval_days, then highest total_reviews, then lower
     lesson code (natural order). It keeps its key, ease, interval_days,
     streak, score, last_score and identity fields.
   - weak_points   = ordered union (survivor first)
   - total_reviews = sum
   - last_reviewed = latest
   - next_review   = earliest
   - also_lessons  = existing also_lessons + lesson codes of merged-away keys
   - Losers are deleted; top-level key_aliases[<loser>] = <survivor>.

b. Legacy hand-split groups (Q10) — every key in the group has the SAME
   lesson-code prefix.
   - Each entry gets legacy_split: true and parent_id: null.
   - 1:1 anchor mapping against use-cases.py labels of the linked file. An
     entry/label pair is a candidate when (normalised = NFKC, casefold,
     collapsed whitespace):
       * one string contains the other, or
       * a head token of the label (text before the first " — ", " - " or
         " (", split on "/", length >= 2) occurs in the grammar_header.
     A mapping is applied only when the entry has exactly one candidate label
     AND that label has exactly one candidate entry in the group. Matched
     entries also get use_case_id, use_case_label and anchor (scoped).
     Unmatched entries stay unanchored.

Mixed groups (some prefixes shared, some not) are reported and skipped.

Never changes next_review (except via the merge rule), never splits
whole-topic entries, never deletes anything except merge losers.

Usage:
  migrate-grammar-state.py [--state PATH] [--vault-root PATH] [--dry-run]
Exit 0 on success, 1 on error.
"""

import argparse
import importlib.util
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

_script_dir = Path(__file__).parent
_spec = importlib.util.spec_from_file_location("use_cases", _script_dir / "use-cases.py")
uc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(uc)

EXCLUDE_FIELDS = ("use_case_id", "parent_id", "legacy_split")


def lesson_code(key: str) -> str:
    return key.split("::", 1)[0]


def natural_key(code: str) -> list:
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", code)]


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").casefold()
    return re.sub(r"\s+", " ", text).strip()


def label_heads(label: str) -> list:
    head = re.split(r" — | - | \(", label, maxsplit=1)[0]
    return [norm(p) for p in head.split("/") if len(norm(p)) >= 2]


def build_groups(grammar_points: dict) -> dict:
    groups = defaultdict(list)
    for key, entry in grammar_points.items():
        if any(f in entry for f in EXCLUDE_FIELDS):
            continue
        lf = entry.get("lesson_file")
        if lf:
            groups[lf].append(key)
    return {lf: keys for lf, keys in groups.items() if len(keys) >= 2}


def classify(keys: list) -> str:
    prefixes = [lesson_code(k) for k in keys]
    if len(set(prefixes)) == len(prefixes):
        return "duplicate"
    if len(set(prefixes)) == 1:
        return "legacy_split"
    return "mixed"


def choose_survivor(keys: list, grammar_points: dict) -> str:
    def rank(k):
        e = grammar_points[k]
        return (
            -(e.get("interval_days") or 0),
            -(e.get("total_reviews") or 0),
            natural_key(lesson_code(k)),
        )
    return sorted(keys, key=rank)[0]


def merge_duplicates(keys: list, grammar_points: dict, key_aliases: dict) -> dict:
    """Merge in place. Returns a report dict."""
    survivor = choose_survivor(keys, grammar_points)
    losers = [k for k in keys if k != survivor]
    s = grammar_points[survivor]
    group = [survivor] + losers

    weak = []
    for k in group:
        for w in grammar_points[k].get("weak_points", []) or []:
            if w not in weak:
                weak.append(w)
    total = sum(grammar_points[k].get("total_reviews") or 0 for k in group)
    last_rev = max((grammar_points[k].get("last_reviewed") or "" for k in group), default="")
    nrs = [grammar_points[k].get("next_review") for k in group if grammar_points[k].get("next_review")]
    also = list(s.get("also_lessons", []) or [])
    for k in losers:
        code = lesson_code(k)
        if code not in also:
            also.append(code)

    s["weak_points"] = weak
    s["total_reviews"] = total
    if last_rev:
        s["last_reviewed"] = last_rev
    if nrs:
        s["next_review"] = min(nrs)
    s["also_lessons"] = also
    for k in losers:
        del grammar_points[k]
        key_aliases[k] = survivor

    return {
        "survivor": survivor, "losers": losers,
        "weak_points": weak, "total_reviews": total,
        "last_reviewed": s.get("last_reviewed"), "next_review": s.get("next_review"),
        "also_lessons": also,
    }


def map_anchors(keys: list, grammar_points: dict, use_cases: list) -> dict:
    """Return {key: use_case dict or None} (1:1 mapping only)."""
    labelled = [u for u in use_cases if u.get("use_case_id")]
    cand = {}
    for k in keys:
        h = norm(grammar_points[k].get("grammar_header", ""))
        matches = []
        for u in labelled:
            lab = norm(u["label"])
            if lab and (lab in h or (h and h in lab)) or any(t in h for t in label_heads(u["label"])):
                matches.append(u["use_case_id"])
        cand[k] = matches
    by_label = defaultdict(list)
    for k, ms in cand.items():
        for m in ms:
            by_label[m].append(k)
    result = {}
    for k, ms in cand.items():
        if len(ms) == 1 and len(by_label[ms[0]]) == 1:
            result[k] = next(u for u in labelled if u["use_case_id"] == ms[0])
        else:
            result[k] = None
    return result


def mark_legacy_split(keys: list, grammar_points: dict, vault_root) -> list:
    """Mark in place. Returns [(key, use_case or None, reason)]."""
    lf = grammar_points[keys[0]].get("lesson_file", "")
    path = Path(vault_root) / lf if vault_root else Path(lf)
    try:
        use_cases = uc.list_use_cases(path)
        reason = None
    except OSError:
        use_cases = []
        reason = "file not readable"
    mapping = map_anchors(keys, grammar_points, use_cases)
    report = []
    for k in keys:
        e = grammar_points[k]
        e["legacy_split"] = True
        e["parent_id"] = None
        u = mapping.get(k)
        if u:
            e["use_case_id"] = u["use_case_id"]
            e["use_case_label"] = u["label"]
            e["anchor"] = u["anchor"]
        report.append((k, u, reason or ("no numbered sections" if not any(x.get("use_case_id") for x in use_cases) else None)))
    return report


def migrate(state_data: dict, vault_root) -> list:
    """Migrate state_data in place. Returns printable report lines."""
    gp = state_data.setdefault("grammar_points", {})
    key_aliases = state_data.setdefault("key_aliases", {})
    lines = []
    groups = build_groups(gp)
    if not groups:
        lines.append("No groups found — nothing to migrate.")
        return lines

    for lf in sorted(groups):
        keys = groups[lf]
        kind = classify(keys)
        if kind == "duplicate":
            r = merge_duplicates(keys, gp, key_aliases)
            lines.append(f"[duplicate merge] {lf}")
            lines.append(f"  survivor: {r['survivor']}   merged away: {', '.join(r['losers'])}")
            lines.append(
                f"  total_reviews={r['total_reviews']} last_reviewed={r['last_reviewed']} "
                f"next_review={r['next_review']} also_lessons={r['also_lessons']} "
                f"weak_points={r['weak_points']}"
            )
            for loser in r["losers"]:
                lines.append(f"  key_aliases[{loser}] = {r['survivor']}")
        elif kind == "legacy_split":
            lines.append(f"[legacy hand-split] {lf}")
            for k, u, reason in mark_legacy_split(keys, gp, vault_root):
                if u:
                    lines.append(f"  {k}: matched → {u['use_case_id']} ({u['label']})")
                else:
                    extra = f" ({reason})" if reason else ""
                    lines.append(f"  {k}: unmatched{extra} — legacy_split only")
        else:
            lines.append(f"[mixed — SKIPPED, resolve manually] {lf}: {', '.join(keys)}")
    if not key_aliases:
        del state_data["key_aliases"]
    return lines


def derive_vault_root(state_path):
    p = Path(state_path).resolve()
    for parent in p.parents:
        if parent.name == ".cowork":
            return parent.parent
    return None


def main():
    parser = argparse.ArgumentParser(description="One-time grammar-state.json migration")
    parser.add_argument("--state", default=".cowork/progress/grammar-state.json")
    parser.add_argument("--vault-root", default=None)
    parser.add_argument("--dry-run", action="store_true", help="Print the report, write nothing")
    args = parser.parse_args()

    state_path = Path(args.state)
    try:
        with open(state_path, encoding="utf-8") as f:
            state_data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        print(f"Error reading state file: {e}", file=sys.stderr)
        sys.exit(1)

    vault_root = Path(args.vault_root) if args.vault_root else derive_vault_root(state_path)
    lines = migrate(state_data, vault_root)
    if args.dry_run:
        lines.insert(0, "DRY RUN — nothing written.")
    for line in lines:
        print(line)
    if args.dry_run:
        sys.exit(0)

    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state_data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"Written: {state_path}")


if __name__ == "__main__":
    main()
