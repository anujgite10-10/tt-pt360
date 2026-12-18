#!/usr/bin/env python3
# PT-360 power: simulated switching activity as OpenSTA set_power_activity commands
# Copyright (c) 2026 Anuj Gite
# SPDX-License-Identifier: MIT
"""
Turns the harness's per-net counts into one set_power_activity command per
driver pin (or input port): density in transitions per ns, duty as the share
of clocks at 1. Nets of the clock network are left to OpenSTA, which gives
them the clock's activity and, after each clock gate, scales it by the
annotated duty of the gate's enable.

    activity.py netlist.v nets.txt activity.txt f_hz activity.tcl
"""

import re
import sys

OUT_PINS = {"X", "Y", "Q", "Q_N", "GCLK", "HI", "LO"}


def parse_netlist(v):
    insts = []
    for m in re.finditer(r"^\s*(sky130_fd_sc_hd__\w+)\s+(\\\S+|\w+)\s*\((.*?)\);", v, re.S | re.M):
        cell, name, body = m.group(1), m.group(2).lstrip("\\"), m.group(3)
        conns = {p: n.strip().lstrip("\\").strip() for p, n in re.findall(r"\.(\w+)\(([^()]*)\)", body) if n.strip()}
        insts.append((cell, name, conns))
    assigns = {a.strip(): b.strip().lstrip("\\").strip() for a, b in re.findall(r"^\s*assign\s+(\S+)\s*=\s*([^;]+);", v, re.M)}
    return insts, assigns


def clock_nets(insts):
    loads = {}
    for cell, name, conns in insts:
        for p, n in conns.items():
            if p not in OUT_PINS:
                loads.setdefault(n, []).append((cell, name, p))
    outs = {name: conns for cell, name, conns in insts}
    clk, todo = {"clk"}, ["clk"]
    while todo:
        n = todo.pop()
        for cell, name, pin in loads.get(n, []):
            base = re.sub(r"sky130_fd_sc_hd__|_\d+$", "", cell)
            through = (base == "dlclkp" and pin == "CLK") or (
                pin == "A" and re.match(r"(clkbuf|clkinv|clkinvlp|clkdlybuf\w*|buf|inv|bufinv|dlygate\w*|dlymetal\w*)$", base))
            if through:
                for p, o in outs[name].items():
                    if p in OUT_PINS and o not in clk:
                        clk.add(o)
                        todo.append(o)
    return clk


def main():
    vpath, names_path, act_path, f_hz, out = sys.argv[1:6]
    f = float(f_hz)
    insts, assigns = parse_netlist(open(vpath).read())
    names = [l.strip() for l in open(names_path)]
    lines = open(act_path).read().split("\n")
    cycles = int(lines[0].split()[1])
    act = {}
    for l in lines[1:]:
        if l.strip():
            i, t, a = map(int, l.split())
            if i < len(names):
                act[names[i]] = (t, a)
    seconds = cycles / f
    driver = {}
    for cell, name, conns in insts:
        for p, n in conns.items():
            if p in OUT_PINS:
                driver[n] = f"{name}/{p}"
    clk = clock_nets(insts)
    ports_in = [n for n in names if re.match(r"(ui_in|uio_in)\[\d\]$|rst_n$|ena$", n)]
    cmds, n_pins, n_clk = [], 0, 0
    for n in ports_in:
        t, a = act[n]
        cmds.append(f"set_power_activity -input_ports [get_ports {{{n}}}] -density {t / seconds * 1e-9:.6e} -duty {a / cycles:.6f}")
    for n, (t, a) in act.items():
        if n in clk:
            n_clk += 1
            continue
        d = driver.get(n)
        if d is None:
            continue
        cmds.append(f"set_power_activity -pins [get_pins {{{d}}}] -density {t / seconds * 1e-9:.6e} -duty {a / cycles:.6f}")
        n_pins += 1
    with open(out, "w") as fo:
        fo.write(f"# activity from {act_path}: {cycles} clocks at {f:.0f} Hz, {seconds:.3f} s\n")
        fo.write("\n".join(cmds) + "\n")
    print(f"{len(ports_in)} input ports, {n_pins} driver pins annotated; {n_clk} clock-network nets left to OpenSTA")


if __name__ == "__main__":
    main()
