/*
 * PT-360 input: STROBE synchroniser, sample register, strobe phase
 * Copyright (c) 2026 Anuj Gite
 * SPDX-License-Identifier: MIT
 */

`default_nettype none

module pt360_input (
    input  wire        clk,
    input  wire        rst_n,
    input  wire [10:0] sample_pins,
    input  wire        strobe,
    output reg  [10:0] sample,     // the last sample, 0..2047
    output reg         g_int,      // gate enable: integrate the sample on the next edge
    output reg         step_req    // that sample was the third of a 120 Hz step
);

  reg       s1, s2, s3;
  reg [1:0] phase;                 // samples since the last step, 0..2

  wire stb_edge = s2 & ~s3;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      s1       <= 1'b0;
      s2       <= 1'b0;
      s3       <= 1'b0;
      sample   <= 11'd0;
      phase    <= 2'd0;
      g_int    <= 1'b0;
      step_req <= 1'b0;
    end else begin
      s1       <= strobe;
      s2       <= s1;
      s3       <= s2;
      g_int    <= stb_edge;
      step_req <= stb_edge & (phase == 2'd2);
      if (stb_edge) begin
        sample <= sample_pins;
        phase  <= (phase == 2'd2) ? 2'd0 : phase + 2'd1;
      end
    end
  end

endmodule
