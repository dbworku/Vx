#!/usr/bin/env bash
# Part of the Vx Project, under the Apache License v2.0 with LLVM Exceptions.
# SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
#
# Use the objects checked by aarch64_vectorization.vx. Static linking keeps the
# host's libraries out of the guest. Leave the C reference unoptimized.
set -euo pipefail

base=$1
for target in neon sve sve2 n2; do
    aarch64-linux-gnu-gcc -O0 -static tests/optimizations/aarch64_vectors.c \
        "$base.$target.o" -o "$base.$target"
done

# Check the ISA boundaries on CPUs without SVE and without SVE2 respectively.
set -x
qemu-aarch64 -cpu cortex-a53 "$base.neon" 0
qemu-aarch64 -cpu a64fx "$base.sve" 64
qemu-aarch64 -cpu neoverse-n2 "$base.n2" 16

for target in sve sve2; do
    for bytes in 16 32 64 128 256; do
        qemu-aarch64 -cpu "max,sve-default-vector-length=$bytes" "$base.$target" "$bytes"
    done
done
