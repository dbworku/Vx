import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const { instance } = await WebAssembly.instantiate(readFileSync(process.argv[2]));
const f = instance.exports;
assert.equal(f.ptr_size(), 4n);
assert.equal(f.folded_size(5n), 9n);
assert.equal(f.record_size(), 8n);
assert.equal(f.nested_size(), 12n);
assert.equal(f.padded_size(), 48n);
assert.equal(f.tensor_size(), 32n);
assert.equal(f.borrowed_tensor_size(), 32n);
assert.equal(f.folded_borrow_size(1n), 33n);
assert.equal(f.tensor_pointer_size(), 4n);
assert.equal(f.scalar_borrow_size(), 4n);

const base = f.memory.grow(1) * 65536;
const bytes = new Uint8Array(f.memory.buffer, base, 128);
// Comparing the entire region also catches a write past the last element.
for (const [operation, dest, length] of [
  ["write_two", 32, 8],
  ["copy_two", 32, 8],
  ["move_two", 4, 8],
  ["copy_records", 32, 16],
  ["copy_borrowed_tensor", 64, 32],
]) {
  for (let i = 0; i < bytes.length; i++) bytes[i] = i + 1;
  const expected = bytes.slice();
  if (operation === "write_two") {
    expected.fill(170, dest, dest + length);
    f.write_two(base + dest);
  } else {
    expected.copyWithin(dest, 0, length);
    f[operation](base, base + dest);
  }
  assert.deepEqual(bytes, expected, operation);
}
