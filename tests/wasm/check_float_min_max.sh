#!/usr/bin/env bash
set -euo pipefail
compiler=$1
source_file=$2
out=$3
for tool in wasm-ld llvm-objdump node; do
  if ! command -v "$tool" >/dev/null; then
    echo "Cannot run Wasm float min/max test: missing $tool" >&2
    if [[ ${GITHUB_ACTIONS:-false} == true ]]; then exit 1; fi
    exit 0
  fi
done
for mode in flat legacy; do
  flags=()
  if [[ $mode == legacy ]]; then flags+=(--legacy-codegen); fi
  VX_NO_AST_FALLBACK=1 "$compiler" "$source_file" "${flags[@]}" --host fleet/host-wasm32-simd128.vx -O3 -c -o "$out.o"
  wasm-ld --fatal-warnings --no-entry --export=min32 --export=max32 --export=min64 --export=max64 "$out.o" -o "$out.wasm"
  for op in min max; do
    for width in 32 64; do
      llvm-objdump -d --disassemble-symbols="$op$width" "$out.wasm" > "$out.asm"
      grep -Fw "f${width}x$((128 / width)).$op" "$out.asm" >/dev/null
    done
  done
  node "$(dirname "$0")/float_min_max.mjs" "$out.wasm"
done
