"""clawd-aristotle CLI.

  clawd-aristotle gen vault ./out/risk_vault [--max-trade N --max-daily N --max-loss N]
  clawd-aristotle gen llm   ./out/my_core  "An escrow that releases to the agent only after ..."
  clawd-aristotle verify ./out/risk_vault [--no-questions] [--loop] [--apply-fixes]
  clawd-aristotle fix <project-id> [--apply]
  clawd-aristotle hw [--bug]          # verify hw/risk_gate.sv (or the seeded-bug build)
  clawd-aristotle props <project-id>
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from . import agent, codegen

HW = Path(__file__).resolve().parent.parent / "hw"


def cmd_gen(a: argparse.Namespace) -> None:
    out = Path(a.out)
    if a.kind == "vault":
        p = codegen.VaultParams(
            name=out.name.replace("-", "_"),
            max_trade_lamports=a.max_trade,
            max_daily_lamports=a.max_daily,
            max_daily_loss_lamports=a.max_loss,
            extra_requirements=a.require or [],
        )
        codegen.write_template(out, p)
    else:
        if not a.description:
            sys.exit("gen llm needs a description")
        codegen.llm_generate(a.description, out)
    print(f"wrote {out}/ (src/lib.rs, Cargo.toml, SPEC.md, aristotle.toml, PROMPT.txt)")
    if shutil.which("cargo") and not a.skip_cargo:
        ok, log = codegen.cargo_gate(out)
        print(log)
        if not ok:
            sys.exit("cargo gate failed: fix the crate before spending Aristotle credits")


def _report(res: agent.RunResult) -> None:
    print(f"\ntask: {res.task_status}  project: {res.project_id}")
    print(res.table() if res.properties else "(install the aristotle CLI to list properties)")
    if res.summary:
        print("\n" + res.summary)


def cmd_verify(a: argparse.Namespace) -> None:
    crate = Path(a.crate)
    if a.loop:
        res = agent.run(agent.verify_until_clean(crate, apply_fixes=a.apply_fixes))
    else:
        res = agent.run(agent.verify(crate, questions=not a.no_questions))
    _report(res)


def cmd_fix(a: argparse.Namespace) -> None:
    props = agent.properties(a.project)
    res = agent.RunResult(a.project, "", "", props)
    _report(agent.run(agent.follow_up(a.project, agent.fix_prompt(res, propose_only=not a.apply))))


def cmd_hw(a: argparse.Namespace) -> None:
    d = HW
    if a.bug:
        d = HW / "demo_bug"
        for f in ("risk_gate.sv", "SPEC.md"):
            shutil.copy(HW / f, d / f)
    prompt = (
        "Perform the formal verification of the risk_gate circuit specified in SPEC.md. "
        "Use aristotle.f as the commands file. Prove every assert in risk_gate.sv. "
        "Report each requirement R-n, return a testbench and VCD for every counterexample, "
        "and list proof coverage gaps."
    )
    _report(agent.run(agent.verify(d, prompt, name=f"clawd/risk_gate{'-bug' if a.bug else ''}")))


def cmd_props(a: argparse.Namespace) -> None:
    _report(agent.RunResult(a.project, "", "", agent.properties(a.project)))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="clawd-aristotle")
    sub = ap.add_subparsers(required=True)

    g = sub.add_parser("gen", help="generate a verifiable program core")
    g.add_argument("kind", choices=["vault", "llm"])
    g.add_argument("out")
    g.add_argument("description", nargs="?")
    g.add_argument("--max-trade", type=int, default=500_000_000)
    g.add_argument("--max-daily", type=int, default=2_000_000_000)
    g.add_argument("--max-loss", type=int, default=1_000_000_000)
    g.add_argument("--require", action="append", help="extra English requirement (repeatable)")
    g.add_argument("--skip-cargo", action="store_true")
    g.set_defaults(fn=cmd_gen)

    v = sub.add_parser("verify", help="submit a crate to Aristotle")
    v.add_argument("crate")
    v.add_argument("--no-questions", action="store_true")
    v.add_argument("--loop", action="store_true", help="resume partial runs; propose fixes for refutations")
    v.add_argument("--apply-fixes", action="store_true", help="with --loop: let Aristotle apply fixes and re-verify")
    v.set_defaults(fn=cmd_verify)

    f = sub.add_parser("fix", help="ask Aristotle to fix refuted properties")
    f.add_argument("project")
    f.add_argument("--apply", action="store_true")
    f.set_defaults(fn=cmd_fix)

    h = sub.add_parser("hw", help="verify the risk_gate RTL")
    h.add_argument("--bug", action="store_true", help="the seeded-bug build (expect a refutation)")
    h.set_defaults(fn=cmd_hw)

    p = sub.add_parser("props")
    p.add_argument("project")
    p.set_defaults(fn=cmd_props)

    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
