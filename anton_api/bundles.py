"""Projects ("bundles"): one folder of source, SPEC.md and Lean each, under DATA_DIR/bundles/<id>/files."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import shutil
import threading
import time
from pathlib import Path, PurePosixPath

from anton import codegen
from anton.specparse import parse_rules

from . import presets, secrets_scan

KIND_BY_EXT = {".rs": "rust", ".c": "c", ".h": "c", ".sv": "verilog", ".v": "verilog", ".svh": "verilog", ".sol": "solidity",
               ".vy": "solidity", ".lean": "lean",
               ".crust": "crust"}
EXCLUDE_DIRS = secrets_scan.SKIP_DIRS
ID_RE = re.compile(r"^b_[A-Za-z0-9_\-]{8,40}$")


class BundleError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


class BundleStore:
    def __init__(self, root: Path) -> None:
        self.root = root / "bundles"
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()  # meta.json is read, changed and written back

    # ---- paths & meta
    def _dir(self, bid: str) -> Path:
        if not ID_RE.match(bid):
            raise BundleError("project not found", 404)
        d = self.root / bid
        if not d.exists():
            raise BundleError("project not found", 404)
        return d

    def files_dir(self, bid: str) -> Path:
        return self._dir(bid) / "files"

    def meta(self, bid: str) -> dict:
        return json.loads((self._dir(bid) / "meta.json").read_text())

    def _save_meta(self, bid: str, meta: dict) -> None:
        d = self._dir(bid)
        tmp = d / f"meta.{secrets.token_hex(4)}.tmp"
        tmp.write_text(json.dumps(meta, indent=2))
        tmp.replace(d / "meta.json")

    def _set_meta(self, bid: str, **fields) -> None:
        with self._lock:
            self._save_meta(bid, {**self.meta(bid), **fields})

    def owner(self, bid: str) -> str | None:
        return self.meta(bid).get("owner")

    def usage(self, owner: str) -> tuple[int, int]:
        """(bundles, bytes) stored for one user."""
        count = size = 0
        for d in self.root.iterdir():
            try:
                if json.loads((d / "meta.json").read_text()).get("owner") != owner:
                    continue
            except (OSError, ValueError):
                continue
            count += 1
            size += sum(p.stat().st_size for p in d.rglob("*") if p.is_file() and not p.is_symlink())
        return count, size

    def list(self, owner: str) -> list[dict]:
        """One user's projects, newest first."""
        out = []
        for d in self.root.iterdir():
            try:
                meta = json.loads((d / "meta.json").read_text())
            except (OSError, ValueError):
                continue
            if meta.get("owner") == owner:
                out.append({"id": meta["id"], "name": meta["name"], "created": meta["created"], "kind": self.kind(meta["id"]),
                            "approved": self.approval(meta["id"])["approved"], "has_lean": bool(self.lean_files(meta["id"]))})
        return sorted(out, key=lambda b: b["created"], reverse=True)

    def delete(self, bid: str) -> None:
        shutil.rmtree(self._dir(bid))

    def _new(self, source: str, name: str, owner: str | None = None) -> tuple[str, Path]:
        bid = "b_" + secrets.token_urlsafe(12).replace("-", "_")
        d = self.root / bid
        (d / "files").mkdir(parents=True)
        (d / "meta.json").write_text(json.dumps({"id": bid, "source": source, "name": name, "owner": owner, "created": time.time(),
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
        for k in ("crust", "solidity", "verilog", "rust", "c", "lean"):
            if k in kinds:
                return k
        return "unknown"

    def _inside(self, bid: str, rel: str) -> Path:
        root = self.files_dir(bid).resolve()
        p = (root / rel)
        if not rel or p.is_symlink() or root not in p.resolve().parents:
            raise BundleError("no such file in this project", 404)
        return p.resolve()

    def read_text(self, bid: str, rel: str) -> str | None:
        p = self._inside(bid, rel)
        return p.read_text(errors="replace") if p.is_file() else None

    def write_spec(self, bid: str, text: str) -> None:
        (self.files_dir(bid) / "SPEC.md").write_text(text)
        self.rescan(bid)

    def write_lean(self, bid: str, rel: str, text: str) -> None:
        p = self._inside(bid, rel)
        if p.suffix != ".lean" or not re.fullmatch(r"[\w\-./]{1,200}", rel) or EXCLUDE_DIRS & set(PurePosixPath(rel).parts):
            raise BundleError("only .lean files can be written this way")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        self.rescan(bid)

    def lean_sources(self, bid: str) -> dict[str, str]:
        return {rel: self.read_text(bid, rel) or "" for rel in self.lean_files(bid)}

    def text_sources(self, bid: str) -> dict[str, str]:
        """Every file that is text, for drafting a model."""
        out = {}
        for f in self.file_list(bid):
            try:
                out[f["path"]] = (self.files_dir(bid) / f["path"]).read_text()
            except UnicodeDecodeError:
                continue
        return out

    # ---- approval: a person agreed to exactly these rules and exactly this Lean
    def rules(self, bid: str) -> list[tuple[str, str]]:
        return parse_rules(self.read_text(bid, "SPEC.md"))

    def _approval_hash(self, bid: str) -> str:
        h = hashlib.sha256((self.read_text(bid, "SPEC.md") or "").encode())
        for rel, text in sorted(self.lean_sources(bid).items()):
            h.update(b"\0" + rel.encode() + b"\0" + hashlib.sha256(text.encode()).digest())
        return h.hexdigest()

    def approval(self, bid: str) -> dict:
        """An approval holds only while SPEC.md and every Lean file are the ones that were approved."""
        rules = self.rules(bid)
        present = self.read_text(bid, "SPEC.md") is not None
        stored, current = self.meta(bid).get("approval"), self._approval_hash(bid)
        ok = bool(present and stored and stored.get("hash") == current)
        reason = ("approved" if ok else "there is no SPEC.md in this project" if not present else
                  "SPEC.md or the Lean files changed after they were approved" if stored else "the rules have not been approved yet")
        return {"spec_present": present, "hash": current, "rules": [{"name": n, "text": t} for n, t in rules], "approved": ok,
                "by": stored.get("by") if ok else None, "at": stored.get("at") if ok else None, "reason": reason}

    def approve(self, bid: str, who: str) -> dict:
        with self._lock:
            if self.read_text(bid, "SPEC.md") is None:
                raise BundleError("this project has no SPEC.md to approve", 404)
            if not self.rules(bid):
                raise BundleError("SPEC.md has no rules in it. Write them as list items like: - **R-1 `rule_name`**: what must hold")
            self._set_meta(bid, approval={"hash": self._approval_hash(bid), "at": time.time(), "by": who})
        return self.approval(bid)

    def apply_proofs(self, bid: str, proofs: dict[str, str], expected_hash: str) -> bool:
        """Write back proofs the kernel accepted. Their statements are unchanged, so an approval carries over. Does
        nothing when the project is no longer the one the run was about."""
        with self._lock:
            if self.content_hash(bid) != expected_hash:
                return False
            approval, was = self.meta(bid).get("approval"), self.approval(bid)["approved"]
            for rel, text in proofs.items():
                self._inside(bid, rel).write_text(text)
            if was:
                self._set_meta(bid, approval={**approval, "hash": self._approval_hash(bid)})
            self.rescan(bid)
        return True

    def lean_files(self, bid: str) -> list[str]:
        return [f["path"] for f in self.file_list(bid) if f["path"].endswith(".lean")]

    def crust(self, bid: str) -> list[dict]:
        return [presets.crust_program(f["path"], (self.files_dir(bid) / f["path"]).read_bytes())
                for f in self.file_list(bid) if f["path"].endswith(".crust")]

    def view(self, bid: str) -> dict:
        meta = {k: v for k, v in self.meta(bid).items() if k not in {"owner", "approval"}}
        return {**meta, "kind": self.kind(bid), "files": self.file_list(bid), "lean_files": self.lean_files(bid),
                "content_hash": self.content_hash(bid), "spec": self.read_text(bid, "SPEC.md"), "approval": self.approval(bid), "crust": self.crust(bid)}

    def rescan(self, bid: str) -> dict:
        result = secrets_scan.scan(self.files_dir(bid))
        result["content_hash"] = self.content_hash(bid)
        result["scanned_at"] = time.time()
        self._set_meta(bid, scan=result)
        return result

    def scan_is_current_and_clean(self, bid: str) -> tuple[bool, str]:
        scan = self.meta(bid).get("scan")
        if not scan:
            return False, "this project has not been scanned for secrets"
        if scan.get("content_hash") != self.content_hash(bid):
            return False, "the project changed after its last secret scan; scan it again"
        if not scan.get("clean"):
            n = len(scan.get("findings", []))
            return False, f"secret scan found {n} finding(s){' and an error' if scan.get('error') else ''}; remove them and upload again"
        return True, "clean"

    # ---- creation
    def from_codegen(self, params: codegen.VaultParams, run_cargo: bool, owner: str | None = None) -> str:
        bid, files = self._new("codegen", params.name, owner)
        codegen.write_template(files, params)
        cargo = {"ran": False, "ok": None, "log": "cargo not found; gate skipped"}
        if run_cargo and shutil.which("cargo"):
            ok, log = codegen.cargo_gate(files)
            cargo = {"ran": True, "ok": ok, "log": log}
            shutil.rmtree(files / "target", ignore_errors=True)
        elif not run_cargo:
            cargo["log"] = "cargo gate not requested"
        self._set_meta(bid, cargo=cargo)
        self.rescan(bid)
        return bid

    def from_upload(self, name: str, files: list[tuple[str, bytes]], max_bytes: int, max_files: int,
                    owner: str | None = None) -> str:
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
        bid, root = self._new("upload", safe, owner)
        for rel, data in clean:
            if any(part in EXCLUDE_DIRS for part in rel.parts[:-1]):
                continue
            out = root / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
        self.rescan(bid)
        return bid
