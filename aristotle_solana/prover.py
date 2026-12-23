"""Our own Lean prover, tried before Aristotle.

Two backends, same result shape (the lean-prover server's `result` event):

* gateway: POST {LEAN_PROVER_URL}/v1/prove  (https://gateway.musebook.trade/prover). The bearer key is read from the
  environment variable named by LEAN_PROVER_KEY_ENV (default LEAN_PROVER_API_KEY). It is never logged or returned.
* local:   the `lean-prover` CLI against an OpenAI-compatible model on this machine (LEAN_PROVER_LOCAL_URL, e.g. the
  Mac MLX server http://127.0.0.1:8080/v1). Run on a throwaway copy of the project, so nothing is touched until the
  caller applies a verified result.

Neither backend can spend Aristotle credits or reach Harmonic. A result only counts when lean-prover's own verifier
accepted it (`verified` and no holes left in what it wrote).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

DEFAULT_MODEL = "deepseek-ai/DeepSeek-Prover-V2-7B"


class ProverError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


_DECL = re.compile(r"^\s*(?:@\[[^\]]*\]\s*)?(?:(?:private|protected|noncomputable)\s+)*(theorem|lemma|example|def|instance)\b\s*([\w.'«»]*)", re.M)
_SORRY = re.compile(r"(?<![\w.'])(sorry|admit)(?![\w'])")


def code_only(src: str) -> str:
    """The source with comments blanked. Block comments nest, as in Lean, and a comment marker inside a string
    is not a comment, so neither can hide a sorry. Strings stay: s!"{sorry}" is a real hole."""
    out, i, depth = [], 0, 0
    while i < len(src):
        two = src[i:i + 2]
        if two == "/-":
            depth, step = depth + 1, 2
        elif depth and two == "-/":
            depth, step = depth - 1, 2
        elif depth:
            step = 1
        elif two == "--":
            end = src.find("\n", i)
            step = (len(src) if end < 0 else end) - i
        elif src[i] == '"' and src[max(i - 1, 0):i + 2] != "'\"'":
            hashes = len(src[:i]) - len(src[:i].rstrip("#"))
            if src[:i - hashes].endswith("r"):  # raw string: r"..." or r#"..."#
                close = '"' + "#" * hashes
                end = src.find(close, i + 1)
                end = len(src) if end < 0 else end + len(close)
            else:
                end = i + 1
                while end < len(src) and src[end] != '"':
                    end += 2 if src[end] == "\\" else 1
                end += 1
            out.append(src[i:end])
            i = max(end, i + 1)
            continue
        else:
            out.append(src[i])
            i += 1
            continue
        out.append("".join("\n" if c == "\n" else " " for c in src[i:i + step]))
        i += step
    return "".join(out)


def lean_statements(src: str) -> list[str]:
    """Every theorem and lemma up to its proof, spacing normalised."""
    code = code_only(src)
    decls = [m for m in _DECL.finditer(code)]
    out = []
    for i, m in enumerate(decls):
        if m.group(1) in {"theorem", "lemma"}:
            end = decls[i + 1].start() if i + 1 < len(decls) else len(code)
            out.append(" ".join(code[m.start():end].split(":=", 1)[0].split()))
    return out


def lean_holes(src: str) -> list[str]:
    """Names of declarations whose body contains sorry/admit (comments ignored). Unnamed ones are 'example@N'."""
    code = code_only(src)
    decls = list(_DECL.finditer(code))
    out: list[str] = []
    for i, m in enumerate(decls):
        end = decls[i + 1].start() if i + 1 < len(decls) else len(code)
        if _SORRY.search(code[m.start():end]):
            out.append(m.group(2) or f"{m.group(1)}@{code.count(chr(10), 0, m.start()) + 1}")
    if not out and _SORRY.search(code):
        out.append("<file>")
    return out


@dataclass
class ProverConfig:
    gateway_url: str | None = None
    key_env: str = "LEAN_PROVER_API_KEY"
    local_url: str | None = None
    local_model: str = DEFAULT_MODEL
    local_bin: str = "lean-prover"
    timeout: float = 1800.0
    hole_seconds: float = 300.0

    @classmethod
    def from_env(cls) -> "ProverConfig":
        e = os.environ.get
        return cls(gateway_url=(e("LEAN_PROVER_URL") or "").rstrip("/") or None, key_env=e("LEAN_PROVER_KEY_ENV", "LEAN_PROVER_API_KEY"),
                   local_url=(e("LEAN_PROVER_LOCAL_URL") or "").rstrip("/") or None,
                   local_model=e("LEAN_PROVER_LOCAL_MODEL", DEFAULT_MODEL), local_bin=e("LEAN_PROVER_BIN", "lean-prover"),
                   timeout=float(e("LEAN_PROVER_TIMEOUT", "1800")), hole_seconds=float(e("LEAN_PROVER_HOLE_SECONDS", "300")))


class ProverClient:
    def __init__(self, cfg: ProverConfig | None = None) -> None:
        self.cfg = cfg or ProverConfig.from_env()

    @property
    def backend(self) -> str | None:
        return "gateway" if self.cfg.gateway_url else ("local" if self.cfg.local_url else None)

    def describe(self) -> dict:
        # Our own prover surfaces (URLs only — never keys). Env-driven, with the
        # existing gateway as the default prove surface.
        surfaces = {
            "prove": os.environ.get("PROVE_CLAWD_URL", "https://prove.clawdcompute.us"),
            "prover": os.environ.get("PROVER_CLAWD_URL", "https://prover.clawdcompute.us"),
            "lean": os.environ.get("LEAN_CLAWD_URL", "https://lean.clawdcompute.us"),
        }
        return {"backend": self.backend, "gateway_url": self.cfg.gateway_url, "local_url": self.cfg.local_url,
                "model": DEFAULT_MODEL, "surfaces": surfaces,
                "key_configured": bool(os.environ.get(self.cfg.key_env)) if self.cfg.gateway_url else None}

    # ---- gateway
    def _prove_gateway(self, source: str, project: str) -> dict:
        key = os.environ.get(self.cfg.key_env, "")
        if not key:
            raise ProverError(f"gateway key not set: export {self.cfg.key_env}", 503)
        body = json.dumps({"source": source, "project": project, "model": "local", "hole_seconds": self.cfg.hole_seconds}).encode()
        req = urllib.request.Request(self.cfg.gateway_url + "/v1/prove", data=body, method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
        try:
            with urllib.request.urlopen(req, timeout=self.cfg.timeout) as r:
                result = None
                for raw in r:
                    line = raw.decode("utf-8", "replace").strip()
                    if not line:
                        continue
                    try:
                        ev = json.loads(line)
                    except ValueError:
                        continue
                    if ev.get("type") == "result":
                        result = ev
                    elif ev.get("type") == "error":
                        raise ProverError(f"prover: {ev.get('error')}", int(ev.get("status") or 502))
        except urllib.error.HTTPError as e:
            hint = ""
            try:
                hint = (json.loads(e.read() or b"{}").get("error") or {})
                hint = hint.get("hint") or hint.get("message") if isinstance(hint, dict) else str(hint)
            except Exception:  # noqa: BLE001
                pass
            raise ProverError(f"prover gateway answered {e.code}" + (f": {hint}" if hint else ""), 503 if e.code in (502, 503, 504) else 502) from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise ProverError(f"prover gateway unreachable ({type(e).__name__})", 503) from None
        if not result:
            raise ProverError("prover returned no result")
        return result

    # ---- local CLI (project context = a throwaway copy of the bundle)
    def _prove_local(self, source: str, rel: str, project_dir: Path | None) -> dict:
        exe = shutil.which(self.cfg.local_bin)
        if not exe:
            raise ProverError(f"{self.cfg.local_bin} not found on PATH (install lean-prover)", 503)
        with tempfile.TemporaryDirectory(prefix="aristotle-prover-") as td:
            work = Path(td) / "p"
            if project_dir:
                shutil.copytree(project_dir, work)
            else:
                work.mkdir()
            f = work / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(source)
            out, rep = Path(td) / "out.lean", Path(td) / "report.json"
            cmd = [exe, "prove", str(f), "--out", str(out), "--json", str(rep), "--backend", "openai", "--base-url", self.cfg.local_url,
                   "--model", self.cfg.local_model, "--prompt-style", "prover", "--max-output-tokens", "2048",
                   "--hole-seconds", str(self.cfg.hole_seconds)]
            try:
                subprocess.run(cmd, capture_output=True, text=True, timeout=self.cfg.timeout)
            except subprocess.TimeoutExpired:
                raise ProverError("local prover timed out", 504) from None
            if not rep.exists():
                raise ProverError("local prover produced no report")
            r = json.loads(rep.read_text())
            return {"type": "result", "kind": "prove", "verified": r.get("verified"), "remaining": r.get("remaining"),
                    "solved": r.get("solved"), "verdict": r.get("verdict"), "holes": r.get("holes", []),
                    "proved_source": out.read_text() if r.get("output") and out.exists() else None, "model": r.get("model")}

    def prove(self, source: str, rel: str = "Scratch.lean", project: str = "core", project_dir: Path | None = None) -> dict:
        if self.cfg.gateway_url:
            return self._prove_gateway(source, project)
        if self.cfg.local_url:
            return self._prove_local(source, rel, project_dir)
        raise ProverError("no prover configured: set LEAN_PROVER_URL (+ LEAN_PROVER_API_KEY) or LEAN_PROVER_LOCAL_URL", 503)
