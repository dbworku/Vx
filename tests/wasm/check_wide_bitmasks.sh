#!/usr/bin/env bash
set -euo pipefail
compiler=$1
fixture=$2
out=$3
for tool in wasm-ld node; do
  if ! command -v "$tool" >/dev/null; then
    echo "Cannot run Wasm wide bitmask test: missing $tool" >&2
    if [[ ${GITHUB_ACTIONS:-false} == true ]]; then exit 1; fi
    exit 0
  fi
done
printf 'abort\nwrite\n' > "$out.imports"
for mode in flat legacy; do
  flags=()
  if [[ $mode == legacy ]]; then flags+=(--legacy-codegen); fi
  for optimization in -O0 -O3; do
    VX_NO_AST_FALLBACK=1 "$compiler" "$fixture" "${flags[@]}" "$optimization" --host fleet/host-wasm32-simd128.vx -c -o "$out.o"
    wasm-ld --fatal-warnings --no-entry --export=length --export=mask32 --export=mask64 --allow-undefined-file="$out.imports" "$out.o" -o "$out.wasm"
    node "$(dirname "$0")/wide_bitmasks.mjs" "$out.wasm"
  done
done
