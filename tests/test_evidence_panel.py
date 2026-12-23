"""Crust's checks beside Anton's proofs: two separate facts, and neither may lend the other a verdict."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import finish, start, upload
from test_crust_projects import IDS

from anton import evidence
from anton_api import presets

ROOT = Path(__file__).resolve().parent.parent
CHECKS = json.loads((presets.CRUST / "checks.json").read_text())


def see(client, bid):
    r = client.get(f"/api/bundles/{bid}/evidence")
    assert r.status_code == 200, r.text
    assert set(r.json()) == {"programs", "model"}  # no total and no overall verdict
    return r.json()


def verdicts(rows):
    return {o["id"]: o["verdict"] for r in rows for o in r["obligations"]}


def test_the_recorded_checks_are_about_the_examples_as_they_are():
    assert list(CHECKS) == IDS
    for e in presets.crust()["examples"]:
        row = CHECKS[e["id"]]
        assert row["kind"] == "executable" and row["source"]["sha256"] == e["sha256"] and row["artifact"]["sha256"]
        assert row["tool"]["compiler_sha256"] == presets.crust()["compiler"]["sha256"]


@pytest.mark.parametrize("example", IDS)
def test_a_program_has_crusts_result_and_the_model_has_none_yet(client, example):
    got = see(client, client.post(f"/api/presets/crust/{example}/bundle").json()["id"])
    assert [p["check"]["row"] for p in got["programs"]] == [CHECKS[example]]
    assert got["model"]["rows"] == [] and got["model"]["missing"]


def test_the_model_side_is_the_run_and_ends_with_an_edit(client):
    b = client.post("/api/presets/crust/agent_budget/bundle").json()
    client.post(f"/api/bundles/{b['id']}/approve", json={"hash": b["approval"]["hash"]})
    run = finish(client, start(client, b["id"]))
    got = see(client, b["id"])
    assert got["model"]["run_id"] == run["id"] and {r["kind"] for r in got["model"]["rows"]} == {"model"}
    assert verdicts(got["model"]["rows"]) == {p["name"]: "proved" if p["status"] == "PROVED" else "unresolved" for p in run["properties"]}
    [path] = b["lean_files"]
    text = client.get(f"/api/bundles/{b['id']}/file", params={"path": path}).json()["text"]
    client.put(f"/api/bundles/{b['id']}/lean", json={"path": path, "text": text + "\n-- edited\n"})
    after = see(client, b["id"])
    assert after["model"]["rows"] == [] and "changed after the last run" in after["model"]["missing"]
    assert after["programs"] == got["programs"]  # the program did not change
    client.put(f"/api/bundles/{b['id']}/lean", json={"path": path, "text": text})
    assert see(client, b["id"])["model"] == got["model"]


def test_a_new_file_ends_the_result_too(client):
    b = upload(client, {"Main.lean": "theorem easy : True := by sorry\n"})
    finish(client, start(client, b["id"]))
    got = see(client, b["id"])
    assert got["programs"] == [] and verdicts(got["model"]["rows"]) == {"easy": "proved"}  # judged with the new proof filled in
    client.put(f"/api/bundles/{b['id']}/lean", json={"path": "Other.lean", "text": "theorem hard : True := by sorry\n"})
    assert see(client, b["id"])["model"]["rows"] == []


def test_a_changed_program_loses_its_result(client):
    raw = (presets.CRUST / "escrow.crust").read_bytes()
    for data, known in ((raw, True), (raw + b"\n", False)):
        got = see(client, upload(client, {"a.crust": data.decode()})["id"])
        assert (got["programs"][0]["check"] is not None) == known


@pytest.mark.parametrize("status", ["QUEUED", "RUNNING", "FAILED", "CANCELED"])
def test_a_run_that_did_not_finish_proves_nothing(status):
    text = "theorem easy : True := trivial\n"
    run = {"status": status, "files": [{"file": "Main.lean", "sha256": evidence._sha(text), "lean": "Lean 4.36.0"}],
           "theorems": [{"file": "Main.lean", "name": "easy", "status": "PROVED", "axioms": []}]}
    assert verdicts(evidence.of_project(run, {}, {"Main.lean": text})) == {"easy": "unresolved"}
    assert verdicts(evidence.of_project({"status": status}, {}, {"Main.lean": text})) == {"easy": "not_run"}


def test_extra_axioms_are_not_proved():
    text = "theorem easy : True := trivial\n"
    run = {"status": "COMPLETE", "files": [{"file": "Main.lean", "sha256": evidence._sha(text), "lean": "Lean 4.36.0"}],
           "theorems": [{"file": "Main.lean", "name": "easy", "status": "PROVED", "axioms": ["cheat"]}]}
    assert verdicts(evidence.of_project(run, {}, {"Main.lean": text})) == {"easy": "unresolved"}


@pytest.mark.skipif(not os.getenv("ANTON_TEST_CRUST"), reason="set ANTON_TEST_CRUST to a checkout of Crust, with Z3 and Lean 4.36.0 installed")
@pytest.mark.parametrize("example", ["agent_budget", "key_vault"])
def test_crust_still_gets_the_same_result(example):
    code = "import sys, json; from pathlib import Path; sys.path.insert(0, 'scripts'); import crust_examples as c; print(json.dumps(c.check(Path(sys.argv[1]), sys.argv[2])))"
    python = os.getenv("ANTON_TEST_CRUST_PYTHON", sys.executable)
    out = subprocess.run([python, "-c", code, os.environ["ANTON_TEST_CRUST"], example], cwd=ROOT, capture_output=True, text=True, check=True)
    assert json.loads(out.stdout) == CHECKS[example]
