/*
 * PT-360 low-pass and decimator: second-order CIC, R = 3, M = 4
 * Copyright (c) 2026 Anuj Gite
 * SPDX-License-Identifier: MIT
 *
 * Two 19-bit integrators run at 360 Hz (gated once per sample); the two
 * 4-deep comb lines run at 120 Hz (gated once per step). c = comb output >>> 7.
 * The comb lines have no reset: after reset they shift in zeros while clr is high.
 */

`default_nettype none

module pt360_lowpass (
    input  wire        clk,
    input  wire        rst_n,
    input  wire [10:0] sample,
    input  wire        g_int,      // gate enable: integrators
    input  wire        g_line,     // gate enable: comb lines
    input  wire        clr,        // shift zeros into the comb lines
    output wire [11:0] c           // low-pass output, signed
);

  wire gclk_int, gclk_cb1, gclk_cb2;
  pt360_clkgate u_cg_int (.clk(clk), .en(g_int),  .gclk(gclk_int));
  pt360_clkgate u_cg_cb1 (.clk(clk), .en(g_line), .gclk(gclk_cb1));
  pt360_clkgate u_cg_cb2 (.clk(clk), .en(g_line), .gclk(gclk_cb2));

  // x = s - 1024, sign-extended to 19 bits
  wire [18:0] x = {{9{~sample[10]}}, sample[9:0]};

  // integrators, 19-bit, wrapping
  reg [18:0] i1, i2;
  always @(posedge gclk_int or negedge rst_n) begin
    if (!rst_n) begin
      i1 <= 19'd0;
      i2 <= 19'd0;
    end else begin
      i1 <= i1 + x;
      i2 <= i2 + i1 + x;
    end
  end

  // comb lines: four 19-bit entries each, [18:0] newest
  reg [75:0] cb1, cb2;
  wire [18:0] cb1_o = cb1[75:57];
  wire [18:0] cb2_o = cb2[75:57];
  wire [18:0] c1 = i2 - cb1_o;
  wire [18:0] c2 = i2 - cb1_o - cb2_o;
  assign c = c2[18:7];

  always @(posedge gclk_cb1) cb1 <= {cb1[56:0], clr ? 19'd0 : i2};
  always @(posedge gclk_cb2) cb2 <= {cb2[56:0], clr ? 19'd0 : c1};

endmodule
