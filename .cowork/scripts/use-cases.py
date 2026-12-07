#!/usr/bin/env python3
"""
Deterministic use-case extraction for extracted grammar-point files
(grammar-index/grammar/**.md).

A use case is a Structure 2 numbered H2 section: a line matching
``^## \\d+\\. (.+)$``. A file with no numbered H2 sections is a single use
case (use_case_id = null). Structure 1 word-type sub-groups (### headings,
bullets) are never split.

Definitions (single source of truth: _practice-grammar-common.md "Grammar
point ID"):
  - label        = heading text with the "N. " prefix stripped, normalised
                   (NFKC, whitespace collapsed, trimmed).
  - use_case_id  = slug(label). On a collision inside one file, "-2", "-3", …
                   is appended. The number is stripped, so renumbering
                   sections never changes identity.
  - anchor       = {"type": "h2-numbered", "text": label}
  - Anchor resolution matches "## " headings after stripping "^\\d+\\.\\s*"
    and normalising; the section body runs to the next "## " heading.

Interface:
  use-cases.py list <file>
      stdout: JSON list [{use_case_id, label, anchor}]. If the file has no
      numbered sections: [{"use_case_id": null, "label": null, "anchor": null}]
  use-cases.py section <file> --anchor "<text>"
      stdout: section body (heading line excluded).
      exit 2 if the anchor does not resolve.
  use-cases.py container <file>
      stdout: "true" if the file is a pure container (has "## Sub-topics"
      and no "## Structure", "## Examples" or numbered "## N." H2), else
      "false". Single source for the practice-grammar container guard.
  exit 1 on unreadable file (error to stderr).

Importable (via importlib, hyphenated filename): list_use_cases(path),
resolve_section(path, anchor_text), slug(label), normalise(text),
is_pure_container(path).
"""

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

NUMBERED_H2 = re.compile(r"^##\s+\d+\.\s*(.+?)\s*$")
ANY_H2 = re.compile(r"^##\s+(.+?)\s*$")
NUMBER_PREFIX = re.compile(r"^\d+\.\s*")
FENCE = re.compile(r"^\s*(```|~~~)")


def normalise(text: str) -> str:
    """NFKC + collapse all whitespace runs to one space + trim."""
    text = unicodedata.normalize("NFKC", text or "")
    return re.sub(r"\s+", " ", text).strip()


def slug(label: str) -> str:
    """NFKC, lowercase, every run of non-\\w characters -> '-', trimmed."""
    text = unicodedata.normalize("NFKC", label or "").lower()
    text = re.sub(r"[^\w]+", "-", text)
    return text.strip("-")


def _content_lines(path) -> list:
    """
    Return the file's lines with YAML frontmatter blanked out and a flag per
    line telling whether it sits inside a fenced code block. Output: list of
    (line, in_fence) tuples, same length as the file.
    """
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    out = []
    i = 0
    # YAML frontmatter: first line '---' up to the next '---'
    if lines and lines[0].strip() == "---":
        for j in range(1, len(lines)):
            if lines[j].strip() == "---":
                for _ in range(j + 1):
                    out.append(("", True))
                i = j + 1
                break
    in_fence = False
    for line in lines[i:]:
        if FENCE.match(line):
            in_fence = not in_fence
            out.append((line, True))
            continue
        out.append((line, in_fence))
    return out


def list_use_cases(path) -> list:
    """
    Return [{use_case_id, label, anchor}] for every numbered H2 section, in
    file order. No numbered sections -> one element with all values None.
    """
    labels = []
    for line, in_fence in _content_lines(path):
        if in_fence:
            continue
        m = NUMBERED_H2.match(line)
        if m:
            labels.append(normalise(m.group(1)))

    if not labels:
        return [{"use_case_id": None, "label": None, "anchor": None}]

    seen = {}
    result = []
    for label in labels:
        base = slug(label) or "use-case"
        n = seen.get(base, 0) + 1
        seen[base] = n
        uc_id = base if n == 1 else f"{base}-{n}"
        result.append({
            "use_case_id": uc_id,
            "label": label,
            "anchor": {"type": "h2-numbered", "text": label},
        })
    return result


def resolve_section(path, anchor_text):
    """
    Return the body (heading line excluded, trailing blank lines stripped) of
    the first "## " section whose heading, with any "N. " prefix stripped and
    normalised, equals normalise(anchor_text). Return None if not found.
    """
    target = normalise(NUMBER_PREFIX.sub("", normalise(anchor_text)))
    lines = _content_lines(path)
    start = None
    for idx, (line, in_fence) in enumerate(lines):
        if in_fence:
            continue
        m = ANY_H2.match(line)
        if not m:
            continue
        if start is not None:
            body = [l for l, _ in lines[start:idx]]
            return _trim(body)
        heading = normalise(NUMBER_PREFIX.sub("", normalise(m.group(1))))
        if heading == target:
            start = idx + 1
    if start is not None:
        return _trim([l for l, _ in lines[start:]])
    return None


def _trim(body: list) -> str:
    while body and not body[0].strip():
        body.pop(0)
    while body and not body[-1].strip():
        body.pop()
    return "\n".join(body)


SUB_TOPICS = "sub-topics"
DRILLABLE_H2 = {"structure", "examples"}


def is_pure_container(path) -> bool:
    """
    True when the file has a "## Sub-topics" H2 and NONE of: a "## Structure"
    H2, a "## Examples" H2, or any numbered "## N." H2. Such a file only links
    to sub-topic files and is never drilled itself. Headings inside fenced
    code blocks and YAML frontmatter are ignored; matching is case-insensitive.

    Use-case counting (list_use_cases) never picks anything up from the
    "## Sub-topics" section: it holds links only, and only numbered H2
    headings are counted.
    """
    has_sub = False
    drillable = False
    for line, in_fence in _content_lines(path):
        if in_fence:
            continue
        if NUMBERED_H2.match(line):
            drillable = True
            continue
        m = ANY_H2.match(line)
        if not m:
            continue
        heading = normalise(m.group(1)).lower()
        if heading == SUB_TOPICS:
            has_sub = True
        elif heading in DRILLABLE_H2:
            drillable = True
    return has_sub and not drillable


def count_use_cases(path) -> int:
    """Number of use cases (>= 1). Convenience for weight computation."""
    return len(list_use_cases(path))


def main():
    parser = argparse.ArgumentParser(description="Use-case extraction for grammar-point files")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_list = sub.add_parser("list", help="List use cases as JSON")
    p_list.add_argument("file")
    p_sec = sub.add_parser("section", help="Print one section body")
    p_sec.add_argument("file")
    p_sec.add_argument("--anchor", required=True)
    p_con = sub.add_parser("container", help="Print true if the file is a pure container")
    p_con.add_argument("file")
    args = parser.parse_args()

    try:
        if args.cmd == "list":
            print(json.dumps(list_use_cases(args.file), ensure_ascii=False, indent=2))
            sys.exit(0)
        if args.cmd == "container":
            print("true" if is_pure_container(args.file) else "false")
            sys.exit(0)
        body = resolve_section(args.file, args.anchor)
    except OSError as e:
        print(f"Error: cannot read {args.file}: {e}", file=sys.stderr)
        sys.exit(1)

    if body is None:
        print(f"Error: anchor not resolved in {args.file}: {args.anchor!r}", file=sys.stderr)
        sys.exit(2)
    print(body)
    sys.exit(0)


if __name__ == "__main__":
    main()
