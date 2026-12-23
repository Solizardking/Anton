"""The client for our own Lean prover (github.com/Solizardking/lean-prover). It is the only prover Anton has.

Two ways to reach it, same answers:

* server: LEAN_PROVER_URL, with the key from the variable named by LEAN_PROVER_KEY_ENV (default LEAN_PROVER_API_KEY).
          The key is read at call time and is never logged or returned.
* local:  the `lean-prover` command on this machine, with a model at LEAN_PROVER_LOCAL_URL. It works on a throwaway
          copy, so the caller's files are never touched.

`prove` looks for proofs. `verify` asks the Lean kernel about a finished file and is what verdicts are based on.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

DEFAULT_MODEL = "deepseek-ai/DeepSeek-Prover-V2-7B"
Say = Callable[[str], None]


class ProverError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


class Stopped(Exception):
    """The caller asked for the job to stop."""


@dataclass
class ProverConfig:
    url: str | None = None
    key_env: str = "LEAN_PROVER_API_KEY"
    local_url: str | None = None
    local_model: str = DEFAULT_MODEL
    local_bin: str = "lean-prover"
    timeout: float = 1800.0
    hole_seconds: float = 300.0
    busy_wait: float = 900.0  # the prover does one job at a time; how long to queue for it
    busy_retry: float = 15.0

    @classmethod
    def from_env(cls) -> "ProverConfig":
        e = os.environ.get
        return cls(url=(e("LEAN_PROVER_URL") or "").rstrip("/") or None,
                   key_env=e("LEAN_PROVER_KEY_ENV", "LEAN_PROVER_API_KEY"),
                   local_url=(e("LEAN_PROVER_LOCAL_URL") or "").rstrip("/") or None,
                   local_model=e("LEAN_PROVER_LOCAL_MODEL", DEFAULT_MODEL), local_bin=e("LEAN_PROVER_BIN", "lean-prover"),
                   timeout=float(e("LEAN_PROVER_TIMEOUT", "1800")), hole_seconds=float(e("LEAN_PROVER_HOLE_SECONDS", "300")),
                   busy_wait=float(e("LEAN_PROVER_BUSY_WAIT", "900")))


class ProverClient:
    def __init__(self, cfg: ProverConfig | None = None) -> None:
        self.cfg = cfg or ProverConfig.from_env()
        self._status: tuple[float, dict] | None = None

    @property
    def backend(self) -> str | None:
        return "server" if self.cfg.url else ("local" if self.cfg.local_url else None)

    @property
    def ready(self) -> bool:
        """Set up well enough to try a job."""
        return bool(os.environ.get(self.cfg.key_env)) if self.cfg.url else bool(self.cfg.local_url)

    @property
    def one_file_at_a_time(self) -> bool:
        """The server gets a single source text, so a file cannot import another file of the project."""
        return bool(self.cfg.url)

    def describe(self) -> dict:
        return {"backend": self.backend, "ready": self.ready, "url": self.cfg.url, "local_url": self.cfg.local_url,
                "key_env": self.cfg.key_env, "model": DEFAULT_MODEL}

    def status(self, max_age: float = 30.0) -> dict:
        """describe() plus what the server says about itself. The status page is public, so no key is sent."""
        out = {**self.describe(), "reachable": None}
        if not self.cfg.url:
            return out
        if self._status and time.monotonic() - self._status[0] < max_age:
            return {**out, **self._status[1]}
        try:
            req = urllib.request.Request(self.cfg.url + "/v1/status", headers={"Accept": "application/json", "User-Agent": "anton"})
            with urllib.request.urlopen(req, timeout=8) as r:
                s = json.loads(r.read(200_000))
            live = {"reachable": True, "lean": str(s.get("lean") or "")[:120], "projects": s.get("projects") or [],
                    "model": s.get("model") or DEFAULT_MODEL, "model_ready": bool(s.get("model_ready")), "busy": bool(s.get("busy"))}
        except (OSError, ValueError, AttributeError):
            live = {"reachable": False}
        self._status = (time.monotonic(), live)
        return {**out, **live}

    # ---- server
    def _post(self, path: str, body: dict, say: Say, stop: Callable[[], bool]) -> dict:
        key = os.environ.get(self.cfg.key_env, "")
        if not key:
            raise ProverError(f"the prover key is not set on this server ({self.cfg.key_env})", 503)
        give_up = time.monotonic() + self.cfg.busy_wait
        while True:
            if stop():
                raise Stopped
            req = urllib.request.Request(self.cfg.url + path, data=json.dumps(body).encode(), method="POST",
                                         headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}", "User-Agent": "anton"})
            try:
                with urllib.request.urlopen(req, timeout=self.cfg.timeout) as r:
                    return self._read(r, say, stop)
            except urllib.error.HTTPError as e:
                detail = self._error_text(e)
                if e.code == 429 and time.monotonic() < give_up:
                    say("The prover is busy with another job. Waiting for a turn.")
                    self._sleep(self.cfg.busy_retry, stop)
                    continue
                raise ProverError(f"the prover answered {e.code}" + (f": {detail}" if detail else ""),
                                  503 if e.code in (429, 502, 503, 504) else 502) from None
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                raise ProverError(f"could not reach the prover ({type(e).__name__})", 503) from None

    @staticmethod
    def _sleep(seconds: float, stop: Callable[[], bool]) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if stop():
                raise Stopped
            time.sleep(min(0.5, seconds))

    @staticmethod
    def _error_text(e: urllib.error.HTTPError) -> str:
        try:
            err = json.loads(e.read(20_000) or b"{}").get("error") or ""
        except (OSError, ValueError, AttributeError):
            return ""
        return str((err.get("hint") or err.get("message") or "") if isinstance(err, dict) else err)[:300]

    @staticmethod
    def _read(stream, say: Say, stop: Callable[[], bool]) -> dict:
        """NDJSON events until the result. The server pings while it works, so `stop` is looked at often."""
        for raw in stream:
            if stop():
                raise Stopped  # closing the connection; the server still finishes, bounded by its own limits
            try:
                ev = json.loads(raw.decode("utf-8", "replace").strip() or "{}")
            except ValueError:
                continue
            kind = ev.get("type") if isinstance(ev, dict) else None
            if kind == "log":
                say(str(ev.get("line") or "")[:500])
            elif kind == "error":
                raise ProverError(f"the prover failed: {ev.get('error')}", 502)
            elif kind == "result":
                return ev
        raise ProverError("the prover closed the connection without a result")

    # ---- local command
    def _run_local(self, args: Callable[[Path, Path], list[str]], source: str, rel: str, project_dir: Path | None,
                   stop: Callable[[], bool]) -> tuple[dict, str | None]:
        exe = shutil.which(self.cfg.local_bin)
        if not exe:
            raise ProverError(f"{self.cfg.local_bin} is not installed here", 503)
        with tempfile.TemporaryDirectory(prefix="anton-prover-") as td:
            work, out, rep = Path(td) / "p", Path(td) / "out.lean", Path(td) / "report.json"
            if project_dir:
                shutil.copytree(project_dir, work, symlinks=True)
            f = work / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(source)
            proc = subprocess.Popen([exe, *args(f, out), "--json", str(rep)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            end = time.monotonic() + self.cfg.timeout
            try:
                while proc.poll() is None:
                    if stop():
                        raise Stopped
                    if time.monotonic() > end:
                        raise ProverError("the local prover ran out of time", 504)
                    time.sleep(0.2)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
            if not rep.exists():
                raise ProverError("the local prover wrote no report")
            return json.loads(rep.read_text()), out.read_text() if out.exists() else None

    # ---- the two questions
    def prove(self, source: str, rel: str = "Main.lean", project: str = "core", project_dir: Path | None = None,
              say: Say = lambda _: None, stop: Callable[[], bool] = lambda: False) -> dict:
        """Try to fill every open proof. `proved_source` may be partial, and is a candidate only: verify() judges it."""
        if self.cfg.url:
            return self._post("/v1/prove", {"source": source, "project": project, "model": "local",
                                            "hole_seconds": self.cfg.hole_seconds}, say, stop)
        if self.cfg.local_url:
            rep, out = self._run_local(lambda f, o: [
                "prove", str(f), "--out", str(o), "--backend", "openai", "--base-url", self.cfg.local_url, "--model", self.cfg.local_model,
                "--prompt-style", "prover", "--max-output-tokens", "2048", "--hole-seconds", str(self.cfg.hole_seconds)],
                source, rel, project_dir, stop)
            return {**rep, "proved_source": out if rep.get("output") else None}
        raise ProverError(NOT_SET_UP, 503)

    def verify(self, source: str, original: str | None = None, rel: str = "Main.lean", project: str = "core",
               project_dir: Path | None = None, say: Say = lambda _: None, stop: Callable[[], bool] = lambda: False) -> dict:
        """The kernel's answer: does it build, which axioms does each theorem use, and are the statements still the
        ones in `original` (compared by kernel type, not by text)."""
        if self.cfg.url:
            return self._post("/v1/verify", {"source": source, "project": project,
                                             **({"original": original} if original is not None else {})}, say, stop)
        if self.cfg.local_url:
            with tempfile.TemporaryDirectory(prefix="anton-original-") as td:
                extra = []
                if original is not None:
                    o = Path(td) / "Original.lean"
                    o.write_text(original)
                    extra = ["--original", str(o)]
                return self._run_local(lambda f, _: ["verify", str(f), *extra], source, rel, project_dir, stop)[0]
        raise ProverError(NOT_SET_UP, 503)


NOT_SET_UP = "no prover is set up: set LEAN_PROVER_URL and LEAN_PROVER_API_KEY, or LEAN_PROVER_LOCAL_URL"
