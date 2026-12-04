// risk_gate: hardware circuit breaker for a low-latency Solana trading path.
// Sits between the strategy and the order/tx builder. A request is granted on
// the next cycle only if: not tripped, nonzero, <= MAX_NOTIONAL, and the window
// spend stays <= MAX_WINDOW_SPEND. Realized losses accumulate; at MAX_LOSS the
// gate trips and stays tripped until owner_reset.
//
// Define DEMO_CAP_BUG to build a variant that checks the window spend before
// adding the request, so spend can overshoot the cap: Aristotle should refute R-2.

module risk_gate #(
    parameter int W                 = 32,
    parameter logic [W-1:0] MAX_NOTIONAL     = 32'd500_000,
    parameter logic [W-1:0] MAX_WINDOW_SPEND = 32'd2_000_000,
    parameter logic [W-1:0] MAX_LOSS         = 32'd1_000_000
) (
    input  logic         clk,
    input  logic         rst_n,        // synchronous, active low
    input  logic         window_tick,  // starts a new spend window
    input  logic         req_valid,
    input  logic [W-1:0] req_notional,
    input  logic         loss_valid,
    input  logic [W-1:0] loss_amt,
    input  logic         owner_reset,  // clears the breaker
    output logic         grant,
    output logic [W-1:0] grant_amt,
    output logic         tripped,
    output logic [W-1:0] spent,
    output logic [W-1:0] loss_total
);

    // Window spend after an optional tick, before this cycle's request.
    logic [W-1:0] spent_base;
    assign spent_base = window_tick ? '0 : spent;

    logic [W:0] spent_sum;                         // one extra bit: never wraps
    assign spent_sum = {1'b0, spent_base} + {1'b0, req_notional};
    logic fits;
`ifdef DEMO_CAP_BUG
    assign fits = spent_base <= MAX_WINDOW_SPEND;  // BUG: checks spend before adding the request
`else
    assign fits = spent_sum <= {1'b0, MAX_WINDOW_SPEND};
`endif

    logic ok;
    assign ok = req_valid && !tripped && (req_notional != '0)
             && (req_notional <= MAX_NOTIONAL) && fits;

    logic [W:0] loss_sum;
    assign loss_sum = {1'b0, loss_total} + {1'b0, loss_amt};

    always_ff @(posedge clk) begin
        if (!rst_n) begin
            grant      <= 1'b0;
            grant_amt  <= '0;
            tripped    <= 1'b0;
            spent      <= '0;
            loss_total <= '0;
        end else begin
            grant     <= ok;
            grant_amt <= ok ? req_notional : '0;
            spent     <= ok ? spent_sum[W-1:0] : spent_base;

            if (owner_reset) begin
                tripped    <= 1'b0;
                loss_total <= '0;
            end else if (loss_valid) begin
                // saturate instead of wrapping
                loss_total <= loss_sum[W] ? '1 : loss_sum[W-1:0];
                if (loss_sum >= {1'b0, MAX_LOSS}) tripped <= 1'b1;
            end
        end
    end

    // ---------------------------------------------------------------- SVA
    a_window_cap: assert property (@(posedge clk) disable iff (!rst_n)
        spent <= MAX_WINDOW_SPEND);

    a_trade_cap: assert property (@(posedge clk) disable iff (!rst_n)
        grant |-> (grant_amt != '0 && grant_amt <= MAX_NOTIONAL));

    a_tripped_blocks: assert property (@(posedge clk) disable iff (!rst_n)
        $past(tripped) && $past(rst_n) |-> !grant);

    c_can_trip: cover property (@(posedge clk) disable iff (!rst_n)
        $rose(tripped));

endmodule: risk_gate
