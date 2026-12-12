//===- aarch64_vectors.c - Vx Compiler ----------------------------*- C -*-===//
//
// Part of the Vx Project, under the Apache License v2.0 with LLVM Exceptions.
// See LICENSE for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//
// Scalar reference for the two loops in pass/aarch64_vectorization.vx.

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/prctl.h>

extern void scale(int32_t *xs, int32_t n);
extern void mix(int32_t *xs, int32_t n);

int main(int argc, char **argv) {
  if (argc != 2)
    return 1;
  int bytes = atoi(argv[1]);
  if (bytes) {
    int vl = prctl(PR_SVE_GET_VL);
    if (vl < 0 || (vl & PR_SVE_VL_LEN_MASK) != bytes) {
      fprintf(stderr, "%s expected %d bytes, PR_SVE_GET_VL returned %d\n",
              argv[0], bytes, vl);
      return 1;
    }
  }

  // Exercise empty loops, full vectors and every tail, checking the untouched
  // suffix too. Leave a full 2048-bit vector of guard elements at the end.
  enum { MaxLength = 257, Capacity = MaxLength + 64 };
  int32_t xs[Capacity];
  for (int n = 0; n <= MaxLength; ++n) {
    for (int i = 0; i < Capacity; ++i)
      xs[i] = i - 129;
    scale(xs, n);
    for (int i = 0; i < Capacity; ++i) {
      int32_t x = i - 129;
      int32_t expected = i < n ? x * 3 + 1 : x;
      if (xs[i] != expected) {
        fprintf(stderr, "%s scale n=%d i=%d got %d expected %d\n", argv[0], n,
                i, xs[i], expected);
        return 1;
      }
    }
    mix(xs, n);
    for (int i = 0; i < Capacity; ++i) {
      int32_t x = i - 129;
      if (i < n) {
        x = x * 3 + 1;
        // Shift left as unsigned to avoid undefined behavior on negative inputs.
        x = x ^ ((uint32_t)x << 3) ^ (x >> 5);
      }
      if (xs[i] != x) {
        fprintf(stderr, "%s mix n=%d i=%d got %d expected %d\n", argv[0], n, i,
                xs[i], x);
        return 1;
      }
    }
  }
  return 0;
}
