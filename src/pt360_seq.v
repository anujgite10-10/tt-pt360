/*
 * PT-360 sequencer: one 120 Hz step as 74 clocks, gate enables, line clearing
 * Copyright (c) 2026 Anuj Gite
 * SPDX-License-Identifier: MIT
 *
 * Gate enables are flip-flops on the ungated clock, set one clock ahead, so each
 * dlclkp latches a clean GATE. For 20 clocks after reset the comb, high-pass
 * and integrator lines are clocked every cycle with zeros at their inputs.
 */

`default_nettype none

module pt360_seq (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       step_req,
    input  wire       rr_go,
    input  wire       rr_valid,
    input  wire       f2_any,
    output reg        clr,
    output reg        g_line,
    output reg        g_hs,
    output reg        g_bh,
    output reg        g_qh,
    output reg        g_ms,
    output reg        g_f1,
    output reg        g_f2,
    output wire       c_start,
    output wire       c_y,
    output wire       c_b,
    output wire       c_abs,
    output wire       c_mul,
    output wire       c_mul0,
    output wire [3:0] mul_bit,
    output wire       c_q,
    output wire       c_pk,
    output wire       c_th,
    output wire       c_dec,
    output wire       c_upd,
    output wire       c_sbt,
    output wire       c_sbu,
    output wire       c_rr0,
    output wire       c_rr1,
    output wire       c_k,
    output wire       c_k0,
    output wire       c_kw,
    output wire [1:0] k_sel,
    output wire [2:0] k_bit,
    output wire       c_rc,
    output wire [2:0] rc_idx,
    output wire       c_rr3,
    output wire       c_f2,
    output wire       c_dv,
    output wire       c_div,
    output wire       div_bit,
    output wire       c_lrn,
    output wire       c_pt
);

  localparam [6:0] S_C   = 7'd1,   // comb and high-pass lines shift
                   S_HS  = 7'd2,   // high-pass running sum
                   S_Y   = 7'd3,   // acc <- y
                   S_B   = 7'd4,   // b line shifts
                   S_ABS = 7'd5,   // |d|, |b|
                   S_M0  = 7'd6,   // d^2, steps 6..14
                   S_M8  = 7'd14,
                   S_Q   = 7'd15,  // q line shifts, m
                   S_PK  = 7'd16,  // peak finder
                   S_TH  = 7'd17,  // thresholds
                   S_DEC = 7'd18,  // decisions
                   S_UPD = 7'd19,  // levels, candidate, beat
                   S_SBT = 7'd20,  // search-back test
                   S_SBU = 7'd21,  // search-back beat
                   S_RR0 = 7'd22,  // limit test of the new RR
                   S_RR1 = 7'd23,  // FIFO1, sums
                   S_KA  = 7'd24,  // RR_LOW, RR_HIGH for the regularity check, 24..35
                   S_RC0 = 7'd36,  // regularity check, 36..43
                   S_RC7 = 7'd43,
                   S_RR3 = 7'd44,  // regular or irregular
                   S_F2  = 7'd45,  // FIFO2
                   S_KB  = 7'd46,  // RR_LOW, RR_HIGH, RR_MISSED for what follows, 46..63
                   S_DV  = 7'd64,  // divider start
                   S_D0  = 7'd65,  // divider, 65..72
                   S_D7  = 7'd72,
                   S_LRN = 7'd73,  // learning
                   S_PT  = 7'd74;  // PROBE_T threshold; last clock

  reg [6:0] st;
  reg       pend;
  reg [4:0] clr_cnt;

  wire       clearing = (clr_cnt != 5'd20);
  wire       go       = (pend | step_req) & ~clearing & (st == 7'd0);
  wire [6:0] st_n     = (st == 7'd0) ? (go ? S_C : 7'd0) : ((st == S_PT) ? 7'd0 : st + 7'd1);
  wire       rc_n     = (st_n >= S_RC0) & (st_n <= S_RC7);

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      st      <= 7'd0;
      pend    <= 1'b0;
      clr_cnt <= 5'd0;
      clr     <= 1'b0;
      g_line  <= 1'b0;
      g_hs    <= 1'b0;
      g_bh    <= 1'b0;
      g_qh    <= 1'b0;
      g_ms    <= 1'b0;
      g_f1    <= 1'b0;
      g_f2    <= 1'b0;
    end else begin
      st      <= st_n;
      pend    <= (pend | step_req) & ~go;
      if (clearing) clr_cnt <= clr_cnt + 5'd1;
      clr     <= clearing;
      g_line  <= clearing | (st_n == S_C);
      g_hs    <= (st_n == S_HS);
      g_bh    <= (st_n == S_B);
      g_qh    <= clearing | (st_n == S_Q);
      g_ms    <= (st_n == S_Q);
      g_f1    <= rr_go & (((st_n == S_RR1) & rr_valid) | (rc_n & ~rr_valid));
      g_f2    <= (st_n == S_F2) & f2_any;
    end
  end

  // shift-add groups of six steps: LOW, HIGH (24..35) and LOW, HIGH, MISSED (46..63)
  reg       kact;
  reg [1:0] ksel;
  reg [6:0] kbase;
  always @(*) begin
    kact  = 1'b1;
    ksel  = 2'd0;
    kbase = S_KA;
    if (st >= S_KA && st <= S_KA + 7'd5) begin
      ksel = 2'd0; kbase = S_KA;
    end else if (st >= S_KA + 7'd6 && st <= S_KA + 7'd11) begin
      ksel = 2'd1; kbase = S_KA + 7'd6;
    end else if (st >= S_KB && st <= S_KB + 7'd5) begin
      ksel = 2'd0; kbase = S_KB;
    end else if (st >= S_KB + 7'd6 && st <= S_KB + 7'd11) begin
      ksel = 2'd1; kbase = S_KB + 7'd6;
    end else if (st >= S_KB + 7'd12 && st <= S_KB + 7'd17) begin
      ksel = 2'd2; kbase = S_KB + 7'd12;
    end else begin
      kact = 1'b0;
    end
  end
  wire [6:0] kn7 = st - kbase;
  wire [2:0] kn  = kn7[2:0];

  assign c_start = (st == S_C);
  assign c_y     = (st == S_Y);
  assign c_b     = (st == S_B);
  assign c_abs   = (st == S_ABS);
  assign c_mul   = (st >= S_M0) & (st <= S_M8);
  assign c_mul0  = (st == S_M0);
  assign mul_bit = 4'd14 - st[3:0];
  assign c_q     = (st == S_Q);
  assign c_pk    = (st == S_PK);
  assign c_th    = (st == S_TH);
  assign c_dec   = (st == S_DEC);
  assign c_upd   = (st == S_UPD);
  assign c_sbt   = (st == S_SBT);
  assign c_sbu   = (st == S_SBU);
  assign c_rr0   = (st == S_RR0);
  assign c_rr1   = (st == S_RR1);
  assign c_k     = kact;
  assign c_k0    = kact & (kn == 3'd0);
  assign c_kw    = kact & (kn == 3'd5);
  assign k_sel   = ksel;
  assign k_bit   = 3'd5 - kn;
  assign c_rc    = (st >= S_RC0) & (st <= S_RC7);
  assign rc_idx  = st[2:0] - S_RC0[2:0];
  assign c_rr3   = (st == S_RR3);
  assign c_f2    = (st == S_F2);
  assign c_dv    = (st == S_DV);
  assign c_div   = (st >= S_D0) & (st <= S_D7);
  assign div_bit = (st == S_D0 + 7'd2);      // low byte of 7200 is 0010_0000
  assign c_lrn   = (st == S_LRN);
  assign c_pt    = (st == S_PT);

endmodule
