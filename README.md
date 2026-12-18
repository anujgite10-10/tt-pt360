# PT-360: Pan-Tompkins heartbeat detector

<p align="center">
  <a href="https://github.com/anujgite10-10/tt-pt360/actions/workflows/test.yaml"><img src="https://img.shields.io/badge/test-passing-2EA043?logo=github" alt="test passing"></a>
  <a href="https://github.com/anujgite10-10/tt-pt360/actions/workflows/gds.yaml"><img src="https://img.shields.io/badge/gds-passing-2EA043?logo=github" alt="gds passing"></a>
  <a href="https://github.com/anujgite10-10/tt-pt360/actions/workflows/regress.yaml"><img src="https://img.shields.io/badge/mitdb-passing-2EA043?logo=github" alt="mitdb passing"></a>
  <a href="https://github.com/anujgite10-10/tt-pt360/actions/workflows/docs.yaml"><img src="https://img.shields.io/badge/docs-passing-2EA043?logo=github" alt="docs passing"></a>
  <img src="https://img.shields.io/badge/PDK-SkyWater%20130%20nm-22D3EE" alt="SkyWater 130 nm">
  <img src="https://img.shields.io/badge/Tiny%20Tapeout-3x2%20tiles-A78BFA" alt="Tiny Tapeout 3x2">
  <img src="https://img.shields.io/badge/HDL-Verilog-F472B6" alt="Verilog">
  <img src="https://img.shields.io/badge/license-MIT-8B949E" alt="MIT license">
</p>

> *The 1985 Pan-Tompkins QRS detector, in fixed point and in silicon.*

