"""Hands a finished run to Crust as evidence about a Lean model, and checks such evidence again. Works offline.

  anton evidence make  RUN OUT     RUN holds run.json and the Lean files as they were sent in
  anton evidence check OUT         runs Lean here and trusts nothing that evidence.json says

OUT gets three things. evidence.json is a set in Crust's draft format with `model` rows only, because Anton has checked
no compiled program. The Lean files are the ones the kernel judged. record.json keeps what the draft has no field for:
the exact statement and the axioms of each theorem, and the hash of each file as it was sent in.

A run that did not finish has no verdict, so nothing in it is exported as proved. See docs/evidence.md.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import __version__, lean
from .verdicts import PROVED, STANDARD_AXIOMS, run_view

SCHEMA = "crust/evidence-set/draft-1"
# These three texts are Crust's, word for word. Its checker compares them.
SCOPE = "a Lean model written by a person. Says nothing about the compiled program"
ASSUMPTIONS = ["Whether the model matches the program is for a person to judge.", "Trusts the Lean kernel and its three standard axioms."]
_PATH = re.compile(r"(?!.*(?:^|/)\.\.?(?:/|$))[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*")
_ROW = {"kind", "scope", "tool", "source", "artifact", "obligations", "assumptions"}


class EvidenceError(ValueError):
    """There is nothing here that can be exported or checked."""


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _short(text: object) -> str:
    return "".join(c if c.isprintable() else " " for c in str(text or "")).strip()[:400] or "no reason given"


def canonical(data: dict) -> bytes:
    """The one spelling Crust accepts: sorted, ASCII, one space of indent."""
    rows = [{**r, "obligations": sorted(r["obligations"], key=lambda o: o["id"])} for r in data["rows"]]
    rows.sort(key=lambda r: (r["kind"], r["source"]["path"], r["source"]["sha256"]))
    return (json.dumps({**data, "rows": rows}, sort_keys=True, ensure_ascii=True, indent=1) + "\n").encode()


def model_row(run: dict, rel: str, text: str, names: list[str]) -> dict:
    """What a run says about the named theorems of one file. `text` is the file as the kernel judged it."""
    status, view = run.get("status"), run_view(run.get("status"))
    report = next((f for f in run.get("files") or [] if f["file"] == rel), None)
    theorems = {t["name"]: t for t in run.get("theorems") or [] if t["file"] == rel}
    version = re.search(r"\d+\.\d+\.\d+[\w.-]*", str((report or {}).get("lean") or ""))
    obligations = []
    for name in names:
        t = theorems.get(name) if report else None
        if t is None:
            verdict, why = "not_run", f"Lean was not asked about it. The run is {status or 'UNKNOWN'}."
        elif not view["has_verdict"]:
            verdict, why = "unresolved", f"The run is {status or 'UNKNOWN'}, not COMPLETE, so nothing in it counts as proved."
        elif t["status"] != PROVED:
            verdict, why = "unresolved", _short(t.get("why"))
        elif not version or not set(t.get("axioms") or []) <= STANDARD_AXIOMS:
            verdict, why = "unresolved", "The run does not say which Lean checked it, or it rests on extra assumptions."
        else:
            verdict, why = "proved", None
        obligations.append({"id": name, "verdict": verdict, "reason": why})
    return {"kind": "model", "scope": SCOPE, "artifact": None, "assumptions": list(ASSUMPTIONS), "obligations": obligations,
            "source": {"path": rel, "sha256": _sha(text)}, "tool": {"anton": __version__, "lean": version[0] if version else "not recorded"}}


def _add_rules_without_a_theorem(run: dict, rows: list[dict]) -> None:
    """Such a rule has no file of its own, so it is listed with the first one."""
    known = {o["id"] for o in rows[0]["obligations"]}
    for p in run.get("properties") or []:
        if not p.get("theorem") and p["name"] not in known:
            rows[0]["obligations"].append({"id": p["name"], "verdict": "unresolved", "reason": _short(p.get("why"))})


def of_project(run: dict, proofs: dict[str, str], now: dict[str, str]) -> list[dict] | None:
    """The rows of a run, or None when the project's Lean files are no longer the ones it judged."""
    judged = {f["file"]: _sha(proofs[f["file"]]) if f["file"] in proofs else f["sha256"] for f in run.get("files") or []}
    current = {rel: _sha(text) for rel, text in now.items()}
    if judged != {rel: sha for rel, sha in current.items() if rel in judged} or (run["status"] == "COMPLETE" and judged != current):
        return None
    rows = []
    for rel, text in sorted(now.items()):
        names = [t["name"] for t in run.get("theorems") or [] if t["file"] == rel] or lean.theorem_names(text)
        if names:
            rows.append(model_row(run, rel, text, names))
    if rows:
        _add_rules_without_a_theorem(run, rows)
    return rows


