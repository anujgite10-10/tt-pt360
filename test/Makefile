# PT-360 cocotb tests (Icarus Verilog)
#   make               RTL, tests 1-15
#   make GATES=yes     gate-level netlist (gate_level_netlist.v), pin-level tests
#   make WAVES=1       also write tb.fst

SIM ?= icarus
TOPLEVEL_LANG ?= verilog
SRC_DIR = $(PWD)/../src
PROJECT_SOURCES = project.v pt360_input.v pt360_seq.v pt360_lowpass.v pt360_highpass.v \
                  pt360_square.v pt360_mwi.v pt360_detect.v pt360_rr.v

ifneq ($(GATES),yes)

# RTL: the clock-gate wrapper is replaced by its behavioural model
SIM_BUILD        = sim_build/rtl
VERILOG_SOURCES += $(addprefix $(SRC_DIR)/,$(PROJECT_SOURCES)) $(PWD)/pt360_clkgate_model.v

else

SIM_BUILD        = sim_build/gl
COMPILE_ARGS    += -DGL_TEST -DFUNCTIONAL -DUSE_POWER_PINS -DSIM -DUNIT_DELAY=\#1
VERILOG_SOURCES += $(PDK_ROOT)/sky130A/libs.ref/sky130_fd_sc_hd/verilog/primitives.v
VERILOG_SOURCES += $(PDK_ROOT)/sky130A/libs.ref/sky130_fd_sc_hd/verilog/sky130_fd_sc_hd.v
VERILOG_SOURCES += $(PWD)/gate_level_netlist.v

endif

ifeq ($(WAVES),1)
COMPILE_ARGS    += -DWAVES
endif

COMPILE_ARGS    += -I$(SRC_DIR)
VERILOG_SOURCES += $(PWD)/tb.v
COCOTB_TOPLEVEL     = tb
COCOTB_TEST_MODULES = test

include $(shell cocotb-config --makefiles)/Makefile.sim
