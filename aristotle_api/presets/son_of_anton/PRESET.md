# Preset: Verify the Son of Anton program

- **Assessment: VERIFY WITH CONDITIONS** (2026-12-05 survey,
  ~/workspace/son-of-anton-survey/VERIFY-ASSESSMENT.md) — not production-ready.
- Target: Solizardking/son_of_anton_program @ commit 6739080,
  programs/son_of_anton_program/src/lib.rs — one file, 219 lines,
  Anchor 0.30.1, 6 instructions (initialize / add_agent / remove_agent /
  deposit / execute_trade / purge), one Vault PDA.
- Headline: **execute_trade currently moves no funds** — the DEX CPI is a
  comment/stub; the program today is an accounting state machine with a
  replay guard. Tracked balance and real lamports diverge after the first
  trade; lamports leave only via purge (to the authority, who is root).
- **Program-ID discrepancy unresolved:** source/README
  2eAYPYKbawLyNjEBiuzmXCsiAmKggKvyVLdTf98xubjf vs Anchor.toml mainnet
  Dykb6tCkmTgZvJphjVMGnc3NnD24KWGxPP5sB3xu8rK2. Deployment and value-at-risk
  were not checked on-chain.
- Blocking decisions before any run (assessment §7): (1) verify the
  accounting machine as-is with "trade moves no funds" as a proved property,
  or wait for the real DEX CPI; (4) fix-first vs verify-as-is on the
  post-init seeds gap (P8) and the balance divergence (P1b).
- ACU estimate (labelled estimate, not a quote): ≈400–900 ACUs ≈ $80–$180
  total (spec 25–50, proof search ~350–800, report 25–50). Harmonic credit
  burn is separate and uncalibrated.
- Lane order: our Lean/DeepSeek prover first; Aristotle/Harmonic only for
  what remains and only after the dev's per-project disclosure approval.
  Nothing in this preset submits anything anywhere.
