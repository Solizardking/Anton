"""The anton command.

  anton new vault ./risk_vault [--max-trade N] [--max-daily N] [--max-loss N] [--rule "..."]
  anton new llm   ./escrow "An escrow that releases to the agent only after ..."
  anton prove ./risk_vault       fill the open proofs, check everything, write back the proofs that hold
  anton check ./risk_vault       check only; no file is changed
  anton evidence make RUN OUT    export a finished run for Crust (docs/evidence.md)
  anton evidence check OUT       check that export again with the Lean on this machine

prove, check and evidence exit with 0 when every property is proved, 1 when some are not, and 2 when there is no verdict.
They use the prover set by LEAN_PROVER_URL and LEAN_PROVER_API_KEY, or LEAN_PROVER_LOCAL_URL.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from . import codegen, engine, evidence, prover as prover_mod
from .specparse import parse_properties

SKIP = {".lake", ".git", "target", "node_modules"}


def cmd_new(a: argparse.Namespace) -> int:
    out = Path(a.out)
    if a.kind == "vault":
        codegen.write_template(out, codegen.VaultParams(
            name=out.name.replace("-", "_"), max_trade_lamports=a.max_trade, max_daily_lamports=a.max_daily,
            max_daily_loss_lamports=a.max_loss, extra_requirements=a.rule or []))
    else:
        if not a.description:
            sys.exit("anton new llm needs a description")
        codegen.llm_generate(a.description, out)
    print(f"wrote {out}")
    if shutil.which("cargo") and not a.skip_cargo:
        ok, log = codegen.cargo_gate(out)
        print(log)
        return 0 if ok else 1
    return 0


def lean_files(path: Path) -> tuple[Path, dict[str, str]]:
    if path.is_file():
        return path.parent, {path.name: path.read_text()}
    return path, {p.relative_to(path).as_posix(): p.read_text() for p in sorted(path.rglob("*.lean"))
                  if not p.is_symlink() and not SKIP & set(p.relative_to(path).parts)}


def cmd_run(a: argparse.Namespace) -> int:
    root, files = lean_files(Path(a.path))
    if not files:
        print("there are no Lean files here, so there is nothing to prove", file=sys.stderr)
        return 2
    spec = root / "SPEC.md"
    wanted = parse_properties(spec.read_text()) if spec.exists() and Path(a.path).is_dir() else []
    try:
        res = engine.run(files, prover_mod.ProverClient(), wanted, root, say=lambda line: print(line, file=sys.stderr), prove=a.prove)
    except prover_mod.ProverError as e:
        print(f"no verdict: {e}", file=sys.stderr)
        return 2
    for rel, text in res["proofs"].items():
        (root / rel).write_text(text)
        print(f"wrote {rel}", file=sys.stderr)
    width = max((len(p["name"]) for p in res["properties"]), default=0)
    for p in res["properties"]:
        print(f"{p['status']:<10}  {p['name']:<{width}}  {p['why'] or ''}".rstrip())
    print(res["summary"]["overall"])
    return 0 if res["summary"]["all_proved"] else 1


def cmd_evidence(a: argparse.Namespace) -> int:
    try:
        data, wrong = (evidence.make(Path(a.run), Path(a.out)), []) if a.action == "make" else evidence.check(Path(a.out), a.lean)
    except evidence.EvidenceError as e:
        print(f"no result: {e}", file=sys.stderr)
        return 2
    print(evidence.show(data))
    if a.action == "check":
        print("\nChecked again with Lean here: " + ("the same" if not wrong else "DIFFERENT\n  " + "\n  ".join(wrong)))
    return 1 if wrong or any(o["verdict"] != "proved" for r in data["rows"] for o in r["obligations"]) else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="anton", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(required=True)
    g = sub.add_parser("new", help="write a crate that is meant to be verified")
    g.add_argument("kind", choices=["vault", "llm"])
    g.add_argument("out")
    g.add_argument("description", nargs="?")
    g.add_argument("--max-trade", type=int, default=500_000_000)
    g.add_argument("--max-daily", type=int, default=2_000_000_000)
    g.add_argument("--max-loss", type=int, default=1_000_000_000)
    g.add_argument("--rule", action="append", help="one more rule in plain English (repeatable)")
    g.add_argument("--skip-cargo", action="store_true")
    g.set_defaults(fn=cmd_new)
    for name, prove, text in (("prove", True, "fill the open proofs and check"), ("check", False, "check only")):
        c = sub.add_parser(name, help=text)
        c.add_argument("path", help="a Lean file, or a project folder")
        c.set_defaults(fn=cmd_run, prove=prove)
    e = sub.add_parser("evidence", help="hand a finished run to Crust, or check such evidence").add_subparsers(dest="action", required=True)
    m = e.add_parser("make", help="export a run")
    m.add_argument("run", help="a folder with run.json and the Lean files as they were sent in")
    c = e.add_parser("check", help="check an export with Lean on this machine")
    c.add_argument("--lean", help="the Lean program to use (default: lean)")
    for p in (m, c):
        p.add_argument("out", help="the folder of the export")
        p.set_defaults(fn=cmd_evidence)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
