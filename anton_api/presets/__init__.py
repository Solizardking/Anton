"""Projects that ship with Anton."""

from __future__ import annotations

from pathlib import Path

from anton.specparse import parse_properties

SON_OF_ANTON = Path(__file__).parent / "son_of_anton"


def son_of_anton() -> dict:
    return {
        "id": "son-of-anton",
        "name": "The Son of Anton program",
        "assessment": "Surveyed on 2026-12-05: worth verifying, not production-ready.",
        "target": {"repo": "Solizardking/son_of_anton_program", "commit": "6739080", "file": "programs/son_of_anton_program/src/lib.rs",
                   "lines": 219, "framework": "Anchor 0.30.1", "instructions": 6},
        "findings": [
            "execute_trade moves no funds. The swap is a comment, so the tracked balance and the real lamports part ways after the first "
            "trade, and lamports only ever leave through purge.",
            "The program ID differs between the source and README (2eAYPYKbawLyNjEBiuzmXCsiAmKggKvyVLdTf98xubjf) and Anchor.toml "
            "(Dykb6tCkmTgZvJphjVMGnc3NnD24KWGxPP5sB3xu8rK2). Neither was checked on chain.",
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
