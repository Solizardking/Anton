"""A first SPEC.md from a template. No model and no network: the same project always gives the same draft.

A draft is never approved by being written. A person reads it, edits it and approves it first.
"""

from __future__ import annotations

from . import pricing

TARGET_FOR_KIND = {"rust": "solana", "crust": "solana", "solidity": "evm", "lean": "lean"}


def target_for(kind: str) -> str:
    return TARGET_FOR_KIND.get(kind, "rust")


def draft_spec(name: str, kind: str, files: list[str], target: str | None = None) -> dict:
    target = (target or target_for(kind)).lower()
    if target not in pricing.TEMPLATES:
        raise ValueError(f"target must be one of {sorted(pricing.TEMPLATES)}")
    tpl = pricing.TEMPLATES[target]
    props = tpl["properties"]
    rules = "\n".join(f"- **R-{i} `{p['name']}`**: {p['statement']}" for i, p in enumerate(props, 1))
    listing = "\n".join(f"- `{f}`" for f in files) or "- (none)"
    text = f"""# DRAFT: rules for {name}

> A draft from Anton's {tpl['name']} template. It has not read your code. Change the rules until they say what your
> program must do, remove the ones that do not apply, and then approve them.

## Rules

{rules}

## Files

{listing}

## Taken as given

- Other programs and contracts that this one calls behave as their interfaces say. They are not checked.
- The clock, account addresses and signatures provided by the chain are correct.
"""
    return {"target": target, "template": tpl["name"], "spec": text, "properties": [p["name"] for p in props]}
