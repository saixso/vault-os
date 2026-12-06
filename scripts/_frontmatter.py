"""Shared stdlib YAML frontmatter parser for vault-os Python scripts.

Single source of truth replacing six divergent per-script parsers. Supports:
  - LF and CRLF line endings, plus closing `---` at EOF without trailing newline
  - Flat `key: value` scalars with JSON double-quoted escapes and YAML `''` single quotes
  - Scalar wikilinks like `solves: [[Problem - X]]` (not misparsed as inline `[...]` lists)
  - Inline `[a, b]` lists and multi-line `- item` lists (with key reset on non-indented lines)
"""
from __future__ import annotations

import json
import re

_FENCE_RE = re.compile(
    r"^---[ \t]*\r?\n(?:(.*?)\r?\n)?---[ \t]*(?:\r?\n|$)",
    re.DOTALL,
)
_KEY_RE = re.compile(r"^([A-Za-z_][\w-]*):[ \t]*(.*)$")


def _unquote(val: str) -> str:
    if len(val) >= 2 and val[0] == val[-1] == '"':
        try:
            return json.loads(val)
        except ValueError:
            return val[1:-1]
    if len(val) >= 2 and val[0] == val[-1] == "'":
        return val[1:-1].replace("''", "'")
    return val


def parse_frontmatter(
    text: str,
    *,
    lower_keys: bool = True,
    include_lists: bool = True,
) -> tuple[dict, str]:
    """Parse leading YAML frontmatter, returning `(fields, body)`."""
    m = _FENCE_RE.match(text)
    if not m:
        return {}, text
    head = m.group(1) or ""
    body = text[m.end():]
    if not head:
        return {}, body

    fm: dict = {}
    key: str | None = None
    for line in head.splitlines():
        km = _KEY_RE.match(line)
        if km:
            raw_key, val = km.group(1), km.group(2).strip()
            key = raw_key.lower() if lower_keys else raw_key
            if include_lists and val.startswith("[") and val.endswith("]") and not val.startswith("[["):
                fm[key] = [_unquote(v.strip()) for v in val[1:-1].split(",") if v.strip()]
            elif val:
                fm[key] = _unquote(val)
            else:
                fm[key] = [] if include_lists else ""
        elif include_lists and key and line.strip().startswith("- "):
            if not isinstance(fm.get(key), list):
                fm[key] = [fm[key]] if fm.get(key) else []
            fm[key].append(_unquote(line.strip()[2:].strip()))
        elif line.strip() and not line.startswith((" ", "\t")):
            key = None
    return fm, body


def read_frontmatter(text: str) -> dict:
    """Flat `key: value` frontmatter preserving key case (list items skipped)."""
    fm, _ = parse_frontmatter(text, lower_keys=False, include_lists=False)
    return fm
