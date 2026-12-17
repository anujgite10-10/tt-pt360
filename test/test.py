# PT-360 tests (cocotb, Icarus Verilog)
# Copyright (c) 2026 Anuj Gite
# SPDX-License-Identifier: MIT
"""Tests 1-15 of the PT-360 verification plan.

The chip runs next to the bit-exact model (pt360_model.py): every SEL byte and
the BEAT pin must match the model after every 120 Hz step, read 260 clocks
after the update strobe. Each test adds its own checks, some on internal
signals (RTL only). With GATES=yes the pin-level tests run on the netlist.
"""

import math
import os

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, Timer

import ecg_synth as E
import pt360_model as M

GL = os.environ.get("GATES") == "yes"
HI, LO = 50, 50              # STROBE high and low, in clocks: 100 clocks per sample
READ = 60                    # read at clock 60 of the period two samples after the update
FS = 360

RR, HR, LAG, FLAGS, COUNT, PROBE_B, PROBE_M, PROBE_T = range(8)
F_LEARNING, F_IRREG, F_SB, F_TW, F_SAT, F_RR8, F_LAG8, F_BEAT = (1 << i for i in range(8))


def sgn(v, bits):
    return v - (1 << bits) if (v >> (bits - 1)) & 1 else v


def snap(d):
    """Model state right after a step."""
    return dict(k=d.k, bytes=d.bytes(), beat_pin=int(d.beat), beat=d.beat_now, sb=d.sb_now,
                c=d.c, c2=d.c2, b=d.b, d=d.d, q=d.q, m=d.m, spki=d.spki, npki=d.npki,
                spkf=d.spkf, npkf=d.npkf, irreg=d.irreg, tw=d.flag_tw, sat=d.flag_sat,
                avg1=d.rr_avg1(), avg2=d.rr_avg2(), peak=d.peak_now, t_qrs=d.t_qrs,
                learning=d.learning, lag=d.lag)


class Chip:
    """The host side: SAMPLE, STROBE and SEL on the pins."""

    def __init__(self, dut):
        self.dut = dut
        self.v = 1024
        self.stb = 0
        self.sel = 0

    def drive(self):
        self.dut.ui_in.value = self.v & 0xFF
        self.dut.uio_in.value = ((self.v >> 8) & 7) | (self.stb << 3) | (self.sel << 4)

    async def read(self):
        """The eight SEL bytes and the BEAT pin."""
        out = []
        for sel in range(8):
            self.sel = sel
            self.drive()
            await Timer(1, unit="ns")
            out.append(int(self.dut.uo_out.value))
        self.sel = 0
        self.drive()
        out.append((int(self.dut.uio_out.value) >> 7) & 1)
        return out


class Run:
    """Chip and model fed the same samples, compared after every step."""

    def __init__(self, dut, chip):
        self.dut = dut
        self.chip = chip
        self.model = M.PT360()
        self.snaps = []        # model state after each step
        self.rows = []         # chip bytes + BEAT pin after each step
        self.mismatches = 0

    async def feed(self, samples, widths=None, on_step=None):
        dut, chip = self.dut, self.chip
        n = len(samples)
        first = self.model.phase        # strobes since the last step, before this call
        for j in range(n + 2):
            real = j < n
            hi, lo = widths[j] if (widths and real) else (HI, LO)
            if real:
                chip.v = samples[j]
                if self.model.sample(samples[j]):
                    self.snaps.append(snap(self.model))
            chip.stb = 1 if real else 0
            chip.drive()
            # the update strobe two periods ago (global strobe count from reset)
            g = first + j - 2
            read_step = g >= 0 and g % 3 == 2 and j >= 2
            events = [(hi, 0), (hi + lo, 2)] + ([(READ, 1)] if read_step else [])
            t = 0
            for at, what in sorted(events):
                if at > t:
                    await ClockCycles(dut.clk, at - t, rising=False)
                    t = at
                if what == 0:
                    chip.stb = 0
                    chip.drive()
                elif what == 1:
                    i = len(self.rows)          # steps are read in order
                    got = await chip.read()
                    want = self.snaps[i]["bytes"] + [self.snaps[i]["beat_pin"]]
                    self.rows.append(got)
                    if got != want:
                        self.mismatches += 1
                        if self.mismatches <= 5:
                            dut._log.error(f"step {i}: chip {got}, model {want}")
                    if on_step:
                        on_step(i, got, self.snaps[i])
        return self

    def beats(self):
        """(step, R-wave estimate, SB) from BEAT_COUNT changes in the chip's bytes."""
        out, last = [], 0
        for i, r in enumerate(self.rows):
            if r[COUNT] != last:
                last = r[COUNT]
                lag = r[LAG] | ((r[FLAGS] >> 6) & 1) << 8
                out.append((i, 3 * i + 2 - 3 * lag - 38, bool(r[FLAGS] & F_SB)))
        return out


