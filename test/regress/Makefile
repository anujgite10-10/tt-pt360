# PT-360 record harness (Verilator)
#   make                       build obj/harness
#   make run DB=mitdb          all 48 records: chip vs model, annotations in ann/

SRC_DIR = ../../src
SRCS = $(addprefix $(SRC_DIR)/,project.v pt360_input.v pt360_seq.v pt360_lowpass.v \
       pt360_highpass.v pt360_square.v pt360_mwi.v pt360_detect.v pt360_rr.v) \
       ../pt360_clkgate_model.v
DB  ?= mitdb
ANN ?= ann

obj/harness: $(SRCS) harness.cpp
	verilator --cc --exe --build -j 2 -O3 --x-assign fast --x-initial fast \
	  -Wno-fatal -Wno-lint -Wno-style --top-module tt_um_anujgite10_10_pt360 \
	  $(SRCS) $(CURDIR)/harness.cpp -Mdir obj -o harness

run: obj/harness
	python3 run.py --db $(DB) --harness obj/harness --ann $(ANN)

clean:
	rm -rf obj ann

.PHONY: run clean
