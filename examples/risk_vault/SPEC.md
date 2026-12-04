# Verify `risk_vault`: the trading agent's spend vault

Target: the crate in this directory, `src/lib.rs`, built with `overflow-checks = true`
(release profile) and no features. Entry points: every `pub fn` on `Vault`.
Model: each Solana instruction calls exactly one of these methods on the deserialized
account; an attacker controls the signer, amounts and call order, but `now` is
non-decreasing across calls.

## Requirements

- **R-1 `no_panic`**: No public function in src/lib.rs panics or overflows for any inputs and any reachable Vault state.
- **R-2 `daily_cap_invariant`**: In src/lib.rs, starting from Vault::new and for any sequence of calls to every public method with arbitrary signers, amounts and non-decreasing `now`, spent_today never exceeds MAX_DAILY (2000000000). Callers pass a `now` that comes from the Solana Clock sysvar.
- **R-3 `trade_cap`**: agent_spend returns Err(OverTradeCap) and leaves the Vault unchanged whenever amount > MAX_TRADE (500000000).
- **R-4 `error_is_noop`**: For every public method, when it returns Err, the Vault is identical to its state before the call.
- **R-5 `agent_auth`**: agent_spend and agent_settle return Err(Unauthorized) and change nothing unless signer == agent.
- **R-6 `owner_auth`**: withdraw, set_paused and reset_breaker return Err(Unauthorized) and change nothing unless signer == owner.
- **R-7 `breaker_trips`**: After agent_settle records losses within one day window totalling at least MAX_DAILY_LOSS (1000000000), tripped is true, and every later agent_spend returns Err(Tripped) until the owner calls reset_breaker.
- **R-8 `paused_blocks_agent`**: While paused is true, agent_spend returns Err(Paused) and changes nothing.
- **R-9 `owner_exit`**: withdraw by the owner of any amount <= balance succeeds regardless of paused and tripped, and decreases balance by exactly that amount.
- **R-10 `conservation`**: balance changes only by: +amount on deposit, -amount on withdraw and agent_spend, +proceeds on agent_settle. No other method changes balance.
- **R-11 `window_monotone`**: day_start never decreases, and a call with now < day_start returns Err(ClockWentBackwards) and changes nothing.

## Evidence wanted back

- A program that reproduces each counterexample.
- Every assumption you added.
- Any function no property reaches.
