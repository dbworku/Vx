// Run with node tests/wasm/check.mjs MODULE.wasm after linking the fixture.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const module = new WebAssembly.Module(readFileSync(process.argv[2]));
assert.deepEqual(WebAssembly.Module.imports(module), []);
const { memory, lookup, lookup_or_zero, match_mask, reverse_i32, select_bits,
  any_equal, all_equal, add_eight } = new WebAssembly.Instance(module).exports;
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

const words = new Int32Array(memory.buffer, table, 4);
words.set([0x01020304, -13, 0x12345678, -2147483648]);
const reversed = words.slice().reverse();
reverse_i32(table, output);
assert.deepEqual(new Int32Array(memory.buffer, output, 4), reversed);

const masks = table - 16;
const other = values.map(v => v ^ 255);
bytes.set(values, table);
bytes.set(other, indices);
for (let base = 0; base < 256; base++) {
  const mask = values.map((_, lane) => base + lane);
  bytes.set(mask, masks);
  select_bits(table, indices, masks, output);
  const expected = mask.map((m, lane) => (values[lane] & m) | (other[lane] & ~m));
  assert.deepEqual(bytes.subarray(output, output + 16), expected);
}

for (let bits = 0; bits <= 0xffff; bits++) {
  for (let lane = 0; lane < 16; lane++) bytes[table + lane] = (bits >> lane) & 1;
  assert.equal(any_equal(table, 1), Number(bits !== 0));
  assert.equal(all_equal(table, 1), Number(bits === 0xffff));
}

// Three aligned 32-byte vectors. Place the output against the memory boundary.
const end = memory.buffer.byteLength;
const left = new Float32Array(memory.buffer, end - 96, 8);
const right = new Float32Array(memory.buffer, end - 64, 8);
const sum = new Float32Array(memory.buffer, end - 32, 8);
left.set([1, 2 ** 24, -3, -0, Infinity, 6.5, -Infinity, 1e-38]);
right.set([7, 1, -5, -0, -Infinity, 4.25, 11, -1e-38]);
add_eight(left.byteOffset, right.byteOffset, sum.byteOffset);
assert.deepEqual(sum, left.map((value, lane) => value + right[lane]));
