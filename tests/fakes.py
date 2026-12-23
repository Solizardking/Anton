"""A stand-in for the Lean prover. It knows which proofs it can find and judges files the way the real one reports."""

from __future__ import annotations

import re
import threading
import time

from anton import lean


def wait(check, seconds: float = 10.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        got = check()
        if got is not None:
            return got
        time.sleep(0.01)
    raise AssertionError("timed out")


def kernel(source: str, original: str | None = None) -> dict:
    """The shape of lean-prover's /v1/verify result, from the text alone."""
    open_names = set(lean.holes(source))
    build_ok = "BROKEN" not in source
    axioms = {n: (["sorryAx"] if n.split(".")[-1] in open_names else ["propext"]) + (["cheat"] if f"{n.split('.')[-1]}_cheats" in source else [])
              for n in lean.theorem_names(source)}
    table = [{"name": n, "axioms": a, "hash": "h", "type": "True"} for n, a in axioms.items()] if build_ok else []
    before = dict(zip(lean.theorem_names(original or ""), lean.statements(original or "")))
    after = dict(zip(lean.theorem_names(source), lean.statements(source)))
    return {"type": "result", "kind": "verify", "build_ok": build_ok, "errors": [] if build_ok else ["1:1: unknown identifier"], "table": table,
            "lean_version": "Lean 4.36.0", "statements_checked": len(before), "statements_missing": [n for n in before if n not in after],
            "statements_changed": [n for n in before if n in after and before[n] != after[n]]}


class FakeProver:
    backend, ready, one_file_at_a_time = "server", True, True

    def __init__(self, can_prove: tuple[str, ...] = ("easy",), fail: Exception | None = None):
        self.can_prove, self.fail, self.calls = can_prove, fail, []
        self.gate = threading.Event()  # clear() makes prove() wait
        self.gate.set()

    def describe(self):
        return {"backend": self.backend, "ready": self.ready}

    status = describe

    def prove(self, source, rel="Main.lean", project="core", project_dir=None, say=lambda _: None, stop=lambda: False):
        self.calls.append(("prove", rel, project))
        while not self.gate.wait(0.01):
            if stop():
                from anton.prover import Stopped
                raise Stopped
        if self.fail:
            raise self.fail
        out = source
        for name in self.can_prove:
            out = re.sub(rf"(theorem {name}\b[^\n]*:= by) sorry", r"\1 trivial", out)
        return {"proved_source": out if out != source else None, "model": "fake", "verified": not lean.holes(out)}

    def verify(self, source, original=None, rel="Main.lean", project="core", project_dir=None, say=lambda _: None, stop=lambda: False):
        self.calls.append(("verify", rel, project))
        return kernel(source, original)
