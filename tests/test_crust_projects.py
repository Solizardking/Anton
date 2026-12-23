"""Crust examples as projects: what the program declares is shown, and is never mistaken for something Anton proved."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from anton import lean
from anton.specparse import parse_properties
from anton_api import presets

ROOT = Path(__file__).resolve().parent.parent
IDS = [e["id"] for e in presets.crust()["examples"]]


@pytest.mark.parametrize("example", IDS)
def test_each_example_shows_its_rules_and_the_compiler(client, example):
    listed = client.get("/api/presets/crust").json()
    entry = next(e for e in listed["examples"] if e["id"] == example)
    b = client.post(f"/api/presets/crust/{example}/bundle").json()
    [program] = b["crust"]
    assert b["kind"] == "crust" and b["scan"]["clean"] and not b["approval"]["approved"]
    assert program["declared"]["rules"] == entry["rules"] and program["declared"]["compiler"] == listed["compiler"]
    text = client.get(f"/api/bundles/{b['id']}/file", params={"path": f"{example}.crust"}).json()["text"]
    assert hashlib.sha256(text.encode()).hexdigest() == entry["sha256"]
    for r in entry["rules"]:
        assert text.splitlines()[r["line"] - 1].strip().startswith(r["kind"] + " ")
    assert not {"status", "verdict"} & {k for r in entry["rules"] for k in r}


def test_only_the_example_with_a_model_can_start_a_run(client):
    b = client.post("/api/presets/crust/agent_budget/bundle").json()
    names = [r["name"] for r in b["approval"]["rules"]]
    model = client.get(f"/api/bundles/{b['id']}/file", params={"path": "proofs/AgentBudget.lean"}).json()["text"]
    assert set(names) == set(lean.theorem_names(model)) == set(parse_properties((presets.CRUST / "SPEC.md").read_text()))
    assert client.post(f"/api/bundles/{b['id']}/runs").status_code == 409  # not approved yet
    other = client.post("/api/presets/crust/escrow/bundle").json()
    assert other["lean_files"] == [] and other["approval"]["rules"] == []
    assert "no Lean" in client.post(f"/api/bundles/{other['id']}/runs").json()["detail"]


def test_a_changed_or_unknown_program_shows_no_rules(client):
    raw = (presets.CRUST / "escrow.crust").read_bytes()
    for data, known in ((raw, True), (raw + b"\n", False), (b"program mine;\n", False), (b"\xff\xfe", False)):
        b = client.post("/api/bundles/upload", files=[("files", ("a.crust", data))]).json()
        assert b["kind"] == "crust" and (b["crust"][0]["declared"] is not None) == known
    assert client.post("/api/presets/crust/nope/bundle").status_code == 404
    assert client.post("/api/presets/crust/..%2Fson_of_anton/bundle").status_code == 404
    assert client.post("/api/templates/solana/bundle").json()["crust"] == []


def test_the_model_is_the_one_in_the_evidence_example():
    assert (presets.CRUST / "AgentBudget.lean").read_bytes() == (ROOT / "examples/evidence/run/AgentBudget.lean").read_bytes()


@pytest.mark.skipif(not os.getenv("ANTON_TEST_CRUST"), reason="set ANTON_TEST_CRUST to a checkout of Crust at the commit in catalog.json")
def test_crusts_own_parser_still_says_the_same():
    code = ("import sys, json; from pathlib import Path; sys.path.insert(0, 'scripts'); import crust_examples as c; "
            "d, f = c.catalog(Path(sys.argv[1])); print(json.dumps([d, {k: v.decode() for k, v in f.items()}]))")
    out = subprocess.run([sys.executable, "-c", code, os.environ["ANTON_TEST_CRUST"]], cwd=ROOT, capture_output=True, text=True, check=True)
    data, files = json.loads(out.stdout)
    assert data == json.loads((presets.CRUST / "catalog.json").read_text())
    assert files == {name: (presets.CRUST / name).read_text() for name in files}
