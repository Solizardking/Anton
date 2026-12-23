"""ACU metering and pricing for formal-verification work.

ACU (Aristotle Compute Unit) is our *metering unit only* — it is not a token,
has no mint, and is never issued on-chain. 1 ACU = $0.20 USD flat.

Work is metered in three stages: ``spec_drafting``, ``proof_search`` and
``report_generation``. Charges are *settled* on SVM — Solana — via x402 in
USDC on Solana (see specs/SOLANA-EVM-VERIFYING-SPEC.md). This module only
estimates and records metering; it never signs, never moves funds.

Calibration anchors (given by the dev, 2026-12-05, verbatim):
  * "developing specs for a small project runs 25–50 ACUs ($5–10)"
  * "proving 10 safety properties on a sample ERC20 runs 500–1,000 ACUs
    ($100–200)"

Cheaper-always rule: our own prover (DeepSeek-Prover-V2-7B) runs first, and
any lemma/property it closes is NOT billed at the external proof-search
rate. The final metered total is capped at the pre-approved estimate cap.
"""

from __future__ import annotations

ACU_USD = 0.20
STAGES = ("spec_drafting", "proof_search", "report_generation")
CHAINS = ("solana", "evm", "rust", "lean")  # target matrix: Solana, EVM, Rust, Lean
TARGETS = CHAINS
SIZES = ("small", "medium", "large")

# Spec drafting ACU range by project size. "small" is the dev's anchor;
# medium/large are linear extrapolations of it, labelled as such in the spec.
SPEC_DRAFTING_ACU = {"small": (25.0, 50.0), "medium": (75.0, 150.0), "large": (200.0, 400.0)}
# Proof search: the ERC20 anchor is 500–1000 ACUs for 10 properties at size
# "small", i.e. 50–100 ACUs per property, scaled by project size.
PROOF_PER_PROPERTY_ACU = {"small": (50.0, 100.0), "medium": (75.0, 150.0), "large": (125.0, 250.0)}
# Lean targets are prover-first native (our own DeepSeek prover is the primary
# engine, Lean kernel the checker), so external proof search is estimated at
# half the anchor rate. This is an ESTIMATE, not a measured price.
PROOF_PER_PROPERTY_ACU_LEAN = {"small": (25.0, 50.0), "medium": (40.0, 75.0), "large": (65.0, 125.0)}
# Report generation: flat base + per-property.
REPORT_BASE_ACU = (5.0, 10.0)
REPORT_PER_PROPERTY_ACU = (1.0, 2.0)

SETTLEMENT = {
    "rail": "x402",
    "chain": "Solana (SVM)",
    "currency": "USDC on Solana",
    "metering_unit": "ACU (metering unit only, not a token; no mint)",
    "acu_usd": ACU_USD,
}


def _rng(pair) -> dict:
    lo, hi = float(pair[0]), float(pair[1])
    return {"acu_low": lo, "acu_high": hi, "usd_low": round(lo * ACU_USD, 2), "usd_high": round(hi * ACU_USD, 2)}


def estimate(target_chain: str = "solana", property_count: int = 10, project_size: str = "small",
             stages: list[str] | None = None, target_type: str | None = None) -> dict:
    """ACU/USD range estimate, broken down by stage.

    Anchors: (evm, 10 properties, small) -> spec_drafting 25–50 ACUs and
    proof_search 500–1,000 ACUs, exactly as calibrated. Solana and Rust use
    the same per-property anchor rate; Lean uses the prover-first rate above.
    All figures are estimates, not measured prices.
    """
    chain = (target_type or target_chain or "solana").lower()
    if chain not in CHAINS:
        raise ValueError(f"target_chain/target_type must be one of {CHAINS}")
    size = (project_size or "small").lower()
    if size not in SIZES:
        raise ValueError(f"project_size must be one of {SIZES}")
    n = int(property_count)
    if n < 0:
        raise ValueError("property_count must be >= 0")
    wanted = [s for s in (stages or list(STAGES)) if s in STAGES]
    per_prop = (PROOF_PER_PROPERTY_ACU_LEAN if chain == "lean" else PROOF_PER_PROPERTY_ACU)[size]
    breakdown = {}
    if "spec_drafting" in wanted:
        breakdown["spec_drafting"] = _rng(SPEC_DRAFTING_ACU[size])
    if "proof_search" in wanted:
        breakdown["proof_search"] = _rng((per_prop[0] * n, per_prop[1] * n))
    if "report_generation" in wanted:
        breakdown["report_generation"] = _rng((REPORT_BASE_ACU[0] + REPORT_PER_PROPERTY_ACU[0] * n,
                                                REPORT_BASE_ACU[1] + REPORT_PER_PROPERTY_ACU[1] * n))
    total = {"acu_low": sum(b["acu_low"] for b in breakdown.values()),
             "acu_high": sum(b["acu_high"] for b in breakdown.values())}
    total["usd_low"] = round(total["acu_low"] * ACU_USD, 2)
    total["usd_high"] = round(total["acu_high"] * ACU_USD, 2)
    return {"target_chain": chain, "target_type": chain, "project_size": size, "property_count": n, "acu_usd": ACU_USD,
            "stages": breakdown, "total": total, "settlement": SETTLEMENT,
            "per_property_proof_search_acu": {"acu_low": per_prop[0], "acu_high": per_prop[1]}}


