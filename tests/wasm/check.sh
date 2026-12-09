#!/usr/bin/env bash
# Run from any directory with vxc, LLVM 22 (including LLD), and Node on PATH.
set -euo pipefail
cd "$(dirname "$0")/../.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
sed '/features:/d' fleet/host-wasm32-simd128.vx > "$work/baseline.vx"

kernels=(lookup lookup_or_zero match_mask reverse_i32 select_bits any_equal all_equal add_eight)
exports=("${kernels[@]/#/--export=}")

check_module() {
  local mode=$1 host=$2
  shift 2
  vxc "$@" --host "$host" -O3 --action emit-obj tests/wasm/lookup.vx -o "$work/kernel.o"
  wasm-ld --fatal-warnings --no-entry "${exports[@]}" \
    "$work/kernel.o" -o "$work/kernel.wasm"
  if [[ $mode == simd128 ]]; then
    for symbol in "${kernels[@]}"; do
      llvm-objdump -d --disassemble-symbols="$symbol" "$work/kernel.wasm" |
        FileCheck tests/wasm/lookup.vx --check-prefix="$symbol" \
          --implicit-check-not='{{(i32|i64|f32|f64)\.(load|store)|f32\.add|\.(extract_lane|replace_lane)|[[:space:]](call|loop)[[:space:]]}}'
    done
  else
    llvm-objdump -d "$work/kernel.wasm" > "$work/baseline.s"
    if grep -Eq '(v128|[if][0-9]+x[0-9]+)\.' "$work/baseline.s"; then
      echo "unexpected SIMD instruction in baseline module" >&2
      exit 1
    fi
  fi
  node tests/wasm/check.mjs "$work/kernel.wasm"
}

for mode in baseline simd128; do
  host="$work/baseline.vx"
  if [[ $mode == simd128 ]]; then host=fleet/host-wasm32-simd128.vx; fi
  check_module "$mode" "$host"
  check_module "$mode" "$host" --legacy-codegen
done
