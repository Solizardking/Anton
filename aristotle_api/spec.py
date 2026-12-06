"""SPEC.md property parsing and the spec-approval gate (Phase 1).

Parsing rule (simple, deterministic, documented): a property is a Markdown
list item in SPEC.md of one of these shapes, in file order, de-duplicated by
name (first occurrence wins):

  - **R-1 `property_name`**: statement...
  - **R-1 property_name**: statement...
  - `property_name`: statement...        (list item starting with a backticked name)

Names must match [A-Za-z][A-Za-z0-9_\\-]*. Anything else in SPEC.md is prose,
not a property. The codegen SPEC.md format (``- **R-n `name`**:``) is the
canonical shape; templates in aristotle_solana.pricing emit the same shape.

Approval: approving a spec records {spec_hash, approved_at, approver,
properties} in the bundle meta. spec_hash = sha256(SPEC.md bytes + NUL +
newline-joined property names). Any later edit to SPEC.md changes the hash,
so the stored approval stops being current — that is the invalidation rule,
and submit prepare checks it.
"""

from __future__ import annotations

import hashlib
import re

_NAME = r"([A-Za-z][A-Za-z0-9_\-]*)"
_PATTERNS = [
    re.compile(rf"^\s*[-*]\s+\*\*R-\d+\s+`?{_NAME}`?\*\*", re.M),
    re.compile(rf"^\s*[-*]\s+`{_NAME}`\s*:", re.M),
    re.compile(rf"^\s*[-*]\s+\*\*{_NAME}\*\*\s*:", re.M),
]


def parse_spec_properties(spec_text: str | None) -> list[str]:
    if not spec_text:
        return []
    found: list[tuple[int, str]] = []
    for pat in _PATTERNS:
        for m in pat.finditer(spec_text):
            found.append((m.start(), m.group(1)))
    out: list[str] = []
    for _, name in sorted(found):
        if name not in out:
            out.append(name)
    return out


def spec_hash(spec_text: str, properties: list[str]) -> str:
    h = hashlib.sha256()
    h.update(spec_text.encode())
    h.update(b"\0")
    h.update("\n".join(properties).encode())
    return h.hexdigest()
