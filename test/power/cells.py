#!/usr/bin/env python3
# PT-360 power: functional Verilog models of the sky130_fd_sc_hd cells in a netlist
# Copyright (c) 2026 Anuj Gite
# SPDX-License-Identifier: MIT
"""
Writes zero-delay models, from the liberty file, for every cell a netlist uses,
so that Verilator can simulate the routed netlist (the PDK's own models use UDPs).

    cells.py liberty.lib netlist.v cells.v
"""

import re
import sys

SEQ = {
    "dfxtp": ("CLK", None, None),
    "dfrtp": ("CLK", "RESET_B", 0),
    "dfstp": ("CLK", "SET_B", 1),
}


def cell_block(lib, name):
    i = lib.find('cell ("%s")' % name)
    if i < 0:
        raise KeyError(name)
    j = lib.index("{", i)
    depth = 0
    for k in range(j, len(lib)):
        if lib[k] == "{":
            depth += 1
        elif lib[k] == "}":
            depth -= 1
            if depth == 0:
                return lib[i:k + 1]
    raise ValueError(name)


def pins_of(block):
    """(name, direction, function) for each logic pin, in order."""
    out = []
    for m in re.finditer(r'\n\s*pin \("(\w+)"\) \{', block):
        start = m.end()
        depth, k = 1, start
        while depth:
            depth += {"{": 1, "}": -1}.get(block[k], 0)
            k += 1
        body = block[start:k]
        top = re.sub(r"\{[^{}]*\}", "", body)          # drop nested groups (timing, power)
        while re.search(r"\{[^{}]*\}", top):
            top = re.sub(r"\{[^{}]*\}", "", top)
        d = re.search(r'direction : "(\w+)"', top)
        f = re.search(r'\bfunction : "([^"]*)"', top)
        out.append((m.group(1), d.group(1) if d else None, f.group(1) if f else None))
    return out


def vexpr(func):
    e = func.replace("!", "~").replace("*", "&").replace("+", "|")
    e = re.sub(r"\b1\b", "1'b1", e)
    e = re.sub(r"\b0\b", "1'b0", e)
    return e


def model(lib, cell):
    short = cell.replace("sky130_fd_sc_hd__", "")
    base = re.sub(r"_\d+$", "", short)
    if re.match(r"(decap|fill|tapvpwrvgnd)", base):
        return f"module {cell} ();\nendmodule\n"
    if base == "diode":
        return f"module {cell} (input DIODE);\nendmodule\n"
    pins = [p for p in pins_of(cell_block(lib, cell)) if p[1] in ("input", "output")]
    ins = [p[0] for p in pins if p[1] == "input"]
    outs = [p for p in pins if p[1] == "output"]
    ports = ", ".join([f"input {p}" for p in ins] + [f"output {p[0]}" for p in outs])
    body = []
    if base == "dlclkp":
        body += ["  reg m0;", "  initial m0 = 1'b0;", "  /* verilator lint_off LATCH */",
                 "  always @(CLK or GATE) if (!CLK) m0 = GATE;", "  /* verilator lint_on LATCH */",
                 "  assign GCLK = CLK & m0;"]
    elif base in SEQ:
        clk, rst, val = SEQ[base]
        body.append("  reg iq;")
        if rst:
            body.append(f"  always @(posedge {clk} or negedge {rst}) if (!{rst}) iq <= 1'b{val}; else iq <= D;")
        else:
            body.append(f"  always @(posedge {clk}) iq <= D;")
        for name, _, func in outs:
            body.append(f"  assign {name} = {'~iq' if func == 'IQ_N' else 'iq'};")
    else:
        for name, _, func in outs:
            if func is None:
                raise ValueError(f"{cell}.{name} has no function")
            body.append(f"  assign {name} = {vexpr(func)};")
    return f"module {cell} ({ports});\n" + "\n".join(body) + "\nendmodule\n"


def main():
    lib = open(sys.argv[1]).read()
    net = open(sys.argv[2]).read()
    used = sorted(set(re.findall(r"^\s*(sky130_fd_sc_hd__\w+)\s", net, re.M)))
    with open(sys.argv[3], "w") as f:
        f.write("// Functional models of sky130_fd_sc_hd cells, written by cells.py from the liberty file\n")
        f.write("/* verilator lint_off UNUSEDSIGNAL */\n/* verilator lint_off DECLFILENAME */\n\n")
        for c in used:
            f.write(model(lib, c) + "\n")
    print(f"{len(used)} cell models")


if __name__ == "__main__":
    main()
