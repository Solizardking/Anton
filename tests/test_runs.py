"""Runs, from the API's side."""

import json

import pytest
from conftest import finish, make_vault, start, upload
from fakes import FakeProver, wait
from fastapi.testclient import TestClient

from anton.prover import ProverError
from anton_api.main import create_app

LEAN = "theorem easy : True := by sorry\ntheorem hard : True := by sorry\n"
SPEC = "- **R-1 `easy`**: it is easy\n- **R-2 `hard`**: it is hard\n"


def test_a_run_from_start_to_report(client):
    b = upload(client, {"proj/Main.lean": LEAN, "proj/SPEC.md": SPEC})
    r = client.post(f"/api/bundles/{b['id']}/runs")
    assert r.status_code == 409 and "approved" in r.json()["detail"]
    assert client.post(f"/api/bundles/{b['id']}/approve", json={"hash": b["approval"]["hash"]}).status_code == 200
    run = finish(client, start(client, b["id"]))
    assert run["status"] == "COMPLETE" and run["summary"]["overall"] == "1 of 2 proved" and run["applied"]
    assert {p["name"]: p["status"] for p in run["properties"]} == {"easy": "PROVED", "hard": "UNRESOLVED"}
    assert "owner" not in run and run["log"]
    # The proof is in the project, and the approval still stands because no statement changed.
    after = client.get(f"/api/bundles/{b['id']}").json()
    assert "trivial" in client.get(f"/api/bundles/{b['id']}/file", params={"path": "Main.lean"}).json()["text"]
    assert after["approval"]["approved"] and after["scan"]["clean"]
    assert "trivial" in client.get(f"/api/runs/{run['id']}/proofs").json()["proofs"]["Main.lean"]
    md = client.get(f"/api/runs/{run['id']}/report").json()["markdown"]
    assert "1 of 2 proved" in md and "| `hard` | UNRESOLVED |" in md and "not an audit" in md and "Nothing was charged" in md
    assert [x["id"] for x in client.get("/api/runs").json()["runs"]] == [run["id"]]


def test_the_vault_starts_with_a_theorem_for_every_rule(client):
    b = make_vault(client, extra_requirements=["The owner never changes."])
    run = finish(client, start(client, b["id"]))
    got = {p["name"]: p["status"] for p in run["properties"]}
    assert got.pop("extra_1") == "UNRESOLVED" and len(got) == 11 and set(got.values()) == {"PROVED"}


def test_without_a_spec_the_theorems_are_the_properties(client):
    b = upload(client, {"Main.lean": LEAN})
    assert [p["name"] for p in finish(client, start(client, b["id"]))["properties"]] == ["easy", "hard"]


def test_nothing_starts_without_lean_a_clean_scan_or_a_prover(client, prover):
    def refused(bid, code, words):
        r = client.post(f"/api/bundles/{bid}/runs")
        assert r.status_code == code and words in r.json()["detail"], r.text
    refused(upload(client, {"a.rs": "fn main() {}"})["id"], 409, "no Lean")
    leaky = upload(client, {"Main.lean": LEAN, "k.txt": "AKIA" + "ABCDEFGHIJKLMNOP"})
    assert not leaky["scan"]["clean"]
    refused(leaky["id"], 409, "secret scan")
    prover.ready = False
    refused(upload(client, {"Main.lean": LEAN})["id"], 503, "not set up")
    assert prover.calls == []


def test_any_edit_ends_the_approval(client):
    b = make_vault(client)
    bid, base = b["id"], f"/api/bundles/{b['id']}"
    lean = client.get(f"{base}/file", params={"path": "proofs/Vault.lean"}).json()["text"]
    for path, body in (("spec", {"text": b["spec"] + "\n- **R-99 `more`**: x\n"}), ("lean", {"path": "proofs/Vault.lean", "text": lean + "\n"})):
        assert client.post(f"{base}/approve").json()["approval"]["approved"]
        assert not client.put(f"{base}/{path}", json=body).json()["approval"]["approved"]
        assert client.post(f"/api/bundles/{bid}/runs").status_code == 409
    assert client.post(f"{base}/approve", json={"hash": b["approval"]["hash"]}).status_code == 409  # approving what is no longer there
    assert not client.post(f"{base}/draft-spec", json={"target": "evm"}).json()["approval"]["approved"]


def test_a_failed_prover_is_not_a_verdict(client, prover):
    prover.fail = ProverError("could not reach the prover", 503)
    run = finish(client, start(client, upload(client, {"Main.lean": LEAN})["id"]))
    assert run["status"] == "FAILED" and not run["run"]["has_verdict"] and "could not reach" in run["error"]
    md = client.get(f"/api/runs/{run['id']}/report").json()["markdown"]
    assert "no verdict" in md and "proved.**" not in md


