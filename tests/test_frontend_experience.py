"""Son of Anton front-end experience support: template starter bundles and
metered report generation (own-prover lane completable without Harmonic)."""

from __future__ import annotations

from tests.conftest import make_vault, submit_payload


def test_template_bundle_is_spec_first_and_unapproved(client):
    r = client.post("/api/templates/solana/bundle", json={"name": "son-of-anton-vault-program"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["template_target"] == "solana"
    paths = {f["path"] for f in b["files"]}
    assert {"SPEC.md", "PROMPT.txt", "TARGET.md"} <= paths
    # Starter is honest: TARGET.md says no source code is included yet.
    assert b["spec"] and "DRAFT" in b["spec"]
    approval = client.get(f"/api/bundles/{b['id']}/spec-approval").json()
    assert approval["spec_present"] and approval["approved"] is False
    assert "conservation" in approval["properties"]  # solana vault template
    assert len(approval["properties"]) == 10


def test_template_bundle_unknown_target_404(client):
    r = client.post("/api/templates/nope/bundle", json={})
    assert r.status_code == 404


def test_erc20_template_bundle_has_10_properties(client):
    b = client.post("/api/templates/evm/bundle", json={}).json()
    approval = client.get(f"/api/bundles/{b['id']}/spec-approval").json()
    assert len(approval["properties"]) == 10
    assert "total_supply_conservation" in approval["properties"]


def test_bundle_report_metered_and_stored(client):
    b = make_vault(client)
    r = client.post(f"/api/bundles/{b['id']}/report")
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["metering"]["stage"] == "report_generation"
    assert rep["metering"]["acu_low"] > 0 and rep["metering"]["acu_usd"] == 0.20
    assert "only PROVED is a pass" in rep["markdown"]
    assert "USDC on Solana" in rep["markdown"]
    # Stored on the bundle: the view carries it for the results step.
    view = client.get(f"/api/bundles/{b['id']}").json()
    assert view.get("report", {}).get("markdown") == rep["markdown"]


def test_son_of_anton_preset_meta_is_honest(client):
    r = client.get("/api/presets/son-of-anton")
    assert r.status_code == 200, r.text
    m = r.json()
    assert m["assessment"] == "verify with conditions"
    assert m["target"]["commit"] == "6739080" and m["target"]["lines"] == 219
    # Assessment property list: P0,P1,P1b,P2,P3,P4,P6,P7,P8,P9 — and NOT P5/P10.
    assert m["properties"] == ["no_panic_checked_arithmetic", "accounting_conservation",
                               "lamport_conservation", "trade_gating", "nonce_monotonicity",
                               "management_gating", "registry_integrity", "deposit_binding",
                               "pda_seed_integrity", "honest_user_progress"]
    assert {e["id"] for e in m["excluded_properties"]} == {"P5", "P10"}
    assert m["estimate_acu"]["low"] == 400 and m["estimate_acu"]["high"] == 900
    assert any("moves NO funds" in h for h in m["headline"])


def test_son_of_anton_preset_bundle_loads_real_source(client):
    r = client.post("/api/presets/son-of-anton/bundle")
    assert r.status_code == 200, r.text
    b = r.json()
    paths = {f["path"] for f in b["files"]}
    assert "programs/son_of_anton_program/src/lib.rs" in paths
    assert "PRESET.md" in paths
    approval = client.get(f"/api/bundles/{b['id']}/spec-approval").json()
    assert len(approval["properties"]) == 10 and approval["approved"] is False


def test_project_report_from_mock_run(client):
    b = make_vault(client)
    prep = client.post("/api/runs/submit/prepare", json=submit_payload(b["id"])).json()
    sub = client.post("/api/runs/submit", json={**submit_payload(b["id"]),
                                                "confirmation_token": prep["confirmation_token"]})
    assert sub.status_code == 200, sub.text
    pid = sub.json()["project_id"]
    r = client.post(f"/api/projects/{pid}/report")
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["metering"]["stage"] == "report_generation"
    # A mock run must never read as a verification of the user's code.
    assert "SIMULATED" in rep["markdown"].splitlines()[0]
    assert "Nothing in this report was verified" in rep["markdown"]
    assert rep["simulated"] and "all properties PROVED" not in rep["markdown"]
    # Stored on the run record.
    recs = client.get("/api/runs/records").json()["records"]
    mine = [x for x in recs if x.get("project_id") == pid]
    assert mine and mine[0].get("report", {}).get("markdown") == rep["markdown"]
