/*
 * PT-360 clock gate
 * Copyright (c) 2026 Anuj Gite
 * SPDX-License-Identifier: MIT
 *
 * sky130_fd_sc_hd__dlclkp, instantiated by name so synthesis keeps it.
 * GATE is latched while CLK is low and GCLK = CLK & latched GATE.
 * RTL simulation uses test/pt360_clkgate_model.v instead of this file.
 */

`default_nettype none

module pt360_clkgate (
    input  wire clk,
    input  wire en,
    output wire gclk
);

  sky130_fd_sc_hd__dlclkp_2 u_icg (
      .CLK (clk),
      .GATE(en),
      .GCLK(gclk)
  );

endmodule
