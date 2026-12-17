#!/usr/bin/env bash
set -euo pipefail
here=$(dirname "$0")
out=$1 test=$2
shift 2
if [[ -z ${VX_TESTS_NEED_WASM_LINKER:-} ]]; then
  llvm-config --targets-built | grep -qw WebAssembly || exit 0
  clang -print-targets | grep -qw wasm32 || exit 0
  wasm-ld --version >/dev/null && node --version >/dev/null || exit 0
fi
clang --target=wasm32-unknown-unknown -ffreestanding -fno-builtin -Wall -Werror \
  -O2 -c "$here/allocator.c" -o "$out.c.o"
cat "$here"/calls/*.vx > "$out.vx"
for mode in "" --legacy-codegen; do
  for opt in -O0 -O3; do
    VX_NO_AST_FALLBACK=1 vxc "$out.vx" "$opt" $mode --host "$here/host.vx" -c -o "$out.o"
    wasm-ld --no-entry --fatal-warnings "${@/#/--export=}" "$out.o" "$out.c.o" -o "$out.wasm"
    node "$here/$test.mjs" "$out.wasm"
  done
done
