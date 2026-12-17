// PT-360 record harness for Verilator
// Copyright (c) 2026 Anuj Gite
// SPDX-License-Identifier: MIT
//
// Streams 11-bit samples (int16 little-endian) into the chip with STROBE every
// 100 clocks (50 high, 50 low) and, 260 clocks after each update strobe
// (strobes 2, 5, 8, ...), reads the eight SEL bytes. Writes 8 bytes per step.
//
//   harness samples.bin bytes.bin [max_samples]

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <vector>

#include "Vtt_um_anujgite10_10_pt360.h"
#include "verilated.h"

static Vtt_um_anujgite10_10_pt360 *top;
static uint64_t cycles = 0;

static void tick() {
  top->clk = 0;
  top->eval();
  top->clk = 1;
  top->eval();
  cycles++;
}

static void set_pins(int sample, int strobe, int sel) {
  top->ui_in = sample & 0xff;
  top->uio_in = ((sample >> 8) & 0x7) | ((strobe & 1) << 3) | ((sel & 7) << 4);
}

int main(int argc, char **argv) {
  if (argc < 3) {
    fprintf(stderr, "usage: %s samples.bin bytes.bin [max_samples]\n", argv[0]);
    return 2;
  }
  FILE *fi = fopen(argv[1], "rb");
  if (!fi) { perror(argv[1]); return 1; }
  std::vector<int16_t> s;
  int16_t v;
  while (fread(&v, 2, 1, fi) == 1) s.push_back(v);
  fclose(fi);
  size_t n = s.size();
  if (argc > 3) { size_t lim = strtoull(argv[3], nullptr, 10); if (lim < n) n = lim; }

  Verilated::commandArgs(argc, argv);
  top = new Vtt_um_anujgite10_10_pt360;
  top->ena = 1;
  top->rst_n = 0;
  set_pins(1024, 0, 0);
  for (int i = 0; i < 32; i++) tick();
  top->rst_n = 1;
  for (int i = 0; i < 32; i++) tick();

  FILE *fo = fopen(argv[2], "wb");
  if (!fo) { perror(argv[2]); return 1; }
  uint8_t bytes[8];
  auto read_bytes = [&](int sample, int strobe) {
    for (int sel = 0; sel < 8; sel++) {
      set_pins(sample, strobe, sel);
      top->eval();
      bytes[sel] = top->uo_out;
    }
    set_pins(sample, strobe, 0);
    top->eval();
    fwrite(bytes, 1, 8, fo);
  };

  // sample k: STROBE high on clocks 100k .. 100k+49, low on 100k+50 .. 100k+99
  // step from strobe j (j % 3 == 2) is read at clock 100j + 260, in period j + 2
  for (size_t k = 0; k < n + 2; k++) {
    bool real = k < n;
    int smp = real ? (s[k] & 0x7ff) : 1024;
    for (int c = 0; c < 100; c++) {
      int stb = real && c < 50;
      set_pins(smp, stb, 0);
      if (c == 60 && k >= 2 && ((k - 2) % 3) == 2) read_bytes(smp, stb);
      tick();
    }
  }
  fclose(fo);
  fprintf(stderr, "%zu samples, %llu clocks\n", n, (unsigned long long)cycles);
  delete top;
  return 0;
}
