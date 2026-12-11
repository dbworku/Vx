import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const { instance } = await WebAssembly.instantiate(readFileSync(process.argv[2]));
const { memory } = instance.exports;
const base = memory.grow(1) * 65536;
for (const bits of [32, 64]) {
  const view = bits === 32 ? Uint32Array : BigUint64Array;
  const lanes = 128 / bits;
  const sign = 1n << BigInt(bits - 1);
  const fraction = bits === 32 ? 23n : 52n;
  const quiet = 1n << (fraction - 1n);
  const infinity = sign - (1n << fraction);
  const one = bits === 32 ? 0x3f800000n : 0x3ff0000000000000n;
  const a = new view(memory.buffer, base, lanes);
  const b = new view(memory.buffer, base + 16, lanes);
  const out = new view(memory.buffer, base + 32, lanes);
  const lane = value => bits === 32 ? Number(value) : value;
  for (const op of ['min', 'max']) {
    const run = (x, y) => {
      a.fill(lane(x));
      b.fill(lane(y));
      instance.exports[op + bits](base, base + 16, base + 32);
    };
    for (const [x, y] of [[0n, sign], [sign, 0n]]) {
      run(x, y);
      for (const got of out) assert.equal(BigInt(got), op === 'min' ? sign : 0n);
    }
    for (const nan of [infinity | 1n, sign | infinity | quiet | 1n]) {
      for (const [x, y] of [[nan, one], [one, nan]]) {
        run(x, y);
        // An arithmetic NaN can have either sign and several valid payloads.
        for (const got of out) assert.equal(BigInt(got) & (infinity | quiet), infinity | quiet);
      }
    }
  }
}
