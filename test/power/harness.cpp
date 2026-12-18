// PT-360 power: gate-level simulation of the routed netlist in real time
// Copyright (c) 2026 Anuj Gite
// SPDX-License-Identifier: MIT
//
// Streams a record (int16 little-endian samples) into the routed netlist with
// STROBE at 360 Hz of a CLK of f Hz: STROBE high for the first half of each
// sample period, SAMPLE set one clock before its rising edge. Like a host, it
// reads the eight SEL bytes 300 clocks after each update strobe (2, 5, 8, ...),
// each SEL held for 16 clocks. Every clock, with CLK low, it samples every net
// and counts transitions and clocks spent at 1. A clock in which no net changes,
// with the inputs about to stay as they are, repeats until the next input event,
// so those clocks are counted without being evaluated (PT360_NOSKIP=1 turns this off).
//
//   harness samples.bin f_hz bytes.bin activity.txt [max_samples]
//
// activity.txt: "cycles <n>" then one line per net bit: index transitions clocks_at_1

#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <algorithm>
#include <vector>

#include "Vtt_um_anujgite10_10_pt360.h"
#include "Vtt_um_anujgite10_10_pt360___024root.h"
#include "verilated.h"

static Vtt_um_anujgite10_10_pt360 *top;

static void set_pins(int sample, int strobe, int sel) {
  top->ui_in = sample & 0xff;
  top->uio_in = ((sample >> 8) & 0x7) | ((strobe & 1) << 3) | ((sel & 7) << 4);
}

int main(int argc, char **argv) {
  if (argc < 5) {
    fprintf(stderr, "usage: %s samples.bin f_hz bytes.bin activity.txt [max_samples]\n", argv[0]);
    return 2;
  }
  FILE *fi = fopen(argv[1], "rb");
  if (!fi) { perror(argv[1]); return 1; }
  std::vector<int16_t> s;
  int16_t v;
  while (fread(&v, 2, 1, fi) == 1) s.push_back(v);
  fclose(fi);
  const double f = atof(argv[2]);
  size_t n = s.size();
  if (argc > 5) { size_t lim = strtoull(argv[5], nullptr, 10); if (lim < n) n = lim; }

  Verilated::commandArgs(argc, argv);
  top = new Vtt_um_anujgite10_10_pt360;
  auto &all = top->rootp->tt_um_anujgite10_10_pt360__DOT__allnets;
  const int nwords = sizeof(all) / sizeof(uint32_t);
  const int nbits = nwords * 32;

  auto tick = [&]() { top->clk = 0; top->eval(); top->clk = 1; top->eval(); };
  top->ena = 1;
  top->rst_n = 0;
  set_pins(1024, 0, 0);
  for (int i = 0; i < 32; i++) tick();
  top->rst_n = 1;
  for (int i = 0; i < 32; i++) tick();

  std::vector<uint32_t> prev(nwords), cur(nwords);
  std::vector<uint64_t> trans(nbits, 0), at1(nbits, 0), last(nbits, 0);
  FILE *fo = fopen(argv[3], "wb");
  if (!fo) { perror(argv[3]); return 1; }

  const uint64_t total = (uint64_t)llround(n * f / 360.0);
  const uint64_t half = (uint64_t)llround(f / 720.0);
  size_t k = 0;                 // next sample
  uint64_t next_start = 0;      // cycle where STROBE of sample k rises
  uint64_t strobe_end = 0;
  int smp = n ? (s[0] & 0x7ff) : 1024;
  int64_t read_at = -1;
  uint8_t bytes[8];
  bool first = true;

  uint64_t evaluated = 0;
  const bool noskip = getenv("PT360_NOSKIP") != nullptr;   // check: evaluate every clock
  for (uint64_t c = 0; c < total; c++) {
    evaluated++;
    if (k < n && c + 1 == next_start) smp = s[k] & 0x7ff;               // SAMPLE one clock early
    int strobe = 0;
    if (k < n && c == next_start) {
      if (k % 3 == 2) read_at = (int64_t)(c + 300);
      strobe_end = c + half;
      k++;
      next_start = (uint64_t)llround(k * f / 360.0);
      if (k < n && next_start <= c + 1) next_start = c + 2;
    }
    if (c < strobe_end) strobe = 1;
    if (read_at >= 0 && (int64_t)c >= read_at + 128) read_at = -1;
    int sel = 0;
    bool reading = read_at >= 0 && (int64_t)c >= read_at;
    if (reading) sel = (int)((c - read_at) / 16);
    set_pins(smp, strobe, sel);

    top->clk = 0;
    top->eval();
    if (reading && ((c - read_at) % 16) == 15) {
      bytes[sel] = top->uo_out;
      if (sel == 7) fwrite(bytes, 1, 8, fo);
    }
    // every net, with CLK low
    memcpy(cur.data(), &all[0], nwords * sizeof(uint32_t));
    bool changed = true;
    if (first) {
      prev = cur;
      first = false;
    } else {
      changed = false;
      for (int w = 0; w < nwords; w++) {
        uint32_t d = cur[w] ^ prev[w];
        if (d) changed = true;
        while (d) {
          int b = __builtin_ctz(d);
          d &= d - 1;
          int i = w * 32 + b;
          if ((prev[w] >> b) & 1) at1[i] += c - last[i];
          last[i] = c;
          trans[i]++;
        }
        prev[w] = cur[w];
      }
    }
    top->clk = 1;
    top->eval();
    // Nothing changed over a whole clock and the inputs stay as they are: every
    // later clock is the same until the next input event, so jump to it.
    if (!changed && !noskip) {
      uint64_t ev = total;
      if (k < n) { ev = std::min(ev, next_start - 1); ev = std::min(ev, next_start); }
      if (c < strobe_end) ev = std::min(ev, strobe_end);
      if (read_at >= 0) {                   // SEL steps every 16 clocks, bytes read on the 16th
        uint64_t r = (uint64_t)read_at;
        if (c + 1 <= r) ev = std::min(ev, r);
        else {
          uint64_t j = (c + 1 - r) / 16;
          uint64_t a = r + 16 * j, b = a + 15;
          if (a >= c + 1) ev = std::min(ev, a);
          if (b >= c + 1) ev = std::min(ev, b);
          ev = std::min(ev, std::min(r + 16 * (j + 1), r + 128));
        }
      }
      if (ev > c + 1) c = ev - 1;
    }
  }
  fclose(fo);
  for (int i = 0; i < nbits; i++)
    if ((prev[i / 32] >> (i % 32)) & 1) at1[i] += total - last[i];

  FILE *fa = fopen(argv[4], "w");
  if (!fa) { perror(argv[4]); return 1; }
  fprintf(fa, "cycles %llu\n", (unsigned long long)total);
  for (int i = 0; i < nbits; i++)
    fprintf(fa, "%d %llu %llu\n", i, (unsigned long long)trans[i], (unsigned long long)at1[i]);
  fclose(fa);
  fprintf(stderr, "%zu samples, %llu clocks at %.0f Hz (%llu evaluated)\n", n, (unsigned long long)total, f,
          (unsigned long long)evaluated);
  delete top;
  return 0;
}
