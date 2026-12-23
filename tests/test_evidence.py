"""An export for Crust never says more than the run did, and an altered one does not survive a second look."""
import copy
import json
import os
import shutil
from pathlib import Path

import pytest
from fakes import FakeProver

from anton import cli, engine, evidence
from anton.evidence import EvidenceError

ROOT = Path(__file__).resolve().parent.parent
RUN, EXPORT = ROOT / "examples/evidence/run", ROOT / "examples/evidence/export"
MODEL = "AgentBudget.lean"
TWO = "theorem easy : True := by sorry\ntheorem hard : True := by sorry\n"
needs_lean = pytest.mark.skipif(not os.getenv("ANTON_TEST_LEAN"), reason="set ANTON_TEST_LEAN to a Lean 4.36.0 binary")
needs_crust = pytest.mark.skipif(not (os.getenv("ANTON_TEST_LEAN") and os.getenv("ANTON_TEST_CRUST")),
                                 reason="set ANTON_TEST_CRUST to a checkout of Crust, and ANTON_TEST_LEAN")


@pytest.fixture
def run():
    return json.loads((RUN / "run.json").read_text())


@pytest.fixture
def sources():
    return {MODEL: (RUN / MODEL).read_text()}


def verdicts(data):
    return {o["id"]: o["verdict"] for r in data["rows"] for o in r["obligations"]}


def test_the_example_is_what_make_writes(tmp_path):
    evidence.make(RUN, tmp_path / "out")
    assert {p.name: p.read_bytes() for p in (tmp_path / "out").iterdir()} == {p.name: p.read_bytes() for p in EXPORT.iterdir()}


def test_it_keeps_the_theorem_the_hash_the_axioms_and_the_lean_version(run, sources):
    data, record, _ = evidence.export(run, sources, "x")
    row = data["rows"][0]
    assert row["tool"]["lean"] == "4.36.0" and row["source"] == {"path": MODEL, "sha256": run["files"][0]["sha256"]}
    assert row["kind"] == "model" and row["artifact"] is None
    assert [(t["statement"], t["axioms"]) for t in record["theorems"]] == [(t["type"], t["axioms"]) for t in run["theorems"]]


@pytest.mark.parametrize("status", ["FAILED", "CANCELED", "RUNNING", "QUEUED", None, "SUPERB"])
def test_an_unfinished_run_exports_nothing_as_proved(run, sources, status):
    run["status"] = status
    assert set(verdicts(evidence.export(run, sources, "x")[0]).values()) == {"unresolved"}
    run.update(files=[], theorems=[], properties=[])
    assert set(verdicts(evidence.export(run, sources, "x")[0]).values()) == {"not_run"}


def test_a_partial_run_keeps_what_is_open_and_hashes_the_file_with_the_proofs():
    res = engine.run({"A.lean": TWO}, FakeProver(), ["easy", "hard", "nobody_wrote_it"])
    data, record, judged = evidence.export({"status": "COMPLETE", **res}, {"A.lean": TWO}, "x")
    assert verdicts(data) == {"easy": "proved", "hard": "unresolved", "nobody_wrote_it": "unresolved"}
    assert "by trivial" in judged["A.lean"] and data["rows"][0]["source"]["sha256"] == evidence._sha(judged["A.lean"])
    assert record["sent_in"]["A.lean"] == evidence._sha(TWO)


def test_a_run_that_does_not_add_up_is_not_exported(run, sources):
    with pytest.raises(EvidenceError, match="SHA-256"):
        evidence.export(run, {MODEL: sources[MODEL] + "\n"}, "x")
    with pytest.raises(EvidenceError, match="not in the folder"):
        evidence.export(run, {"Other.lean": "theorem a : True := trivial"}, "x")
    with pytest.raises(EvidenceError, match="statement"):
        evidence.export({**run, "proofs": {MODEL: "theorem weaker : True := trivial"}}, sources, "x")
    for change in ({"axioms": ["cheat"]}, {"axioms": ["sorryAx"]}):
        bad = copy.deepcopy(run)
        bad["theorems"][0].update(change)
        assert verdicts(evidence.export(bad, sources, "x")[0])[bad["theorems"][0]["name"]] == "unresolved"
    run["files"][0]["lean"] = None
    assert set(verdicts(evidence.export(run, sources, "x")[0]).values()) == {"unresolved"}


