"""Deterministic draft-spec generator for Son of Anton.

Template/rule-based only — no LLM, no network. It surveys the bundle's file
list/kind, picks the target template (Solana / EVM / Rust / Lean) from
aristotle_solana.pricing, and emits a DRAFT SPEC.md in the canonical
``- **R-n `name`**:`` shape that aristotle_api.spec.parse_spec_properties
reads. A draft is NEVER approved by generating it: it must go through the
spec-approval gate (POST /api/bundles/{id}/spec/approve) before any submit
prepare can succeed.
"""

from __future__ import annotations

from . import pricing

TARGET_FOR_KIND = {"rust": "solana", "lean": "lean", "c": "rust", "verilog": "rust", "unknown": "rust"}


def draft_spec(bundle_name: str, kind: str, files: list[str], target_chain: str | None = None) -> dict:
    target = (target_chain or TARGET_FOR_KIND.get(kind, "rust")).lower()
    if target not in pricing.TEMPLATES:
        raise ValueError(f"target_chain must be one of {sorted(pricing.TEMPLATES)}")
    tpl = pricing.TEMPLATES[target]
    props = tpl["properties"]
    body = "\n".join(f"- **R-{i} `{p['name']}`**: [{p['category']}] {p['statement']}"
                     for i, p in enumerate(props, 1))
    file_lines = "\n".join(f"- `{f}`" for f in files) or "- (no files)"
    text = f"""# DRAFT SPEC — {bundle_name} ({tpl['name']} template, target: {target})

> DRAFT generated deterministically by Son of Anton from the {tpl['name']}
> template. It is NOT approved. A human must review, edit, and approve it
> (spec-approval gate) before any proof search can be prepared.

Target chain/type: {target}. Proving side: Lean (our own DeepSeek prover
first, Lean kernel re-check, Aristotle/Harmonic lane for what remains).

## Surveyed files

{file_lines}

## Properties

{body}

## Stated contracts / assumptions

- External programs, CPI-called programs, precompiles and sysvars (Solana),
  and external contracts (EVM) are assumed per their stated contracts, not
  verified, unless their source is in this bundle and named here.
- Verdict law: only PROVED is a pass. A property stopped by its budget is
  UNRESOLVED / no verdict — never a pass, never evidence of security.
"""
    return {"target_chain": target, "template": tpl["name"], "spec": text,
            "properties": [p["name"] for p in props], "approved": False}
