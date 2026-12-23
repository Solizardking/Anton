"""The research page: its numbers are about the files as they are, and nothing counts as proved that Lean did not accept."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from anton import evidence, lean
from anton_api import presets

ROOT = Path(__file__).resolve().parent.parent
DATA = json.loads((ROOT / "frontend/src/assets/research.json").read_text())
FILES = {f["id"]: f for f in DATA["lean_files"]}
sys.path.insert(0, str(ROOT / "scripts"))
import research  # noqa: E402

needs_lean = pytest.mark.skipif(not os.getenv("ANTON_TEST_LEAN"), reason="set ANTON_TEST_LEAN to a Lean 4.36.0 binary")
AGAIN = "run scripts/research.py again"


def test_antons_own_files_are_the_ones_on_the_page():
    mine = {f["path"]: f["sha256"] for f in DATA["lean_files"] if f["project"] == "Anton"}
    assert mine == {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in ROOT.glob("examples/*/proofs/*.lean")}, AGAIN


def test_the_page_and_the_presets_are_about_the_same_crust():
    assert DATA["crust"]["commit"] == presets.crust()["commit"], AGAIN
    checks = json.loads((presets.CRUST / "checks.json").read_text())
    for name, row in checks.items():
        program = next(p for p in DATA["programs"] if p["id"] == name)
        assert program["compiled"]["sha256"] == row["artifact"]["sha256"] and program["compiled"]["total"] == len(row["obligations"]), AGAIN


def test_whatever_is_not_proved_says_why():
    for f in FILES.values():
        assert 0 <= f["proved"] <= f["theorems"] and bool(f["reasons"]) == (f["proved"] < f["theorems"]), f["id"]
    for p in DATA["programs"]:
        assert set(p["models"]) <= set(FILES) and p["models"] == research.MODELS.get(p["id"], [])
        assert p["compiled"] is None or 0 <= p["compiled"]["proved"] <= p["compiled"]["total"]


def test_only_a_file_with_the_programs_own_bytes_is_tied_to_it():
    tied = [(p["id"], m) for p in DATA["programs"] for m in p["models"] if p["compiled"] and FILES[m]["bytes_of"] == p["compiled"]["sha256"]]
    assert tied == [("checked-debit", "Crust:native/ExactCanary.lean")]
    assert research.bytes_in("def pinnedELF : List UInt8 := [\n  127, 69]\n") == hashlib.sha256(bytes([127, 69])).hexdigest()
    assert research.bytes_in("-- pinnedELF\ntheorem a : True := trivial\n") is None


@needs_lean
def test_a_bad_file_is_not_counted(tmp_path):
    (tmp_path / "Other.lean").write_text("theorem x : True := trivial\n")
    for name, text, proved in (("Good", "private theorem a : True := trivial\ntheorem b : True := trivial\n", 2),
                               ("Sorry", "theorem a : True := trivial\ntheorem b : 1 = 2 := by sorry\n", 1),
                               ("Axiom", "axiom cheat : False\ntheorem a : 1 = 2 := cheat.elim\n", 0),
                               ("Broken", "theorem a : 1 = 2 := rfl\n", 0),
                               ("Imports", "import Other\ntheorem a : True := trivial\n", 0)):
        (tmp_path / f"{name}.lean").write_text(text)
        row = research.lean_file("Crust", tmp_path, f"{name}.lean", os.environ["ANTON_TEST_LEAN"])
        assert row["proved"] == proved and bool(row["reasons"]) == (proved < row["theorems"]), (name, row)


@needs_lean
def test_lean_still_accepts_antons_files():
    for f in DATA["lean_files"]:
        if f["project"] == "Anton":
            text = (ROOT / f["path"]).read_text()
            names = lean.theorem_names(text)
            assert len(names) == f["theorems"] and not any(evidence.ask_lean(text, names, os.environ["ANTON_TEST_LEAN"]).values())


@pytest.mark.skipif(not os.getenv("ANTON_TEST_CRUST"), reason="set ANTON_TEST_CRUST to a checkout of Crust at the commit in catalog.json")
def test_no_lean_file_in_crust_was_left_out():
    crust = Path(os.environ["ANTON_TEST_CRUST"])
    now = {p: hashlib.sha256((crust / p).read_bytes()).hexdigest() for p in research.tracked(crust, "*.lean") if lean.theorem_names((crust / p).read_text())}
    assert now == {f["path"]: f["sha256"] for f in DATA["lean_files"] if f["project"] == "Crust"}, AGAIN
    out = subprocess.run(["git", "-C", str(crust), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    assert out == DATA["crust"]["commit"]