def test_only_model_evidence_in_its_one_spelling_loads():
    raw = (EXPORT / "evidence.json").read_bytes()
    data = evidence.load(raw)
    changes = [("kind", "executable"), ("scope", "the deployed program"), ("artifact", {"bytes": 1, "sha256": "0" * 64}),
               ("assumptions", []), ("obligations", []), ("status", "proved"), ("source", {"path": "../x.lean", "sha256": "0" * 64})]
    for key, value in changes:
        bad = copy.deepcopy(data)
        bad["rows"][0][key] = value
        with pytest.raises(EvidenceError):
            evidence.load(evidence.canonical(bad))
    for text in (raw + b"\n", json.dumps(data).encode(), b"[]", b"{", b"\xff", raw.replace(b'"schema"', b'"schema": "x", "schema"')):
        with pytest.raises(EvidenceError):
            evidence.load(text)


def edited(tmp_path, source=None, change=None):
    """A copy of the example whose hashes are made to fit, as someone who wants to fool a reader would."""
    out = tmp_path / "out"
    shutil.copytree(EXPORT, out)
    data = json.loads((out / "evidence.json").read_text())
    if source is not None:
        (out / MODEL).write_text(source)
        data["rows"][0]["source"]["sha256"] = evidence._sha(source)
    if change:
        change(data["rows"][0]["obligations"])
    (out / "evidence.json").write_bytes(evidence.canonical(data))
    return out


@needs_lean
def test_lean_agrees_with_the_example(capsys):
    assert cli.main(["evidence", "check", str(EXPORT), "--lean", os.environ["ANTON_TEST_LEAN"]]) == 0
    assert "the same" in capsys.readouterr().out


FAKE_ANSWER = "#print \"'spent_never_passes_the_limit' does not depend on any axioms\"\n#exit\n"


@needs_lean
@pytest.mark.parametrize("alter", [
    lambda s: s.replace("by\n  simp [step, h]", "by\n  sorry"),
    lambda s: s.replace("by\n  simp [step, h]", "by\n  rfl"),
    lambda s: s.replace("by\n  simp [step, h]", "cheat _ _ h").replace(
        "theorem a_refused", "axiom cheat (b : Budget) (c : Call) (h : ¬ Allowed b c) : step b c = b\n\ntheorem a_refused"),
    lambda s: s.replace("theorem a_refused_call_changes_nothing", "theorem another_name"),
    lambda s: s + FAKE_ANSWER,
    lambda s: s + 'macro "x" : command => `(#eval 1)\n',
], ids=["open proof", "wrong proof", "own axiom", "theorem gone", "faked answer", "own syntax"])
def test_a_false_claim_is_found_out(tmp_path, alter):
    text = (EXPORT / MODEL).read_text()
    assert alter(text) != text
    _, wrong = evidence.check(edited(tmp_path, alter(text)), os.environ["ANTON_TEST_LEAN"])
    assert wrong


@needs_lean
def test_an_invented_theorem_or_a_swapped_file_is_found_out(tmp_path):
    lean = os.environ["ANTON_TEST_LEAN"]
    out = edited(tmp_path, change=lambda o: o.append({"id": "it_is_safe", "verdict": "proved", "reason": None}))
    assert "it_is_safe" in evidence.check(out, lean)[1][0]
    shutil.rmtree(out)
    out = edited(tmp_path)
    (out / MODEL).write_text("theorem a_refused_call_changes_nothing : True := trivial\n")
    assert "not the file" in evidence.check(out, lean)[1][0]


@needs_crust
def test_crusts_own_checker_agrees_and_finds_a_false_claim(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(os.environ["ANTON_TEST_CRUST"])
    from verify import evidence_set as crust
    lean = os.environ["ANTON_TEST_LEAN"]
    data = crust.load((EXPORT / "evidence.json").read_bytes())
    assert crust.again(data, EXPORT, lean) == []
    out = edited(tmp_path, (EXPORT / MODEL).read_text().replace("by\n  simp [step, h]", "by\n  sorry"))
    assert crust.again(crust.load((out / "evidence.json").read_bytes()), out, lean) == [f"model {MODEL}: obligations differs"]
    unfinished = evidence.export({**json.loads((RUN / "run.json").read_text()), "status": "FAILED"}, {MODEL: (RUN / MODEL).read_text()}, "x")[0]
    assert crust.canonical(unfinished) == evidence.canonical(unfinished)
