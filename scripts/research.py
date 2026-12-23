"""Prove everything on the research page again, and write what came out.

    python3 scripts/research.py --crust ../crust --lean "$(command -v lean)"

Needs a clean checkout of https://github.com/Solizardking/Crust at the commit in anton_api/presets/crust/catalog.json, the
Python packages it uses, Z3 and Lean 4.36.0. It takes about a minute. Run scripts/crust_examples.py first if Crust moved.
Lean can run code in a file while it checks it, so read what changed in Crust before you start this.
"""

from __future__ import annotations

import argparse
import collections
import datetime
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from anton import evidence, lean  # noqa: E402

OUT = ROOT / "frontend/src/assets/research.json"
PRESETS = ROOT / "anton_api/presets/crust"

# Which Lean file is about which program. A person decided this from what each file says about itself. Nothing checks it,
# except for a file that holds the compiled bytes themselves: `bytes_of` compares those with the program.
MODELS = {
    "agent_budget": ["Crust:examples/evidence-set/AgentBudget.lean"],
    "checked-debit": ["Crust:native/CheckedDebit.lean", "Crust:native/ExactCanary.lean"],
    "token": ["Crust:CrustToken.lean", "Crust:native/Ctc1ByteModel.lean", "Crust:native/Ctc1Refine.lean"],
    "draft-amm": ["Crust:native/DraftAmm.lean"],
    "finance-14": ["Crust:native/FinanceFast.lean"],
    "risk_vault": ["Anton:examples/risk_vault/proofs/Vault.lean"],
    "risk_gate": ["Anton:examples/risk_gate/proofs/RiskGate.lean"],
}


def tracked(repo: Path, pattern: str) -> list[str]:
    return subprocess.run(["git", "-C", str(repo), "ls-files", pattern], check=True, capture_output=True, text=True).stdout.split()


def bytes_in(text: str) -> str | None:
    """The SHA-256 of the program that a Lean file spells out byte by byte, if it does."""
    m = re.search(r"^def pinnedELF : List UInt8 := \[([\d,\s]+)\]", text, re.M)
    return hashlib.sha256(bytes(int(n) for n in m[1].split(","))).hexdigest() if m else None


def lean_file(project: str, repo: Path, path: str, exe: str) -> dict:
    """One Lean file, put to the kernel here and now. Whatever does not come back as proved says why."""
    text = (repo / path).read_bytes().decode()
    names = lean.theorem_names(text)
    local = [m for m in re.findall(r"^import (\S+)", text, re.M) if any((repo / d / f"{m}.lean").exists() for d in (".", Path(path).parent))]
    if local:
        why = dict.fromkeys(names, f"not checked here: it imports {', '.join(local)}, and this checker takes one file at a time")
    else:
        why = evidence.ask_lean(text, names, exe) if names else {}
    reasons = collections.Counter(w for w in why.values() if w)
    return {"id": f"{project}:{path}", "project": project, "path": path, "sha256": hashlib.sha256(text.encode()).hexdigest(),
            "theorems": len(names), "proved": len(names) - sum(reasons.values()), "reasons": sorted(reasons), "bytes_of": bytes_in(text)}


def lean_files(crust: Path, exe: str) -> list[dict]:
    jobs = [("Anton", ROOT, p) for p in tracked(ROOT, "examples/*/proofs/*.lean")] + [("Crust", crust, p) for p in tracked(crust, "*.lean")]
    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(lambda j: lean_file(*j, exe), jobs))
    return [r for r in rows if r["theorems"]]


def devnet(crust: Path) -> list[dict]:
    """Crust proves its six devnet programs again. The compiled bytes must be the ones in its own receipt."""
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "receipt.json"
        subprocess.run([sys.executable, "-m", "verify.programs", "--out", str(out)], cwd=crust, check=False, stdout=subprocess.DEVNULL)
        now = json.loads(out.read_text())["programs"]
    then = {p["program"]: p for p in json.loads((crust / "verify/receipts/program-proofs.json").read_text())["programs"]}
    for p in now:
        if p["elf_sha256"] != then[p["program"]]["elf_sha256"]:
            raise SystemExit(f"{p['program']} compiles to other bytes than Crust's receipt names")
    return now


