# Historical reference — NOT the verified program

## `son_of_anton_sketch.rs` — early sketch, kept for reference only

This file is the dev's original Son of Anton sketch, preserved verbatim as a
historical reference. **It is not the program that was formally verified, it is
not a verification target or preset in this app, and no verification result in
this repository covers it.**

The verified program is the later `programs/son_of_anton_program/src/lib.rs`
from `Solizardking/son_of_anton_program` @ commit `6739080` (219 lines), whose
accounting machine was modelled in Lean and proved under documented
assumptions. That model is not in this repository. Three theorems about the same bookkeeping are in
`examples/clawd_paper/proofs/Paper.lean`.

### How the sketch differs from the verified program

- **Placeholder program ID:** the sketch declares
  `declare_id!("SonOfAnton1111111111111111111111111111111111")` — a placeholder,
  not a deployed program address.
- **Only 3 instructions:** `initialize`, `execute_trade`, `purge`. The verified
  program has 6 (it adds `add_agent`, `remove_agent`, and `deposit`).
- **Simpler state:** the sketch's `Vault` is just `authority`, `balance`, and
  `anton_seed` — no agent registry (the verified program holds up to 8 agents),
  and no nonce / replay protection.
- **Unchecked arithmetic:** `execute_trade` does `vault.balance -= amount`
  directly. The verified program uses checked arithmetic throughout.
- **Does not compile as written:** `execute_trade` requires
  `ctx.accounts.agent.is_verified`, but `agent` is declared as a plain
  `Signer` account, which has no `is_verified` field.

Because of these differences, nothing proved about the verified program's
model says anything about this sketch. It is kept so the project's history is
inspectable — nothing more.