async def start(dut):
    cocotb.start_soon(Clock(dut.clk, 20, unit="ns").start())
    dut.ena.value = 1
    chip = Chip(dut)
    await reset(dut, chip)
    return chip


async def reset(dut, chip):
    chip.v, chip.stb, chip.sel = 1024, 0, 0
    chip.drive()
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 32, rising=False)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 32, rising=False)


def internal(dut):
    return dut.user_project


def check(cond, what):
    assert cond, what


# ---------------------------------------------------------------------------- 1
@cocotb.test()
async def test01_reset(dut):
    """After reset every byte reads 0 except FLAGS[0] (LEARNING); BEAT low."""
    chip = await start(dut)
    got = await chip.read()
    check(got == [0, 0, 0, F_LEARNING, 0, 0, 0, 0, 0], f"bytes after reset {got}")
    check(int(dut.uio_oe.value) == 0x80, "only uio[7] drives")
    # run some beats, then reset again: everything clears and learning restarts
    sig, _ = E.ecg([0.8] * 6, r_mv=1.0)
    run = await Run(dut, chip).feed(sig)
    check(run.mismatches == 0, "chip matches the model")
    check(run.rows[-1][COUNT] > 0, "beats were counted before the second reset")
    await reset(dut, chip)
    got = await chip.read()
    check(got == [0, 0, 0, F_LEARNING, 0, 0, 0, 0, 0], f"bytes after the second reset {got}")
    run = await Run(dut, chip).feed(sig[:1800])
    check(run.mismatches == 0, "after the second reset the chip matches a fresh model")


