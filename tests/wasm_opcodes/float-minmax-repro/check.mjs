// node check.mjs module.wasm
import { readFileSync } from 'node:fs';
const module = new WebAssembly.Module(readFileSync(process.argv[2]));
const vx = new WebAssembly.Instance(module).exports;
const failures = [];
for (const bits of [32, 64]) {
  const lanes = 128 / bits;
  const Word = bits === 32 ? Uint32Array : BigUint64Array;
  const zero = bits === 32 ? 0 : 0n;
  const negativeZero = bits === 32 ? 0x80000000 : 0x8000000000000000n;
  const signalingNaN = bits === 32 ? 0x7f800001 : 0x7ff0000000000001n;
  const one = bits === 32 ? 0x3f800000 : 0x3ff0000000000000n;
  const quietNaN = bits === 32 ? 0x7fc00000 : 0x7ff8000000000000n;
  const width = bits / 4;
  const hex = word => '0x' + word.toString(16).padStart(width, '0');
  const address = vx.memory.grow(1) * 65536;
  const b = new Word(vx.memory.buffer, address, 3 * lanes);
  for (const op of ['min', 'max']) {
    for (const [a, c, expected] of [
      [zero, negativeZero, op === 'min' ? negativeZero : zero],
      [negativeZero, zero, op === 'min' ? negativeZero : zero],
      [signalingNaN, one, null],
    ]) {
      b.fill(a, 0, lanes); b.fill(c, lanes, 2 * lanes);
      vx[`f${bits}_${op}`](b.byteOffset, b.byteOffset + 16, b.byteOffset + 32);
      const actual = b[2 * lanes];
      const ok = expected === null ? (actual & quietNaN) === quietNaN : actual === expected;
      if (!ok) failures.push({ op: `f${bits}.${op}`, a: hex(a), b: hex(c),
        expected: expected === null ? 'arithmetic NaN (quiet)' : hex(expected), actual: hex(actual) });
    }
  }
}
console.log(JSON.stringify(failures, null, 2));
process.exitCode = failures.length ? 1 : 0;