def per_property_budgets(est: dict, property_names: list[str]) -> dict[str, dict]:
    """Derive a per-property proof-search budget (ACUs + USD) from an estimate."""
    pp = est["per_property_proof_search_acu"]
    return {name: {"acu_low": pp["acu_low"], "acu_high": pp["acu_high"],
                   "usd_low": round(pp["acu_low"] * ACU_USD, 2), "usd_high": round(pp["acu_high"] * ACU_USD, 2)}
            for name in property_names}


def prover_first_savings(est: dict, closed_count: int, project_size: str = "small", target_type: str = "solana") -> dict:
    """Cheaper-always accounting: items our own prover closed are not billed
    at the external proof-search rate. Returns ACUs avoided and the net
    (capped) proof-search range. The metered total never exceeds the
    pre-approved estimate cap (the original estimate's total high)."""
    per_prop = (PROOF_PER_PROPERTY_ACU_LEAN if target_type == "lean" else PROOF_PER_PROPERTY_ACU)[project_size]
    avoided = {"acu_low": per_prop[0] * closed_count, "acu_high": per_prop[1] * closed_count}
    avoided["usd_low"] = round(avoided["acu_low"] * ACU_USD, 2)
    avoided["usd_high"] = round(avoided["acu_high"] * ACU_USD, 2)
    proof = est["stages"].get("proof_search", {"acu_low": 0.0, "acu_high": 0.0})
    net_proof = {"acu_low": max(0.0, proof["acu_low"] - avoided["acu_low"]),
                 "acu_high": max(0.0, proof["acu_high"] - avoided["acu_high"])}
    return {"closed_by_own_prover": closed_count, "acus_avoided": avoided,
            "net_proof_search_acu": net_proof,
            "metered_total_cap_acu": est["total"]["acu_high"],
            "rule": "lemmas/properties closed by our own prover are not billed at the external "
                    "proof-search rate; the final metered total is capped at the pre-approved estimate cap"}


# ---------------------------------------------------------------- templates

def _props(rows):
    return [{"name": n, "category": c, "statement": s} for n, c, s in rows]


# Sample ERC20: exactly 10 safety properties (the pricing calibration target).
ERC20_PROPERTIES = _props([
    ("total_supply_conservation", "conservation",
     "totalSupply always equals the sum of all account balances; transfers, mints and burns preserve or explicitly adjust it."),
    ("transfer_balance_gating", "gating",
     "transfer/transferFrom revert when the sender's (or allowance spender's) amount exceeds the available balance or allowance; no balance goes negative."),
    ("no_unauthorized_mint", "authority",
     "Only the designated minter/owner can increase totalSupply; every other caller reverts and changes nothing."),
    ("no_unauthorized_burn", "authority",
     "burn decreases only the caller's own balance (or an allowance-approved amount); no caller can burn another account's tokens without allowance."),
    ("allowance_accounting", "conservation",
     "transferFrom decreases the spender's allowance by exactly the amount transferred, except an infinite (type(uint256).max) allowance which is unchanged, per the token's stated convention."),
    ("transfer_exact_amounts", "conservation",
     "A successful transfer debits the sender by exactly `amount` and credits the recipient by exactly `amount` (zero fee unless a fee is a stated contract)."),
    ("no_overflow_underflow", "no-overflow",
     "No arithmetic in any public function overflows or underflows for any inputs and any reachable state (checked arithmetic / Solidity >=0.8 semantics)."),
    ("zero_address_guard", "gating",
     "Transfers and mints to the zero address revert, and approvals to the zero address revert, as stated in the spec."),
    ("error_is_noop", "gating",
     "When any public function reverts, all token state (balances, allowances, totalSupply) is identical to before the call."),
    ("pause_gating", "gating",
     "While paused (if a pause exists), transfers, mints and burns revert and change nothing; unpausing is restricted to the stated authority. If no pause exists, this property is recorded as not applicable in the spec, never silently dropped."),
])