# ---------------------------------------------------------------------------- 2
@cocotb.test()
async def test02_strobe(dut):
    """A 4-clock and a 400-clock STROBE pulse each count as exactly one sample."""
    chip = await start(dut)
    sig, _ = E.ecg([0.8] * 3, r_mv=1.0)
    widths = [(4, 96) if j % 2 == 0 else (400, 100) for j in range(len(sig))]
    run = await Run(dut, chip).feed(sig, widths=widths)
    check(len(run.rows) == len(sig) // 3, "one step per three strobes")
    check(run.mismatches == 0, "chip matches the model sample for sample")


# ---------------------------------------------------------------------------- 3
@cocotb.test()
async def test03_offset(dut):
    """10 s of the value 1024 keeps b, m and every probe at 0."""
    chip = await start(dut)
    zero = []

    def on_step(i, got, s):
        zero.append(got[PROBE_B] == 0 and got[PROBE_M] == 0 and got[PROBE_T] == 0)
        if not GL:
            u = internal(dut)
            zero.append(int(u.u_square.bh0.value) == 0 and int(u.u_mwi.m.value) == 0)

    run = await Run(dut, chip).feed(E.constant(1024, 2 if GL else 10), on_step=on_step)
    check(run.mismatches == 0, "chip matches the model")
    check(all(zero), "b, m and the probes stay 0")


# ---------------------------------------------------------------------------- 4
@cocotb.test(skip=GL)
async def test04_lowpass_impulse(dut):
    """One 1025 in a run of 1024 gives the model's 23-tap response every third sample."""
    chip = await start(dut)
    c2 = []

    async def watch():
        while True:
            await FallingEdge(dut.clk)
            if int(internal(dut).u_seq.st.value) == 1:          # comb step
                c2.append(sgn(int(internal(dut).u_lowpass.c2.value), 19))

    cocotb.start_soon(watch())
    run = await Run(dut, chip).feed([1024] * 30 + [1025] + [1024] * 60)
    want = [s["c2"] for s in run.snaps]
    check(c2[:len(want)] == want, f"CIC sum per step {c2[:len(want)]}, model {want}")
    check([v for v in want if v] == [3, 6, 9, 12, 9, 6, 3], "the decimated 23-tap triangle")
    check(run.mismatches == 0, "chip matches the model")


# ---------------------------------------------------------------------------- 5
@cocotb.test(skip=GL)
async def test05_lowpass_gain(dut):
    """A constant 1124 settles c at 112 (= 100 x 144 >>> 7)."""
    chip = await start(dut)
    cs = []
    run = await Run(dut, chip).feed(
        E.constant(1124, 2),
        on_step=lambda i, got, s: cs.append(sgn(int(internal(dut).u_highpass.hp.value) & 0xFFF, 12)))
    check(cs == [s["c"] for s in run.snaps], "c matches the model at every step")
    check(cs[-1] == 112, f"c settles at {cs[-1]}")
    check(run.mismatches == 0, "chip matches the model")


# ---------------------------------------------------------------------------- 6
@cocotb.test(skip=GL)
async def test06_lowpass_wrap(dut):
    """60 s of a full-scale 10 Hz square wave matches the model; q saturates, SAT sets."""
    chip = await start(dut)
    sq = [0 if (i // 18) % 2 else 2047 for i in range(60 * FS)]
    run = await Run(dut, chip).feed(sq)
    check(run.mismatches == 0, "chip matches the model for 60 s")
    check(any(s["q"] == 16383 for s in run.snaps), "q saturates")
    check(run.rows[-1][FLAGS] & F_SAT, "SAT is set")


# ---------------------------------------------------------------------------- 7
@cocotb.test(skip=GL)
async def test07_mains(dut):
    """A 1 mV, 60 Hz sine keeps |c| at 1 or less after the first 23 samples."""
    chip = await start(dut)
    sig = [1024 + round(200 * math.sin(2 * math.pi * 60 * i / FS)) for i in range(10 * FS)]
    cs = []
    run = await Run(dut, chip).feed(
        sig, on_step=lambda i, got, s: cs.append(sgn(int(internal(dut).u_highpass.hp.value) & 0xFFF, 12)))
    after = [abs(c) for i, c in enumerate(cs) if 3 * i + 2 >= 23]
    check(max(after) <= 1, f"max |c| after 23 samples = {max(after)}")
    check(run.mismatches == 0, "chip matches the model")


# ---------------------------------------------------------------------------- 8
@cocotb.test(skip=GL)
async def test08_highpass(dut):
    """A step returns b to 0 within 19 steps of c settling, matching the model."""
    chip = await start(dut)
    sig = E.constant(1024, 2) + E.constant(1224, 3)
    bs = []
    run = await Run(dut, chip).feed(
        sig, on_step=lambda i, got, s: bs.append(sgn(int(internal(dut).u_square.bh0.value), 12)))
    check(bs == [s["b"] for s in run.snaps], "b matches the model at every step")
    cfin = run.snaps[-1]["c"]
    settle = next(i for i, s in enumerate(run.snaps) if i > 240 and s["c"] == cfin)
    back = max(i for i, b in enumerate(bs) if b != 0) + 1
    dut._log.info(f"step input at step 240, c settles at {settle}, b back to 0 at {back}")
    check(back - settle <= 19, f"b back to 0 {back - settle} steps after c settles")
    check(run.mismatches == 0, "chip matches the model")


# ---------------------------------------------------------------------------- 9
@cocotb.test()
async def test09_beats(dut):
    """Synthetic beats of 0.2, 1 and 4 mV match the model in d, q and m; SAT stays clear."""
    chip = await start(dut)
    for mv in ([1.0] if GL else [0.2, 1.0, 4.0]):
        await reset(dut, chip)
        sig, _ = E.ecg([0.8] * 10, r_mv=mv)
        bad = []

        def on_step(i, got, s):
            if not GL:
                u = internal(dut)
                d = (int(u.u_square.absd.value), int(u.u_square.q.value), int(u.u_mwi.m.value))
                if d != (abs(s["d"]), s["q"], s["m"]):
                    bad.append((i, d, (abs(s["d"]), s["q"], s["m"])))

        run = await Run(dut, chip).feed(sig, on_step=on_step)
        peak_q = max(s["q"] for s in run.snaps)
        peak_m = max(s["m"] for s in run.snaps)
        dut._log.info(f"{mv} mV: peak q {peak_q}, peak m {peak_m}, beats {len(run.beats())}")
        check(not bad, f"{mv} mV: |d|, q, m differ at {bad[:3]}")
        check(run.mismatches == 0, f"{mv} mV: chip matches the model")
        check(not run.rows[-1][FLAGS] & F_SAT, f"{mv} mV: SAT clear")
        check(len(run.beats()) >= 8, f"{mv} mV: beats detected")


# ---------------------------------------------------------------------------- 10
@cocotb.test(skip=GL)
async def test10_learning(dut):
    """No BEAT in the first 240 steps; then SPKI equals half the largest learning peak."""
    chip = await start(dut)
    sig, _ = E.ecg([0.8] * 12, r_mv=1.0)
    spki = {}
    run = await Run(dut, chip).feed(
        sig, on_step=lambda i, got, s: spki.__setitem__(i, int(internal(dut).u_detect.spki.value)))
    check(all(r[COUNT] == 0 and r[8] == 0 for r in run.rows[:240]), "no BEAT in the first 240 steps")
    check(all(r[FLAGS] & F_LEARNING for r in run.rows[:239]), "LEARNING set for steps 0..238")
    check(not run.rows[239][FLAGS] & F_LEARNING, "LEARNING clear after step 239")
    peaks = [s["peak"][0] for s in run.snaps[:240] if s["peak"]]
    check(spki[239] == max(peaks) >> 1, f"SPKI {spki[239]}, largest learning peak {max(peaks)}")
    check(run.mismatches == 0, "chip matches the model")


# ---------------------------------------------------------------------------- 11
@cocotb.test()
async def test11_lockout(dut):
    """Two R waves 150 ms apart give one BEAT."""
    chip = await start(dut)
    sig, r = E.ecg([0.8] * 8 + [0.15, 0.65] + [0.8] * 4, r_mv=1.0)
    run = await Run(dut, chip).feed(sig)
    near = lambda x: [b for b in run.beats() if abs(b[1] - x) <= 18]     # 50 ms
    check(len(near(r[8])) == 1, "the first R wave of the pair is a beat")
    check(len(near(r[9])) == 0, "the second, 150 ms later, is not")
    check(len(near(r[10])) == 1, "the next beat is detected")
    check(run.mismatches == 0, "chip matches the model")


# ---------------------------------------------------------------------------- 12
@cocotb.test(skip=GL)
async def test12_twave(dut):
    """A broad bump 300 ms after an R wave, above THRI1 with under half the slope: TW, no BEAT."""
    chip = await start(dut)
    rr = [0.8] * 10
    _, r = E.ecg(rr)
    t0 = r[8] / FS + 0.30
    sig, r = E.ecg(rr, extra=[(t0, lambda t: 0.9 * math.exp(-0.5 * (t / 0.045) ** 2))])
    run = await Run(dut, chip).feed(sig)
    kb = round(t0 * FS) // 3
    tw = [s for s in run.snaps if s["peak"] and kb <= s["k"] <= kb + 40 and s["tw"]]
    check(len(tw) >= 1, "the bump is a peak above THRI1 rejected as a T wave")
    pk = tw[0]["peak"]
    prev = run.snaps[tw[0]["k"] - 1]
    thri1 = (3 * prev["npki"] + prev["spki"]) >> 2
    check(pk[0] > thri1, f"PEAKI {pk[0]} above THRI1 {thri1}")
    check(run.rows[tw[0]["k"]][FLAGS] & F_TW, "TW set")
    check(not [b for b in run.beats() if abs(b[1] - round(t0 * FS)) <= 54], "no BEAT for the bump")
    check(run.mismatches == 0, "chip matches the model")


# ---------------------------------------------------------------------------- 13
@cocotb.test()
async def test13_searchback(dut):
    """At 75 bpm, one beat between THRI2 and THRI1 is found by search-back."""
    chip = await start(dut)
    amps = [1.0] * 9 + [0.4] + [1.0] * 4
    sig, r = E.ecg([0.8] * 13, r_mv=amps)
    run = await Run(dut, chip).feed(sig)
    sb = [b for b in run.beats() if b[2]]
    check(len(sb) == 1, f"one search-back beat, got {sb}")
    k, est, _ = sb[0]
    model_sb = [(s["k"], 3 * s["k"] + 2 - 3 * s["lag"] - 38) for s in run.snaps if s["sb"]]
    check(model_sb == [(k, est)], f"search-back beat {k, est}, model {model_sb}")
    check(abs(est - r[9]) <= 54, f"R-wave estimate {est}, small beat at {r[9]}")
    prev = [b for b in run.beats() if b[0] < k][-1]
    kf_prev = (prev[1] + 36) // 3
    avg2 = run.snaps[k - 1]["avg2"]
    check(k - kf_prev == (53 * avg2 >> 5) + 1, "fires once 166% of RR_AVG2 has passed")
    check(run.mismatches == 0, "chip matches the model")


# ---------------------------------------------------------------------------- 14
@cocotb.test(skip=GL)
async def test14_irregular(dut):
    """RRs alternating 0.6 s and 1.0 s set IRREG and halve PROBE_T."""
    chip = await start(dut)
    sig, _ = E.ecg([0.8] * 8 + [0.6, 1.0] * 6, r_mv=3.0)
    run = await Run(dut, chip).feed(sig)
    irr = [i for i, r in enumerate(run.rows) if r[FLAGS] & F_IRREG]
    check(irr, "IRREG sets")
    ok = True
    for i in irr:
        s = run.snaps[i]
        full = min(((3 * s["npki"] + s["spki"]) >> 2) >> 8, 255)
        ok &= run.rows[i][PROBE_T] == full >> 1
    check(ok, "PROBE_T is half the regular threshold while IRREG is set")
    check(run.mismatches == 0, "chip matches the model")


# ---------------------------------------------------------------------------- 15
@cocotb.test(skip=GL)
async def test15_rate(dut):
    """75 bpm reads RR 96 and HR 75; a jump to 120 bpm reloads RR_AVG2 after 8 beats."""
    chip = await start(dut)
    sig, _ = E.ecg([0.8] * 12 + [0.5] * 12, r_mv=1.0)
    avg2 = {}
    run = await Run(dut, chip).feed(
        sig, on_step=lambda i, got, s: avg2.__setitem__(i, int(internal(dut).u_rr.sum2.value) >> 3))
    b = run.beats()
    slow = [run.rows[i] for i, _, _ in b[4:12]]
    check(all(abs(x[RR] - 96) <= 1 and abs(x[HR] - 75) <= 1 for x in slow), "RR 96 +-1, HR 75 +-1")
    fast = [i for i, _, _ in b if run.rows[i][RR] == 60]
    check(avg2[fast[6]] == 96 and avg2[fast[7]] == 60, "RR_AVG2 reloads at the 8th fast beat")
    check(abs(run.rows[fast[-1]][HR] - 120) <= 1, "HR 120 +-1 at 120 bpm")
    check(run.mismatches == 0, "chip matches the model")
