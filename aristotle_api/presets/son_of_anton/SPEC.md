# SPEC — Son of Anton program (preset, from VERIFY-ASSESSMENT 2026-12-05)

> Preset status: **assessment: VERIFY WITH CONDITIONS** — not production-ready.
> Target pinned: Solizardking/son_of_anton_program @ 6739080, single file
> programs/son_of_anton_program/src/lib.rs (219 lines, Anchor 0.30.1).
> The app-repo sketch (sonofanton/son_of_anton.rs) is NOT the program and is
> excluded as a verification target.

## Headline findings (surfaced, not hidden)

- **execute_trade moves NO funds.** It checks agent membership, nonce and
  tracked balance, then only decrements the tracked balance and updates
  stats. The DEX CPI is a comment ("In production: CPI to Jupiter/Raydium/
  DFlow goes here"). Tracked balance and actual vault lamports diverge after
  the first trade; lamports leave only via purge. Property P1b states this
  formally instead of hiding it.
- **Program-ID discrepancy UNRESOLVED:** declare_id! / README name
  2eAYPYKbawLyNjEBiuzmXCsiAmKggKvyVLdTf98xubjf, while Anchor.toml
  [programs.mainnet] names Dykb6tCkmTgZvJphjVMGnc3NnD24KWGxPP5sB3xu8rK2.
  Deployment / value-at-risk were NOT checked on-chain.
- Authority is root by design: it alone manages agents and purge drains
  everything to authority. That is a trust assumption, not a property.

## Properties

- **R-1 `no_panic_checked_arithmetic`**: [no-overflow] (P0) Every handler completes or errors cleanly; all adds/subs are checked; zero amounts are rejected on deposit and execute_trade.
- **R-2 `accounting_conservation`**: [conservation] (P1) Tracked balance == sum of deposits − sum of successful trade amounts, total_volume == sum of successful trade amounts, and trade_count == number of successful trades, invariant across all instructions (purge is terminal).
- **R-3 `lamport_conservation`**: [conservation] (P1b) Actual vault lamports decrease only via purge (close → authority); execute_trade moves zero lamports; deposit moves exactly amount in.
- **R-4 `trade_gating`**: [gating] (P2) execute_trade succeeds iff the signer is a registered agent, expected_nonce == trade_nonce, and 0 < amount ≤ tracked balance; any failure changes no state.
- **R-5 `nonce_monotonicity`**: [progress] (P3) trade_nonce increases by exactly 1 per successful trade, never decreases, and never resets while the vault account lives.
- **R-6 `management_gating`**: [authority] (P4) add_agent, remove_agent and purge succeed only for the vault.authority signer (has_one); failures change no state.
- **R-7 `registry_integrity`**: [authority] (P6) agents.len() ≤ 8 (MAX_AGENTS), no duplicates; add/remove affect exactly the named key and preserve the other members as a set (swap_remove does not preserve order).
- **R-8 `deposit_binding`**: [conservation] (P7) A successful deposit(amount) raises tracked balance by exactly amount, raises vault lamports by exactly amount, and lowers the depositor by exactly amount (System Program transfer taken as a stated contract); a failed CPI changes nothing.
- **R-9 `pda_seed_integrity`**: [authority] (P8, SPLIT) At init the vault address is the PDA of [b"anton_vault", authority, anton_seed] with the recorded bump, and authority and anton_seed are immutable after init. FLAGGED: post-init instructions carry no seeds constraints, so derivation for later instructions is not enforced as written — expect this property to come back split (immutability holds, post-init derivation flagged).
- **R-10 `honest_user_progress`**: [progress] (P9, Lean lane only) A registered agent with the correct nonce and sufficient tracked balance can always execute a trade; the authority can always purge; anyone with funds can deposit (Clock sysvar taken as a stated assumption). Aristotle does no liveness reasoning — this property belongs to the Lean/DeepSeek lane and is expected to be unresolved on the Harmonic lane.

## Crossed out (from the assessment — do not re-add silently)

- P5 authority impotence: FALSE by design (authority can purge and drain
  everything). Replaced by P4 management gating + the root-trust assumption.
- P10 fee accounting bounds: the program charges no fees; nothing to bound.

## Stated contracts / assumptions

- System Program transfer (deposit CPI), PDA derivation, and the Clock
  sysvar are taken as stated/modelled contracts; CPI-called programs are not
  verified. Anchor generated code is in the model boundary as documented in
  specs/SOLANA-EVM-VERIFYING-SPEC.md.
- Verdict law: only PROVED is a pass. A property stopped by its budget is
  UNRESOLVED / no verdict — never a pass, never evidence of security.
- ACU estimate (assessment, labelled estimate): ≈400–900 ACUs ≈ $80–$180
  total for this program. Harmonic credit burn is separate and uncalibrated.
