#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=${VX_REPO:?Set VX_REPO to the compiler source checkout}
compiler=${VXC:-vxc}
cd "$here"
python3 generate.py
mkdir -p results
python3 -c 'import json; print("\n".join(c["name"] for c in json.load(open("spec.json"))))' > results/exports.txt
mapfile -t symbols < results/exports.txt
sed 's/\[simd128\]/[simd128, relaxed-simd]/' "$repo/fleet/host-wasm32-simd128.vx" > relaxed-host.vx
for mode in flat legacy flat.relaxed legacy.relaxed; do
  flags=(); if [[ $mode == legacy* ]]; then flags+=(--legacy-codegen); fi
  host="$repo/fleet/host-wasm32-simd128.vx"; validate=()
  if [[ $mode == *.relaxed ]]; then host=relaxed-host.vx; validate+=(--enable-relaxed-simd); fi
  prefix=results/$mode
  VX_NO_AST_FALLBACK=1 VX_SOLVER=z3 "$compiler" "${flags[@]}" --host "$host" --std-path "$repo/stdlib" -O3 -c public.vx -o "$prefix.o" > "$prefix.compile.log" 2>&1
  # Only permit the scalar libm functions needed by the strict fused operation.
  wasm-ld --fatal-warnings --no-entry --allow-undefined-file=libm.txt "${symbols[@]/#/--export=}" "$prefix.o" -o "$prefix.wasm"
  wasm-validate "${validate[@]}" "$prefix.wasm"
  wasm-objdump -d "$prefix.wasm" > "$prefix.asm"
  rm -f "$prefix.runtime.json"
  node check.mjs "$prefix.wasm" "$prefix.runtime.json" || [[ -s $prefix.runtime.json ]]
done
for arch in aarch64 haswell; do
  host="$repo/tests/backend/pass/hosts/host_aarch64.vx"
  if [[ $arch == haswell ]]; then host="$here/host_haswell.vx"; fi
  VX_NO_AST_FALLBACK=1 VX_SOLVER=z3 "$compiler" --host "$host" --std-path "$repo/stdlib" -O3 -c public.vx -o "results/$arch.o" > "results/$arch.log" 2>&1
  llvm-objdump -d --no-show-raw-insn --disassemble-symbols=k_f32_4_min,k_f32_4_mul_add,k_f32_4_rsqrt_estimate,k_u8_16_lookup,k_u64_2_gt "results/$arch.o" > "results/$arch.asm"
done
arithmetic_status=0
python3 gaps.py || arithmetic_status=$?
python3 slices.py
{
  git -C "$repo" rev-parse HEAD
  sha256sum "$(command -v "$compiler")"
  llvm-config --version
  wasm-ld --version
  wasm-objdump --version
  node --version
} > results/toolchain.txt
python3 report.py
exit "$arithmetic_status"
