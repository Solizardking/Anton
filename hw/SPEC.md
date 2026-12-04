# Formally verify `risk_gate` (rtl: `risk_gate.sv`)

Top module: `risk_gate`, default parameters (W = 32, MAX_NOTIONAL = 500000,
MAX_WINDOW_SPEND = 2000000, MAX_LOSS = 1000000). Single clock `clk`, free running;
use a fair clock for the liveness-style requirements.

Assume `rst_n` is low in the first cycle and high afterwards, except where a
requirement says otherwise. All other inputs are arbitrary on every cycle.

Prove every `assert` in `risk_gate.sv` and report the `cover`. Then prove:

- **R-1 trade cap**: whenever `grant` is high at a rising edge of `clk`,
  `grant_amt` is nonzero and at most MAX_NOTIONAL.
- **R-2 window cap**: at every rising edge after reset, `spent` is at most
  MAX_WINDOW_SPEND, for any sequence of requests and window ticks.
- **R-3 breaker blocks**: if `tripped` is high at a rising edge and `rst_n` is high,
  `grant` is low at the next rising edge.
- **R-4 breaker sticks**: once `tripped` is high it stays high until a rising edge
  where `owner_reset` or reset is asserted.
- **R-5 breaker trips**: if `loss_valid` is high with `owner_reset` low at a rising
  edge and `loss_total + loss_amt >= MAX_LOSS`, `tripped` is high at the next edge.
- **R-6 grant is exact**: `grant` is high at edge n+1 exactly when, at edge n,
  `req_valid` was high, `tripped` was low, `req_notional` was nonzero and at most
  MAX_NOTIONAL, and the window spend plus `req_notional` was at most MAX_WINDOW_SPEND.
- **R-7 no-wrap loss**: `loss_total` never decreases except on `owner_reset` or reset.

Evidence wanted back: a testbench and VCD that replay each counterexample on the RTL
as written, every assumption you added, and proof coverage gaps.

Do not modify `risk_gate.sv`.