def export(run: dict, sources: dict[str, str], subject: str) -> tuple[dict, dict, dict[str, str]]:
    """(evidence set, record, the Lean files as judged). `sources` are the files as they were sent in."""
    status = run.get("status")
    reports = {f["file"]: f for f in run.get("files") or []}
    theorems = {(t["file"], t["name"]): t for t in run.get("theorems") or []}
    proofs = run.get("proofs") or {}
    for rel in {*reports, *proofs} - set(sources):
        raise EvidenceError(f"{rel} is in the run, but not in the folder")
    rows, record, judged = [], [], {}
    for rel, sent in sorted(sources.items()):
        if not _PATH.fullmatch(rel):
            raise EvidenceError(f"{rel!r}: Crust takes plain ASCII file names only")
        report = reports.get(rel)
        if report and report["sha256"] != _sha(sent):
            raise EvidenceError(f"{rel} is not the file this run was about: its SHA-256 differs")
        text = judged[rel] = proofs.get(rel) or sent
        if not set(lean.statements(sent)) <= set(lean.statements(text)):
            raise EvidenceError(f"{rel}: a statement is not the one that was sent in")
        names = lean.theorem_names(sent)
        for name in names:
            t = theorems.get((rel, name), {}) if report else {}
            record.append({"file": rel, "theorem": name, "statement": t.get("type"), "axioms": t.get("axioms")})
        if names:
            rows.append(model_row(run, rel, text, names))
    if not rows:
        raise EvidenceError("there is no theorem here")
    _add_rules_without_a_theorem(run, rows)
    return ({"schema": SCHEMA, "subject": _short(subject), "rows": rows},
            {"run_status": status, "sent_in": {rel: _sha(t) for rel, t in sorted(sources.items())}, "theorems": record}, judged)


