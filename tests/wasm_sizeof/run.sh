#!/usr/bin/env bash
set -euo pipefail
compiler=$1
fixture=$2
out=$3
for tool in wasm-ld node; do
  if ! command -v "$tool" >/dev/null; then
    echo "Cannot run the Wasm pointer size test without $tool" >&2
    if [[ ${GITHUB_ACTIONS:-false} == true ]]; then exit 1; fi
    exit 0
  fi
done
exports=(ptr_size folded_size record_size nested_size padded_size tensor_size
         borrowed_tensor_size folded_borrow_size tensor_pointer_size scalar_borrow_size
         write_two copy_two move_two copy_records copy_borrowed_tensor)
for mode in flat legacy; do
  flags=()
  if [[ $mode == legacy ]]; then flags+=(--legacy-codegen); fi
  VX_NO_AST_FALLBACK=1 "$compiler" "$fixture" --host fleet/host-wasm32-simd128.vx \
    -O3 "${flags[@]}" -c -o "$out.$mode.o"
  wasm-ld --no-entry --fatal-warnings --export-memory "${exports[@]/#/--export=}" \
    "$out.$mode.o" -o "$out.$mode.wasm"
  node "$(dirname "$0")/check.mjs" "$out.$mode.wasm"
done
