"""Projects that ship with Anton."""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path

from anton.specparse import parse_properties

SON_OF_ANTON = Path(__file__).parent / "son_of_anton"
CRUST = Path(__file__).parent / "crust"


def son_of_anton() -> dict:
    return {
        "id": "son-of-anton",
        "name": "The Son of Anton program",
        "assessment": "An example to verify, not ready for real funds.",
        "target": {"repo": "Solizardking/son_of_anton_program", "commit": "6739080", "file": "programs/son_of_anton_program/src/lib.rs",
                   "lines": 219, "framework": "Anchor 0.30.1", "instructions": 6},
        "findings": [
            "execute_trade moves no funds. The swap is a comment, so the tracked balance and the real lamports part ways after the first "
            "trade, and lamports only ever leave through purge.",
            "The program ID differs between the source and README (2eAYPYKbawLyNjEBiuzmXCsiAmKggKvyVLdTf98xubjf) and Anchor.toml "
            "(Dykb6tCkmTgZvJphjVMGnc3NnD24KWGxPP5sB3xu8rK2). On 23 December 2026 neither address had an account on mainnet.",
            "The authority controls everything by design: it manages the agents, and purge sends it the whole vault. That is a trust "
            "assumption, not a property.",
        ],
        "properties": parse_properties((SON_OF_ANTON / "SPEC.md").read_text()),
        "left_out": [
            {"name": "authority impotence", "why": "false by design: the authority can purge everything"},
            {"name": "fee accounting bounds", "why": "the program charges no fees"},
        ],
    }


def son_of_anton_files() -> list[tuple[str, bytes]]:
    return [("programs/son_of_anton_program/src/lib.rs", (SON_OF_ANTON / "lib.rs").read_bytes()),
            ("SPEC.md", (SON_OF_ANTON / "SPEC.md").read_bytes()), ("PRESET.md", (SON_OF_ANTON / "PRESET.md").read_bytes())]


@lru_cache(maxsize=1)
def crust() -> dict:
    """Crust's example programs, with the rules Crust's parser read in them. Written by scripts/crust_examples.py."""
    data = json.loads((CRUST / "catalog.json").read_text())
    return {**data, "examples": [{**e, "has_model": e["id"] == "agent_budget"} for e in data["examples"]]}


@lru_cache(maxsize=1)
def _crust_checks() -> dict:
    return json.loads((CRUST / "checks.json").read_text())


def crust_check(sha256: str) -> dict | None:
    """Crust's own result for exactly this program, as recorded by scripts/crust_examples.py. Anton did not run it."""
    row = next((r for r in _crust_checks().values() if r["source"]["sha256"] == sha256), None)
    return row and {"row": row, "repo": crust()["repo"], "commit": crust()["commit"]}


def crust_files(example: str) -> list[tuple[str, bytes]] | None:
    """The files of a new project, or None if there is no such example."""
    found = next((e for e in crust()["examples"] if e["id"] == example), None)
    if found is None:
        return None
    files = [(f"{example}.crust", (CRUST / f"{example}.crust").read_bytes())]
    if found["has_model"]:
        files += [("SPEC.md", (CRUST / "SPEC.md").read_bytes()), ("proofs/AgentBudget.lean", (CRUST / "AgentBudget.lean").read_bytes())]
    return files


def crust_program(path: str, raw: bytes) -> dict:
    """What a .crust file declares. Known only for a file that is, byte for byte, one of the examples above."""
    data, sha = crust(), hashlib.sha256(raw).hexdigest()
    found = next((e for e in data["examples"] if e["sha256"] == sha), None)
    known = found and {"rules": found["rules"], "compiler": data["compiler"], "repo": data["repo"], "commit": data["commit"], "source": found["path"]}
    return {"path": path, "sha256": sha, "declared": known}