def make(run_dir: Path, out: Path) -> dict:
    try:
        run = json.loads((run_dir / "run.json").read_text())
        sources = {p.relative_to(run_dir).as_posix(): p.read_bytes().decode() for p in sorted(run_dir.rglob("*.lean")) if not p.is_symlink()}
        data, record, judged = export(run, sources, run.get("name") or run_dir.resolve().name)
    except (OSError, KeyError, TypeError, AttributeError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise EvidenceError(f"this run cannot be read: {type(e).__name__} {e}") from None
    if out.exists() and any(out.iterdir()):
        raise EvidenceError(f"{out} is not empty")
    for rel, text in judged.items():
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        (out / rel).write_bytes(text.encode())
    (out / "evidence.json").write_bytes(canonical(data))
    (out / "record.json").write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n")
    return data


def load(raw: bytes) -> dict:
    """A set that Anton could have written. Anything else is refused, including Crust's `executable` rows."""
    try:
        data = json.loads(raw)
        good = (set(data) == {"schema", "subject", "rows"} and data["schema"] == SCHEMA and data["rows"] and canonical(data) == raw and all(
            set(r) == _ROW and r["kind"] == "model" and r["scope"] == SCOPE and r["artifact"] is None and r["assumptions"] == ASSUMPTIONS
            and _PATH.fullmatch(r["source"]["path"]) and set(r["source"]) == {"path", "sha256"} and r["obligations"]
            and len({o["id"] for o in r["obligations"]}) == len(r["obligations"]) and all(
                set(o) == {"id", "verdict", "reason"} and o["verdict"] in {"proved", "unresolved", "not_run"}
                and (o["reason"] is None) == (o["verdict"] == "proved") for o in r["obligations"]) for r in data["rows"]))
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        good = False
    if not good:
        raise EvidenceError("this is not a set of model evidence in Crust's draft format")
    return data


def ask_lean(text: str, names: list[str], lean_bin: str, timeout: float = 300) -> dict[str, str | None]:
    """Why each theorem is not proved, or None if it is. Runs Lean on this machine, on one file that needs no other."""
    odd = lean.cautions(text)
    if odd:
        return dict.fromkeys(names, f"not checked: the file uses {', '.join(odd)}, so its text can mean something else")
    # The file cannot know this mark, so it cannot fake the lines after it.
    mark, declared = secrets.token_hex(16), set(lean.theorem_names(text))
    asked = [n for n in names if n in declared]
    probe = text + f'\n#print "{mark}"\n' + "".join(f"#print axioms _root_.{n}\n" for n in asked)
    with tempfile.TemporaryDirectory(prefix="anton-evidence-") as td:
        (Path(td) / "Evidence.lean").write_bytes(probe.encode())
        try:
            done = subprocess.run([lean_bin, "Evidence.lean"], cwd=td, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return dict.fromkeys(names, "Lean ran out of time")
    _, found, answer = done.stdout.partition(mark)
    if done.returncode or not found:
        return dict.fromkeys(names, "Lean refused the file")
    answer = re.sub(r"'_private\.\S*?\.0\.", "'", answer)  # how Lean spells the name of a private theorem
    axioms = {n: set(re.split(r"[,\s]+", a.strip())) for n, a in re.findall(r"'(\S+)' depends on axioms: \[([^\]]*)\]", answer)}
    axioms |= {n: set() for n in re.findall(r"'(\S+)' does not depend on any axioms", answer)}
    out: dict[str, str | None] = {}
    for n in names:
        extra = axioms[n] - STANDARD_AXIOMS if n in axioms else {"nothing Lean reported"}
        out[n] = None if not extra else f"it rests on {', '.join(sorted(extra))}"
    return out


def check(out: Path, lean_bin: str | None = None) -> tuple[dict, list[str]]:
    """The set, and everything in it that does not hold here. Only what it calls proved is put to Lean."""
    exe = shutil.which(lean_bin or "lean")
    if not exe:
        raise EvidenceError("Lean is not installed here")
    try:
        data = load((out / "evidence.json").read_bytes())
        texts = {r["source"]["path"]: (out / r["source"]["path"]).read_bytes() for r in data["rows"]}
    except OSError as e:
        raise EvidenceError(f"a file is missing: {e.filename}") from None
    wrong = []
    for row in data["rows"]:
        path = row["source"]["path"]
        if hashlib.sha256(texts[path]).hexdigest() != row["source"]["sha256"]:
            wrong.append(f"{path}: this is not the file the evidence is about")
            continue
        claimed = [o["id"] for o in row["obligations"] if o["verdict"] == "proved"]
        if claimed:
            wrong += [f"{path}: {n} is called proved, but {why}" for n, why in ask_lean(texts[path].decode(), claimed, exe).items() if why]
    return data, wrong


def show(data: dict) -> str:
    out = [data["subject"]]
    for r in data["rows"]:
        good = sum(o["verdict"] == "proved" for o in r["obligations"])
        out.append(f"\nMODEL: {good} of {len(r['obligations'])} proved, {r['source']['path']}\n  About {r['scope']}.")
        out += [f"  {o['verdict']:<10}  {o['id']}" + (f"  ({o['reason']})" if o["reason"] else "") for o in r["obligations"]]
    return "\n".join(out + ["\nThis is not an audit, and no compiled program was checked."])
