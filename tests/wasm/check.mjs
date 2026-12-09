// Run with node tests/wasm/check.mjs MODULE.wasm after linking the fixture.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const module = new WebAssembly.Module(readFileSync(process.argv[2]));
assert.deepEqual(WebAssembly.Module.imports(module), []);
const { memory, lookup, lookup_or_zero, match_mask } = new WebAssembly.Instance(module).exports;
// Grow a caller-owned page above the linker-reserved stack. The final vector
// ends exactly at the linear memory boundary.
memory.grow(1);
const table = memory.buffer.byteLength - 48;
const indices = table + 16;
const output = indices + 16;
const bytes = new Uint8Array(memory.buffer);
const values = Uint8Array.from({ length: 16 }, (_, lane) => 100 + lane);
for (let base = 0; base < 256; base++) {
  // Each lane visits every byte. Adjacent lanes exercise different high bits.
  const selectors = Uint8Array.from(values, (_, lane) => base + lane * 73);
  for (const fn of [lookup, lookup_or_zero]) {
    const expected = selectors.map(i => fn === lookup_or_zero && i >= 128 ? 0 : values[i & 15]);
    for (const dest of [output, table, indices]) {
      bytes.set(values, table);
      bytes.set(selectors, indices);
      bytes.fill(255, output);
      fn(table, indices, dest);
      assert.deepEqual(bytes.subarray(dest, dest + 16), expected,
        `${fn.name} base=${base} destination=${dest}`);
    }
  }
}
bytes.set(values, table);
for (let lane = 0; lane < 16; lane++) {
  assert.equal(match_mask(table, 100 + lane), 1n << BigInt(lane));
}
assert.equal(match_mask(table, 99), 0n);
bytes.fill(99, output);
assert.equal(match_mask(output, 99), 65535n);
