"""Bounded local proof planner for typed Crust-inspired model fixtures."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler, Request

SCHEMA = "clawd/crust-agent-receipt/v1"
LEAN_VERSION = "4.36.0"
ELAB = """import Lean
set_option autoImplicit false
set_option warningAsError true
set_option maxHeartbeats 120000
"""
ALLOWED_AXIOMS = frozenset({"propext", "Classical.choice", "Quot.sound"})
AXIOMS = re.compile(r"'crust_goal' depends on axioms: \[([^\]\r\n]*)\]")
AXIOM_FREE = "'crust_goal' does not depend on any axioms"
MAX_BYTES = 16384


@dataclass(frozen=True)
class Goal:
    context: str
    statement: str
    recipes: tuple[tuple[str, str], ...]


# These fixture definitions and recipes are repository-authored, not model text.
GOALS = {
    "credit-identity": Goal("", "(n : Nat) : n + 0 = n",
                            (("simp", "simp"), ("rfl", "rfl"))),
    "debit-conserves": Goal(
        """def move (a b qty : Nat) : Nat × Nat := (a - qty, b + qty)
""",
        "(a b qty : Nat) (h : qty ≤ a) : (move a b qty).1 + (move a b qty).2 = a + b",
        (("simp", "simp [move]"),
         ("subgoal", "have hDebit : a - qty + qty = a := Nat.sub_add_cancel h\n  "
                     "change a - qty + (b + qty) = a + b\n  omega"),
         ("unfold", "unfold move\n  omega")),
    ),
    # Intentionally outside the truth of the model. Passing this fixture is a bug.
    "invalid-unconditional-debit": Goal(
        "", "(a qty : Nat) : a - qty + qty = a",
        (("omega", "omega"), ("rfl", "rfl")),
    ),
}


def sha(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def render(goal: Goal, recipe: str) -> str:
    return ELAB + goal.context + "\ntheorem crust_goal " + goal.statement + " := by\n  " + recipe + "\n#print axioms crust_goal\n"


class Lean:
    def __init__(self, binary: Path):
        self.bin = str(binary.resolve(strict=True))
        with tempfile.TemporaryDirectory(prefix="crust-version-") as work:
            self.version = subprocess.check_output(
                [self.bin, "--version"], cwd=work, timeout=60, text=True
            ).strip()
        if f"version {LEAN_VERSION}," not in self.version:
            raise ValueError(f"Expected Lean {LEAN_VERSION}")
        self.environment = {k: os.environ[k] for k in ("PATH", "HOME", "LEAN_SYSROOT") if k in os.environ}
        # Never inherit Lean library/plugin search paths or application credentials.

    def check(self, goal: Goal, recipe: str, timeout: int = 60) -> dict:  # Lean loads slowly from a cold disk; heartbeats limit the proof
        src = render(goal, recipe)
        result = {"proof_sha256": sha(src), "status": "tool_error", "axioms": None}
        with tempfile.TemporaryDirectory(prefix="crust-lean-") as work:
            p = Path(work) / "Main.lean"
            p.write_text(src, encoding="utf-8")
            try:
                proc = subprocess.run(
                    [self.bin, str(p)], cwd=work, env=self.environment,
                    capture_output=True, text=True, timeout=timeout, check=False,
                )
            except subprocess.TimeoutExpired:
                return {**result, "status": "lean_timeout"}
            except OSError:
                return result
        if proc.returncode != 0:
            return {**result, "status": "lean_rejected"}
        audit = AXIOMS.findall(proc.stdout)
        axiom_lines = [l.strip() for l in proc.stdout.splitlines() if l.strip()]
        if axiom_lines == [AXIOM_FREE]:
            axioms = []
        elif len(audit) == len(axiom_lines) == 1 and AXIOMS.fullmatch(axiom_lines[0]):
            axioms = [a.strip() for a in audit[0].split(",") if a.strip()]
        else:
            return {**result, "status": "axiom_audit_failed"}
        if not set(axioms) <= ALLOWED_AXIOMS:
            return {**result, "status": "axiom_audit_failed", "axioms": axioms}
        return {**result, "status": "proved", "axioms": sorted(axioms)}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def loopback_selector(port: int):
    if not 1 <= port <= 65535:
        raise ValueError("Invalid loopback port")
    opener = build_opener(ProxyHandler({}), NoRedirect())

    def select(goal: Goal, remaining: tuple[str, ...], feedback: str | None) -> str:
        body = json.dumps({
            "messages": [
                {"role": "system", "content": "Choose one proof recipe ID. Return exactly the ID, not code."},
                {"role": "user", "content": json.dumps({
                    "goal": goal.statement, "context": goal.context,
                    "options": dict((k, v) for k, v in goal.recipes if k in remaining),
                    "last_check": feedback,
                })},
            ],
            "temperature": 0, "max_tokens": 12, "stream": False,
        }).encode()
        req = Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=body,
                      headers={"Content-Type": "application/json"})
        with opener.open(req, timeout=15) as response:
            raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Oversized response")
        candidate = json.loads(raw)["choices"][0]["message"]["content"]
        if not isinstance(candidate, str):
            raise ValueError("Invalid selector response")
        return candidate.strip()
    return select


def goal_binding(g: Goal) -> str:
    return sha(ELAB + g.context + "\n" + g.statement)


def run_goal(goal_id: str, lean: Lean, select=None, budget: int = 3) -> dict:
    if not 1 <= budget <= 4:
        raise ValueError("Budget must be 1–4")
    goal = GOALS[goal_id]
    remaining = dict(goal.recipes)
    rows = []
    for _ in range(min(budget, len(remaining))):
        if not remaining:
            break
        feedback = rows[-1]["status"] if rows else None
        try:
            candidate = select(goal, tuple(remaining), feedback) if select else next(iter(remaining))
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            rows.append({"recipe": None, "status": "selector_error"})
            break
        if not isinstance(candidate, str) or candidate not in remaining:
            # Discard raw model output. It is never written to a receipt or executed.
            rows.append({"recipe": None, "status": "format_rejected"})
            continue
        verdict = lean.check(goal, remaining.pop(candidate))
        rows.append({"recipe": candidate, **verdict})
        if verdict["status"] in {"proved", "tool_error", "axiom_audit_failed"}:
            break
    proved = bool(rows and rows[-1]["status"] == "proved")
    return {
        "schema": SCHEMA, "scope": "model-fixture", "goal": goal_id,
        "statement_sha256": goal_binding(goal), "lean": lean.version,
        "attempt_budget": budget, "attempts": rows,
        "first_pass": bool(rows and rows[0]["status"] == "proved"),
        "verdict": "proved" if proved else "unresolved",
        "remote_escalation": "disabled", "credits_spent": 0,
    }


def replay_proof(receipt: dict, lean: Lean) -> bool:
    if receipt.get("schema") != SCHEMA or receipt.get("scope") != "model-fixture":
        return False
    goal = GOALS.get(receipt.get("goal"))
    if not goal or receipt.get("statement_sha256") != goal_binding(goal):
        return False
    if receipt.get("lean") != lean.version or receipt.get("verdict") != "proved":
        return False
    attempts = receipt.get("attempts")
    if not isinstance(attempts, list) or not 1 <= len(attempts) <= 4:
        return False
    if any(not isinstance(a, dict) for a in attempts):
        return False
    last = attempts[-1]
    if last.get("status") != "proved":
        return False
    recipe = dict(goal.recipes).get(last.get("recipe"))
    if recipe is None or last.get("proof_sha256") != sha(render(goal, recipe)):
        return False
    actual = lean.check(goal, recipe)
    return actual["status"] == "proved" and all(last.get(k) == v for k, v in actual.items())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sp = ap.add_subparsers(dest="cmd", required=True)
    run = sp.add_parser("run")
    run.add_argument("goal", choices=sorted(GOALS))
    run.add_argument("--lean", required=True, type=Path)
    run.add_argument("--local-model-port", type=int)
    run.add_argument("--budget", type=int, default=3)
    run.add_argument("--out", required=True, type=Path)
    verify = sp.add_parser("verify-proof")
    verify.add_argument("receipt", type=Path)
    verify.add_argument("--lean", required=True, type=Path)
    a = ap.parse_args(argv)
    os.umask(0o077)
    try:
        lean = Lean(a.lean)
        if a.cmd == "run":
            if a.out.exists():
                raise ValueError("Output already exists")
            selector = loopback_selector(a.local_model_port) if a.local_model_port is not None else None
            receipt = run_goal(a.goal, lean, selector, a.budget)
            with a.out.open("x", encoding="utf-8") as f:
                json.dump(receipt, f, indent=2)
                f.write("\n")
            print(f"{a.goal}: {receipt['verdict']} ({len(receipt['attempts'])} attempts)")
            return 0 if receipt["verdict"] == "proved" else 2
        with a.receipt.open("rb") as f:
            raw = f.read(MAX_BYTES + 1)
        payload = json.loads(raw) if len(raw) <= MAX_BYTES else None
        ok = isinstance(payload, dict) and replay_proof(payload, lean)
        print("Local model proof re-checked" if ok else "No verified proof in receipt")
        return 0 if ok else 2
    except (OSError, subprocess.SubprocessError, ValueError, TypeError) as e:
        ap.exit(2, f"Crust agent stopped: {e}\n")


if __name__ == "__main__":
    raise SystemExit(main())