# Solana vault/token example (Anchor/Pinocchio Rust core, SVM).
SOLANA_VAULT_PROPERTIES = _props([
    ("no_panic_no_overflow", "no-overflow",
     "No public function panics or overflows for any inputs and any reachable state (release profile overflow-checks = true)."),
    ("conservation", "conservation",
     "Vault balance changes only by +amount on deposit, -amount on withdraw/spend, +proceeds on settle; no other path changes it."),
    ("withdraw_gating", "gating",
     "withdraw succeeds only for the owner and only for amount <= balance; otherwise it errors and changes nothing."),
    ("spend_caps", "gating",
     "agent_spend errors and changes nothing when amount exceeds the per-trade cap or would exceed the daily cap."),
    ("agent_authority", "authority",
     "agent_spend/agent_settle error and change nothing unless the signer is the designated agent."),
    ("owner_authority", "authority",
     "withdraw/set_paused/reset_breaker error and change nothing unless the signer is the owner."),
    ("error_is_noop", "gating",
     "For every public method, when it returns Err the state is identical to before the call."),
    ("breaker_progress", "progress",
     "After recorded daily losses reach the stated threshold the breaker trips, later spends error until the owner resets it, and the owner can always withdraw up to balance (progress/exit)."),
    ("window_monotone", "progress",
     "The day window never moves backwards; a call with now < day_start errors and changes nothing (Clock sysvar is a stated assumption)."),
    ("pda_cpi_boundary", "authority",
     "Only the stated PDA (seeds stated in the spec) can authorise the CPI transfer of exactly the approved amount; CPI-called programs are assumed, not verified (stated contract)."),
])

# Generic Rust core (non-Solana-specific Rust code).
RUST_PROPERTIES = _props([
    ("no_panic_no_overflow", "no-overflow",
     "No public function panics, overflows, or unwraps a None/Err for any inputs and any reachable state."),
    ("invariant_preservation", "conservation",
     "Every public function preserves the type's stated invariant, including on error paths."),
    ("error_is_noop", "gating",
     "When a fallible public function returns Err, observable state is identical to before the call."),
    ("authority_checks", "authority",
     "Every privileged operation checks its stated authority/capability before mutating state, and fails closed."),
    ("bounds_gating", "gating",
     "Every stated bound (caps, lengths, ranges) is enforced before the bounded value is used or stored."),
])

# Lean lemma set (proving side itself as a target).
LEAN_PROPERTIES = _props([
    ("statement_fidelity", "conservation",
     "Each Lean theorem statement matches the property stated in SPEC.md exactly; proving a weakened statement is a failure, not a pass."),
    ("no_sorry_no_admit", "no-overflow",
     "No sorry, admit, or axiom beyond the standard set (propext, Classical.choice, Quot.sound) remains in any proved file."),
    ("kernel_checked", "progress",
     "Every claimed proof is accepted by the Lean kernel on an independent local re-check (Phase 2 recheck), not only by the generating model."),
])

TEMPLATES = {"evm": {"name": "sample-erc20", "properties": ERC20_PROPERTIES},
             "solana": {"name": "solana-vault", "properties": SOLANA_VAULT_PROPERTIES},
             "rust": {"name": "rust-core", "properties": RUST_PROPERTIES},
             "lean": {"name": "lean-lemmas", "properties": LEAN_PROPERTIES}}
