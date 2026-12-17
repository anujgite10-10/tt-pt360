# PT-360: synthetic ECG for the tests
# Copyright (c) 2026 Anuj Gite
# SPDX-License-Identifier: MIT
"""Synthetic lead-II-like beats at 360 Hz in MIT-BIH units (200 counts/mV,
1024 = 0 V). Each beat is a sum of Gaussian waves: P, Q, R, S and T."""

import math

FS = 360
COUNTS_PER_MV = 200

# (name, centre in s relative to R, width sigma in s, amplitude relative to R)
WAVES = [
    ("P", -0.200, 0.025, 0.15),
    ("Q", -0.030, 0.008, -0.10),
    ("R", 0.000, 0.010, 1.00),
    ("S", 0.030, 0.010, -0.25),
    ("T", 0.280, 0.050, 0.30),
]


def beat_shape(t, r_mv, waves=WAVES, t_scale=1.0):
    """Value in mV at time t (s) from an R wave of r_mv. P, Q, S and T scale with R."""
    v = 0.0
    for _, c, w, a in waves:
        v += a * r_mv * math.exp(-0.5 * ((t - c * t_scale) / w) ** 2)
    return v


def ecg(rr_list, r_mv=1.0, lead_in=1.0, tail=1.0, extra=None):
    """Samples for a list of RR intervals (s). The first R wave is at lead_in.

    `r_mv` is a number or a list (one amplitude per beat).
    `extra` is a list of (time s, function t -> mV) added on top, for bumps.
    Returns (samples, list of R-wave sample indices)."""
    r_times = [lead_in]
    for rr in rr_list:
        r_times.append(r_times[-1] + rr)
    n = int((r_times[-1] + tail) * FS)
    amps = r_mv if isinstance(r_mv, (list, tuple)) else [r_mv] * len(r_times)
    mv = [0.0] * n
    for rt, a in zip(r_times, amps):
        lo = max(0, int((rt - 0.5) * FS))
        hi = min(n, int((rt + 0.6) * FS))
        for i in range(lo, hi):
            mv[i] += beat_shape(i / FS - rt, a)
    for t0, f in (extra or []):
        lo = max(0, int((t0 - 0.5) * FS))
        hi = min(n, int((t0 + 0.5) * FS))
        for i in range(lo, hi):
            mv[i] += f(i / FS - t0)
    samples = [max(0, min(2047, 1024 + round(v * COUNTS_PER_MV))) for v in mv]
    return samples, [round(rt * FS) for rt in r_times]


def constant(value, seconds):
    return [value] * int(seconds * FS)
