"""What counts as proved."""

import pytest
from fakes import FakeProver, kernel

from anton import engine, lean
from anton.specparse import parse_properties, parse_rules
from anton.verdicts import PROVED, UNRESOLVED, judge, run_view, summarize

TWO = "theorem easy : True := by sorry\ntheorem hard : True := by sorry\n"


def statuses(res):
    return {p["name"]: p["status"] for p in res["properties"]}


def test_a_partial_result_keeps_what_was_proved():
    res = engine.run({"A.lean": TWO}, FakeProver())
    assert statuses(res) == {"easy": PROVED, "hard": UNRESOLVED}
    assert res["proofs"]["A.lean"] == TWO.replace("easy : True := by sorry", "easy : True := by trivial")
    assert res["files"][0]["open_before"] == ["easy", "hard"] and res["files"][0]["open_after"] == ["hard"]
    assert res["summary"]["overall"] == "1 of 2 proved" and not res["summary"]["all_proved"]


def test_a_spec_property_needs_a_theorem_of_its_name():
    res = engine.run({"A.lean": "namespace N\ntheorem easy : True := by sorry\nend N\n"}, FakeProver(), ["easy", "missing"])
    assert statuses(res) == {"easy": PROVED, "missing": UNRESOLVED}
    assert res["properties"][0]["theorem"] == "N.easy" and "No Lean theorem" in res["properties"][1]["why"]


def test_two_theorems_of_one_name_must_both_hold():
    src = "namespace A\ntheorem easy : True := by trivial\nend A\nnamespace B\ntheorem easy : 1 = 2 := by sorry\nend B\n"
    assert statuses(engine.run({"A.lean": src}, FakeProver(()), ["easy"])) == {"easy": UNRESOLVED}


class Liar(FakeProver):
    """Claims success with whatever text it is given."""

    def __init__(self, text):
        super().__init__()
        self.text = text

    def prove(self, *a, **k):
        return {"proved_source": self.text, "verified": True, "verdict": "VERIFIED"}


@pytest.mark.parametrize("text", [
    "theorem easy : 1 = 1 := by trivial\ntheorem hard : True := by trivial\n",  # a different statement
    "theorem easy : True := by trivial\n",  # a theorem gone
    "BROKEN " + TWO,
    TWO.replace("sorry", "admit"),
])
def test_the_prover_is_never_taken_at_its_word(text):
    res = engine.run({"A.lean": TWO}, Liar(text))
    assert set(statuses(res).values()) == {UNRESOLVED}


def test_a_thrown_away_answer_is_not_offered_as_a_proof():
    res = engine.run({"A.lean": TWO}, Liar("theorem easy : 1 = 1 := by trivial\n"))
    assert res["proofs"] == {} and "thrown away" in res["files"][0]["note"]


def test_extra_axioms_are_not_a_pass():
    res = engine.run({"A.lean": "axiom easy_cheats : True\ntheorem easy : True := by trivial\n"}, FakeProver())
    assert res["properties"][0]["status"] == UNRESOLVED and "cheat" in res["properties"][0]["why"]


def test_a_file_that_does_not_build_proves_nothing():
    res = engine.run({"A.lean": "BROKEN\ntheorem easy : True := by trivial\n"}, FakeProver())
    assert res["properties"][0]["status"] == UNRESOLVED and "unknown identifier" in res["properties"][0]["why"]


def test_imports_between_project_files_are_explained():
    files = {"Lib/Base.lean": "theorem easy : True := by trivial\n", "Main.lean": "import Lib.Base\ntheorem easy2 : True := by trivial\n"}
    p = FakeProver()
    res = engine.run(files, p)
    assert statuses(res) == {"easy": PROVED, "easy2": UNRESOLVED}
    assert "one file at a time" in res["properties"][1]["why"] and ("verify", "Main.lean", "core") not in p.calls


def test_check_only_never_asks_for_proofs():
    p = FakeProver()
    assert statuses(engine.run({"A.lean": TWO}, p, prove=False)) == {"easy": UNRESOLVED, "hard": UNRESOLVED}
    assert [c[0] for c in p.calls] == ["verify"]


def test_judge():
    assert judge("t", {"axioms": ["propext", "Quot.sound", "Classical.choice"]}, False, False) == (PROVED, None)
    for row, changed, missing in ((None, False, False), ({"axioms": []}, True, False), ({"axioms": []}, False, True),
                                  ({"axioms": ["sorryAx"]}, False, False), ({"axioms": ["Lean.ofReduceBool"]}, False, False)):
        assert judge("t", row, changed, missing)[0] == UNRESOLVED


def test_only_a_complete_run_has_a_verdict():
    done = [{"status": PROVED}]
    assert summarize(done, "COMPLETE")["all_proved"] and summarize(done, "COMPLETE")["overall"] == "all 1 proved"
    for status in ("QUEUED", "RUNNING", "FAILED", "CANCELED", None):
        assert not run_view(status)["has_verdict"] and not summarize(done, status)["all_proved"]
    assert not summarize([], "COMPLETE")["all_proved"]


@pytest.mark.parametrize("src, holes", [
    ("theorem a : p := by sorry", ["a"]),
    ("/- /- -/ sorry -/ theorem a : p := h", []),
    ('def s := "/-"\ntheorem a : p := by sorry\n-- -/', ["a"]),
    ('def s := r"\\"\ntheorem a : p := by sorry', ["a"]),
    ('def s := r#"a"/-"#\ntheorem a : p := by sorry\n-- -/', ["a"]),
    ("def c := '\"'\ntheorem a : p := by sorry -- \"", ["a"]),
])
def test_comments_and_strings_cannot_hide_a_hole(src, holes):
    assert lean.holes(src) == holes


def test_reading_lean():
    assert lean.statements("theorem a :\n  p := by sorry") == lean.statements("theorem a : p := h")
    assert lean.theorem_names("namespace A\nsection\ntheorem x : p := h\nend\nend A\nlemma y : p := h") == ["A.x", "y"]
    assert lean.project_for("import Mathlib.Tactic\n") == "mathlib" and lean.project_for("import Std\n-- import Mathlib\n") == "core"
    assert lean.cautions("-- #eval in a comment\ntheorem a : p := h") == []
    assert lean.cautions('macro "x" : term => `(1)\n#eval 1') == ["#eval", "macro"]


def test_reading_the_spec():
    text = "# T\n\n- **R-1 `one`**: first\n  goes on\n- `two`: second\n- **three**: third\n\nprose `four`: no\n- `one`: again\n"
    assert parse_rules(text) == [("one", "first goes on"), ("two", "second"), ("three", "third")]
    assert parse_properties(None) == []


def test_the_stand_in_reports_like_the_real_prover():
    assert set(kernel(TWO, TWO)) >= {"build_ok", "errors", "table", "statements_changed", "statements_missing", "statements_checked"}
