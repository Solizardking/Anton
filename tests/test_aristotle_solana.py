import tomllib
from pathlib import Path

from aristotle_solana import agent, codegen


def test_vault_generates_and_builds(tmp_path: Path):
    out = codegen.write_template(tmp_path / "risk_vault", codegen.VaultParams(extra_requirements=["X holds."]))
    assert (out / "src/lib.rs").exists()
    spec = (out / "SPEC.md").read_text()
    assert "R-1 `no_panic`" in spec and "R-12 `extra_1`" in spec
    manifest = tomllib.loads((out / "aristotle.toml").read_text())
    assert manifest["requested_properties"]["daily_cap_invariant"]["kind"] == "natural_language"
    ok, log = codegen.cargo_gate(out)
    assert ok, log


def test_fix_prompt_defaults_to_proposal():
    res = agent.RunResult("p", "COMPLETE", "", [{"name": "trade_cap", "status": "REFUTED"}])
    assert "without applying" in agent.fix_prompt(res)
    assert res.refuted and not res.unresolved
