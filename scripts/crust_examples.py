"""Copy Crust's example programs into Anton, with the rules they declare and what Crust proves about the compiled bytes.

    python3 scripts/crust_examples.py --crust ../crust

Needs a checkout of https://github.com/Solizardking/Crust, the Python packages it uses, Z3 and Lean 4.36.0. It takes a
minute or two. Anton itself never runs Crust: it shows what this wrote. The copies are Apache-2.0, like the originals. Read the new programs before you commit.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "anton_api/presets/crust"
TITLES = {
    "agent_budget": ("Agent budget", "An AI agent can never spend past the limit its owner set."),
    "escrow": ("SOL escrow", "A buyer's SOL goes to the seller or back to the buyer."),
    "token_escrow": ("Token escrow", "The same for USDC and other SPL tokens."),
    "key_vault": ("Key vault", "A record of a wallet's post-quantum key set, where no epoch works twice."),
    "swap_pool": ("Swap pool", "The accounting of a swap pool. It holds no tokens."),
    "launch_curve": ("Launch curve", "A token launchpad with a bonding curve."),
}


def catalog(crust: Path) -> tuple[dict, dict[str, bytes]]:
    """What to write: the catalog and the files next to it."""
    sys.path.insert(0, str(crust))
    from compiler.program import parse_program
    from compiler.version import __version__, compiler_sha256

    def git(*args: str) -> bytes:
        return subprocess.run(["git", "-C", str(crust), *args], check=True, capture_output=True).stdout

    if git("status", "--porcelain", "--", "compiler", "examples"):
        raise SystemExit("The Crust checkout has changes in it, so its commit would not say what was copied.")
    files, examples = {}, []
    for name, (title, about) in TITLES.items():
        path = f"examples/programs/{name}.crust"
        raw = (crust / path).read_bytes()
        program = parse_program(raw.decode())
        rules = [{"where": a.name, "kind": "always", "text": r.text, "line": r.line} for a in program.accounts.values() for r in a.rules]
        for ins in program.instructions:
            rules += [{"where": ins.name, "kind": "ensure", "text": r.text, "line": r.line} for r in ins.ensures]
            rules += [{"where": ins.name, "kind": "once", "text": r.text, "line": r.line} for r in ins.once]
        files[f"{name}.crust"] = raw
        examples.append({"id": name, "title": title, "about": about, "path": path, "sha256": hashlib.sha256(raw).hexdigest(),
                         "rules": sorted(rules, key=lambda r: r["line"])})
    files["AgentBudget.lean"] = (crust / "examples/evidence-set/AgentBudget.lean").read_bytes()
    return {"repo": "Solizardking/Crust", "commit": git("rev-parse", "HEAD").decode().strip(),
            "compiler": {"version": __version__, "sha256": compiler_sha256()}, "examples": examples}, files


def check(crust: Path, name: str) -> dict:
    """Crust compiles the program and proves its rules, here and now. Returns its `executable` row as Crust wrote it."""
    sys.path.insert(0, str(crust))
    from verify.evidence_set import executable_row
    return executable_row(f"examples/programs/{name}.crust", crust)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--crust", type=Path, required=True, help="a clean checkout of Crust")
    crust = ap.parse_args(argv).crust.resolve()
    data, files = catalog(crust)
    with ProcessPoolExecutor(max_workers=3) as pool:
        checks = dict(zip(TITLES, pool.map(check, [crust] * len(TITLES), TITLES)))
    OUT.mkdir(parents=True, exist_ok=True)
    for name, raw in files.items():
        (OUT / name).write_bytes(raw)
    (OUT / "catalog.json").write_text(json.dumps(data, indent=1) + "\n")
    (OUT / "checks.json").write_text(json.dumps(checks, indent=1) + "\n")
    for e in data["examples"]:
        found = checks[e["id"]]["obligations"]
        print(f"{e['id']}: {len(e['rules'])} rules, Crust proved {sum(o['verdict'] == 'proved' for o in found)} of {len(found)}")
    print(f"Crust {data['compiler']['version']} at {data['commit'][:7]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
