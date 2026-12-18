#!/usr/bin/env python3
# PT-360 power: expose every net of the routed netlist to the simulation harness
# Copyright (c) 2026 Anuj Gite
# SPDX-License-Identifier: MIT
"""
Adds one public vector, allnets, that holds every wire and port bit of the
netlist, so the harness can count each net's transitions and time at 1.

    instrument.py netlist.v netlist_instrumented.v nets.txt
"""

import re
import sys


def main():
    src, dst, names = sys.argv[1:4]
    v = open(src).read()
    top = re.search(r"^module\s+(\w+)", v, re.M).group(1)
    wires = re.findall(r"^\s*wire\s+(\\\S+|\w+)\s*;", v, re.M)
    ports = []
    for m in re.finditer(r"^\s*(input|output)\s+(?:\[(\d+):(\d+)\]\s+)?(\w+)\s*;", v, re.M):
        if m.group(2):
            hi, lo = int(m.group(2)), int(m.group(3))
            ports += [f"{m.group(4)}[{i}]" for i in range(lo, hi + 1)]
        else:
            ports.append(m.group(4))
    nets = ports + wires
    refs = [n + " " if n.startswith("\\") else n for n in nets]       # escaped names end at a space
    inst = (f"\n  // power: every net, for the harness\n"
            f"  wire [{len(nets) - 1}:0] allnets /*verilator public_flat_rd*/;\n"
            f"  assign allnets = {{{', '.join(reversed(refs))}}};\n")
    end = v.rindex("endmodule")
    open(dst, "w").write(v[:end] + inst + v[end:])
    with open(names, "w") as f:
        for n in nets:
            f.write(n.lstrip("\\") + "\n")
    print(f"{top}: {len(ports)} port bits, {len(wires)} wires")


if __name__ == "__main__":
    main()
