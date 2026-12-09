#!/usr/bin/env bash
# VXC and VX name the compiler binary and matching checkout, with wasm-ld and node on PATH.
set -euo pipefail
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
for mode in flat legacy; do
  args=()
  if [[ "$mode" == legacy ]]; then args=(--legacy-codegen); fi
  "${VXC:-vxc}" --host "$VX/fleet/host-wasm32-simd128.vx" --std-path "$VX/stdlib" -O3 \
    "${args[@]}" -c minmax.vx -o "$work/$mode.o"
  wasm-ld --no-entry --export=f32_min --export=f32_max --export=f64_min --export=f64_max \
    "$work/$mode.o" -o "$work/$mode.wasm"
  node check.mjs "$work/$mode.wasm" || failed=1
done
exit "${failed:-0}"
