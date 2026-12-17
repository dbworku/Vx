#!/usr/bin/env bash
set -euo pipefail
compiler=$1
fixture=$2
out=$3
here=$(dirname "$0")

clang --target=wasm32-unknown-unknown -ffreestanding -fno-builtin -Wall -Werror \
  -O2 -c "$here/allocator.c" -o "$out.c.o"
exports=(take_malloc indirect_malloc take_calloc take_realloc take_aligned take_free
         take_write take_heap take_grow tensor_sum)
for mode in flat legacy; do
  flag=
  if [[ $mode == legacy ]]; then flag=--legacy-codegen; fi
  for opt in -O0 -O3; do
    base="$out.$mode.$opt"
    VX_NO_AST_FALLBACK=1 "$compiler" "$fixture" "$opt" ${flag:+"$flag"} --host "$here/host.vx" -c -o "$base.o"
    wasm-ld --no-entry --fatal-warnings "${exports[@]/#/--export=}" "$base.o" "$out.c.o" -o "$base.wasm"
    node "$here/check.mjs" "$base.wasm"
  done
done