**PT-360** is a heartbeat (QRS) detector chip, written in Verilog for the SkyWater 130 nm process and
built through [Tiny Tapeout](https://tinytapeout.com). It takes one ECG lead as 11-bit samples at
360 Hz, the format of the MIT-BIH Arrhythmia Database, and runs the Pan-Tompkins algorithm in fixed
point: a CIC low-pass that also brings the rate down to 120 Hz, a high-pass, a derivative, squaring
and a 150 ms moving-window integrator, then adaptive thresholds with T-wave rejection and
search-back. For every beat it raises a BEAT pin and reports the RR interval, the heart rate and the
time of the R wave. On all 48 MIT-BIH records, scored with `bxb`, it finds 99.78% of the beats with
99.26% positive predictivity, and the chip matches its bit-exact Python model byte for byte.
The design fills six Tiny Tapeout tiles (509 × 226 µm) and meets timing at 50 MHz in all nine timing corners.

<p align="center">
  <img src="docs/images/chip_annotated.png" alt="GDS render of PT-360 with the CIC low-pass, high-pass, derivative and square, integrator, QRS detector, RR tracker and sequencer outlined and labelled, 508.76 by 225.76 µm" width="96%">
</p>

<p align="center"><b>3D view:</b> <a href="https://anujgite10-10.github.io/tt-pt360/">anujgite10-10.github.io/tt-pt360</a></p>

---

## 🫀 At a glance

| | |
|---|---|
| **Input** | one ECG lead, 11-bit samples at 360 Hz (0 to 2047, 1024 = 0 V), one STROBE per sample |
| **Processing rate** | 120 Hz, after a CIC low-pass (R = 3, M = 4, N = 2) that also decimates by 3 |
| **Outputs** | BEAT pin (high 100 ms per beat) and eight bytes: RR, HR, LAG, FLAGS, BEAT_COUNT and three probes |
| **Accuracy, MIT-BIH** | 48 records, `bxb`: sensitivity 99.78%, positive predictivity 99.26% |
| **Beat timing** | R wave placed to a median 0.0 ms (IQR ±2.8 ms); BEAT a median 275 ms after the R wave |
| **Datapath** | one 120 Hz step in 74 clocks: 9-step shift-add square, shift-add RR limits, restoring divider for HR |
| **Clock gating** | 10 `sky130_fd_sc_hd__dlclkp` gates: each delay line and RR FIFO clocks only when it shifts |
| **Clock** | 10 MHz nominal, works from 1 MHz; timing closed at 50 MHz in all nine corners |
| **Size** | 5,941 cells after place and route (1,363 flip-flops), Tiny Tapeout 3x2 tiles |
| **Power** | 35.8 µW at a 1 MHz clock (99.5 nJ per input sample), 357 µW at 10 MHz: OpenSTA, typical corner, activity from record 100 |

---

## 📈 Accuracy on MIT-BIH

| | Scored | Beats | True positives | False negatives | False positives | Sensitivity | Positive predictivity |
|---|---|---:|---:|---:|---:|---:|---:|
| **PT-360**, `bxb` | from 5 min (AAMI EC57) | 91,285 | 91,086 | 199 | 676 | **99.78%** | **99.26%** |
| PT-360, `bxb -f 0` | whole records | 109,494 | 109,178 | 316 | 708 | 99.71% | 99.36% |
| Pan and Tompkins, 1985 [1] | whole records | 116,137 | 115,860 | 277 | 507 | 99.76% | 99.56% |

<p align="center">
  <img src="docs/images/pt360_accuracy.png" alt="Sensitivity and positive predictivity for each of the 48 MIT-BIH records; the lowest are records 203 (98.63% sensitivity) and 114 (85.18% positive predictivity)" width="92%">
</p>

---

## 〰️ Signal chain

| Stage | Rate | Integer operation | Delay | Word |
|---|---|---|---|---|
| Offset | 360 Hz | x = s − 1024 | 0 | 11-bit signed |
| Low-pass, ÷ 3 | 360 → 120 Hz | second-order CIC, R = 3, M = 4: two cascaded 12-sample sums, every third output kept; c = sum ⋙ 7 | 30.6 ms | 19-bit wrapping; c 12-bit |
| High-pass | 120 Hz | y = 19·c[k−9] − (c[k] + … + c[k−18]); b = sat12(y ⋙ 4) | 75 ms | 16-bit running sum; b 12-bit |
| Derivative | 120 Hz | d = b[k] − b[k−2] | 8.3 ms | 13-bit |
| Squaring | 120 Hz | q = min(d² ≫ 4, 16383) | 0 | 14-bit |
| Integrator | 120 Hz | m = q[k] + … + q[k−17], 150 ms | 70.8 ms | 19-bit |

<p align="center">
  <img src="docs/images/pt360_filters.png" alt="Band-pass gain of PT-360 against the 1985 filters, 4.85 to 11.47 Hz at minus 3 dB, and the CIC low-pass response with its nulls at 60 and 120 Hz" width="92%">
</p>

## 🧭 Decision rules

| Rule | PT-360, once per 120 Hz step | 1985 [1] |
|---|---|---|
| Learning | 240 steps (2 s): SPK holds the largest peak; then SPK ≫ 1, NPK = 0 | 2 s learning phase |
| Peak | top of an integrator lobe: PEAKI = max m, PEAKF = max \|b\|, SLOPE = max \|d\| | local maximum |
| Lockout | RR ≤ 24 steps (200 ms): ignored | 200 ms |
| Thresholds | THR1 = NPK + ((SPK − NPK) ⋙ 2), halved while IRREG; THR2 = THR1 ≫ 1 | eqs. 14, 15, 19, 20, 22, 23 |
| QRS | above THRI1 and THRF1: SPK ← SPK + ((PEAK − SPK) ⋙ 3), BEAT | eqs. 12, 17 |
| T wave | RR ≤ 43 steps (358 ms) and SLOPE < ½ of the last QRS's: noise | 360 ms, half the slope |
| Noise | NPK ← NPK + ((PEAK − NPK) ⋙ 3) | eqs. 13, 18 |
| Search-back | no QRS for 53/32 · RR_AVG2 (166%): the largest noise peak above THRI2 and THRF2, outside the T-wave window, becomes a QRS; SPK ← SPK + ((PEAK − SPK) ⋙ 2) | eqs. 16, 21; T-wave window as in [3] |
| RR averages | RR_AVG1: last 8 RRs; RR_AVG2: last 8 RRs within 59/64 and 37/32 of RR_AVG2, reloaded after 8 outliers | eqs. 24–29 |
| Heart rate | HR = 7200 / RR_AVG1 bpm, saturating at 255 | — |

---

## 🔭 Architecture

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontFamily": "Inter, Segoe UI, Helvetica, Arial, sans-serif", "fontSize": "14px", "primaryColor": "#ffffff", "primaryTextColor": "#1f2328", "primaryBorderColor": "#1f2328", "lineColor": "#57606a", "edgeLabelBackground": "#eaeef2", "tertiaryColor": "#f6f8fa"}}}%%
flowchart TB
    PIN_IN["<b>Host to chip</b><br/>SAMPLE[10:0] · STROBE, 360 Hz"]

    subgraph FILT["Filters · one step per three samples (120 Hz)"]
        direction LR
        OFF["Offset<br/>x = s − 1024"] --> CIC["CIC low-pass<br/>R = 3, M = 4, N = 2<br/>÷ 3 · c = sum ≫ 7"] --> HP["High-pass<br/>19 c(k−9) − Σ c(k…k−18)<br/>b = sat12(y ≫ 4)"] --> DER["Derivative<br/>d = b(k) − b(k−2)"] --> SQ["Square<br/>q = min(d² ≫ 4, 16383)"] --> MWI["Integrator<br/>m = Σ q(k…k−17), 150 ms"]
    end

    subgraph DET["Detector"]
        direction LR
        PK["Peak finder<br/>PEAKI · PEAKF · slope"] --> THR{"Above THRI1<br/>and THRF1?"}
        THR -->|yes| TW{"T wave?<br/>RR ≤ 358 ms and<br/>slope < half"}
        TW -->|no| QRS["QRS<br/>SPK += (PEAK − SPK) ≫ 3"]
        TW -->|yes| NOISE["Noise<br/>NPK += (PEAK − NPK) ≫ 3"]
        THR -->|no| NOISE
        NOISE --> CAND["Search-back candidate<br/>above THR2, past the T-wave window"]
        CAND -->|"no QRS for 166% of RR_AVG2"| QRS
    end

    subgraph RRT["RR tracker"]
        direction LR
        F1[("FIFO1<br/>last 8 RRs")] --> AV["RR_AVG1 · RR_AVG2<br/>LOW 92% · HIGH 116% · MISSED 166%"] --> HRD["HR = 7200 / RR_AVG1<br/>restoring divider"]
        F2[("FIFO2<br/>last 8 regular RRs")] --> AV
    end

    PIN_OUT["<b>Chip to host</b><br/>BEAT pin · uo_out by SEL:<br/>RR · HR · LAG · FLAGS · BEAT_COUNT · PROBE_B · PROBE_M · PROBE_T"]

    PIN_IN --> FILT
    MWI -->|m| PK
    HP -.->|"b"| PK
    DER -.->|"d"| PK
    QRS -->|RR| RRT
    RRT -->|"limits, IRREG"| DET
    QRS --> PIN_OUT
    RRT --> PIN_OUT

    classDef pins fill:#eaeef2,stroke:#57606a,color:#1f2328
    classDef filt fill:#e3eefa,stroke:#1f4e79,color:#1f2328
    classDef beat fill:#fbe7f1,stroke:#a3166f,color:#1f2328
    classDef plain fill:#ffffff,stroke:#57606a,color:#1f2328
    class PIN_IN,PIN_OUT pins
    class OFF,CIC,HP,DER,SQ,MWI filt
    class QRS beat
    class PK,THR,TW,NOISE,CAND,F1,F2,AV,HRD plain
    style FILT fill:#f3f8fd,stroke:#1f4e79,color:#1f2328
    style DET fill:#fdf5f9,stroke:#a3166f,color:#1f2328
    style RRT fill:#f6f8fa,stroke:#57606a,color:#1f2328
```

---

## ⏱️ Beat timing

<p align="center">
  <img src="docs/images/pt360_record119.png" alt="Ten seconds of MIT-BIH record 119 through the chip: the ECG, the band-pass output, the integrator against its threshold, and the BEAT pin, 12 of 12 beats found" width="92%">
</p>

<p align="center">
  <img src="docs/images/pt360_timing.png" alt="Histograms over MIT-BIH: R-wave estimate error, median 0.0 ms; and R wave to beat decision, median 275 ms" width="92%">
</p>

| Measure (48 records, model = chip) | Median | Spread |
|---|---:|---|
| R-wave estimate s − 3·LAG − 38 minus the reference R wave | 0.0 ms | IQR −2.8 to +2.8 ms; 95% within 30.6 ms |
| R wave to BEAT, threshold beats (90,890) | 272 ms | maximum 425 ms |
| R wave to BEAT, search-back beats (197) | 703 ms | maximum 1,769 ms |

---

## 🔬 The chip

<p align="center">
  <img src="docs/images/chip_layout_modules.png" alt="Placed and routed PT-360 with every cell coloured by RTL module, and a bar chart of cell area by module; the QRS detector takes 30.1% of the logic area" width="96%">
</p>

<p align="center">
  <img src="docs/images/chip_floorplan_clock_density.png" alt="Three views of the die: floorplan with power stripes and the 43 I/O pins; the clock tree with its ungated branch and 10 gated branches; and standard-cell density in 10 µm bins" width="96%">
</p>

### Sign-off

| Check (Tiny Tapeout GDS run) | Result |
|---|---|
| DRC (Magic), routing DRC, LVS, antenna | 0 errors, 0 violations |
| Tiny Tapeout precheck | pass |
| Gate-level simulation of the routed netlist | tests 1, 2, 3, 9, 11 and 13 pass |
| Setup at 50 MHz, all 9 corners | **0 violations**, worst slack +3.05 ns |
| Hold, all 9 corners | **0 violations**, worst slack +0.11 ns, no hold delay cells |
| Typical corner (tt, 25 °C, 1.80 V) | setup slack +9.26 ns: f<sub>max</sub> ≈ 93 MHz |
| Slow corner (ss, 100 °C, 1.60 V) | setup slack +3.35 ns (+3.05 ns at maximum wire RC): f<sub>max</sub> ≈ 60 MHz (59 MHz) |
| Utilisation | 68.7 % of the 110,874 µm² core (5,941 logic cells, tap cells included) |
| Clock constraints | setup uncertainty 0.25 ns, hold uncertainty 0.05 ns ([`src/pt360.sdc`](src/pt360.sdc)), ±5 % derate |
| Max-slew and max-capacitance checks | warnings only: 264 slew at the typical corner; 1,455 slew and 8 capacitance at the slow corner |

### Timing closure

| Build | Hold delay cells | Detailed routing | Setup slack, ss at max RC |
|---|---:|---|---:|
| 2x2 tiles | — | global placement failed: the cells need 93 % of the core | — |
| 3x2, setup and hold uncertainty 0.25 ns | — | stalled at 107 violations, shorts and spacing on met1 and met2 | — |
| 4x2, setup and hold uncertainty 0.25 ns | 1,075 | 0 violations | −0.03 ns |
| **3x2, hold uncertainty 0.05 ns, control decodes from flip-flops (this design)** | **0** | **0 violations** | **+3.05 ns** |

### Storage

| Block | RTL module | Flip-flops, spec estimate | Flip-flops, routed chip |
|---|---|---:|---:|
| Input: synchroniser, edge detect, sample | `pt360_input` | 14 | 18 |
| CIC low-pass: 2 integrators, 2 combs × 4 × 19 b, phase | `pt360_lowpass` | 192 | 190 |
| High-pass: 20 × 12 b line, 16 b running sum | `pt360_highpass` | 244 | 256 |
| Derivative + square: b history, shift-add multiplier | `pt360_square` | 24 | 78 |
| Integrator: 18 × 14 b line, 19 b running sum | `pt360_mwi` | 271 | 271 |
| QRS detector: peak finder, levels, search-back, timers, outputs | `pt360_detect` | 228 | 258 |
| RR tracker: 2 FIFOs × 8 × 9 b, sums, limits, HR divider | `pt360_rr` | 173 | 238 |
| Sequencer: step counter, gate enables, control decodes | `pt360_seq` | 33 | 54 |
| **Total** | | **1,179** | **1,363** |

| | |
|---|---|
| **Process** | SkyWater 130 nm, `sky130_fd_sc_hd` standard cells |
| **Flow** | Tiny Tapeout `ttsky27a` template, LibreLane 3.0.17 |
| **Tiles** | 3x2 (508.76 × 225.76 µm) |
| **Top module** | `tt_um_anujgite10_10_pt360` |
| **Clock** | 10 MHz nominal (`clock_hz = 10000000`), timing target 50 MHz (`CLOCK_PERIOD = 20`) |

---

## ⚡ Power

<p align="center">
  <img src="docs/images/pt360_power.png" alt="Power by block at 1 and 10 MHz on a log scale: the clock network and the always-clocked flip-flops of the QRS detector, RR tracker, sequencer, multiplier and input take nearly all of it; the clock-gated delay lines use under 0.01 µW each" width="92%">
</p>

| Clock | Clock network | Flip-flops | Logic | Total | Leakage, in the total | Energy per input sample |
|---|---:|---:|---:|---:|---:|---:|
| 1 MHz | 17.0 µW | 18.8 µW | 0.05 µW | **35.8 µW** | 56.5 nW | **99.5 nJ** |
| 10 MHz | 169.8 µW | 187.4 µW | 0.05 µW | **357.2 µW** | 56.5 nW | **992.3 nJ** |

| Measurement | |
|---|---|
| Tool | OpenSTA `report_power`, built from source |
| Corner | typical: `sky130_fd_sc_hd__tt_025C_1v80` liberty, nominal extracted parasitics of the routed 3x2 layout |
| Switching activity | gate-level simulation of the routed netlist (Verilator, cell functions from the liberty file) on the first 60 s of MIT-BIH record 100, STROBE at 360 Hz, a host reading the eight bytes after every step; output bytes equal the model's at all 7,200 steps, at both clocks |
| Annotation | transitions and time at 1 of every net, on its driver pin (5,665 pins and 18 input ports); the clock network takes the clock's activity, scaled after each clock gate by its enable's duty |
| Scripts | [`test/power/`](test/power) |

---

## 🔌 Interface

### Pins

| Pin | Dir | Name | Function |
|---|---|---|---|
| `clk` | in | CLK | system clock, 1 to 50 MHz |
| `rst_n` | in | RST_N | active low; clears all state, learning restarts on release |
| `ui_in[7:0]` | in | SAMPLE[7:0] | low 8 bits of the sample |
| `uio[2:0]` | in | SAMPLE[10:8] | high 3 bits of the sample |
| `uio[3]` | in | STROBE | rising edge marks a new sample, 360 per second |
| `uio[6:4]` | in | SEL[2:0] | picks the byte on `uo_out` |
| `uio[7]` | out | BEAT | high for 12 steps (100 ms) after each QRS |
| `uo_out[7:0]` | out | DATA[7:0] | the byte that SEL picks |
| `uio_oe` | — | — | fixed at `8'b1000_0000`: only `uio[7]` drives |

### Output bytes

| SEL | Byte | Meaning |
|---|---|---|
| 0 | RR[7:0] | last RR interval in steps of 1/120 s (8.33 ms); RR[8] in FLAGS; saturates at 511 |
| 1 | HR | 7200 / RR_AVG1 in beats per minute, saturating at 255; 0 until the first RR |
| 2 | LAG[7:0] | 120 Hz steps from the R wave (the PEAKF sample) to the beat decision; LAG[8] in FLAGS |
| 3 | FLAGS | [0] LEARNING · [1] IRREG · [2] SB, beat from search-back · [3] TW, T wave rejected since the last beat · [4] SAT, b or q saturated since reset · [5] RR[8] · [6] LAG[8] · [7] BEAT |
| 4 | BEAT_COUNT | beats since reset, wrapping at 256 |
| 5 | PROBE_B | b[11:4], the band-pass output, signed |
| 6 | PROBE_M | min(m ≫ 8, 255), the integrator output |
| 7 | PROBE_T | min(THRI1 ≫ 8, 255), the integrator threshold on the PROBE_M scale |

### Host timing

| Item | Rule |
|---|---|
| STROBE high, low | at least 4 clocks each |
| SAMPLE setup, hold | 1 clock before the STROBE rising edge, 4 clocks after it |
| Result updates | after strobes 2, 5, 8, … counted from 0 after reset (one 120 Hz step per three samples) |
| Work per step | 74 clocks |
| Read window | from 256 clocks after an update strobe to the next update strobe |
| R-wave time | input sample s − 3·LAG − 38, where s is the strobe after which BEAT_COUNT changed |
| Delay to b | 38 input samples (105.6 ms): 11 in the low-pass, 27 in the high-pass |
| Lockout, T-wave window, learning, BEAT pulse | 24, 43, 240 and 12 steps (200 ms, 358 ms, 2 s, 100 ms) |

---

## 🧪 Verification

| # | Test | What it checks | RTL | Gate level |
|---|---|---|---|---|
| 1 | reset | every byte reads 0 except FLAGS[0] (LEARNING); BEAT low | ✅ | ✅ |
| 2 | strobe | a 4-clock and a 400-clock STROBE pulse each count as one sample | ✅ | ✅ |
| 3 | offset | 10 s of the value 1024 keeps b, m and every probe at 0 | ✅ | ✅ |
| 4 | lowpass_impulse | one 1025 in a run of 1024 gives the model's 23-tap response | ✅ | — |
| 5 | lowpass_gain | a constant 1124 settles c at 112 | ✅ | — |
| 6 | lowpass_wrap | 60 s of a full-scale 10 Hz square wave matches the model; q saturates, SAT sets | ✅ | — |
| 7 | mains | a 1 mV, 60 Hz sine keeps \|c\| ≤ 1 after the first 23 samples | ✅ | — |
| 8 | highpass | a step returns b to 0 within 19 steps, matching the model | ✅ | — |
| 9 | beats | synthetic beats of 0.2, 1 and 4 mV match the model in d, q and m; SAT clear | ✅ | ✅ |
| 10 | learning | no BEAT in the first 240 steps; SPKI = half the largest learning peak | ✅ | — |
| 11 | lockout | two R waves 150 ms apart give one BEAT | ✅ | ✅ |
| 12 | twave | a broad bump 300 ms after an R wave, under half the slope: TW, no BEAT | ✅ | — |
| 13 | searchback | at 75 bpm, a beat between THRI2 and THRI1 is found by search-back | ✅ | ✅ |
| 14 | irregular | RRs alternating 0.6 s and 1.0 s set IRREG and halve PROBE_T | ✅ | — |
| 15 | rate | 75 bpm reads RR 96 and HR 75; a jump to 120 bpm reloads RR_AVG2 after 8 beats | ✅ | — |
| 16–17 | mitdb | all 48 MIT-BIH records, full length, Verilator: every byte at every step equals the model; `bxb` scores | ✅ | — |
| 18 | power | 60 s of record 100 through the routed netlist at 1 and 10 MHz: every byte at every step equals the model | — | ✅ |

---

## 📊 Results

| Metric | Value | Source |
|---|---|---|
| QRS detection, MIT-BIH | sensitivity 99.78 %, positive predictivity 99.26 % (48 records, from 5 min); 99.71 % and 99.36 % over whole records | `bxb`; chip = model on every record |
| R-wave timing | median error 0.0 ms, 95 % of beats within 30.6 ms | LAG byte, 91,087 matched beats |
| Latency | R wave to BEAT: median 272 ms (maximum 425 ms); search-back beats: median 703 ms | 48 records |
| Area | 74.2 × 10³ µm² of logic in 5,941 cells, 1,363 flip-flops; 68.7 % of the 3x2 core | post-route metrics |
| Top clock | 50 MHz in all 9 corners; f<sub>max</sub> ≈ 93 MHz typical, ≈ 59 MHz at the slow corner | post-route STA |
| Power | 35.8 µW at 1 MHz (99.5 nJ per input sample); 357 µW at 10 MHz | OpenSTA, typical corner, activity from record 100 |

---

## 📚 References

1. J. Pan and W. J. Tompkins, "A real-time QRS detection algorithm," *IEEE Trans. Biomed. Eng.*, vol. BME-32, no. 3, pp. 230–236, 1985. [doi:10.1109/TBME.1985.325532](https://doi.org/10.1109/TBME.1985.325532)
2. P. S. Hamilton and W. J. Tompkins, "Quantitative investigation of QRS detection rules using the MIT/BIH arrhythmia database," *IEEE Trans. Biomed. Eng.*, vol. BME-33, no. 12, pp. 1157–1165, 1986. [doi:10.1109/TBME.1986.325695](https://doi.org/10.1109/TBME.1986.325695)
3. P. S. Hamilton, `qrsdet2.cpp`, open-source QRS detector, E.P. Limited, 2002, as distributed in ECG-kit on PhysioNet: [physionet.org/files/ecgkit/1.0/common/eplimited/src/qrsdet2.c](https://physionet.org/files/ecgkit/1.0/common/eplimited/src/qrsdet2.c)
4. G. B. Moody and R. G. Mark, "The impact of the MIT-BIH Arrhythmia Database," *IEEE Eng. Med. Biol. Mag.*, vol. 20, no. 3, pp. 45–50, 2001. [doi:10.1109/51.932724](https://doi.org/10.1109/51.932724)
5. A. L. Goldberger et al., "PhysioBank, PhysioToolkit, and PhysioNet: components of a new research resource for complex physiologic signals," *Circulation*, vol. 101, no. 23, pp. e215–e220, 2000. [doi:10.1161/01.CIR.101.23.e215](https://doi.org/10.1161/01.CIR.101.23.e215)
6. E. B. Hogenauer, "An economical class of digital filters for decimation and interpolation," *IEEE Trans. Acoust., Speech, Signal Process.*, vol. 29, no. 2, pp. 155–162, 1981. [doi:10.1109/TASSP.1981.1163535](https://doi.org/10.1109/TASSP.1981.1163535)
7. MIT-BIH Arrhythmia Database and the WFDB Software Package (`bxb`, `sumstats`), PhysioNet: [physionet.org/content/mitdb](https://physionet.org/content/mitdb/) · [physionet.org/content/wfdb](https://physionet.org/content/wfdb/)

---

<p align="center">
  <sub>Designed by <b>Anuj Gite</b> · <a href="https://tinytapeout.com">Tiny Tapeout</a> · SkyWater 130 nm · MIT license</sub>
</p>
