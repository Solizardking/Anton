"""Templates, the preset, pricing, the command line and the smaller helpers."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from fakes import FakeProver

from anton import cli, codegen, lean, llm, pricing, specdraft
from anton.clef import ClefClient, ClefError
from anton.specparse import parse_properties
from anton_api.solanaos import eligible_for_recheck

ROOT = Path(__file__).parent.parent


def test_vault_rules_and_theorems_match(tmp_path):
    p = codegen.VaultParams(name="v", max_trade_lamports=7, max_daily_lamports=8, max_daily_loss_lamports=9, day_seconds=10)
    codegen.write_template(tmp_path, p)
    src = (tmp_path / "proofs/Vault.lean").read_text()
    names = {n.split(".")[-1] for n in lean.theorem_names(src)}
    assert set(parse_properties((tmp_path / "SPEC.md").read_text())) <= names and lean.holes(src) == []
    for line in ("def MAX_TRADE : Nat := 7", "def MAX_DAILY : Nat := 8", "def MAX_DAILY_LOSS : Nat := 9", "def DAY_SECONDS : Int := 10"):
        assert line in src


def test_the_example_is_what_the_template_writes(tmp_path):
    codegen.write_template(tmp_path / "risk_vault", codegen.VaultParams())
    for f in (tmp_path / "risk_vault").rglob("*"):
        if f.is_file():
            assert (ROOT / "examples" / f.relative_to(tmp_path)).read_text() == f.read_text(), f.name


@pytest.mark.parametrize("name", ["risk_vault", "risk_gate"])
def test_every_example_rule_has_a_theorem(name):
    d = ROOT / "examples" / name
    names = {n.split(".")[-1] for f in d.rglob("*.lean") for n in lean.theorem_names(f.read_text())}
    assert set(parse_properties((d / "SPEC.md").read_text())) <= names


@pytest.mark.skipif(not os.environ.get("ANTON_TEST_LEAN"), reason="set ANTON_TEST_LEAN to a Lean 4.36.0 binary")
@pytest.mark.parametrize("path", sorted((ROOT / "examples").rglob("*.lean")), ids=lambda p: p.stem)
def test_the_example_proofs_hold_in_lean(path, tmp_path):
    src = path.read_text()
    f = tmp_path / path.name
    f.write_text(src + "\n" + "\n".join(f"#print axioms {n}" for n in lean.theorem_names(src)) + "\n")
    r = subprocess.run([os.environ["ANTON_TEST_LEAN"], str(f)], capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout
    assert "sorryAx" not in r.stdout and r.stdout.count("axioms") == len(lean.theorem_names(src))


@pytest.mark.skipif(not shutil.which("cargo"), reason="needs cargo")
def test_the_vault_crate_builds_and_passes_its_tests(tmp_path):
    codegen.write_template(tmp_path / "v", codegen.VaultParams(name="v"))
    ok, log = codegen.cargo_gate(tmp_path / "v")
    assert ok, log


def test_templates_and_drafts(client):
    for target, count in (("evm", 10), ("solana", 10), ("rust", 5), ("lean", 3)):
        b = client.post(f"/api/templates/{target}/bundle").json()
        assert len(b["approval"]["rules"]) == count and "DRAFT" in b["spec"] and not b["approval"]["approved"]
        assert [f["path"] for f in b["files"]] == ["SPEC.md"]
    assert client.post("/api/templates/nope/bundle").status_code == 422
    assert specdraft.draft_spec("x", "solidity", [])["target"] == "evm"


def test_son_of_anton_preset(client):
    m = client.get("/api/presets/son-of-anton").json()
    assert m["target"]["commit"] == "6739080" and len(m["properties"]) == 10 and "moves no funds" in m["findings"][0]
    b = client.post("/api/presets/son-of-anton/bundle").json()
    assert b["kind"] == "rust" and b["scan"]["clean"] and not b["approval"]["approved"]
    assert [r["name"] for r in b["approval"]["rules"]] == m["properties"]


def test_pricing(client):
    est = pricing.estimate("evm", 10, "small")
    assert (est["stages"]["spec_drafting"]["acu_low"], est["stages"]["spec_drafting"]["acu_high"]) == (25, 50)
    assert (est["stages"]["proof_search"]["usd_low"], est["stages"]["proof_search"]["usd_high"]) == (100, 200)
    r = client.post("/api/pricing/estimate", json={"target": "evm", "property_count": 10, "already_proved": 3}).json()
    assert r["stages"]["proof_search"]["acu_low"] == 350
    assert pricing.estimate("lean", 2, already_proved=9)["stages"]["proof_search"]["acu_high"] == 0
    info = client.get("/api/pricing").json()
    assert info["settlement"]["live"] is False and len(info["templates"]["evm"]["properties"]) == 10
    assert not [p for p in client.get("/api/openapi.json").json()["paths"] if any(w in p for w in ("pay", "charge", "credit", "purchase"))]


def test_cli(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli.prover_mod, "ProverClient", FakeProver)
    f = tmp_path / "Main.lean"
    f.write_text("theorem easy : True := by sorry\ntheorem hard : True := by sorry\n")
    assert cli.main(["check", str(tmp_path)]) == 1 and "sorry" in f.read_text()
    assert cli.main(["prove", str(tmp_path)]) == 1 and "easy : True := by trivial" in f.read_text()
    assert "1 of 2 proved" in capsys.readouterr().out
    f.write_text("theorem easy : True := by sorry\n")
    assert cli.main(["prove", str(f)]) == 0
    (tmp_path / "empty").mkdir()
    assert cli.main(["prove", str(tmp_path / "empty")]) == 2


def test_a_key_only_goes_to_its_own_service():
    assert [p.name for p in llm.select_providers({"OPENROUTER_API_KEY": "o"})] == ["openrouter"]
    both = llm.select_providers({"OPENROUTER_API_KEY": "o", "GATEWAY_API_KEY": "g"})
    assert [(p.name, p.api_key) for p in both] == [("gateway", "g"), ("openrouter", "o")]
    with pytest.raises(llm.NoKeyConfigured):
        llm.chat_completion([], "m", env={})


def test_llm_falls_back(monkeypatch):
    class Reply:
        def __init__(self, text):
            self.text = text

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, *a):
            return json.dumps({"choices": [{"message": {"content": self.text}}]}).encode()
    seen = []

    def opener(req, timeout):
        seen.append((req.full_url, json.loads(req.data)["model"]))
        if "gateway" in req.full_url:
            raise OSError("down")
        return Reply("hi")
    assert llm.chat_completion([], "claude-opus-5-5", env={"GATEWAY_API_KEY": "g", "OPENROUTER_API_KEY": "o"}, opener=opener) == "hi"
    assert "openrouter.ai" in seen[1][0] and "/" in seen[1][1]


def test_clef_is_off_unless_named(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "o")
    assert ClefClient.from_env() is None
    monkeypatch.setenv("CLAWD_CLEF_MODEL", "some/model")
    assert ClefClient.from_env().model == "some/model"
    monkeypatch.setattr("anton.clef.llm.chat_completion", lambda *a, **k: '{"choice": "run_again", "confidence": 2, "rationale": "r"}')
    assert ClefClient("m").next_step(1, [{"name": "a"}])["choice"] == "run_again"
    monkeypatch.setattr("anton.clef.llm.chat_completion", lambda *a, **k: '{"choice": "ship it"}')
    with pytest.raises(ClefError):
        ClefClient("m").next_step(1, [{"name": "a"}])


def test_solanaos_eligibility():
    run = {"kind": "prove", "status": "COMPLETE", "properties": [{"name": "a", "status": "PROVED"}, {"name": "b", "status": "PROVED"}]}
    assert eligible_for_recheck(run, ["a", "b"])
    for bad_run, required in ((run, []), (run, ["a"]), (run, ["a", "a"]), (run, ["a", "c"]), ({**run, "status": "FAILED"}, ["a", "b"]),
                              ({**run, "kind": "draft"}, ["a", "b"]), ({**run, "properties": [{"name": "a", "status": "UNRESOLVED"}]}, ["a"]), (None, ["a"])):
        assert not eligible_for_recheck(bad_run, required)


def test_nothing_is_left_of_the_old_vendor():
    old = ("aris" + "totle", "harm" + "onic")
    listed = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True).stdout.split("\n")
    hits = [f for f in listed if f and (ROOT / f).is_file() and
            any(w in f.lower() or w in (ROOT / f).read_text(errors="ignore").lower().replace(old[0] + "_data", "") for w in old)]  # the Fly volume's name
    assert hits == []
