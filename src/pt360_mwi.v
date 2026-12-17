/*
 * PT-360 moving-window integrator: m = q[k] + ... + q[k-17]
 * Copyright (c) 2026 Anuj Gite
 * SPDX-License-Identifier: MIT
 *
 * An 18-deep line of q and the 19-bit running sum m, each gated once per step.
 * The line has no reset: after reset it shifts in zeros while clr is high.
 */

`default_nettype none

module pt360_mwi (
    input  wire        clk,
    input  wire        rst_n,
    input  wire [13:0] q,
    input  wire        g_qh,       // gate enable: q line
    input  wire        g_ms,       // gate enable: running sum
    input  wire        clr,        // shift zeros into the line
    output reg  [18:0] m
);

  wire gclk_qh, gclk_ms;
  pt360_clkgate u_cg_qh (.clk(clk), .en(g_qh), .gclk(gclk_qh));
  pt360_clkgate u_cg_ms (.clk(clk), .en(g_ms), .gclk(gclk_ms));

  // eighteen 14-bit entries: [13:0] newest, [251:238] = q[k-18] before the shift
  reg [251:0] qh;
  always @(posedge gclk_qh) qh <= {qh[237:0], clr ? 14'd0 : q};

  always @(posedge gclk_ms or negedge rst_n) begin
    if (!rst_n) m <= 19'd0;
    else m <= m + {5'd0, q} - {5'd0, qh[251:238]};
  end

endmodule
