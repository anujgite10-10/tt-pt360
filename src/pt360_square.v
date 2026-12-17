/*
 * PT-360 band-pass output, derivative and squaring
 * Copyright (c) 2026 Anuj Gite
 * SPDX-License-Identifier: MIT
 *
 *   b = sat12(y >>> 4)          into a 3-deep line (gated once per step)
 *   d = b[k] - b[k-2]           |d| and |b| registered for the peak finder
 *   q = min(d^2 >> 4, 16383)    d^2 by a 9-step shift-add; |d| >= 512 saturates
 *
 * acc holds y, then the product.
 */

`default_nettype none

module pt360_square (
    input  wire        clk,
    input  wire        rst_n,
    input  wire [17:0] y,
    input  wire        c_y,        // acc <- y
    input  wire        c_b,        // b line shifts this clock (for SAT)
    input  wire        g_bh,       // gate enable: b line
    input  wire        c_abs,      // |d|, |b| <- line
    input  wire        c_mul,      // multiply step
    input  wire        c_mul0,     // first multiply step
    input  wire [3:0]  mul_bit,    // bit of |d| for this step, 8..0
    input  wire        c_q,        // q is taken this clock (for SAT)
    output wire [11:0] b,          // b[k], signed
    output reg  [11:0] absd,       // |d|
    output reg  [10:0] absb,       // min(|b|, 2047)
    output wire [13:0] q,
    output reg         sat         // b or q has saturated since reset
);

  wire gclk_bh;
  pt360_clkgate u_cg_bh (.clk(clk), .en(g_bh), .gclk(gclk_bh));

  reg [17:0] acc;

  // b = sat12(acc >>> 4)
  wire        ovf   = (acc[17] != acc[16]) | (acc[17] != acc[15]);
  wire [11:0] b_new = ovf ? {acc[17], {11{~acc[17]}}} : acc[15:4];

  reg [11:0] bh0, bh1, bh2;
  always @(posedge gclk_bh or negedge rst_n) begin
    if (!rst_n) begin
      bh0 <= 12'd0;
      bh1 <= 12'd0;
      bh2 <= 12'd0;
    end else begin
      bh0 <= b_new;
      bh1 <= bh0;
      bh2 <= bh1;
    end
  end
  assign b = bh0;

  // |d| from both differences, |b| capped at 2047
  wire [12:0] d1     = {bh0[11], bh0} - {bh2[11], bh2};
  wire [12:0] d2     = {bh2[11], bh2} - {bh0[11], bh0};
  wire [11:0] dabs   = d1[12] ? d2[11:0] : d1[11:0];
  wire [11:0] nb     = 12'd0 - bh0;
  wire [11:0] babs   = bh0[11] ? nb : bh0;
  wire [10:0] babs_c = babs[11] ? 11'h7ff : babs[10:0];

  // shift-add square of |d| (9 bits; larger saturates)
  wire        mbit   = absd[mul_bit];
  wire [17:0] acc_sh = c_mul0 ? 18'd0 : {acc[16:0], 1'b0};
  wire [17:0] acc_ad = acc_sh + (mbit ? {9'd0, absd[8:0]} : 18'd0);
  wire        qsat   = |absd[11:9];
  assign q = qsat ? 14'h3fff : acc[17:4];

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      acc  <= 18'd0;
      absd <= 12'd0;
      absb <= 11'd0;
      sat  <= 1'b0;
    end else begin
      if (c_y) acc <= y;
      if (c_mul) acc <= acc_ad;
      if (c_abs) begin
        absd <= dabs;
        absb <= babs_c;
      end
      if ((c_b & ovf) | (c_q & qsat)) sat <= 1'b1;
    end
  end

endmodule
