/*
 * PT-360: Pan-Tompkins heartbeat detector
 * Copyright (c) 2026 Anuj Gite
 * SPDX-License-Identifier: MIT
 *
 * ui_in[7:0]   SAMPLE[7:0]          uio[2:0]  SAMPLE[10:8]
 * uio[3]       STROBE               uio[6:4]  SEL[2:0]
 * uio[7]       BEAT (output)        uo_out    the byte that SEL picks
 */

`default_nettype none

module tt_um_anujgite10_10_pt360 (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);

  // ------------------------------------------------------------------ input
  wire [10:0] sample;
  wire        g_int, step_req;

  pt360_input u_input (
      .clk        (clk),
      .rst_n      (rst_n),
      .sample_pins({uio_in[2:0], ui_in}),
      .strobe     (uio_in[3]),
      .sample     (sample),
      .g_int      (g_int),
      .step_req   (step_req)
  );

  // ------------------------------------------------------------------ sequencer
  wire       clr, g_line, g_hs, g_bh, g_qh, g_ms, g_f1, g_f2;
  wire       c_start, c_y, c_b, c_abs, c_mul, c_mul0, c_q, c_pk, c_th, c_dec, c_upd;
  wire       c_sbt, c_sbu, c_rr0, c_rr1, c_k, c_k0, c_kw, c_rc, c_rr3, c_f2, c_dv, c_div;
  wire       div_bit, c_lrn, c_pt;
  wire [3:0] mul_bit;
  wire [2:0] rc_idx, k_bit;
  wire [1:0] k_sel;
  wire       rr_go, rr_valid, f2_any;

  pt360_seq u_seq (
      .clk     (clk),
      .rst_n   (rst_n),
      .step_req(step_req),
      .rr_go   (rr_go),
      .rr_valid(rr_valid),
      .f2_any  (f2_any),
      .clr     (clr),
      .g_line  (g_line),
      .g_hs    (g_hs),
      .g_bh    (g_bh),
      .g_qh    (g_qh),
      .g_ms    (g_ms),
      .g_f1    (g_f1),
      .g_f2    (g_f2),
      .c_start (c_start),
      .c_y     (c_y),
      .c_b     (c_b),
      .c_abs   (c_abs),
      .c_mul   (c_mul),
      .c_mul0  (c_mul0),
      .mul_bit (mul_bit),
      .c_q     (c_q),
      .c_pk    (c_pk),
      .c_th    (c_th),
      .c_dec   (c_dec),
      .c_upd   (c_upd),
      .c_sbt   (c_sbt),
      .c_sbu   (c_sbu),
      .c_rr0   (c_rr0),
      .c_rr1   (c_rr1),
      .c_k     (c_k),
      .c_k0    (c_k0),
      .c_kw    (c_kw),
      .k_sel   (k_sel),
      .k_bit   (k_bit),
      .c_rc    (c_rc),
      .rc_idx  (rc_idx),
      .c_rr3   (c_rr3),
      .c_f2    (c_f2),
      .c_dv    (c_dv),
      .c_div   (c_div),
      .div_bit (div_bit),
      .c_lrn   (c_lrn),
      .c_pt    (c_pt)
  );

  // ------------------------------------------------------------------ filters
  wire [11:0] c;
  wire [17:0] y;
  wire [11:0] b, absd;
  wire [10:0] absb;
  wire [13:0] q;
  wire [18:0] m;
  wire        sat;

  pt360_lowpass u_lowpass (
      .clk   (clk),
      .rst_n (rst_n),
      .sample(sample),
      .g_int (g_int),
      .g_line(g_line),
      .clr   (clr),
      .c     (c)
  );

  pt360_highpass u_highpass (
      .clk   (clk),
      .rst_n (rst_n),
      .c     (c),
      .g_line(g_line),
      .g_hs  (g_hs),
      .clr   (clr),
      .y     (y)
  );

  pt360_square u_square (
      .clk    (clk),
      .rst_n  (rst_n),
      .y      (y),
      .c_y    (c_y),
      .c_b    (c_b),
      .g_bh   (g_bh),
      .c_abs  (c_abs),
      .c_mul  (c_mul),
      .c_mul0 (c_mul0),
      .mul_bit(mul_bit),
      .c_q    (c_q),
      .b      (b),
      .absd   (absd),
      .absb   (absb),
      .q      (q),
      .sat    (sat)
  );

  pt360_mwi u_mwi (
      .clk  (clk),
      .rst_n(rst_n),
      .q    (q),
      .g_qh (g_qh),
      .g_ms (g_ms),
      .clr  (clr),
      .m    (m)
  );

  // ------------------------------------------------------------------ decisions
  wire [8:0]  rr, lag;
  wire [9:0]  missed;
  wire [7:0]  count, hr;
  wire        learning, flag_sb, flag_tw, beat, irreg;
  wire [18:0] thri1;

  pt360_detect u_detect (
      .clk     (clk),
      .rst_n   (rst_n),
      .m       (m),
      .absb    (absb),
      .absd    (absd),
      .missed  (missed),
      .rr_valid(rr_valid),
      .irreg   (irreg),
      .c_start (c_start),
      .c_pk    (c_pk),
      .c_th    (c_th),
      .c_dec   (c_dec),
      .c_upd   (c_upd),
      .c_sbt   (c_sbt),
      .c_sbu   (c_sbu),
      .c_lrn   (c_lrn),
      .c_pt    (c_pt),
      .rr      (rr),
      .lag     (lag),
      .count   (count),
      .learning(learning),
      .flag_sb (flag_sb),
      .flag_tw (flag_tw),
      .beat    (beat),
      .thri1   (thri1),
      .rr_go   (rr_go)
  );

  pt360_rr u_rr (
      .clk     (clk),
      .rst_n   (rst_n),
      .rr      (rr),
      .rr_go   (rr_go),
      .c_start (c_start),
      .c_rr0   (c_rr0),
      .c_rr1   (c_rr1),
      .c_k     (c_k),
      .c_k0    (c_k0),
      .k_sel   (k_sel),
      .k_bit   (k_bit),
      .c_kw    (c_kw),
      .c_rc    (c_rc),
      .rc_idx  (rc_idx),
      .c_rr3   (c_rr3),
      .c_f2    (c_f2),
      .c_dv    (c_dv),
      .c_div   (c_div),
      .div_bit (div_bit),
      .g_f1    (g_f1),
      .g_f2    (g_f2),
      .missed  (missed),
      .rr_valid(rr_valid),
      .irreg   (irreg),
      .hr      (hr),
      .f2_any  (f2_any)
  );

  // ------------------------------------------------------------------ outputs
  wire [7:0] flags   = {beat, lag[8], rr[8], sat, flag_tw, flag_sb, irreg, learning};
  wire [7:0] probe_m = (|m[18:16]) ? 8'hff : m[15:8];
  wire [7:0] probe_t = (|thri1[18:16]) ? 8'hff : thri1[15:8];

  reg [7:0] data;
  always @(*) begin
    case (uio_in[6:4])
      3'd0:    data = rr[7:0];
      3'd1:    data = hr;
      3'd2:    data = lag[7:0];
      3'd3:    data = flags;
      3'd4:    data = count;
      3'd5:    data = b[11:4];
      3'd6:    data = probe_m;
      default: data = probe_t;
    endcase
  end

  assign uo_out  = data;
  assign uio_out = {beat, 7'b0};
  assign uio_oe  = 8'b1000_0000;

  wire _unused = &{ena, uio_in[7], 1'b0};

endmodule
