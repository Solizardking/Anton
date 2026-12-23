"""Reads the rules out of SPEC.md.

A rule is a list item in one of these shapes. The first use of a name wins, and everything else is prose:

  - **R-1 `rule_name`**: what must hold
  - **R-1 rule_name**: what must hold
  - `rule_name`: what must hold
  - **rule_name**: what must hold
"""

from __future__ import annotations

import re

_NAME = r"([A-Za-z][A-Za-z0-9_\-]*)"
_PATTERNS = [
    re.compile(rf"^\s*[-*]\s+\*\*R-\d+\s+`?{_NAME}`?\*\*", re.M),
    re.compile(rf"^\s*[-*]\s+`{_NAME}`\s*:", re.M),
    re.compile(rf"^\s*[-*]\s+\*\*{_NAME}\*\*\s*:", re.M),
]


def parse_rules(text: str | None) -> list[tuple[str, str]]:
    """(name, statement) in file order."""
    found = sorted((m.start(), m.end(), m.group(1)) for pat in _PATTERNS for m in pat.finditer(text or ""))
    out: dict[str, str] = {}
    for i, (_, end, name) in enumerate(found):
        if name not in out:
            stop = found[i + 1][0] if i + 1 < len(found) else len(text)
            body = re.split(r"\n\s*(?:\n|#)", text[end:stop], maxsplit=1)[0]
            out[name] = " ".join(body.lstrip(": ").split())
    return list(out.items())


def parse_properties(text: str | None) -> list[str]:
    return [name for name, _ in parse_rules(text)]
