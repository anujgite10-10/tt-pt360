/*
 * PT-360 RR tracker and heart rate
 * Copyright (c) 2026 Anuj Gite
 * SPDX-License-Identifier: MIT
 *
 * RR_AVG1: mean of the last 8 RRs; RR_AVG2: mean of the last 8 RRs inside
 * RR_LOW = (59 RR_AVG2) >> 6 .. RR_HIGH = (37 RR_AVG2) >> 5; RR_MISSED =
 * (53 RR_AVG2) >> 5. The limits are registers, refilled by a 6-step shift-add
 * whenever RR_AVG2 changes. The two FIFOs are gated lines with no reset: the
 * first RR fills FIFO1 with 8 shifts and FIFO2 is then loaded from it.
 * HR = min(7200 / RR_AVG1, 255) by restoring division, 8 quotient bits.
 */

`default_nettype none

module pt360_rr (
    input  wire       clk,
    input  wire       rst_n,
    input  wire [8:0] rr,
    input  wire       rr_go,       // an RR was measured this step
    input  wire       c_start,
    input  wire       c_rr0,       // limit test of the new RR; or first-RR sums
    input  wire       c_rr1,       // FIFO1 shift, sums, outlier count
    input  wire       c_k,         // shift-add step for a limit
    input  wire       c_k0,        // first shift-add step
    input  wire [1:0] k_sel,       // 0: RR_LOW (59), 1: RR_HIGH (37), 2: RR_MISSED (53)
    input  wire [2:0] k_bit,       // bit of the constant for this step, 5..0
    input  wire       c_kw,        // last shift-add step: write the limit
    input  wire       c_rc,        // regularity check, one FIFO1 entry per clock
    input  wire [2:0] rc_idx,
    input  wire       c_rr3,       // regular or irregular
    input  wire       c_f2,        // FIFO2 update
    input  wire       c_dv,        // divider start
    input  wire       c_div,       // divider step
    input  wire       div_bit,     // dividend bit for this step
    input  wire       g_f1,        // gate enable: FIFO1
    input  wire       g_f2,        // gate enable: FIFO2
    output reg  [9:0] missed,      // RR_MISSED
    output reg        rr_valid,
    output reg        irreg,
    output reg  [7:0] hr,
    output wire       f2_any       // FIFO2 changes at c_f2
);

  wire gclk_f1, gclk_f2;
  pt360_clkgate u_cg_f1 (.clk(clk), .en(g_f1), .gclk(gclk_f1));
  pt360_clkgate u_cg_f2 (.clk(clk), .en(g_f2), .gclk(gclk_f2));

  reg [71:0] fifo1, fifo2;         // eight 9-bit entries, [8:0] newest
  reg [11:0] sum1, sum2;
  reg [2:0]  outliers;
  reg [8:0]  low;                  // RR_LOW
  reg [9:0]  high;                 // RR_HIGH
  reg [14:0] kacc;                 // shift-add accumulator
  reg        in_lim_r, f2_shift, f2_reload, ok, div_on;
  reg [8:0]  rem;

  wire [8:0] avg1 = sum1[11:3];
  wire [8:0] avg2 = sum2[11:3];

  always @(posedge gclk_f1) fifo1 <= {fifo1[62:0], rr};
  always @(posedge gclk_f2) fifo2 <= f2_reload ? fifo1 : {fifo2[62:0], rr};

  // RR_LOW <= v <= RR_HIGH
  wire [8:0] f1_sel = fifo1[rc_idx*9 +: 9];
  wire [8:0] v      = c_rc ? f1_sel : rr;
  wire       in_lim = (v >= low) & ({1'b0, v} <= high);

  // limits: kacc <- 2 kacc + bit * RR_AVG2, six steps from the constant's MSB
  wire [5:0]  kconst = (k_sel == 2'd0) ? 6'd59 : (k_sel == 2'd1) ? 6'd37 : 6'd53;
  wire [14:0] kacc_n = (c_k0 ? 15'd0 : {kacc[13:0], 1'b0}) + (kconst[k_bit] ? {6'd0, avg2} : 15'd0);

  wire [11:0] s1_new = sum1 + {3'b0, rr} - {3'b0, fifo1[71:63]};
  wire [11:0] s2_new = sum2 + {3'b0, rr} - {3'b0, fifo2[71:63]};

  // divider step: 2 rem + bit against RR_AVG1
  wire [9:0]  dt  = {rem, div_bit};
  wire [10:0] dd  = {1'b0, dt} - {2'b0, avg1};
  wire        dge = ~dd[10];

  assign f2_any = rr_go & (~rr_valid | ok | f2_shift | f2_reload);

  // registers that are always written before they are read: no reset
  always @(posedge clk) begin
    if (c_rr0) in_lim_r <= in_lim;
    if (c_k) kacc <= kacc_n;
    if (c_rc) ok <= ((rc_idx == 3'd0) | ok) & in_lim;
    if (c_dv) rem <= 9'd28;                  // 7200 = 28 * 256 + 32
    if (c_div & div_on) rem <= dge ? dd[8:0] : dt[8:0];
  end

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      sum1      <= 12'd0;
      sum2      <= 12'd0;
      outliers  <= 3'd0;
      low       <= 9'd0;
      high      <= 10'd0;
      missed    <= 10'd0;
      f2_shift  <= 1'b0;
      f2_reload <= 1'b0;
      div_on    <= 1'b0;
      rr_valid  <= 1'b0;
      irreg     <= 1'b0;
      hr        <= 8'd0;
    end else begin
      if (c_start) begin
        f2_shift  <= 1'b0;
        f2_reload <= 1'b0;
        div_on    <= 1'b0;
      end

      if (c_rr0 & rr_go & ~rr_valid) begin  // the first RR fills both averages
        sum1 <= {rr, 3'b0};
        sum2 <= {rr, 3'b0};
      end

      if (c_rr1 & rr_go & rr_valid) begin
        sum1 <= s1_new;
        if (in_lim_r) begin
          sum2     <= s2_new;
          outliers <= 3'd0;
          f2_shift <= 1'b1;
        end else if (outliers == 3'd7) begin   // 8 outliers in a row: reload
          sum2      <= s1_new;
          outliers  <= 3'd0;
          f2_reload <= 1'b1;
        end else begin
          outliers <= outliers + 3'd1;
        end
      end

      if (c_kw & rr_go) begin
        case (k_sel)
          2'd0:    low    <= kacc_n[14:6];
          2'd1:    high   <= kacc_n[14:5];
          default: missed <= kacc_n[14:5];
        endcase
      end

      if (c_rr3 & rr_go) begin
        if (!rr_valid) begin
          f2_reload <= 1'b1;
        end else if (ok) begin               // all 8 inside: regular
          sum2      <= sum1;
          irreg     <= 1'b0;
          f2_reload <= 1'b1;
        end else begin
          irreg <= 1'b1;
        end
      end

      if (c_f2 & rr_go) rr_valid <= 1'b1;

      if (c_dv & rr_go) begin
        if (avg1 < 9'd29) begin              // 7200 / 28 > 255
          hr     <= 8'd255;
          div_on <= 1'b0;
        end else begin
          hr     <= 8'd0;
          div_on <= 1'b1;
        end
      end

      if (c_div & div_on) hr <= {hr[6:0], dge};
    end
  end

endmodule
