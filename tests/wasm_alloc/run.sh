#!/usr/bin/env bash
set -euo pipefail
compiler=$1
fixture=$2
out=$3
here=$(dirname "$0")
# Repository CI installs lld and builds LLVM's WebAssembly target.
# Local LLVM installations may omit the Wasm linker or Node.js.
missing_tool() {
  echo "Cannot execute wasm32 allocator test: $1" >&2
  if [[ ${GITHUB_ACTIONS:-false} == true ]]; then exit 1; fi
  exit 0
}
for tool in clang wasm-ld node; do
  command -v "$tool" >/dev/null || missing_tool "missing $tool"
done
clang -print-targets | grep -w wasm32 >/dev/null || missing_tool "clang lacks WebAssembly support"

clang --target=wasm32-unknown-unknown -ffreestanding -fno-builtin -Wall -Werror \
  -O2 -c "$here/allocator.c" -o "$out.c.o"
exports=(take_malloc indirect_malloc take_calloc take_realloc take_aligned take_free
         take_heap take_grow tensor_sum)
for mode in flat legacy; do
  flags=()
  if [[ $mode == legacy ]]; then flags+=(--legacy-codegen); fi
  for opt in -O0 -O3; do
    base="$out.$mode.$opt"
    VX_NO_AST_FALLBACK=1 "$compiler" "$fixture" "$opt" "${flags[@]}" --host "$here/host.vx" -c -o "$base.o"
    wasm-ld --no-entry --fatal-warnings "${exports[@]/#/--export=}" "$base.o" "$out.c.o" -o "$base.wasm"
    node "$here/check.mjs" "$base.wasm"
  done
done
