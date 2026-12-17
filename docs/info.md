<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

PT-360 is a fixed-point Pan-Tompkins QRS detector. It takes one ECG lead as 11-bit samples at
360 Hz (0 to 2047, 1024 = 0 V, the MIT-BIH format), finds each heartbeat, and reports the RR
interval, the heart rate and the time of the R wave.

**Filters.** The input first passes a second-order CIC low-pass (R = 3, M = 4) that also divides
the rate by 3, so everything after it runs at 120 Hz. Then come the 1985 stages, rescaled so each
keeps its 1985 time span at the new rate:

| Stage      | Operation                                              | Word            |
|------------|--------------------------------------------------------|-----------------|
| Offset     | x = s - 1024                                           | 11-bit signed   |
| Low-pass   | two cascaded 12-sample sums, every third kept; c = sum >>> 7 | 19-bit wrapping |
| High-pass  | y = 19 c[k-9] - (c[k] + ... + c[k-18]); b = sat12(y >>> 4) | 12-bit signed   |
| Derivative | d = b[k] - b[k-2]                                      | 13-bit signed   |
| Squaring   | q = min(d^2 >> 4, 16383)                               | 14-bit          |
| Integrator | m = q[k] + ... + q[k-17] (150 ms)                      | 19-bit          |

**Decisions.** Once per 120 Hz step a peak finder marks the top of each integrator lobe (PEAKI),
the largest band-pass value in it (PEAKF) and the steepest slope. Two adaptive thresholds per
signal follow the signal and noise peak levels; a peak above both thresholds is a QRS, unless it
comes within 358 ms of the last QRS with under half its slope (a T wave). Peaks within 200 ms of
a QRS are ignored. If no QRS is found within 166% of the average RR interval, the largest peak
between the lower and upper thresholds is taken (search-back). The thresholds learn from the first
2 s after reset and are halved while the rhythm is irregular.

**Datapath.** A sequencer runs each 120 Hz step in 44 clocks: the filter stages, a 9-step
shift-add square, the peak finder, the decisions, the RR averages and a restoring divider for the
heart rate. Every delay line (low-pass combs, high-pass, derivative, integrator, the two RR FIFOs)
clocks through its own `sky130_fd_sc_hd__dlclkp` gate, so it sees one clock edge per step.

### Output bytes

SEL (uio[6:4]) picks the byte on uo_out:

| SEL | Byte       | Meaning                                                                  |
|-----|------------|--------------------------------------------------------------------------|
| 0   | RR[7:0]    | last RR interval in 1/120 s steps; RR[8] in FLAGS; saturates at 511      |
| 1   | HR         | 7200 / RR_AVG1 in beats per minute, saturating at 255; 0 until the first RR |
| 2   | LAG[7:0]   | 120 Hz steps from the R wave to the beat decision; LAG[8] in FLAGS       |
| 3   | FLAGS      | [0] LEARNING [1] IRREG [2] SB [3] TW [4] SAT [5] RR[8] [6] LAG[8] [7] BEAT |
| 4   | BEAT_COUNT | beats since reset, wrapping at 256                                       |
| 5   | PROBE_B    | b[11:4], the band-pass output, signed                                    |
| 6   | PROBE_M    | min(m >> 8, 255), the integrator output                                  |
| 7   | PROBE_T    | min(THRI1 >> 8, 255), the integrator threshold                           |

BEAT (uio[7]) is high for 12 steps (100 ms) after each QRS.

## How to test

Run the clock at 1 to 50 MHz (10 MHz nominal) and release rst_n.

1. Put a sample on SAMPLE (ui[7:0], uio[2:0]) and raise STROBE (uio[3]) for at least 4 clocks,
   360 times a second. Keep SAMPLE steady from 1 clock before the rising edge to 4 clocks after it.
2. Hold STROBE low for at least 4 clocks between samples.
3. Results change after every third strobe (strobes 2, 5, 8, ... after reset). Read them 256
   clocks or more after such a strobe.
4. When BEAT_COUNT changes, read RR, HR, LAG and FLAGS. The R wave was input sample
   s - 3 * LAG - 38, where s is the strobe after which the count changed.

Reading SEL 6 and SEL 7 after every update plots the integrator against its threshold.

## External hardware

A microcontroller or the RP2040 on the demo board to stream ECG samples (for example a MIT-BIH
record) and read the bytes; any 0 to 2047 ECG front end works the same way.