def programs(crust: Path) -> list[dict]:
    catalog, checks = json.loads((PRESETS / "catalog.json").read_text()), json.loads((PRESETS / "checks.json").read_text())
    rows = []
    for e in catalog["examples"]:
        row = checks[e["id"]]
        rows.append({"id": e["id"], "title": e["title"], "about": e["about"], "project": "Crust", "source": e["path"], "on_devnet": False,
                     "compiled": {"of": "checks", "total": len(row["obligations"]), "proved": sum(o["verdict"] == "proved" for o in row["obligations"]),
                                  "sha256": row["artifact"]["sha256"], "repeated": True}})
    for p in devnet(crust):
        rows.append({"id": p["program"], "title": p["program"], "about": p["claim"][0].upper() + p["claim"][1:] + ".", "project": "Crust",
                     "source": "verify/programs.py", "on_devnet": True,
                     "compiled": {"of": "specification", "total": 1, "proved": int(p["status"] == "proved"), "sha256": p["elf_sha256"], "repeated": True}})
    old = json.loads((crust / "verify/receipts/finance-proofs.json").read_text())
    done = [r for r in old["results"] if r["opcode"] is not None and r["status"] == "proved"]
    rows.append({"id": "finance-14", "title": "Native finance", "about": "Fourteen financial operations in one program.", "project": "Crust",
                 "source": "verify/receipts/finance-proofs.json", "on_devnet": False,
                 "compiled": {"of": "operations", "total": 14, "proved": len(done), "sha256": old["elf_sha256"], "repeated": False}})
    rows.append({"id": "risk_vault", "title": "Trading vault", "about": "A Solana vault with 11 rules, written in Rust.", "project": "Anton",
                 "source": "examples/risk_vault/src/lib.rs", "on_devnet": False, "compiled": None})
    rows.append({"id": "risk_gate", "title": "Risk gate", "about": "The same idea in hardware, written in Verilog.", "project": "Anton",
                 "source": "examples/risk_gate/risk_gate.sv", "on_devnet": False, "compiled": None})
    for r in rows:
        r["models"] = MODELS.get(r["id"], [])
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--crust", type=Path, required=True, help="a clean checkout of Crust")
    ap.add_argument("--lean", required=True, help="a Lean 4.36.0 binary")
    args = ap.parse_args(argv)
    crust, catalog = args.crust.resolve(), json.loads((PRESETS / "catalog.json").read_text())
    head = subprocess.run(["git", "-C", str(crust), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", str(crust), "status", "--porcelain", "-uno"], check=True, capture_output=True, text=True).stdout
    if head != catalog["commit"] or dirty:
        raise SystemExit(f"Crust must be a clean checkout of {catalog['commit']}. Run scripts/crust_examples.py first if it moved.")
    version = re.search(r"\d+\.\d+\.\d+", subprocess.run([args.lean, "--version"], check=True, capture_output=True, text=True).stdout)[0]
    with ThreadPoolExecutor(2) as pool:
        files, progs = pool.submit(lean_files, crust, args.lean), pool.submit(programs, crust)
        data = {"checked_on": datetime.datetime.now(datetime.UTC).date().isoformat(), "crust": {"repo": catalog["repo"], "commit": head},
                "lean": version, "programs": progs.result(), "lean_files": files.result()}
    missing = {m for p in data["programs"] for m in p["models"]} - {f["id"] for f in data["lean_files"]}
    if missing:
        raise SystemExit(f"MODELS names files that are not there: {sorted(missing)}")
    OUT.write_text(json.dumps(data, indent=1) + "\n")
    for project in ("Crust", "Anton"):
        mine = [f for f in data["lean_files"] if f["project"] == project]
        print(f"{project}: Lean accepted {sum(f['proved'] for f in mine)} of {sum(f['theorems'] for f in mine)} theorems in {len(mine)} files")
    for p in data["programs"]:
        print(f"{p['id']}: {p['compiled'] and (p['compiled']['proved'], p['compiled']['total'])}, {len(p['models'])} models")
    return 0


if __name__ == "__main__":
    sys.exit(main())
