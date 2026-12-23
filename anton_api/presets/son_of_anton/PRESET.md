# The Son of Anton program

A small Anchor program for a vault that up to eight agents may trade from. Use it to try Anton on real source code. It is not ready for real funds.

- **Source:** [son_of_anton_program](https://github.com/Solizardking/son_of_anton_program) at commit `6739080`, one file of 219 lines, Anchor 0.30.1.
- **Six instructions:** `initialize`, `add_agent`, `remove_agent`, `deposit`, `execute_trade`, `purge`.

## Know this first

- **`execute_trade` moves no funds.** The swap is a comment in the source. The tracked balance and the real lamports part ways after the first trade, and lamports only leave through `purge`.
- **It is not on mainnet.** The source and `Anchor.toml` name two different program ids. On 23 December 2026 neither address had an account there.
- **The authority controls everything.** It manages the agents, and `purge` sends it the whole vault. That is by design.
- **One rule should not fully hold.** Later instructions do not check how the vault address was derived. See R-9 in `SPEC.md`.

There is no Lean model here yet. Draft one in Anton, or add your own.
