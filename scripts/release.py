#!/usr/bin/env python3
"""Builds the source archive to publish, and a list of exactly what is in it. It publishes nothing.

  python3 scripts/release.py [--out dist]

It takes the files of the current commit, without the settings of the hosted site, and stops if one of them holds
something private. The same commit always gives the same archive.
"""

import argparse
import gzip
import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from anton_api.secrets_scan import RULES, SENSITIVE_NAMES  # noqa: E402

HOSTED = {"DEPLOY.md", "fly.toml", "docs/PUBLICATION-CHECKLIST.md"}  # how we run our own site and releases
PRIVATE = [
    ("id", re.compile(r"\b(?!0{8}-)[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")),
    ("home-folder", re.compile(r"/Users/\w+|/home/(?!app\b)\w+|~/\w+")),
    ("email", re.compile(r"\b[\w.+-]+@(?!example\.com\b)[\w-]+\.(?:com|org|net|io|dev|trade|us|app|xyz)\b")),
]
LOCKS = {"frontend/package-lock.json", "ergo/go.sum"}  # other people's package names and hashes
FAKE = re.compile(r"^tests/|^\.github/")  # made-up secrets, so that the tests have something to find


def problems(name: str, data: bytes) -> list[str]:
    """What must not be published. Never includes the text that matched."""
    out = [f"{name}: file name"] if SENSITIVE_NAMES.search(name) and name != ".env.example" else []
    if name in LOCKS or b"\0" in data[:8000]:
        return out
    rules = PRIVATE + [r for r in RULES if not (r[0] == "generic-assigned-secret" and FAKE.search(name))]
    for i, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
        out += [f"{name}:{i}: {rule}" for rule, pattern in rules if pattern.search(line)]
    return out


def build(root: Path = ROOT) -> tuple[str, bytes, dict]:
    def git(*args: str) -> bytes:
        return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True).stdout
    if git("status", "--porcelain"):
        sys.exit("commit or remove your changes first, so the archive matches a commit")
    entries = []
    for row in git("ls-tree", "-r", "-z", "HEAD").decode().split("\0")[:-1]:
        meta, name = row.split("\t", 1)
        mode, kind, sha = meta.split()
        if name in HOSTED:
            continue
        if kind != "blob" or mode == "120000":
            sys.exit(f"{name} is a link or a submodule, which this does not handle")
        entries.append((name, mode, git("cat-file", "blob", sha)))
    found = [p for name, _, data in entries for p in problems(name, data)]
    if found:
        sys.exit("not fit to publish:\n  " + "\n  ".join(found))
    version = tomllib.loads(next(d for n, _, d in entries if n == "pyproject.toml").decode())["project"]["version"]
    when, base, raw = int(git("log", "-1", "--format=%ct")), f"anton-{version}", io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for name, mode, data in sorted(entries):
            info = tarfile.TarInfo(f"{base}/{name}")
            info.size, info.mtime, info.mode = len(data), when, 0o755 if mode == "100755" else 0o644
            tar.addfile(info, io.BytesIO(data))
    packed = gzip.compress(raw.getvalue(), mtime=0)
    return base, packed, {
        "schema": "anton/release-manifest/v1", "version": version, "commit": git("rev-parse", "HEAD").decode().strip(),
        "archive": f"{base}.tar.gz", "sha256": hashlib.sha256(packed).hexdigest(), "bytes": len(packed), "left_out": sorted(HOSTED),
        "files": [{"path": n, "bytes": len(d), "sha256": hashlib.sha256(d).hexdigest()} for n, _, d in sorted(entries)],
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "dist")
    out = ap.parse_args().out
    base, packed, manifest = build()
    out.mkdir(parents=True, exist_ok=True)
    (out / manifest["archive"]).write_bytes(packed)
    (out / f"{base}.manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"{manifest['archive']}: {len(manifest['files'])} files, {manifest['bytes']:,} bytes\nsha256 {manifest['sha256']}\n"
          f"Nothing was published. Next: docs/PUBLICATION-CHECKLIST.md")


if __name__ == "__main__":
    main()
