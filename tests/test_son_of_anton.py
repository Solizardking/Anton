"""Son of Anton: spec-approval gate, per-property budgets, ACU pricing,
prover-first savings, and Phase 2 local re-verification."""

from conftest import make_vault, submit_payload

from aristotle_api import recheck as recheck_mod
from aristotle_api.spec import parse_spec_properties, spec_hash
from aristotle_solana import pricing


# ---------------------------------------------------------------- spec parsing

def test_parse_codegen_spec_shape():
    spec = "# Verify\n\n- **R-1 `no_panic`**: x\n- **R-2 `conservation`**: y\nprose `ignored`: z\n"
    assert parse_spec_properties(spec) == ["no_panic", "conservation"]
    assert spec_hash(spec, ["no_panic"]) != spec_hash(spec + " ", ["no_panic"])


def _codegen_unapproved(client):
    r = client.post("/api/codegen", json={"run_cargo": False})
    assert r.status_code == 200, r.text
    return r.json()


def test_submit_prepare_blocked_until_spec_approved(client):
    b = _codegen_unapproved(client)
    st = client.get(f"/api/bundles/{b['id']}/spec-approval").json()
    assert st["spec_present"] and not st["approved"] and len(st["properties"]) >= 5
    r = client.post("/api/runs/submit/prepare", json=submit_payload(b["id"]))
    assert r.status_code == 409 and "spec approval required" in r.json()["detail"]
    assert client.gw.calls["submit"] == 0
    ra = client.post(f"/api/bundles/{b['id']}/spec/approve")
    assert ra.status_code == 200 and ra.json()["approved"]
    assert ra.json()["approval"]["approver"]  # principal id or "operator"
    assert client.post("/api/runs/submit/prepare", json=submit_payload(b["id"])).status_code == 200


def test_spec_edit_invalidates_approval(client):
    b = make_vault(client)  # fixture approves
    assert client.get(f"/api/bundles/{b['id']}/spec-approval").json()["approved"]
    assert client.put(f"/api/bundles/{b['id']}/spec", json={"text": b["spec"] + "\n- **R-99 `extra_prop`**: more\n"}).status_code == 200
    st = client.get(f"/api/bundles/{b['id']}/spec-approval").json()
    assert not st["approved"] and "stale" in st["reason"]
    assert client.post("/api/runs/submit/prepare", json=submit_payload(b["id"])).status_code == 409


def test_spec_hash_bound_into_confirmation_token(client):
    b = make_vault(client)
    p = submit_payload(b["id"])
    prep = client.post("/api/runs/submit/prepare", json=p).json()
    assert prep["summary"]["spec_approval"]["spec_hash"]
    # Re-approving an edited spec changes the hash -> old token no longer matches.
    client.put(f"/api/bundles/{b['id']}/spec", json={"text": b["spec"] + "\n- **R-99 `extra_prop`**: more\n"})
    client.post(f"/api/bundles/{b['id']}/spec/approve")
    r = client.post("/api/runs/submit", json={**p, "confirmation_token": prep["confirmation_token"]})
    assert r.status_code == 409
    assert client.gw.calls["submit"] == 0


# ---------------------------------------------------------------- per-property budgets

def test_property_budgets_validation(client):
    b = make_vault(client)
    props = client.get(f"/api/bundles/{b['id']}/spec-approval").json()["properties"]
    ok = submit_payload(b["id"], cap_credits=10, property_budgets={props[0]: 4, props[1]: {"credits": 5, "acus": 25}})
    prep = client.post("/api/runs/submit/prepare", json=ok)
    assert prep.status_code == 200, prep.text
    assert prep.json()["summary"]["property_budgets"][props[0]]["credits"] == 4.0
    unknown = submit_payload(b["id"], property_budgets={"nope": 1})
    assert client.post("/api/runs/submit/prepare", json=unknown).status_code == 400
    over = submit_payload(b["id"], cap_credits=10, property_budgets={props[0]: 7, props[1]: 7})
    r = client.post("/api/runs/submit/prepare", json=over)
    assert r.status_code == 400 and "exceeds" in r.json()["detail"]
    assert client.gw.calls["submit"] == 0


# ---------------------------------------------------------------- pricing

def test_pricing_anchors():
    est = pricing.estimate("evm", 10, "small")
    assert (est["stages"]["spec_drafting"]["acu_low"], est["stages"]["spec_drafting"]["acu_high"]) == (25.0, 50.0)
    assert (est["stages"]["proof_search"]["acu_low"], est["stages"]["proof_search"]["acu_high"]) == (500.0, 1000.0)
    assert est["stages"]["spec_drafting"]["usd_low"] == 5.0 and est["stages"]["proof_search"]["usd_high"] == 200.0
    assert est["settlement"]["rail"] == "x402" and "Solana" in est["settlement"]["chain"]
    for target in ("solana", "rust"):
        e2 = pricing.estimate(target, 10, "small")
        assert e2["stages"]["proof_search"]["acu_low"] == 500.0
    lean = pricing.estimate("lean", 10, "small")  # estimate, prover-first rate
    assert lean["stages"]["proof_search"]["acu_high"] < est["stages"]["proof_search"]["acu_high"]


