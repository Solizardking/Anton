"""The paper: its copies match, every theorem it names exists, and Lean accepts them."""
import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PAPER = ROOT / "docs/CLAWD_PAPER.md"
PROOFS = ROOT / "examples/clawd_paper/proofs/Paper.lean"
THEOREMS = re.findall(r"^theorem (\w+)", PROOFS.read_text(), re.M)


def test_the_copies_match():
    assert (ROOT / "frontend/src/assets/CLAWD_PAPER.md").read_bytes() == PAPER.read_bytes()
    assert (ROOT / "frontend/public/reference/clawd-paper.lean").read_bytes() == PROOFS.read_bytes()


def test_the_appendix_lists_every_theorem_once():
    appendix = PAPER.read_text().split("## Appendix A")[1].split("## Appendix B")[0]
    assert sorted(re.findall(r"^\| `(\w+)`", appendix, re.M)) == sorted(THEOREMS)


def test_links_inside_the_paper_lead_somewhere():
    text = PAPER.read_text()
    anchors = {re.sub(r"[^\w\s-]", "", h.lower()).strip().replace(" ", "-") for h in re.findall(r"^#+ (.+)$", text, re.M)}
    assert set(re.findall(r"\]\(#([^)]+)\)", text)) <= anchors


@pytest.mark.skipif(not os.getenv("ANTON_TEST_LEAN"), reason="set ANTON_TEST_LEAN to a Lean 4.36.0 binary")
def test_lean_accepts_every_theorem(tmp_path):
    source = tmp_path / "Paper.lean"
    source.write_text(PROOFS.read_text() + "".join(f"\n#print axioms Paper.{t}" for t in THEOREMS))
    out = subprocess.run([os.environ["ANTON_TEST_LEAN"], str(source)], capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stdout + out.stderr
    assert out.stdout.count("axioms") == len(THEOREMS) and "warning" not in out.stdout
    used = {a.strip() for names in re.findall(r"\[(.*?)\]", out.stdout) for a in names.split(",")}
    assert used <= {"propext", "Classical.choice", "Quot.sound"}
