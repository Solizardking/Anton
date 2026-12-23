# Rules for `risk_gate`: a circuit breaker in hardware

The circuit is `risk_gate.sv`, top module `risk_gate`, with its default parameters and one clock. `rst_n` is low in the
first cycle. Every other input can be anything on every cycle.

## Rules

- **R-1 `trade_cap`**: Whenever grant is high, grant_amt is nonzero and at most MAX_NOTIONAL.
- **R-2 `window_cap`**: After a reset, spent never exceeds MAX_WINDOW_SPEND, for any sequence of inputs.
- **R-3 `breaker_blocks`**: If tripped is high in a cycle, grant is low in the next one.
- **R-4 `breaker_sticks`**: Once tripped is high it stays high until a cycle with owner_reset or reset.
- **R-5 `breaker_trips`**: If a loss brings loss_total to MAX_LOSS or more, and owner_reset is low, tripped is high in the next cycle.
- **R-6 `grant_is_exact`**: grant is high exactly when, one cycle earlier, there was a valid nonzero request of at most MAX_NOTIONAL that fits in the window, and the breaker was off.
- **R-7 `no_wrap_loss`**: loss_total never goes down, except on owner_reset or reset.

## How these are checked

`proofs/RiskGate.lean` models one clock cycle of the circuit and has one theorem per rule. The model was written by hand
to follow the SystemVerilog, so read them side by side before you rely on it. Building with `DEMO_CAP_BUG` changes the
circuit so that R-2 fails; the model describes the normal build.
