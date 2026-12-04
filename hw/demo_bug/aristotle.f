# Same RTL, built with the pre-add cap check. Expect R-2 / a_window_cap refuted:
# e.g. spent = 1_900_000, request 500_000 -> spent = 2_400_000 > MAX_WINDOW_SPEND.
--top risk_gate
-D DEMO_CAP_BUG
risk_gate.sv