def test_pricing_endpoints_and_templates(client):
    info = client.get("/api/pricing").json()
    assert info["acu_usd"] == 0.20 and set(info["targets"]) == {"solana", "evm", "rust", "lean"}
    erc20 = client.get("/api/templates/evm").json()
    assert len(erc20["properties"]) == 10
    r = client.post("/api/pricing/estimate", json={"target_chain": "evm", "property_count": 10,
                                                   "project_size": "small",
                                                   "property_names": [p["name"] for p in erc20["properties"]],
                                                   "prover_closed": 3})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["estimate"]["stages"]["proof_search"]["acu_low"] == 500.0
    assert body["per_property_budgets"][erc20["properties"][0]["name"]]["acu_low"] == 50.0
    assert body["prover_first_savings"]["acus_avoided"]["acu_low"] == 150.0
    assert body["prover_first_savings"]["net_proof_search_acu"]["acu_low"] == 350.0


def test_prover_first_savings_in_prepare_summary(client):
    b = make_vault(client)
    prep = client.post("/api/runs/submit/prepare", json=submit_payload(b["id"])).json()
    s = prep["summary"]
    assert s["pricing_estimate"]["acu_usd"] == 0.20
    assert s["prover_first_savings"]["metered_total_cap_acu"] == s["pricing_estimate"]["total"]["acu_high"]


def test_draft_spec_is_never_auto_approved(client):
    b = _codegen_unapproved(client)
    r = client.post(f"/api/bundles/{b['id']}/draft-spec", json={"target_chain": "evm"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["approved"] is False and not body["spec_approval"]["approved"]
    assert "total_supply_conservation" in body["properties"]
    assert client.post("/api/runs/submit/prepare", json=submit_payload(b["id"])).status_code == 409


# ---------------------------------------------------------------- recheck

PROPS = [{"name": "t1", "status": "PROVED"}, {"name": "t2", "status": "UNRESOLVED"}]
GOOD = {"A.lean": "theorem t1 : True := trivial\n"}


def _runner_ok(cmd, cwd):
    if "RecheckAudit" in " ".join(cmd):
        return 0, "'t1' depends on axioms: [propext, Classical.choice, Quot.sound]", ""
    return 0, "", ""


def _runner_fail(cmd, cwd):
    return 1, "", "kernel error"


def test_recheck_confirms_proved_only():
    rep = recheck_mod.recheck_files(GOOD, PROPS, runner=_runner_ok, which=lambda _: "/fake/lean")
    assert rep["status"] == "confirmed" and rep["kernel_check"]["ok"]
    assert rep["axiom_audit"]["available"] and rep["nonstandard_axioms"] == {}
    by = {p["name"]: p for p in rep["per_property"]}
    assert by["t1"]["recheck"] == "confirmed"
    assert by["t2"]["recheck"] == "not_checked"  # never upgraded


def test_recheck_flags_kernel_failure_and_holes():
    rep = recheck_mod.recheck_files(GOOD, PROPS, runner=_runner_fail, which=lambda _: "/fake/lean")
    assert rep["status"] == "flagged"
    holed = {"A.lean": "theorem t1 : True := by sorry\n"}
    rep2 = recheck_mod.recheck_files(holed, PROPS, runner=_runner_ok, which=lambda _: "/fake/lean")
    assert rep2["status"] == "flagged" and rep2["holes"]


def test_recheck_unavailable_without_binary_or_sources():
    rep = recheck_mod.recheck_files(GOOD, PROPS, runner=_runner_ok, which=lambda _: None)
    assert rep["status"] == "unavailable"
    assert {p["name"]: p["recheck"] for p in rep["per_property"]}["t1"] == "unavailable"
    rep2 = recheck_mod.recheck_files({}, PROPS, runner=_runner_ok, which=lambda _: "/fake/lean")
    assert rep2["status"] == "unavailable"


def test_reverify_endpoint_stores_report_on_record(client):
    b = make_vault(client)
    p = submit_payload(b["id"])
    prep = client.post("/api/runs/submit/prepare", json=p).json()
    pid = client.post("/api/runs/submit", json={**p, "confirmation_token": prep["confirmation_token"]}).json()["project_id"]
    r = client.post(f"/api/projects/{pid}/reverify")
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["project_id"] == pid and rep["status"] in ("confirmed", "flagged", "unavailable")
    assert "never upgrades" in rep["law"]
    recs = client.get("/api/runs/records").json()["records"]
    assert any(rec.get("recheck") for rec in recs)
    d = client.get(f"/api/projects/{pid}").json()
    assert d["recheck"] is not None


def test_reverify_mock_seed_project(client):
    r = client.post("/api/projects/mock-vault-complete/reverify")
    assert r.status_code == 200, r.text
    rep = r.json()
    assert "proofs/Vault.lean" in rep["files"]
    by = {p["name"]: p for p in rep["per_property"]}
    assert by["error_is_noop"]["recheck"] == "not_checked"  # REFUTED is never upgraded
