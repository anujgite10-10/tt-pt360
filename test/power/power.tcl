# PT-360 power: OpenSTA report_power on the routed netlist with simulated activity
# Copyright (c) 2026 Anuj Gite
# SPDX-License-Identifier: MIT
#
#   sta -no_init -exit power.tcl
# with these environment variables: LIB (liberty), NETLIST, SPEF, SDC, F_HZ,
# ACTIVITY (from activity.py), OUT (folder for the reports)

read_liberty $::env(LIB)
read_verilog $::env(NETLIST)
link_design tt_um_anujgite10_10_pt360
read_spef $::env(SPEF)
source $::env(SDC)

# the clock at the frequency of the simulation
set period [expr {1.0e9 / $::env(F_HZ)}]
create_clock -name clk -period $period [get_ports {clk}]
set_clock_transition 0.15 [get_clocks {clk}]
set_propagated_clock [get_clocks {clk}]

source $::env(ACTIVITY)

set out $::env(OUT)
report_activity_annotation > $out/annotation.rpt
report_power -digits 6 > $out/power.rpt
report_power -digits 6 -format json > $out/power.json
report_power -instances [get_cells *] -digits 9 -format json > $out/instances.json
