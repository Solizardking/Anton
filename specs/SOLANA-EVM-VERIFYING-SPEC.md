# Son of Anton — Solana + EVM Formal Verifying Spec

**Agent:** Son of Anton (our agent; repo: Solizardking/aristotle-agent —
the ordered rename to `son-of-anton` was found taken by an existing repo, so
the GitHub name is unchanged for now; GitHub would redirect the old URL if a
rename ever lands). **Platform lane it operates:** Harmonic Aristotle.
**Proving side:** Lean — our own DeepSeek-Prover-V2-7B prover first
(prove.clawdcompute.us / prover.clawdcompute.us / lean.clawdcompute.us,
gateway.musebook.trade/prover as the existing default), Lean kernel
re-verification locally, and the Aristotle/Harmonic lane for what remains.

## 1. Target matrix

| Target | What is verified | Model |
| --- | --- | --- |
| Solana programs | Anchor / Pinocchio Rust cores (SVM) | Source model under Harmonic's compiler semantics; stated contracts for sysvars, PDAs, CPI |
| EVM contracts | Solidity / Vyper, incl. ERC20 | Source model; EVM bytecode is **not** modelled (see §4 boundary) |
| Rust code | Generic Rust cores / crates | Source model, same property taxonomy |
| Lean | Lemma sets / proof obligations | Our own prover first; Lean kernel is the checker |

## 2. Workflow (the gates are the product)

```
SURVEY → DRAFT SPEC → **SPEC APPROVAL (human, hash-bound)** → SECRET SCAN →
PROVER-FIRST (ours, free) → PREPARE (estimate + budgets, one-time token) →
SUBMIT (Aristotle/Harmonic lane) → WATCH → REPORT → **LOCAL RE-CHECK (Lean kernel)**
```

- **Spec drafting** is deterministic/template-based (`aristotle_solana/specdraft.py`)
  or human-written. A draft is never auto-approved.
- **Spec approval** records `{spec_hash, approved_at, approver, properties}`
  where `spec_hash = sha256(SPEC.md + property list)`. Editing SPEC.md
  invalidates the approval. Submit prepare is blocked (409) without a
  current approval, and the hash is bound into the one-time confirmation
  token, so a post-confirm spec edit breaks the token.
- **Per-property budgets**: a property stopped by its own budget is
  UNRESOLVED / no verdict — never a pass, never evidence of security.
- **Re-check (Phase 2)**: downloaded Lean artifacts are re-checked locally
  (hole scan, Lean kernel on a temp copy, `#print axioms` audit). Recheck
  can confirm or flag a PROVED property; it never upgrades a non-PROVED
  property; failed/unavailable rechecks are reported as-is.

## 3. Property taxonomy

conservation · withdraw/transfer gating · authority impotence ·
no-overflow/no-panic · progress (incl. owner exit) · error-is-noop.
Worked templates served by the API (`GET /api/templates/{target}`):

- **EVM sample ERC20 — exactly 10 safety properties**: total_supply_conservation,
  transfer_balance_gating, no_unauthorized_mint, no_unauthorized_burn,
  allowance_accounting, transfer_exact_amounts, no_overflow_underflow,
  zero_address_guard, error_is_noop, pause_gating.
- **Solana vault/token — 10 safety properties**: no_panic_no_overflow,
  conservation, withdraw_gating, spend_caps, agent_authority,
  owner_authority, error_is_noop, breaker_progress, window_monotone,
  pda_cpi_boundary.
- Rust (5) and Lean (3) starter sets in `aristotle_solana/pricing.py`.

SPEC.md property parsing rule: list items `- **R-n \`name\`**:` (canonical),
`- **R-n name**:`, `` - `name`: ``, or `- **name**:` — file order, deduped.
See `aristotle_api/spec.py`.

## 4. Stated contracts, assumptions, and the honest boundary

- Solana: Clock and other sysvars, PDA derivation, and CPI-called programs
  are **assumed contracts**, stated per-spec — CPI targets are not verified
  even when supplied. `sol_poseidon` / alt_bn128 are stated contracts, not
  modelled syscalls.
- **Deployed-bytecode boundary (honest):** a verdict covers the *source
  model* under the prover's compiler semantics — for Solana that is a
  neighbouring build of the sBPF artefact, for EVM it is source, not
  deployed bytecode. No claim is made about deployed bytecode unless a
  bytecode model is actually used, and none is in this repo today.
- EVM: external contracts are assumed per stated interfaces; reentrancy
  claims cover only the call patterns named in the spec.
- No termination, liveness (beyond named progress properties), concurrency,
  compute-unit / gas-cost, circuit, or trusted-setup claims.

## 5. Verdict law

Only **PROVED** is a pass, and only "formally verified under documented
assumptions." REFUTED is a finding (counterexample verbatim). UNRESOLVED,
OUT_OF_BUDGET, budget-stopped, and recheck-flagged/unavailable are reported
exactly as they are — never rounded up, never called secure.

## 6. Metering and pricing (ACU), settled on SVM

Work is metered in **ACUs** across three stages: **spec drafting, proof
search, and report generation**. **1 ACU = $0.20 USD flat.** ACU is a
metering unit only — not a token, no mint.

Calibration anchors (dev, 2026-12-05, verbatim): *"developing specs for a
small project runs 25–50 ACUs ($5–10)"* and *"proving 10 safety properties
on a sample ERC20 runs 500–1,000 ACUs ($100–200)"* — i.e. 50–100 ACUs per
property for proof search at small size. Solana and Rust use the same
per-property anchor rate; Lean targets are estimated at half that rate
(prover-first native). Medium/large figures are extrapolations of the
anchors, labelled estimates — not measured prices. Estimator:
`aristotle_solana/pricing.py`, `GET /api/pricing`,
`POST /api/pricing/estimate`.

**Settlement:** charges are settled on **SVM — Solana — via x402, in USDC
on Solana**. This repo only records metering; it builds no wallet signing
and moves no funds.

**Cheaper-always rule (our pricing rule, implemented):** our own prover
runs first, and lemmas/properties it closes are **not billed at the
external proof-search rate**. The prepare summary shows prover-first
savings (closed items, ACUs avoided), and the final metered total is
**capped at the pre-approved estimate cap**.
