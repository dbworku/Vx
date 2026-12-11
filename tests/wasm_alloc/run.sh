#!/usr/bin/env bash
set -euo pipefail
compiler=$1 fixture=$2 out=$3 here=$(dirname "$0")
missing() {
  echo "Cannot execute wasm32 allocator test: $1" >&2
  [[ ${GITHUB_ACTIONS:-false} == true ]] && exit 1 || exit 0
}
for tool in clang wasm-ld node; do
  command -v "$tool" >/dev/null || missing "missing $tool"
done
clang -print-targets | grep -w wasm32 >/dev/null || missing "clang lacks WebAssembly support"

clang --target=wasm32-unknown-unknown -ffreestanding -fno-builtin -Wall -Werror \
  -O2 -c "$here/allocator.c" -o "$out.c.o"
exports=(take_malloc indirect_malloc take_calloc take_realloc take_aligned take_free
         take_heap take_grow tensor_sum)
for mode in flat legacy; do
  flags=(); [[ $mode == legacy ]] && flags+=(--legacy-codegen)
  VX_NO_AST_FALLBACK=1 "$compiler" "$fixture" -O3 "${flags[@]}" --host "$here/host.vx" -c -o "$out.$mode.o"
  wasm-ld --no-entry --fatal-warnings "${exports[@]/#/--export=}" "$out.$mode.o" "$out.c.o" -o "$out.$mode.wasm"
  node "$here/check.mjs" "$out.$mode.wasm"
done
