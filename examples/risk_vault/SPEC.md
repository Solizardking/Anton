# Rules for `risk_vault`: a trading agent's spend vault

The program is `src/lib.rs`, built with `overflow-checks = true`. Its entry points are its `pub fn`s. Whoever calls them
chooses the signer, the amounts and the order of the calls.

## Rules

- **R-1 `no_panic`**: No public function panics, for any arguments and any state.
- **R-2 `daily_cap_invariant`**: Starting from Vault::new, no sequence of calls gets spent_today above MAX_DAILY (2000000000).
- **R-3 `trade_cap`**: agent_spend with an amount above MAX_TRADE (500000000) always fails and changes nothing. The error is OverTradeCap, unless the signer, pause or breaker check fails first.
- **R-4 `error_is_noop`**: When a public method returns Err, the vault is exactly as it was before the call.
- **R-5 `agent_auth`**: agent_spend and agent_settle return Err(Unauthorized) and change nothing unless the signer is the agent.
- **R-6 `owner_auth`**: withdraw, set_paused and reset_breaker return Err(Unauthorized) and change nothing unless the signer is the owner.
- **R-7 `breaker_trips`**: Once the day's recorded losses reach MAX_DAILY_LOSS (1000000000), tripped is true. It stays true until the owner calls reset_breaker, and while it is true every agent_spend fails.
- **R-8 `paused_blocks_agent`**: While the vault is paused, agent_spend by the agent returns Err(Paused) and changes nothing.
- **R-9 `owner_exit`**: The owner can withdraw any nonzero amount up to the balance, paused or tripped or not, and the balance falls by exactly that amount.
- **R-10 `conservation`**: The balance changes by +amount on deposit, -amount on withdraw and agent_spend, and +proceeds on agent_settle. No other method changes it.
- **R-11 `window_monotone`**: day_start never decreases, and the agent can neither spend nor settle with a clock from before day_start.

## How these are checked

`proofs/Vault.lean` models `src/lib.rs` and has one theorem per rule, with the same name. A proof there is about the
model. The model was written by hand to follow the Rust, so read them side by side before you rely on it.
