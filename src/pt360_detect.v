/*
 * PT-360 detector: peak finder, adaptive thresholds, QRS / noise / T-wave
 * decisions, search-back, learning, and the beat outputs
 * Copyright (c) 2026 Anuj Gite
 * SPDX-License-Identifier: MIT
 *
 * Runs one 120 Hz step as a fixed sequence of clocks (c_* from pt360_seq).
 * Level updates use L + ((P - L) >>> 3) = (7L + P) >> 3 (and >>> 2 = (3L + P) >> 2);
 * thresholds use NPK + ((SPK - NPK) >>> 2) = (3 NPK + SPK) >> 2, so each is one adder.
 */

`default_nettype none

module pt360_detect (
    input  wire        clk,
    input  wire        rst_n,
    // filter chain
    input  wire [18:0] m,          // integrator output
    input  wire [10:0] absb,       // min(|b|, 2047)
    input  wire [11:0] absd,       // |d|
    // RR tracker
    input  wire [8:0]  avg2,       // RR_AVG2
    input  wire        rr_valid,
    input  wire        irreg,
    // sequencer
    input  wire        c_start,
    input  wire        c_pk,       // peak finder, timers
    input  wire        c_th,       // thresholds for the decisions
    input  wire        c_dec,      // decisions
    input  wire        c_upd,      // level, candidate and beat updates
    input  wire        c_sbt,      // search-back test
    input  wire        c_sbu,      // search-back update
    input  wire        c_lrn,      // learning counter
    input  wire        c_pt,       // thresholds for PROBE_T
    // results
    output reg  [8:0]  rr,         // last RR, saturates at 511
    output reg  [8:0]  lag,        // steps from the R wave to the decision
    output reg  [7:0]  count,      // beats since reset
    output reg         learning,
    output reg         flag_sb,    // the last beat came from search-back
    output reg         flag_tw,    // a T wave was rejected since the last beat
    output wire        beat,       // BEAT pin
    output reg  [18:0] thri1,      // THRI1
    output reg         rr_go       // an RR was measured this step
);

  localparam [9:0] LOCKOUT = 10'd24;
  localparam [9:0] TWAVE   = 10'd43;

  // peak finder
  reg [18:0] lobe_max;
  reg [4:0]  lobe_age;
  reg [10:0] bmax;
  reg [7:0]  bmax_age;
  reg [11:0] dmax;
  reg        peak_r;
  // levels
  reg [18:0] spki, npki;
  reg [10:0] spkf, npkf, thrf1;
  reg [11:0] last_slope;
  // search-back candidate
  reg        cand_valid;
  reg [18:0] cand_pi;
  reg [10:0] cand_pf;
  reg [8:0]  cand_age;
  // timers
  reg [9:0]  t_qrs;               // steps since the last QRS's R wave
  reg        have_qrs;
  reg [7:0]  learn;
  reg [3:0]  beat_timer;
  // per-step decisions
  reg        is_qrs, is_noise, is_tw, is_cand, learn_i, learn_f, sb_go, beat_now;

  assign beat = |beat_timer;

  // ---------------------------------------------------------------- peak finder
  wire       gt_m   = m > lobe_max;
  wire       lt_h   = m < {1'b0, lobe_max[18:1]};
  wire       gt_b   = absb > bmax;
  wire       gt_d   = absd > dmax;
  wire [4:0] la_inc = (&lobe_age) ? lobe_age : lobe_age + 5'd1;
  wire [7:0] ba_inc = (&bmax_age) ? bmax_age : bmax_age + 8'd1;
  // the lobe ends when m falls below half its maximum, or 24 steps after it
  wire       pk_now = ~gt_m & (|lobe_max) & (lt_h | (lobe_age >= 5'd23));

  // ---------------------------------------------------------------- thresholds
  wire [20:0] ti     = {1'b0, npki, 1'b0} + {2'b0, npki} + {2'b0, spki};
  wire [12:0] tf     = {1'b0, npkf, 1'b0} + {2'b0, npkf} + {2'b0, spkf};
  wire [18:0] thri_n = irreg ? {1'b0, ti[20:3]} : ti[20:2];
  wire [10:0] thrf_n = irreg ? {1'b0, tf[12:3]} : tf[12:2];

  // ---------------------------------------------------------------- RR of this peak
  wire [8:0]  age     = c_sbu ? cand_age : {1'b0, bmax_age};
  wire [10:0] rr_c    = {1'b0, t_qrs} - {2'b0, age};
  wire        rr_neg  = rr_c[10];
  wire        lock    = have_qrs & (rr_neg | (rr_c[9:0] <= LOCKOUT));
  wire        twin    = have_qrs & (rr_neg | (rr_c[9:0] <= TWAVE));
  wire [8:0]  rr_sat  = (rr_c[10] | rr_c[9]) ? 9'd511 : rr_c[8:0];

  // ---------------------------------------------------------------- decisions
  wire above1 = (lobe_max > thri1) & (bmax > thrf1);
  wire above2 = (lobe_max > {1'b0, thri1[18:1]}) & (bmax > {1'b0, thrf1[10:1]});
  wire slope_lo = dmax < {1'b0, last_slope[11:1]};
  wire tw     = above1 & twin & slope_lo;
  wire valid  = peak_r & ~learning & ~lock;
  wire qrs    = valid & above1 & ~tw;
  wire noise  = valid & ~(above1 & ~tw);
  wire cand   = noise & above2 & ~twin & (~cand_valid | (lobe_max > cand_pi));

  // ---------------------------------------------------------------- level unit
  wire        lv_sb = c_sbu;                  // search-back: (3L + P) >> 2, P = candidate
  wire        lv_n  = c_upd & is_noise;       // noise peak: NPK
  wire [18:0] li    = lv_n ? npki : spki;
  wire [18:0] pi    = lv_sb ? cand_pi : lobe_max;
  wire [10:0] lf    = lv_n ? npkf : spkf;
  wire [10:0] pf    = lv_sb ? cand_pf : bmax;
  wire [21:0] si7   = {li, 3'b0} - {3'b0, li} + {3'b0, pi};
  wire [20:0] si3   = {1'b0, li, 1'b0} + {2'b0, li} + {2'b0, pi};
  wire [18:0] ni    = lv_sb ? si3[20:2] : si7[21:3];
  wire [13:0] sf7   = {lf, 3'b0} - {3'b0, lf} + {3'b0, pf};
  wire [12:0] sf3   = {1'b0, lf, 1'b0} + {2'b0, lf} + {2'b0, pf};
  wire [10:0] nf    = lv_sb ? sf3[12:2] : sf7[13:3];

  // ---------------------------------------------------------------- search-back test
  // t_qrs > RR_MISSED = (53 RR_AVG2) >> 5  <=>  32 t_qrs - 53 RR_AVG2 - 1 >= 0
  wire [16:0] mt   = {2'b0, t_qrs, 5'b0} - {3'b0, avg2, 5'b0} - {4'b0, avg2, 4'b0}
                   - {6'b0, avg2, 2'b0} - {8'b0, avg2} - 17'd1;
  wire        miss = ~mt[16];

  wire qrs_now = (c_upd & is_qrs) | (c_sbu & sb_go);

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      lobe_max   <= 19'd0;
      lobe_age   <= 5'd0;
      bmax       <= 11'd0;
      bmax_age   <= 8'd0;
      dmax       <= 12'd0;
      peak_r     <= 1'b0;
      spki       <= 19'd0;
      npki       <= 19'd0;
      spkf       <= 11'd0;
      npkf       <= 11'd0;
      thri1      <= 19'd0;
      thrf1      <= 11'd0;
      last_slope <= 12'd0;
      cand_valid <= 1'b0;
      cand_pi    <= 19'd0;
      cand_pf    <= 11'd0;
      cand_age   <= 9'd0;
      t_qrs      <= 10'd1023;
      have_qrs   <= 1'b0;
      learn      <= 8'd0;
      learning   <= 1'b1;
      beat_timer <= 4'd0;
      is_qrs     <= 1'b0;
      is_noise   <= 1'b0;
      is_tw      <= 1'b0;
      is_cand    <= 1'b0;
      learn_i    <= 1'b0;
      learn_f    <= 1'b0;
      sb_go      <= 1'b0;
      beat_now   <= 1'b0;
      rr         <= 9'd0;
      lag        <= 9'd0;
      count      <= 8'd0;
      flag_sb    <= 1'b0;
      flag_tw    <= 1'b0;
      rr_go      <= 1'b0;
    end else begin
      if (c_start) begin
        rr_go    <= 1'b0;
        beat_now <= 1'b0;
      end

      // timers advance, then the peak finder looks at m, |b| and |d|
      if (c_pk) begin
        if (|beat_timer) beat_timer <= beat_timer - 4'd1;
        if (~&t_qrs) t_qrs <= t_qrs + 10'd1;
        if (cand_valid & ~&cand_age) cand_age <= cand_age + 9'd1;
        lobe_max <= gt_m ? m : lobe_max;
        lobe_age <= gt_m ? 5'd0 : la_inc;
        bmax     <= gt_b ? absb : bmax;
        bmax_age <= gt_b ? 8'd0 : ba_inc;
        dmax     <= gt_d ? absd : dmax;
        peak_r   <= pk_now;
      end

      if (c_th | c_pt) begin
        thri1 <= thri_n;
        thrf1 <= thrf_n;
      end

      if (c_dec) begin
        is_qrs   <= qrs;
        is_noise <= noise;
        is_tw    <= valid & tw;
        is_cand  <= cand;
        learn_i  <= peak_r & learning & (lobe_max > spki);
        learn_f  <= peak_r & learning & (bmax > spkf);
      end

      if (c_upd) begin
        if (is_qrs) begin
          spki       <= ni;
          spkf       <= nf;
          last_slope <= dmax;
        end
        if (is_noise) begin
          npki <= ni;
          npkf <= nf;
        end
        if (learn_i) spki <= lobe_max;
        if (learn_f) spkf <= bmax;
        if (is_tw) flag_tw <= 1'b1;
        if (is_cand) begin
          cand_valid <= 1'b1;
          cand_pi    <= lobe_max;
          cand_pf    <= bmax;
          cand_age   <= {1'b0, bmax_age};
        end
        if (peak_r) begin          // the lobe is used up
          lobe_max <= 19'd0;
          lobe_age <= 5'd0;
          bmax     <= 11'd0;
          bmax_age <= 8'd0;
          dmax     <= 12'd0;
        end
      end

      if (c_sbt) sb_go <= ~beat_now & ~learning & rr_valid & cand_valid & miss;

      if (c_sbu & sb_go) begin
        spki <= ni;
        spkf <= nf;
      end

      if (qrs_now) begin
        if (have_qrs) begin
          rr    <= rr_sat;
          rr_go <= 1'b1;
        end
        have_qrs   <= 1'b1;
        t_qrs      <= {1'b0, age};
        cand_valid <= 1'b0;
        lag        <= age;
        count      <= count + 8'd1;
        flag_sb    <= c_sbu;
        flag_tw    <= 1'b0;
        beat_timer <= 4'd12;
        beat_now   <= 1'b1;
      end

      if (c_lrn & learning) begin
        learn <= learn + 8'd1;
        if (learn == 8'd239) begin
          learning <= 1'b0;
          spki     <= {1'b0, spki[18:1]};
          spkf     <= {1'b0, spkf[10:1]};
          npki     <= 19'd0;
          npkf     <= 11'd0;
        end
      end
    end
  end

endmodule
