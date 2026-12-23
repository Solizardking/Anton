"""ACU estimates for verification work.

An ACU (Anton Compute Unit) is a unit of measure only. It is not a token, it has no mint and it is never issued.
1 ACU = $0.20. Three stages are measured: spec_drafting, proof_search and report_generation.

Nothing here charges anyone. Payments are not built: this module only does the arithmetic. When they are, the plan is
x402 in USDC on Solana.

The two anchors were set by the owner on 2026-12-05:
  * "developing specs for a small project runs 25–50 ACUs ($5–10)"
  * "proving 10 safety properties on a sample ERC20 runs 500–1,000 ACUs ($100–200)"
Every other figure is scaled from those two. They are estimates, not measured costs.
"""

from __future__ import annotations

ACU_USD = 0.20
STAGES = ("spec_drafting", "proof_search", "report_generation")
TARGETS = ("solana", "evm", "rust", "lean")
SIZES = ("small", "medium", "large")

# Spec drafting ACU range by project size. "small" is the dev's anchor;
# medium/large are linear extrapolations of it, labelled as such in the spec.
SPEC_DRAFTING_ACU = {"small": (25.0, 50.0), "medium": (75.0, 150.0), "large": (200.0, 400.0)}
# Proof search: the ERC20 anchor is 500–1000 ACUs for 10 properties at size
# "small", i.e. 50–100 ACUs per property, scaled by project size.
PROOF_PER_PROPERTY_ACU = {"small": (50.0, 100.0), "medium": (75.0, 150.0), "large": (125.0, 250.0)}
# A Lean project arrives with its statements written, so half the rate is assumed. An estimate, not a measurement.
PROOF_PER_PROPERTY_ACU_LEAN = {"small": (25.0, 50.0), "medium": (40.0, 75.0), "large": (65.0, 125.0)}
# Report generation: flat base + per-property.
REPORT_BASE_ACU = (5.0, 10.0)
REPORT_PER_PROPERTY_ACU = (1.0, 2.0)

SETTLEMENT = {
    "live": False,
    "rail": "x402",
    "chain": "Solana",
    "currency": "USDC on Solana",
    "unit": "ACU (a unit of measure, not a token)",
    "acu_usd": ACU_USD,
}


def _rng(pair) -> dict:
    lo, hi = float(pair[0]), float(pair[1])
    return {"acu_low": lo, "acu_high": hi, "usd_low": round(lo * ACU_USD, 2), "usd_high": round(hi * ACU_USD, 2)}


def estimate(target: str = "solana", property_count: int = 10, project_size: str = "small",
             stages: list[str] | None = None, already_proved: int = 0) -> dict:
    """An ACU and USD range per stage. A property that is already proved needs no proof search."""
    target, size, n = (target or "solana").lower(), (project_size or "small").lower(), int(property_count)
    if target not in TARGETS:
        raise ValueError(f"target must be one of {TARGETS}")
    if size not in SIZES:
        raise ValueError(f"project_size must be one of {SIZES}")
    if n < 0 or already_proved < 0:
        raise ValueError("counts must not be negative")
    left = max(0, n - already_proved)
    per = (PROOF_PER_PROPERTY_ACU_LEAN if target == "lean" else PROOF_PER_PROPERTY_ACU)[size]
    everything = {
        "spec_drafting": _rng(SPEC_DRAFTING_ACU[size]),
        "proof_search": _rng((per[0] * left, per[1] * left)),
        "report_generation": _rng((REPORT_BASE_ACU[0] + REPORT_PER_PROPERTY_ACU[0] * n,
                                   REPORT_BASE_ACU[1] + REPORT_PER_PROPERTY_ACU[1] * n)),
    }
    breakdown = {s: r for s, r in everything.items() if s in (stages or STAGES)}
    total = _rng((sum(b["acu_low"] for b in breakdown.values()), sum(b["acu_high"] for b in breakdown.values())))
    return {"target": target, "project_size": size, "property_count": n, "already_proved": min(n, already_proved), "acu_usd": ACU_USD,
            "stages": breakdown, "total": total, "per_property": _rng(per), "settlement": SETTLEMENT}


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
     "Every claimed proof is accepted by the Lean kernel in a separate check, not only by the model that wrote it."),
])

TEMPLATES = {"evm": {"name": "sample-erc20", "properties": ERC20_PROPERTIES},
             "solana": {"name": "solana-vault", "properties": SOLANA_VAULT_PROPERTIES},
             "rust": {"name": "rust-core", "properties": RUST_PROPERTIES},
             "lean": {"name": "lean-lemmas", "properties": LEAN_PROPERTIES}}
