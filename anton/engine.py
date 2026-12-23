"""One verification run, from Lean sources to a verdict per property.

For each file: ask the prover to fill the open proofs, then ask the Lean kernel about the result, comparing it with the
file as it was sent in. The prover's own opinion is never used. If its version does not build, or changes a statement,
it is thrown away and the original file is judged instead.
"""

from __future__ import annotations

import hashlib
import time
from pathlib import Path
from typing import Callable

from . import lean
from .prover import ProverClient, Stopped
from .verdicts import PROVED, UNRESOLVED, judge, summarize

__all__ = ["Stopped", "match_properties", "run"]


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _local_imports(src: str, files: dict[str, str]) -> list[str]:
    modules = {rel[:-5].replace("/", ".") for rel in files}
    return [m for m in lean.imports(src) if any(k == m or k.endswith("." + m) for k in modules)]


def _usable(v: dict) -> bool:
    return bool(v.get("build_ok")) and not v.get("statements_changed") and not v.get("statements_missing") and bool(v.get("statements_checked"))


def check_file(rel: str, src: str, files: dict[str, str], prover: ProverClient, project_dir: Path | None = None,
               say: Callable[[str], None] = lambda _: None, stop: Callable[[], bool] = lambda: False, prove: bool = True) -> dict:
    """The report on one file. `proof` is the new text of the file when the kernel accepted one, else None."""
    started = time.time()
    names, open_before = lean.theorem_names(src), lean.holes(src)
    out = {"file": rel, "sha256": _sha(src), "open_before": open_before, "proof": None, "note": None, "model": None, "lean": None,
           "cautions": lean.cautions(src), "theorems": []}

    def unresolved(why: str) -> dict:
        out["theorems"] = [{"name": n, "file": rel, "status": UNRESOLVED, "why": why, "axioms": [], "type": None} for n in names]
        return {**out, "open_after": open_before, "seconds": round(time.time() - started, 1)}

    needs = _local_imports(src, files) if prover.one_file_at_a_time else []
    if needs:
        say(f"{rel}: skipped, it imports {', '.join(needs)}.")
        return unresolved(f"This file imports {', '.join(needs)} from the same project, and the prover takes one file at a time. "
                          "Put them in one file.")
    project = lean.project_for(src)
    verdict = None
    if prove and open_before:
        say(f"{rel}: looking for {len(open_before)} open proof{'s' if len(open_before) > 1 else ''}.")
        res = prover.prove(src, rel, project, project_dir, say, stop)
        out["model"] = res.get("model")
        candidate = res.get("proved_source")
        if candidate and candidate != src:
            say(f"{rel}: checking the new proofs with the Lean kernel.")
            v = prover.verify(candidate, src, rel, project, project_dir, say, stop)
            if _usable(v) and set(lean.statements(src)) <= set(lean.statements(candidate)):
                verdict, out["proof"] = v, candidate
            else:
                out["note"] = "The prover's version was thrown away: it did not build, or it changed a statement."
                say(f"{rel}: {out['note']}")
    if verdict is None:
        say(f"{rel}: checking with the Lean kernel.")
        verdict = prover.verify(src, None, rel, project, project_dir, say, stop)
    out["lean"] = verdict.get("lean_version") or verdict.get("toolchain")
    if not verdict.get("build_ok"):
        errors = [str(e) for e in verdict.get("errors") or []]
        return unresolved("Lean could not build this file" + (f": {errors[0][:600]}" if errors else "."))
    rows = {r.get("name"): r for r in verdict.get("table") or []}
    changed, missing = set(verdict.get("statements_changed") or []), set(verdict.get("statements_missing") or [])
    for n in names:
        row = rows.get(n)
        status, why = judge(n, row, n in changed, n in missing)
        out["theorems"].append({"name": n, "file": rel, "status": status, "why": why, "axioms": sorted((row or {}).get("axioms") or []),
                                "type": (row or {}).get("type")})
    return {**out, "open_after": lean.holes(out["proof"] or src), "seconds": round(time.time() - started, 1)}


def match_properties(wanted: list[str], theorems: list[dict]) -> list[dict]:
    """One row per property of the spec. A property is proved when the theorem of the same name is. With no spec, the
    theorems themselves are the properties."""
    if not wanted:
        return [{**t, "theorem": t["name"]} for t in theorems]
    out = []
    for name in wanted:
        found = [t for t in theorems if t["name"] == name or t["name"].endswith("." + name)]
        bad = next((t for t in found if t["status"] != PROVED), None)
        if not found:
            row = {"status": UNRESOLVED, "theorem": None, "file": None, "axioms": [], "type": None,
                   "why": f"No Lean theorem named {name} is in this project, so there was nothing to prove."}
        else:
            t = bad or found[0]
            row = {k: t[k] for k in ("status", "file", "axioms", "type", "why")} | {"theorem": t["name"]}
        out.append({"name": name, **row})
    return out


def run(files: dict[str, str], prover: ProverClient, wanted: list[str] | None = None, project_dir: Path | None = None,
        say: Callable[[str], None] = lambda _: None, stop: Callable[[], bool] = lambda: False,
        progress: Callable[[dict], None] = lambda _: None, prove: bool = True) -> dict:
    """Judge every Lean file. Raises ProverError or Stopped; `progress` has the report so far by then."""
    reports: list[dict] = []

    def report(status: str) -> dict:
        theorems = [t for r in reports for t in r["theorems"]]
        props = match_properties(wanted or [], theorems)
        return {"files": [{k: v for k, v in r.items() if k not in {"proof", "theorems"}} for r in reports], "theorems": theorems,
                "properties": props, "proofs": {r["file"]: r["proof"] for r in reports if r["proof"]},
                "summary": summarize(props, status)}

    for rel in sorted(files):
        if stop():
            raise Stopped
        reports.append(check_file(rel, files[rel], files, prover, project_dir, say, stop, prove))
        progress(report("RUNNING"))
    return report("COMPLETE")