def test_cancel(client, prover):
    prover.gate.clear()
    first, second = (start(client, upload(client, {"Main.lean": LEAN})["id"]) for _ in range(2))
    assert client.post(f"/api/bundles/{first['bundle_id']}/runs").status_code == 409  # one run per project at a time
    wait(lambda: client.get(f"/api/runs/{first['id']}").json()["status"] == "RUNNING" or None)
    assert client.post(f"/api/runs/{second['id']}/cancel").json()["status"] == "CANCELED"
    client.post(f"/api/runs/{first['id']}/cancel")
    assert finish(client, first)["status"] == "CANCELED"
    assert client.post(f"/api/runs/{first['id']}/cancel").status_code == 409


def test_a_change_during_a_run_is_not_overwritten(client, prover):
    prover.gate.clear()
    bid = upload(client, {"Main.lean": LEAN})["id"]
    run = start(client, bid)
    wait(lambda: prover.calls or None)
    mine = LEAN + "-- mine\n"
    client.put(f"/api/bundles/{bid}/lean", json={"path": "Main.lean", "text": mine})
    prover.gate.set()
    run = finish(client, run)
    assert run["status"] == "COMPLETE" and run["applied"] is False
    assert client.get(f"/api/bundles/{bid}/file", params={"path": "Main.lean"}).json()["text"] == mine


def test_a_change_before_a_run_starts_fails_it(client, prover):
    prover.gate.clear()
    start(client, upload(client, {"Main.lean": LEAN})["id"])
    bid = upload(client, {"Main.lean": LEAN})["id"]
    run = start(client, bid)
    client.put(f"/api/bundles/{bid}/lean", json={"path": "Main.lean", "text": LEAN + "\n"})
    prover.gate.set()
    run = finish(client, run)
    assert run["status"] == "FAILED" and "changed" in run["error"]


def test_a_restart_picks_the_run_up_again(settings, auth_token):
    slow = FakeProver()
    slow.gate.clear()
    head = {"Authorization": f"Bearer {auth_token}"}
    with TestClient(create_app(settings, slow), headers=head) as c:
        run = start(c, upload(c, {"Main.lean": LEAN})["id"])
        wait(lambda: slow.calls or None)
    with TestClient(create_app(settings, FakeProver()), headers=head) as c:
        done = finish(c, run)
        assert done["status"] == "COMPLETE" and done["summary"]["proved"] == 1


def test_stream(client):
    run = start(client, upload(client, {"Main.lean": LEAN})["id"])
    text = client.get(f"/api/runs/{run['id']}/stream").text
    events = [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: {") and "status" in line]
    assert events[-1]["status"] == "COMPLETE" and text.rstrip().endswith("event: done\ndata: {}")


@pytest.mark.parametrize("answer, builds", [("theorem easy : True := by sorry\ntheorem hard : True := by sorry", True), ("BROKEN\ntheorem easy : True := by sorry", False)])
def test_drafting_a_model(settings, auth_token, answer, builds):
    asked = []

    def complete(messages):
        asked.append(messages)
        return f"Here:\n```lean\n{answer}\n```"
    with TestClient(create_app(settings, FakeProver(), complete=complete), headers={"Authorization": f"Bearer {auth_token}"}) as c:
        b = upload(c, {"p/src/lib.rs": "pub fn f() {}", "p/SPEC.md": SPEC})
        run = finish(c, start(c, b["id"], "draft-lean"))
        assert run["status"] == "COMPLETE" and run["draft"]["builds"] is builds and len(asked) == (1 if builds else 2)
        assert ("no theorem named hard" in " ".join(run["draft"]["problems"])) is (not builds)
        assert "pub fn f" in asked[0][1]["content"]
        after = c.get(f"/api/bundles/{b['id']}").json()
        assert after["lean_files"] == ["proofs/Model.lean"] and not after["approval"]["approved"]  # a draft is never approved
        assert c.post(f"/api/bundles/{b['id']}/draft-lean").status_code == 409  # does not overwrite
        assert c.get(f"/api/runs/{run['id']}/report").status_code == 409


def test_drafting_needs_rules_and_a_key(client):
    assert client.post(f"/api/bundles/{upload(client, {'a.rs': 'x'})['id']}/draft-lean").status_code == 409
    assert client.post(f"/api/bundles/{upload(client, {'a.rs': 'x', 'SPEC.md': SPEC})['id']}/draft-lean").status_code == 503
