#!/usr/bin/env python3
# PT-360 record regression: chip (Verilator) against the bit-exact model
# Copyright (c) 2026 Anuj Gite
# SPDX-License-Identifier: MIT
"""
For each MIT-BIH record: feed the upper signal to the Verilator build of the
chip and to the Python model, compare the eight SEL bytes after every 120 Hz
step, and write the chip's beats as a WFDB annotation file (.pt360) for bxb.

    run.py --db mitdb --harness obj/harness --ann out [--minutes 10] [records...]

Exits non-zero if any byte of any step differs.
"""

import argparse
import os
import subprocess
import sys
import tempfile

import numpy as np
import wfdb

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import pt360_model  # noqa: E402

FS = 360
NAMES = ["RR", "HR", "LAG", "FLAGS", "BEAT_COUNT", "PROBE_B", "PROBE_M", "PROBE_T"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True, help="folder with the MIT-BIH .hea/.dat/.atr files")
    ap.add_argument("--harness", required=True, help="Verilator harness binary")
    ap.add_argument("--ann", required=True, help="folder for the .pt360 annotation files")
    ap.add_argument("--minutes", type=float, default=0, help="only the first N minutes (0: all)")
    ap.add_argument("records", nargs="*")
    a = ap.parse_args()

    recs = a.records or sorted(f[:-4] for f in os.listdir(a.db) if f.endswith(".hea"))
    os.makedirs(a.ann, exist_ok=True)
    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        for rec in recs:
            sig = wfdb.rdrecord(os.path.join(a.db, rec), physical=False, channels=[0]).d_signal[:, 0]
            if a.minutes:
                sig = sig[: int(a.minutes * 60 * FS)]
            sig = sig.astype(np.int16)
            sfile = os.path.join(tmp, rec + ".bin")
            bfile = os.path.join(tmp, rec + ".bytes")
            sig.tofile(sfile)
            subprocess.run([a.harness, sfile, bfile], check=True, stderr=subprocess.DEVNULL)
            chip = np.fromfile(bfile, dtype=np.uint8).reshape(-1, 8)
            _, rows = pt360_model.run_bytes(sig.tolist())
            model = np.array(rows, dtype=np.uint8).reshape(-1, 8)

            n = min(len(chip), len(model))
            diff = np.nonzero((chip[:n] != model[:n]).any(axis=1))[0]
            ok = len(chip) == len(model) and len(diff) == 0
            beats = pt360_model.beats_from_bytes(chip.tolist())
            est = np.array([e for _, e, _ in beats], dtype=np.int64)
            est = np.sort(est[(est >= 0) & (est < len(sig))])
            wfdb.wrann(rec, "pt360", est, symbol=["N"] * len(est), write_dir=a.ann)
            print(f"{rec}: {len(chip)} steps, {len(beats)} beats, "
                  f"{'match' if ok else 'MISMATCH'}", flush=True)
            if not ok:
                bad += 1
                if len(chip) != len(model):
                    print(f"    chip {len(chip)} steps, model {len(model)} steps")
                for k in diff[:5]:
                    cols = [f"{NAMES[j]} chip {chip[k, j]} model {model[k, j]}"
                            for j in range(8) if chip[k, j] != model[k, j]]
                    print(f"    step {k}: " + "; ".join(cols))
    print(f"{len(recs) - bad} of {len(recs)} records match the model")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
