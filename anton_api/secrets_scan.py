"""Looks for secrets in a bundle before any of it is sent to the prover or to a model.

gitleaks runs when installed (with our own config and ignore path, so a .gitleaks.toml or .gitleaksignore
inside the upload cannot switch rules off); the regex scan always runs as well. Findings never include the
matched secret, only the rule, file and line. Any finding blocks a run, and there is no way to skip it.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

RULES: list[tuple[str, re.Pattern]] = [
    ("private-key-pem", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY")),
    ("aws-access-key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}")),
    ("openai-style-key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9]{32,}\b")),
    ("clawd-key", re.compile(r"\b(?:mbg_live|lpw|lpk)_[A-Za-z0-9_\-]{16,}")),
    ("slack-token", re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}")),
    ("stripe-key", re.compile(r"\b(?:sk|rk)_live_[A-Za-z0-9]{16,}")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("solana-keypair-array", re.compile(r"\[\s*(?:\d{1,3}\s*,\s*){63}\d{1,3}\s*\]")),
    ("generic-assigned-secret", re.compile(
        r"(?i)\b(?:api[_-]?key|secret|token|passwd|password|private[_-]?key)\b\s*[:=]\s*[\"'][A-Za-z0-9_\-+/=]{16,}[\"']")),
]
SENSITIVE_NAMES = re.compile(
    r"(?i)(^|/)(\.env(\..*)?|id_rsa|id_ed25519|credentials\.json|.*\.pem|.*\.p12|.*keypair.*\.json|"
    r"\.gitleaks\.toml|\.gitleaksignore|\.npmrc|\.pypirc)$")
# Must match what a bundle leaves out of an upload: anything uploaded is scanned.
SKIP_DIRS = {"target", ".git", "node_modules", ".lake", "__pycache__"}
MAX_SCAN_BYTES = 2 * 1024 * 1024


def iter_files(root: Path):
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts[:-1]) or (p.is_dir()):
            continue
        if p.is_symlink():
            continue
        yield p, rel.as_posix()


def regex_scan(root: Path) -> list[dict]:
    out = []
    for p, rel in iter_files(root):
        if SENSITIVE_NAMES.search(rel):
            out.append({"rule": "sensitive-filename", "file": rel, "line": None, "engine": "regex"})
        if p.stat().st_size > MAX_SCAN_BYTES:
            # Never call a file clean that was not read.
            out.append({"rule": "file-too-large-to-scan", "file": rel, "line": None, "engine": "regex"})
            continue
        try:
            text = p.read_text(errors="ignore")
        except OSError:
            continue
        for i, line in enumerate(text.splitlines(), 1):
            for rule, rx in RULES:
                if rx.search(line):
                    out.append({"rule": rule, "file": rel, "line": i, "engine": "regex"})
        for rule, rx in RULES[-2:-1]:  # keypair arrays often span lines
            if rx.search(text.replace("\n", " ")) and not any(f["rule"] == rule and f["file"] == rel for f in out):
                out.append({"rule": rule, "file": rel, "line": None, "engine": "regex"})
    return out


def gitleaks_scan(root: Path) -> tuple[bool, list[dict], str | None]:
    exe = shutil.which("gitleaks")
    if not exe:
        return False, [], None
    with tempfile.TemporaryDirectory() as td:
        cfg = Path(td) / "gitleaks.toml"
        cfg.write_text("[extend]\nuseDefault = true\n")
        report = Path(td) / "report.json"
        ignore_dir = Path(td) / "ignore"
        ignore_dir.mkdir()
        cmd = [exe, "dir", str(root), "--no-banner", "--redact", "--report-format", "json", "--report-path",
               str(report), "--exit-code", "0", "-c", str(cfg), "-i", str(ignore_dir), "--log-level", "error"]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        except (subprocess.TimeoutExpired, OSError) as e:
            return True, [], f"gitleaks failed: {e}"
        if r.returncode != 0:
            return True, [], f"gitleaks exited {r.returncode}"
        try:
            data = json.loads(report.read_text() or "[]")
        except (OSError, json.JSONDecodeError):
            return True, [], "gitleaks report unreadable"
    findings = []
    for f in data:
        file = str(f.get("File", ""))
        try:
            file = Path(file).resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            pass
        if any(part in SKIP_DIRS for part in Path(file).parts[:-1]):
            continue
        findings.append({"rule": f.get("RuleID"), "file": file, "line": f.get("StartLine"), "engine": "gitleaks"})
    return True, findings, None


def scan(root: Path) -> dict:
    used_gitleaks, gl_findings, gl_error = gitleaks_scan(root)
    findings = gl_findings + regex_scan(root)
    seen, uniq = set(), []
    for f in findings:
        k = (f["rule"], f["file"], f["line"])
        if k not in seen:
            seen.add(k)
            uniq.append(f)
    # A gitleaks error fails closed: we cannot claim the bundle is clean.
    clean = not uniq and gl_error is None
    return {"clean": clean, "engines": (["gitleaks"] if used_gitleaks else []) + ["regex"],
            "findings": uniq, "error": gl_error}
