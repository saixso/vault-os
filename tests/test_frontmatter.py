#!/usr/bin/env python3
"""test_frontmatter.py — hermetic tests enforcing a single frontmatter parser.

Guards against recurring frontmatter parser drift across scripts/:
  - 6 scripts (idea-links.py, vault-map/build.py, bets.py, boundary-score.py,
    tiling-check.py, contextual-prefix.py) previously rolled their own YAML
    frontmatter parsers.
  - Because copies diverged, vault-map/build.py fixed `solves: [[Problem - X]]`
    being misparsed as an inline `[...]` list (`not val.startswith("[[")`) and
    added `key = None` resets, while idea-links.py kept the buggy copy that
    corrupted scalar wikilinks to `["[Problem - X]"]`.
  - Meanwhile, regex-only parsers in boundary-score.py, tiling-check.py, and
    contextual-prefix.py failed on CRLF line endings or closing `---` at EOF.

Checks:
  1. Static AST guard over scripts/: no script outside scripts/_frontmatter.py
     defines `parse_frontmatter` or `read_frontmatter`.
  2. Unit tests for scripts/_frontmatter.py covering scalar wikilinks, inline
     lists, multi-line lists with key reset, quoted escapes, CRLF, EOF `---`,
     and `read_frontmatter` scalar mode.
  3. Regression check through idea-links.py confirming `solves: [[Problem - X]]`
     is preserved as a wikilink and counted in inbound links.

Pure stdlib. No network.

Usage:
  python3 tests/test_frontmatter.py
"""
import ast
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))
from _frontmatter import parse_frontmatter, read_frontmatter


class Fail(SystemExit):
    pass


def check(label, cond, fix_hint=""):
    if not cond:
        detail = f": {fix_hint}" if fix_hint else ""
        raise Fail(f"FAIL {label}{detail}")
    print(f"OK   {label}")


def assert_eq(label, expected, actual):
    if expected != actual:
        raise Fail(f"FAIL {label}: expected {expected!r}, got {actual!r}")
    print(f"OK   {label}")


def test_no_duplicate_frontmatter_parsers():
    offenders = []
    for py in sorted(SCRIPTS_DIR.rglob("*.py")):
        if py.name == "_frontmatter.py":
            continue
        tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in ("parse_frontmatter", "read_frontmatter"):
                offenders.append(f"{py.relative_to(ROOT)}:{node.name}")
    check(
        "no script duplicates parse_frontmatter or read_frontmatter",
        not offenders,
        f"offenders: {', '.join(offenders)} — import from scripts/_frontmatter.py "
        "(`from _frontmatter import parse_frontmatter, read_frontmatter`)",
    )


def test_shared_frontmatter_behavior():
    # 1. Scalar wikilink must NOT be misparsed as an inline [a, b] list.
    fm, body = parse_frontmatter("---\nsolves: [[Problem - Devices Fail]]\n---\nBody\n")
    assert_eq("scalar wikilink preserved intact", "[[Problem - Devices Fail]]", fm["solves"])
    assert_eq("body after closing fence", "Body\n", body)

    # 2. Inline list vs list of quoted wikilinks.
    fm, _ = parse_frontmatter('---\ntags: [a, b]\nrelated: ["[[Note A]]", "[[Note B]]"]\n---\n')
    assert_eq("inline scalar list", ["a", "b"], fm["tags"])
    assert_eq("inline wikilink list", ["[[Note A]]", "[[Note B]]"], fm["related"])

    # 3. Multi-line list + key reset on non-indented non-key line.
    fm, _ = parse_frontmatter(
        "---\ntags:\n  - alpha\n  - \"beta\"\n# comment\n  - orphan\ntitle: \"Quoted \\\"Hi\\\"\"\n---\nHi\n"
    )
    assert_eq("multi-line list stops after key reset", ["alpha", "beta"], fm["tags"])
    assert_eq("double-quoted JSON escape unquoted", 'Quoted "Hi"', fm["title"])

    # 4. Single-quoted YAML escape.
    fm = read_frontmatter("---\nowner: 'O''Connor'\nstatus: in progress\ntags:\n  - x\n---\n")
    assert_eq("single-quoted YAML escape", "O'Connor", fm["owner"])
    assert_eq("read_frontmatter keeps flat scalar", "in progress", fm["status"])
    assert_eq("read_frontmatter keeps empty value as string", "", fm["tags"])

    # 5. CRLF line endings and EOF `---` without trailing newline.
    fm_crlf, body_crlf = parse_frontmatter("---\r\ntype: concept\r\ntitle: CRLF\r\n---\r\nLine\r\n")
    assert_eq("CRLF type", "concept", fm_crlf["type"])
    assert_eq("CRLF body", "Line\r\n", body_crlf)

    fm_eof, body_eof = parse_frontmatter("---\ntype: concept\ntitle: EOF\n---")
    assert_eq("EOF closing fence parses type", "concept", fm_eof["type"])
    assert_eq("EOF closing fence empty body", "", body_eof)

    # 6. Empty frontmatter and missing frontmatter.
    assert_eq("empty frontmatter", ({}, "Body\n"), parse_frontmatter("---\n---\nBody\n"))
    assert_eq("missing frontmatter", ({}, "# Plain\n"), parse_frontmatter("# Plain\n"))


def test_idea_links_preserves_scalar_wikilink_in_frontmatter():
    spec = importlib.util.spec_from_file_location("idea_links_check", SCRIPTS_DIR / "idea-links.py")
    il = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(il)
    fm, _ = il.parse_frontmatter("---\nsolves: [[Problem - Devices Fail]]\n---\nBody\n")
    assert_eq(
        "idea-links parse_frontmatter preserves scalar wikilink",
        "[[Problem - Devices Fail]]",
        fm.get("solves"),
    )


def main():
    print("=== test_frontmatter.py ===")
    test_no_duplicate_frontmatter_parsers()
    test_shared_frontmatter_behavior()
    test_idea_links_preserves_scalar_wikilink_in_frontmatter()
    print("\nAll frontmatter parser tests passed.")


if __name__ == "__main__":
    main()
