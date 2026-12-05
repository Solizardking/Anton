"""Bundles: the exact directory a run would upload. Lives under DATA_DIR/bundles/<id>/files."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import shutil
import time
import tomllib
from pathlib import Path, PurePosixPath

from aristotle_solana import codegen

from . import secrets_scan

KIND_BY_EXT = {".rs": "rust", ".c": "c", ".h": "c", ".sv": "verilog", ".v": "verilog", ".svh": "verilog", ".lean": "lean"}
EXCLUDE_DIRS = {"target", ".git", "node_modules", "__pycache__"}
ID_RE = re.compile(r"^b_[A-Za-z0-9_\-]{8,40}$")


class BundleError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


class BundleStore:
    def __init__(self, root: Path) -> None:
        self.root = root / "bundles"
        self.root.mkdir(parents=True, exist_ok=True)

    # ---- paths & meta
    def _dir(self, bid: str) -> Path:
        if not ID_RE.match(bid):
            raise BundleError("bad bundle id", 404)
        d = self.root / bid
        if not d.exists():
            raise BundleError("bundle not found", 404)
        return d

    def files_dir(self, bid: str) -> Path:
        return self._dir(bid) / "files"

    def meta(self, bid: str) -> dict:
        return json.loads((self._dir(bid) / "meta.json").read_text())

    def _save_meta(self, bid: str, meta: dict) -> None:
        (self._dir(bid) / "meta.json").write_text(json.dumps(meta, indent=2))

    def _new(self, source: str, name: str) -> tuple[str, Path]:
        bid = "b_" + secrets.token_urlsafe(12).replace("-", "_")
        d = self.root / bid
        (d / "files").mkdir(parents=True)
        (d / "meta.json").write_text(json.dumps({"id": bid, "source": source, "name": name, "created": time.time(),
                                                 "scan": None, "cargo": None}))
        return bid, d / "files"

    # ---- content
    def file_list(self, bid: str) -> list[dict]:
        root = self.files_dir(bid)
        out = []
        for p in sorted(root.rglob("*")):
            rel = p.relative_to(root)
            if p.is_dir() or any(part in EXCLUDE_DIRS for part in rel.parts[:-1]) or p.is_symlink():
                continue
            out.append({"path": rel.as_posix(), "bytes": p.stat().st_size})
        return out

    def content_hash(self, bid: str) -> str:
        root = self.files_dir(bid)
        h = hashlib.sha256()
        for f in self.file_list(bid):
            h.update(f["path"].encode() + b"\0")
            h.update(hashlib.sha256((root / f["path"]).read_bytes()).digest())
        return h.hexdigest()

    def kind(self, bid: str) -> str:
        kinds = {KIND_BY_EXT.get(PurePosixPath(f["path"]).suffix) for f in self.file_list(bid)} - {None}
        for k in ("verilog", "rust", "c", "lean"):
            if k in kinds:
                return k
        return "unknown"

    def read_text(self, bid: str, rel: str) -> str | None:
        p = self.files_dir(bid) / rel
        return p.read_text(errors="replace") if p.exists() else None

    def write_text(self, bid: str, rel: str, text: str) -> None:
        if rel not in {"SPEC.md", "PROMPT.txt"}:
            raise BundleError("only SPEC.md and PROMPT.txt are editable here")
        (self.files_dir(bid) / rel).write_text(text)
        self.rescan(bid)

    def write_lean(self, bid: str, rel: str, text: str) -> None:
        """Replace an existing .lean file of the bundle (used only to apply a verified proof from our own prover)."""
        p = (self.files_dir(bid) / rel).resolve()
        root = self.files_dir(bid).resolve()
        if p.suffix != ".lean" or root not in p.parents or not p.is_file() or p.is_symlink():
            raise BundleError("only existing .lean files of the bundle can be updated this way")
        p.write_text(text)

    def set_prover_first(self, bid: str, report: dict) -> None:
        meta = self.meta(bid)
        meta["prover_first"] = report
        self._save_meta(bid, meta)

    def prover_first(self, bid: str) -> dict | None:
        return self.meta(bid).get("prover_first")

    def lean_files(self, bid: str) -> list[str]:
        return [f["path"] for f in self.file_list(bid) if f["path"].endswith(".lean")]

    def view(self, bid: str) -> dict:
        meta = self.meta(bid)
        manifest = None
        mt = self.read_text(bid, "aristotle.toml")
        if mt:
            try:
                manifest = tomllib.loads(mt)
            except tomllib.TOMLDecodeError as e:
                manifest = {"error": f"aristotle.toml does not parse: {e}"}
        return {**meta, "kind": self.kind(bid), "files": self.file_list(bid), "content_hash": self.content_hash(bid),
                "spec": self.read_text(bid, "SPEC.md"), "prompt": self.read_text(bid, "PROMPT.txt"),
                "manifest": manifest}

    def rescan(self, bid: str) -> dict:
        result = secrets_scan.scan(self.files_dir(bid))
        result["content_hash"] = self.content_hash(bid)
        result["scanned_at"] = time.time()
        meta = self.meta(bid)
        meta["scan"] = result
        self._save_meta(bid, meta)
        return result

    def scan_is_current_and_clean(self, bid: str) -> tuple[bool, str]:
        scan = self.meta(bid).get("scan")
        if not scan:
            return False, "bundle has not been secret-scanned"
        if scan.get("content_hash") != self.content_hash(bid):
            return False, "bundle changed since its last secret scan; rescan it"
        if not scan.get("clean"):
            n = len(scan.get("findings", []))
            return False, f"secret scan found {n} finding(s){' and an error' if scan.get('error') else ''}; fix them before submitting"
        return True, "clean"

    def stage(self, bid: str, dest: Path) -> Path:
        """Copy exactly the listed files (no target/, .git, symlinks) to a fresh dir for upload."""
        src = self.files_dir(bid)
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        for f in self.file_list(bid):
            out = dest / f["path"]
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src / f["path"], out)
        return dest

    # ---- creation
    def from_codegen(self, params: codegen.VaultParams, run_cargo: bool) -> str:
        bid, files = self._new("codegen", params.name)
        codegen.write_template(files, params)
        cargo = {"ran": False, "ok": None, "log": "cargo not found; gate skipped"}
        if run_cargo and shutil.which("cargo"):
            ok, log = codegen.cargo_gate(files)
            cargo = {"ran": True, "ok": ok, "log": log}
            shutil.rmtree(files / "target", ignore_errors=True)
        elif not run_cargo:
            cargo["log"] = "cargo gate not requested"
        meta = self.meta(bid)
        meta["cargo"] = cargo
        self._save_meta(bid, meta)
        self.rescan(bid)
        return bid

    def from_upload(self, name: str, files: list[tuple[str, bytes]], max_bytes: int, max_files: int) -> str:
        if not files:
            raise BundleError("no files uploaded")
        if len(files) > max_files:
            raise BundleError(f"too many files (max {max_files})")
        if sum(len(b) for _, b in files) > max_bytes:
            raise BundleError(f"upload too large (max {max_bytes} bytes)")
        clean: list[tuple[PurePosixPath, bytes]] = []
        for raw, data in files:
            rel = PurePosixPath(raw.replace("\\", "/").lstrip("/"))
            if not rel.parts or any(part in ("..", "") for part in rel.parts) or rel.is_absolute():
                raise BundleError(f"bad path in upload: {raw!r}")
            clean.append((rel, data))
        # Strip a single common top folder (directory uploads arrive as "<folder>/...").
        tops = {r.parts[0] for r, _ in clean}
        if len(tops) == 1 and all(len(r.parts) > 1 for r, _ in clean):
            clean = [(PurePosixPath(*r.parts[1:]), d) for r, d in clean]
        safe = re.sub(r"[^A-Za-z0-9_.\-/]", "_", name)[:80] or "upload"
        bid, root = self._new("upload", safe)
        for rel, data in clean:
            if any(part in EXCLUDE_DIRS for part in rel.parts[:-1]):
                continue
            out = root / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
        self.rescan(bid)
        return bid
