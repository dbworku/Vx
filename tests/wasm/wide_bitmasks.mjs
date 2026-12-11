import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const env = {
  abort() { throw Error('unexpected abort'); },
  write() { throw Error('unexpected diagnostic'); },
};
const { instance } = await WebAssembly.instantiate(readFileSync(process.argv[2]), { env });
const { memory, length, mask32, mask64 } = instance.exports;
const base = memory.grow(1) * 65536;
const bytes = new Uint8Array(memory.buffer, base);
for (const width of [32, 64]) {
  const read = width === 32 ? () => BigInt(mask32(base, 65) >>> 0) :
                              () => BigInt.asUintN(64, mask64(base, 65));
  // Exercise every bit, including the transition between each 16-byte load.
  for (let i = 0; i < width; i++) {
    bytes.fill(1, 0, width);
    bytes[i] = 65;
    assert.equal(read(), 1n << BigInt(i));
  }
  let mixed = 0n;
  for (let i = 0; i < width; i++) {
    bytes[i] = (i * 7 + 3) % 11 < 5 ? 65 : 1;
    if (bytes[i] === 65) mixed |= 1n << BigInt(i);
  }
  assert.equal(read(), mixed);
}

// The long path combines four SIMD chunks after it reaches a 256-byte boundary.
for (let start = 0; start < 64; start++) {
  for (const n of [0, 1, 63, 64, 65, 191, 255, 256, 257, 511, 512, 4095]) {
    bytes.fill(65, 0, 4352);
    bytes[start + n] = 0;
    assert.equal(length(base + start), BigInt(n), `offset ${start}, length ${n}`);
  }
}
// The read through the last byte must stay inside the final linear-memory page.
bytes.fill(65, bytes.length - 512);
bytes[bytes.length - 1] = 0;
assert.equal(length(base + bytes.length - 512), 511n);
