/*
 * PT-360 high-pass: y = 19 c[k-9] - (c[k] + ... + c[k-18])
 * Copyright (c) 2026 Anuj Gite
 * SPDX-License-Identifier: MIT
 *
 * A 20-deep line of c (gated once per step) and a 16-bit running sum (gated on
 * the next clock). y is ready one clock after the sum.
 */

`default_nettype none

module pt360_highpass (
    input  wire        clk,
    input  wire        rst_n,
    input  wire [11:0] c,
    input  wire        g_line,     // gate enable: c line
    input  wire        g_hs,       // gate enable: running sum
    input  wire        clr,        // shift zeros into the line
    output wire [17:0] y           // signed
);

  wire gclk_hp, gclk_hs;
  pt360_clkgate u_cg_hp (.clk(clk), .en(g_line), .gclk(gclk_hp));
  pt360_clkgate u_cg_hs (.clk(clk), .en(g_hs),   .gclk(gclk_hs));

  // twenty 12-bit entries: [11:0] = c[k] ... [239:228] = c[k-19]
  reg [239:0] hp;
  always @(posedge gclk_hp) hp <= {hp[227:0], clr ? 12'd0 : c};

  wire [11:0] h0  = hp[11:0];
  wire [11:0] h9  = hp[119:108];
  wire [11:0] h19 = hp[239:228];

  // c[k] + ... + c[k-18]
  reg [15:0] hsum;
  always @(posedge gclk_hs or negedge rst_n) begin
    if (!rst_n) hsum <= 16'd0;
    else hsum <= hsum + {{4{h0[11]}}, h0} - {{4{h19[11]}}, h19};
  end

  wire [17:0] h9e = {{6{h9[11]}}, h9};
  assign y = {h9e[13:0], 4'b0} + {h9e[16:0], 1'b0} + h9e - {{2{hsum[15]}}, hsum};

endmodule
