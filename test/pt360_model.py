# PT-360: bit-exact integer model of the chip
# Copyright (c) 2026 Anuj Gite
# SPDX-License-Identifier: MIT
"""Reference model of PT-360, a fixed-point Pan-Tompkins QRS detector.

Every stage and decision rule works on integers with the chip's word widths,
so the RTL must match this model on every probe at every 120 Hz step.

Feed one 360 Hz sample (0..2047, 1024 = 0 V) per call to ``sample``. Every
third call (strobes 2, 5, 8, ... after reset) runs one 120 Hz step and returns
True; the step's results are then in the attributes and in ``byte(sel)``.
"""

LEARN_STEPS = 240    # 2 s of learning after reset
LOCKOUT = 24         # a peak this close to the last QRS (in steps) is ignored
TWAVE = 43           # T-wave test window
BEAT_STEPS = 12      # BEAT pin width
LOBE_TIMEOUT = 24    # a lobe ends this many steps after its maximum
HR_NUM = 7200        # 60 s x 120 steps/s


def wrap(v, bits):
    """Two's complement wrap to `bits` bits."""
    v &= (1 << bits) - 1
    return v - (1 << bits) if v >> (bits - 1) else v


def sat12(v):
    return max(-2048, min(2047, v))


class PT360:
    def __init__(self):
        self.reset()

    # ------------------------------------------------------------------ reset
    def reset(self):
        self.phase = 0                # strobe phase, 0..2
        self.k = -1                   # index of the last 120 Hz step
        # low-pass: second-order CIC, R = 3, M = 4 (19-bit wrapping registers)
        self.i1 = 0
        self.i2 = 0
        self.comb1 = [0] * 4          # I2 at steps k-1 .. k-4
        self.comb2 = [0] * 4          # C1 at steps k-1 .. k-4
        # high-pass
        self.hp = [0] * 19            # c[k-1] .. c[k-19]
        self.hp_sum = 0               # c[k-1] + ... + c[k-19], 16-bit
        # derivative
        self.bh = [0] * 2             # b[k-1], b[k-2]
        # moving-window integrator
        self.qh = [0] * 18            # q[k-1] .. q[k-18]
        self.msum = 0                 # q[k-1] + ... + q[k-18], 19-bit
        # peak finder
        self.lobe_max = 0             # 19 b
        self.lobe_age = 0             # 5 b
        self.bmax = 0                 # 11 b, largest |b| in the lobe
        self.bmax_age = 0             # 8 b
        self.dmax = 0                 # 12 b, largest |d| in the lobe
        # signal and noise levels
        self.spki = 0                 # 19 b
        self.npki = 0                 # 19 b
        self.spkf = 0                 # 11 b
        self.npkf = 0                 # 11 b
        self.last_slope = 0           # 12 b
        # search-back candidate
        self.cand_valid = False
        self.cand_pi = 0              # 19 b
        self.cand_pf = 0              # 11 b
        self.cand_age = 0             # 9 b
        # timers
        self.t_qrs = 1023             # steps since the last QRS's R wave, 10 b
        self.have_qrs = False
        self.learn = 0                # 8 b
        self.learning = True
        # RR tracker
        self.rr_valid = False
        self.fifo1 = [0] * 8          # last 8 RRs
        self.fifo2 = [0] * 8          # last 8 RRs inside the limits
        self.sum1 = 0                 # 12 b
        self.sum2 = 0                 # 12 b
        self.outliers = 0             # 3 b
        self.irreg = False
        # outputs
        self.rr = 0                   # 9 b
        self.hr = 0                   # 8 b
        self.lag = 0                  # 9 b
        self.count = 0                # 8 b
        self.flag_sb = False
        self.flag_tw = False
        self.flag_sat = False
        self.beat_timer = 0
        self.probe_b = 0
        self.probe_m = 0
        self.probe_t = 0
        # values of the last step, for inspection
        self.c2 = self.c = self.b = self.d = self.q = self.m = 0
        self.peak_now = None          # (PEAKI, PEAKF, SLOPE, age) if a lobe ended
        self.beat_now = False         # a QRS was decided at this step
        self.sb_now = False

    # ------------------------------------------------------------ derived
    def thresholds(self):
        """THRI1, THRI2, THRF1, THRF2 from the current levels."""
        thri1 = self.npki + ((self.spki - self.npki) >> 2)
        thrf1 = self.npkf + ((self.spkf - self.npkf) >> 2)
        if self.irreg:
            thri1 >>= 1
            thrf1 >>= 1
        return thri1, thri1 >> 1, thrf1, thrf1 >> 1

    def rr_avg1(self):
        return self.sum1 >> 3

    def rr_avg2(self):
        return self.sum2 >> 3

    @staticmethod
    def limits(avg2):
        """RR_LOW (92 %), RR_HIGH (116 %), RR_MISSED (166 %)."""
        return (59 * avg2) >> 6, (37 * avg2) >> 5, (53 * avg2) >> 5

    @property
    def beat(self):
        return self.beat_timer > 0

    def flags(self):
        return (int(self.learning) | int(self.irreg) << 1 | int(self.flag_sb) << 2
                | int(self.flag_tw) << 3 | int(self.flag_sat) << 4 | (self.rr >> 8) << 5
                | (self.lag >> 8) << 6 | int(self.beat) << 7)

    def byte(self, sel):
        return [self.rr & 255, self.hr, self.lag & 255, self.flags(), self.count,
                self.probe_b, self.probe_m, self.probe_t][sel]

    def bytes(self):
        return [self.byte(s) for s in range(8)]

    # ------------------------------------------------------------ 360 Hz
    def sample(self, s):
        """One input sample, 0..2047. Returns True when a 120 Hz step ran."""
        x = (s & 2047) - 1024
        self.i1 = wrap(self.i1 + x, 19)
        self.i2 = wrap(self.i2 + self.i1, 19)
        if self.phase == 2:
            self.phase = 0
            self._step()
            return True
        self.phase += 1
        return False

    # ------------------------------------------------------------ 120 Hz
    def _step(self):
        self.k += 1

        # --- filters
        c1 = wrap(self.i2 - self.comb1[3], 19)
        c2 = wrap(c1 - self.comb2[3], 19)
        self.comb1 = [self.i2] + self.comb1[:3]
        self.comb2 = [c1] + self.comb2[:3]
        c = c2 >> 7                                   # 12-bit signed

        s_new = wrap(self.hp_sum + c - self.hp[18], 16)
        y = 19 * self.hp[8] - s_new                   # 19 c[k-9] - (c[k] + ... + c[k-18])
        yb = y >> 4
        b = sat12(yb)
        self.hp = [c] + self.hp[:18]
        self.hp_sum = s_new

        d = b - self.bh[1]                            # 13-bit signed
        self.bh = [b, self.bh[0]]

        sq = (d * d) >> 4
        q = min(sq, 16383)                            # 14-bit unsigned

        m = (self.msum + q - self.qh[17]) & ((1 << 19) - 1)
        self.qh = [q] + self.qh[:17]
        self.msum = m

        if b != yb or q != sq:
            self.flag_sat = True
        self.c2, self.c, self.b, self.d, self.q, self.m = c2, c, b, d, q, m

        # --- timers advance one step
        if self.beat_timer:
            self.beat_timer -= 1
        self.t_qrs = min(self.t_qrs + 1, 1023)
        if self.cand_valid:
            self.cand_age = min(self.cand_age + 1, 511)
        self.lobe_age = min(self.lobe_age + 1, 31)
        self.bmax_age = min(self.bmax_age + 1, 255)

        # --- peak finder
        if m > self.lobe_max:
            self.lobe_max = m
            self.lobe_age = 0
        ab = min(abs(b), 2047)
        if ab > self.bmax:
            self.bmax = ab
            self.bmax_age = 0
        ad = abs(d)
        if ad > self.dmax:
            self.dmax = ad
        peak = None
        if self.lobe_max and (m < (self.lobe_max >> 1) or self.lobe_age >= LOBE_TIMEOUT):
            peak = (self.lobe_max, self.bmax, self.dmax, self.bmax_age)
            self.lobe_max = self.lobe_age = self.bmax = self.bmax_age = self.dmax = 0

        self.peak_now = peak

        # --- classifier
        self.beat_now = False
        self.sb_now = False
        if peak:
            pi, pf, slope, age = peak
            if self.learning:
                self.spki = max(self.spki, pi)
                self.spkf = max(self.spkf, pf)
            else:
                rr = self.t_qrs - age
                if not (self.have_qrs and rr <= LOCKOUT):
                    thri1, thri2, thrf1, thrf2 = self.thresholds()
                    qrs = pi > thri1 and pf > thrf1
                    if qrs and self.have_qrs and rr <= TWAVE and slope < (self.last_slope >> 1):
                        qrs = False
                        self.flag_tw = True
                    if qrs:
                        self.spki += (pi - self.spki) >> 3
                        self.spkf += (pf - self.spkf) >> 3
                        self.last_slope = slope
                        self._qrs(rr, age, sb=False)
                    else:
                        self.npki += (pi - self.npki) >> 3
                        self.npkf += (pf - self.npkf) >> 3
                        # search-back candidate: above both lower thresholds,
                        # larger than the stored one, and outside the T-wave window
                        if (pi > thri2 and pf > thrf2
                                and not (self.have_qrs and rr <= TWAVE)
                                and (not self.cand_valid or pi > self.cand_pi)):
                            self.cand_valid = True
                            self.cand_pi, self.cand_pf, self.cand_age = pi, pf, age

        # --- search-back
        if (not self.beat_now and not self.learning and self.rr_valid and self.cand_valid
                and self.t_qrs > self.limits(self.rr_avg2())[2]):
            pi, pf, age = self.cand_pi, self.cand_pf, self.cand_age
            self.spki += (pi - self.spki) >> 2
            self.spkf += (pf - self.spkf) >> 2
            self._qrs(self.t_qrs - age, age, sb=True)

        # --- learning
        if self.learning:
            self.learn += 1
            if self.learn == LEARN_STEPS:
                self.learning = False
                self.spki >>= 1
                self.spkf >>= 1
                self.npki = 0
                self.npkf = 0

        # --- outputs
        self.probe_b = (b >> 4) & 255
        self.probe_m = min(m >> 8, 255)
        self.probe_t = min(self.thresholds()[0] >> 8, 255)

    def _qrs(self, rr, age, sb):
        if self.have_qrs:
            self.rr = min(rr, 511)
            self._rr_update(self.rr)
        self.have_qrs = True
        self.t_qrs = age
        self.cand_valid = False
        self.lag = min(age, 511)
        self.count = (self.count + 1) & 255
        self.flag_sb = sb
        self.flag_tw = False
        self.beat_timer = BEAT_STEPS
        self.beat_now = True
        self.sb_now = sb

    def _rr_update(self, rr):
        if not self.rr_valid:
            self.fifo1 = [rr] * 8
            self.fifo2 = [rr] * 8
            self.sum1 = self.sum2 = rr << 3
            self.rr_valid = True
        else:
            low, high, _ = self.limits(self.rr_avg2())
            inside = low <= rr <= high
            self.sum1 += rr - self.fifo1[7]
            self.fifo1 = [rr] + self.fifo1[:7]
            if inside:
                self.sum2 += rr - self.fifo2[7]
                self.fifo2 = [rr] + self.fifo2[:7]
                self.outliers = 0
            elif self.outliers == 7:
                self.fifo2 = list(self.fifo1)
                self.sum2 = self.sum1
                self.outliers = 0
            else:
                self.outliers += 1
            low, high, _ = self.limits(self.rr_avg2())
            if all(low <= v <= high for v in self.fifo1):
                self.fifo2 = list(self.fifo1)
                self.sum2 = self.sum1
                self.irreg = False
            else:
                self.irreg = True
        self.hr = min(HR_NUM // self.rr_avg1(), 255)


def run(samples):
    """Run a whole record. Returns the model and a list of beats, each
    (strobe index s, step k, R-wave sample estimate, LAG, search-back)."""
    dut = PT360()
    beats = []
    for s, v in enumerate(samples):
        if dut.sample(int(v)) and dut.beat_now:
            beats.append((s, dut.k, s - 3 * dut.lag - 38, dut.lag, dut.sb_now))
    return dut, beats


def run_bytes(samples):
    """Run a record and return the model and the eight SEL bytes after every
    step, one row per step (as the host reads them)."""
    dut = PT360()
    rows = []
    for v in samples:
        if dut.sample(int(v)):
            rows.append(dut.bytes())
    return dut, rows


def beats_from_bytes(rows):
    """Beats as the host sees them: BEAT_COUNT changes after step k (strobe
    s = 3k + 2); the R wave was sample s - 3 LAG - 38. Returns (s, estimate, sb)."""
    beats = []
    last = 0
    for k, r in enumerate(rows):
        if r[4] != last:
            last = r[4]
            s = 3 * k + 2
            lag = r[2] | ((r[3] >> 6) & 1) << 8
            beats.append((s, s - 3 * lag - 38, (r[3] >> 2) & 1))
    return beats
