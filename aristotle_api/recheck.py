"""Independent local re-verification (Phase 2) — Son of Anton's HOL4-analog.

Given a project's Lean sources (downloaded artifacts / bundle Lean files),
recheck them locally, without Harmonic:

1. Scan every .lean source for sorry/admit holes (aristotle_solana.prover.lean_holes).
2. If a `lean` or `lake` binary is available, run a kernel check on a TEMP
   COPY (originals are never mutated).
3. Axiom audit: append `#print axioms <name>` for each declared theorem to a
   temp audit file and run the kernel on it; parse the axiom list. If that is
   not feasible, the audit step is reported unavailable — honestly, not hidden.

Law: recheck is SEPARATE from the Harmonic verdict. It can confirm or flag a
PROVED property; it NEVER upgrades a non-PROVED property; a failed or
unavailable recheck is reported as-is.

The runner is injectable for tests: runner(cmd, cwd) -> (returncode, stdout,
stderr). The default runner uses subprocess + shutil.which.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from aristotle_solana.prover import lean_holes

STANDARD_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}
_DECL_NAME = re.compile(r"^\s*(?:theorem|lemma)\s+([\w.']+)", re.M)
_AXIOM_LINE = re.compile(r"'?([\w.']+)'?\s+depends on axioms:\s*\[([^\]]*)\]")


def _default_runner(cmd: list[str], cwd: str):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=600)
    return r.returncode, r.stdout, r.stderr


def _theorem_names(files: dict[str, str]) -> list[str]:
    names: list[str] = []
    for src in files.values():
        for n in _DECL_NAME.findall(src):
            if n not in names:
                names.append(n)
    return names


def recheck_files(files: dict[str, str], properties: list[dict], runner=None,
                  which=shutil.which) -> dict:
    """files: {relative path: Lean source}. properties: gateway property dicts."""
    runner = runner or _default_runner
    lean_files = {k: v for k, v in files.items() if k.endswith(".lean")}
    holes = {rel: lean_holes(src) for rel, src in lean_files.items()}
    holes = {rel: h for rel, h in holes.items() if h}
    report: dict = {"checked_at": time.time(), "files": sorted(lean_files),
                    "holes": holes, "kernel_check": {"available": False, "ok": None, "detail": ""},
                    "axiom_audit": {"available": False, "axioms": {}, "detail": ""}}

    lean_bin, lake_bin = which("lean"), which("lake")
    if not lean_files:
        report["status"] = "unavailable"
        report["detail"] = "no Lean sources were available for this project; nothing was re-checked"
    elif not lean_bin and not lake_bin:
        report["status"] = "unavailable"
        report["detail"] = "no lean/lake binary on this machine; hole scan only"
    else:
        with tempfile.TemporaryDirectory(prefix="aristotle-recheck-") as td:
            work = Path(td)
            for rel, src in lean_files.items():
                p = work / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(src)
            use_lake = lake_bin and (work / "lakefile.toml").exists() or (work / "lakefile.lean").exists()
            errors = []
            for rel in sorted(lean_files):
                cmd = ([lake_bin, "env", "lean", rel] if use_lake else [lean_bin, rel])
                try:
                    rc, out, err = runner(cmd, str(work))
                except Exception as e:  # noqa: BLE001
                    rc, out, err = 1, "", f"runner failed: {type(e).__name__}"
                if rc != 0:
                    errors.append(f"{rel}: {(err or out).strip()[:500]}")
            report["kernel_check"] = {"available": True, "ok": not errors,
                                      "detail": "; ".join(errors) if errors else "lean kernel accepted every file"}
            # Axiom audit on a temp copy: first file's declarations, appended prints.
            names = _theorem_names(lean_files)
            if names and lean_bin:
                audit_src = "\n\n".join(lean_files[r] for r in sorted(lean_files))
                audit_src += "\n" + "\n".join(f"#print axioms {n}" for n in names) + "\n"
                (work / "RecheckAudit.lean").write_text(audit_src)
                try:
                    rc, out, err = runner([lean_bin, "RecheckAudit.lean"], str(work))
                    axioms = {}
                    for m in _AXIOM_LINE.finditer(out or ""):
                        axioms[m.group(1)] = [a.strip().strip("'") for a in m.group(2).split(",") if a.strip()]
                    if axioms:
                        report["axiom_audit"] = {"available": True, "axioms": axioms,
                                                 "detail": "parsed from #print axioms output"}
                    else:
                        report["axiom_audit"] = {"available": False, "axioms": {},
                                                 "detail": "kernel produced no parseable #print axioms output"}
                except Exception as e:  # noqa: BLE001
                    report["axiom_audit"] = {"available": False, "axioms": {}, "detail": f"audit run failed: {type(e).__name__}"}
            else:
                report["axiom_audit"] = {"available": False, "axioms": {},
                                         "detail": "no theorem declarations found to audit"}
        bad_axioms = {n: [a for a in axs if a not in STANDARD_AXIOMS]
                      for n, axs in report["axiom_audit"]["axioms"].items()}
        bad_axioms = {n: a for n, a in bad_axioms.items() if a}
        report["nonstandard_axioms"] = bad_axioms
        if holes or report["kernel_check"]["ok"] is False or bad_axioms:
            report["status"] = "flagged"
            report["detail"] = ("holes, kernel errors, or non-standard axioms found — see fields; "
                                "the Harmonic verdict itself is unchanged")
        else:
            report["status"] = "confirmed"
            report["detail"] = "local Lean kernel re-check accepted the sources, no holes found"

    # Per-property law: only PROVED properties can be confirmed/flagged.
    per = []
    for p in properties or []:
        status = str(p.get("status", "UNKNOWN")).upper()
        if status != "PROVED":
            per.append({"name": p.get("name"), "harmonic_status": status, "recheck": "not_checked",
                        "note": "recheck never upgrades a non-PROVED property"})
        elif report["status"] == "confirmed":
            per.append({"name": p.get("name"), "harmonic_status": status, "recheck": "confirmed",
                        "note": "independently re-checked locally"})
        elif report["status"] == "flagged":
            per.append({"name": p.get("name"), "harmonic_status": status, "recheck": "flagged",
                        "note": report["detail"]})
        else:
            per.append({"name": p.get("name"), "harmonic_status": status, "recheck": "unavailable",
                        "note": report["detail"]})
    report["per_property"] = per
    report["law"] = ("recheck is separate from the Harmonic verdict; it can confirm or flag a PROVED "
                     "property and never upgrades a non-PROVED property")
    return report
