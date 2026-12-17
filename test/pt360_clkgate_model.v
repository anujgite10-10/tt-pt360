/*
 * PT-360 clock gate, behavioural model for RTL simulation
 * Copyright (c) 2026 Anuj Gite
 * SPDX-License-Identifier: MIT
 */

`default_nettype none

module pt360_clkgate (
    input  wire clk,
    input  wire en,
    output wire gclk
);

  reg en_l;
  initial en_l = 1'b0;

  /* verilator lint_off LATCH */
  always @(clk or en) if (!clk) en_l = en;
  /* verilator lint_on LATCH */

  assign gclk = clk & en_l;

endmodule
