"""Independent local re-verification (Phase 2) — Son of Anton's HOL4-analog.

Given a project's Lean sources (downloaded artifacts / bundle Lean files),
recheck them locally, without Harmonic:

1. Scan every .lean source for sorry/admit holes (aristotle_solana.prover.lean_holes).
2. If a `lean` or `lake` binary is available, check a TEMP COPY (originals are
   never mutated). Sources that can run code are not run at all.
3. Axiom audit: `#print axioms <name>` for each declared theorem. "confirmed"
   needs an answer for every theorem; anything less is reported unavailable.

Law: recheck is SEPARATE from the Harmonic verdict. It can confirm or flag a
PROVED property; it NEVER upgrades a non-PROVED property; a failed or
unavailable recheck is reported as-is.

The runner is injectable for tests: runner(cmd, cwd) -> (returncode, stdout,
stderr). The default runner uses subprocess + shutil.which.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from aristotle_solana.prover import code_only, lean_holes

STANDARD_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}
_DECL = re.compile(r"^\s*(?:@\[[^\]]*\]\s*)?(?:(?:private|protected|noncomputable)\s+)*(?:theorem|lemma)\s+([\w.'«»]+)"
                   r"|^\s*(namespace|section|end)\b[ \t]*([\w.'«»]*)", re.M)
_AXIOM_LINE = re.compile(r"'([^\s]+)' (?:depends on axioms:\s*\[([^\]]*)\]|does not depend on any axioms)")
# Commands that run code while Lean checks a file, or that can change what "#print axioms" prints.
_METAPROGRAM = re.compile(r"#eval|\b(?:run_cmd|run_tac|run_meta|by_elab|elab|elab_rules|macro|macro_rules|syntax|notation|"
                          r"infixl?|infixr|prefix|postfix|initialize|builtin_initialize|implemented_by|extern|unsafe|"
                          r"native_decide|ofReduceBool|skipKernelTC)\b|\bimport\s+Lean\b|\bopen\s+Lean\b")


def _default_runner(cmd: list[str], cwd: str):
    # Checking a file can run code from it, so the server's keys never reach the process.
    env = {k: os.environ[k] for k in ("PATH", "HOME", "ELAN_HOME", "LEAN_SYSROOT") if k in os.environ}
    r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=600)
    return r.returncode, r.stdout, r.stderr


def _theorem_names(files: dict[str, str]) -> list[str]:
    """Full names, with their namespaces."""
    names: list[str] = []
    for src in files.values():
        scopes: list[tuple[str, str]] = []
        for m in _DECL.finditer(code_only(src)):
            if m.group(1):
                full = ".".join([n for kind, n in scopes if kind == "namespace" and n] + [m.group(1)])
                if full not in names:
                    names.append(full)
            elif m.group(2) == "end":
                if scopes:
                    scopes.pop()
            else:
                scopes.append((m.group(2), m.group(3)))
    return names


def _axioms(out: str) -> dict[str, list[str]]:
    return {m.group(1): [a.strip() for a in (m.group(2) or "").split(",") if a.strip()] for m in _AXIOM_LINE.finditer(out)}


def _names_property(prop, names: list[str]) -> bool:
    return bool(prop) and any(n == prop or n.endswith("." + str(prop)) for n in names)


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
    unsafe = {rel: sorted(set(_METAPROGRAM.findall(src))) for rel, src in lean_files.items()}
    unsafe = {rel: words for rel, words in unsafe.items() if words}
    names = _theorem_names(lean_files)
    if not lean_files:
        report["status"] = "unavailable"
        report["detail"] = "no Lean sources were available for this project; nothing was re-checked"
    elif not lean_bin and not lake_bin:
        report["status"] = "unavailable"
        report["detail"] = "no lean/lake binary on this machine; hole scan only"
    elif unsafe:
        report["status"] = "unavailable"
        report["detail"] = ("not run: the sources use commands that can run code or change what Lean prints ("
                            + "; ".join(f"{rel}: {', '.join(w)}" for rel, w in sorted(unsafe.items())) + "). Check them by hand")
    else:
        with tempfile.TemporaryDirectory(prefix="aristotle-recheck-") as td:
            work = Path(td)
            for rel, src in lean_files.items():
                p = work / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(src)
            use_lake = bool(lake_bin) and any((work / f).exists() for f in ("lakefile.toml", "lakefile.lean"))
            lean_cmd = [lake_bin, "env", "lean"] if use_lake or not lean_bin else [lean_bin]
            errors, axioms = [], {}
            for rel in sorted(lean_files):
                # Each file is audited on its own: joining files breaks imports and clashing names.
                wanted = _theorem_names({rel: lean_files[rel]})
                audit = (work / rel).with_name(f"RecheckAudit{len(axioms)}_{Path(rel).stem}.lean")
                audit.write_text(lean_files[rel] + "\n" + "\n".join(f"#print axioms {n}" for n in wanted) + "\n")
                try:
                    rc, out, err = runner([*lean_cmd, rel], str(work))
                    if rc == 0 and wanted:
                        rc, out, err = runner([*lean_cmd, audit.relative_to(work).as_posix()], str(work))
                        for n, used in _axioms(out or "").items():
                            axioms[n] = sorted(set(used) | set(axioms.get(n, [])))
                except Exception as e:  # noqa: BLE001
                    rc, out, err = 1, "", f"runner failed: {type(e).__name__}"
                if rc != 0:
                    errors.append(f"{rel}: {(err or out).strip()[:500]}")
            report["kernel_check"] = {"available": True, "ok": not errors,
                                      "detail": "; ".join(errors) if errors else "lean accepted every file"}
            missing = [n for n in names if n not in axioms]
            report["axiom_audit"] = {
                "available": bool(names) and not missing, "axioms": axioms,
                "detail": ("no theorem declarations found to audit" if not names else
                           f"no axiom list for: {', '.join(missing)}" if missing else "every theorem audited")}
        bad_axioms = {n: [a for a in axs if a not in STANDARD_AXIOMS]
                      for n, axs in report["axiom_audit"]["axioms"].items()}
        bad_axioms = {n: a for n, a in bad_axioms.items() if a}
        report["nonstandard_axioms"] = bad_axioms
        if holes or report["kernel_check"]["ok"] is False or bad_axioms:
            report["status"] = "flagged"
            report["detail"] = ("holes, kernel errors, or non-standard axioms found — see fields; "
                                "the Harmonic verdict itself is unchanged")
        elif not report["axiom_audit"]["available"]:
            report["status"] = "unavailable"
            report["detail"] = "Lean accepted the sources, but not every theorem could be audited: " + report["axiom_audit"]["detail"]
        else:
            report["status"] = "confirmed"
            report["detail"] = "Lean accepted the sources again, with no holes and only standard axioms"

    # Per-property law: only PROVED properties can be confirmed/flagged.
    per = []
    for p in properties or []:
        status = str(p.get("status", "UNKNOWN")).upper()
        if status != "PROVED":
            per.append({"name": p.get("name"), "harmonic_status": status, "recheck": "not_checked",
                        "note": "recheck never upgrades a non-PROVED property"})
        elif report["status"] == "confirmed" and not _names_property(p.get("name"), names):
            per.append({"name": p.get("name"), "harmonic_status": status, "recheck": "unavailable",
                        "note": "no theorem with this name is in the re-checked sources"})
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
