import assert from 'node:assert/strict';
import fs from 'node:fs';

const [file, op, type] = process.argv.slice(2);
const stop = new Error('Vx abort');
let stderr = '';
const env = {
  abort() { throw stop; },
  write(fd, ptr, n) {
    assert.equal(fd, 2);
    stderr += Buffer.from(memory.buffer, ptr, n).toString('utf8');
    return n;
  },
};
const mod = new WebAssembly.Module(fs.readFileSync(file));
const {memory, probe} = new WebAssembly.Instance(mod, {env}).exports;
const base = memory.grow(1) * 65536;
const left = base, right = base + 16, dest = base + 64;
const sentinel = new Uint8Array(memory.buffer, dest - 16, 48);
const bits = Number(type.slice(1)), lanes = 128 / bits;
const signed = type.startsWith('i');
const integerView = {
  i8: Int8Array, u8: Uint8Array, i16: Int16Array, u16: Uint16Array,
  i32: Int32Array, u32: Uint32Array, i64: BigInt64Array, u64: BigUint64Array,
};
let values = 0, traps = 0;
function checkedValue(run, expected, output) {
  sentinel.fill(0xa5);
  stderr = '';
  run();
  assert.deepEqual([...output], expected);
  assert.equal(stderr, '');
  assert.ok(sentinel.slice(0, 16).every(b => b === 0xa5));
  assert.ok(sentinel.slice(-16).every(b => b === 0xa5));
  values++;
}

const dividing = ['intdiv', 'div_assign', 'div_discard'].includes(op);
const compound = {
  add_assign: (x, y) => x + y, sub_assign: (x, y) => x - y,
  mul_assign: (x, y) => x * y, and_assign: (x, y) => x & y,
  or_assign: (x, y) => x | y, xor_assign: (x, y) => x ^ y,
};
if (dividing || Object.hasOwn(compound, op) || (op === 'neg' && signed)) {
  const View = integerView[type];
  const a = new View(memory.buffer, left, lanes), b = new View(memory.buffer, right, lanes);
  const output = new View(memory.buffer, dest, lanes);
  const wrap = signed ? BigInt.asIntN : BigInt.asUintN;
  const lane = x => bits === 64 ? x : Number(x);
  const sign = 1n << BigInt(bits - 1);
  const edge = [0n, 1n, -1n, sign, sign - 1n, sign + 1n, 3n, -3n, 7n, -7n];
  // Each pair appears at every lane position, including unsigned sign-bit / MAX
  // (legal, result zero) and opposite-sign division that truncates toward zero.
  for (let i = 0; i < edge.length; i++) {
    for (let j = 0; j < (op === 'neg' ? 1 : edge.length); j++) {
      const expected = [];
      for (let k = 0; k < lanes; k++) {
        const x = wrap(bits, edge[(i + k) % edge.length]);
        let y = wrap(bits, edge[(j + 3 * k) % edge.length]);
        if (dividing && (y === 0n || (signed && x === -sign && y === -1n))) y = 1n;
        a[k] = lane(x);
        b[k] = lane(y);
        let result = x;
        if (op === 'neg') result = -x;
        else if (dividing && op !== 'div_discard') result = x / y;
        else if (Object.hasOwn(compound, op)) result = compound[op](x, y);
        expected.push(lane(wrap(bits, result)));
      }
      checkedValue(() => probe(left, right, dest), expected, output);
    }
  }
  if (dividing) {
    for (let k = 0; k < lanes; k++) {
      const failures = [[1n, 0n, 'attempt to divide by zero']];
      if (signed) failures.push([-sign, -1n, 'attempt to divide with overflow']);
      for (const [x, y, message] of failures) {
        a.fill(lane(7n));
        b.fill(lane(2n));
        a[k] = lane(x);
        b[k] = lane(y);
        sentinel.fill(0xa5);
        stderr = '';
        assert.throws(() => probe(left, right, dest), err => err === stop, `lane ${k}: ${message}`);
        assert.equal(stderr.trimEnd(), message);
        assert.ok(sentinel.every(v => v === 0xa5), `output changed before aborting on lane ${k}`);
        traps++;
      }
    }
  }
} else if (op === 'neg') {
  // Read/write raw bits to preserve signaling NaNs, payloads and signed zero.
  const View = bits === 32 ? Uint32Array : BigUint64Array;
  const a = new View(memory.buffer, left, lanes), output = new View(memory.buffer, dest, lanes);
  const sign = 1n << BigInt(bits - 1);
  const inf = bits === 32 ? 0x7f800000n : 0x7ff0000000000000n;
  const quiet = bits === 32 ? 0x400000n : 0x8000000000000n;
  const edge = [0n, 1n, inf - 1n, inf, inf + 1n, inf | quiet | 0x1234n];
  const patterns = edge.flatMap(x => [x, x | sign]);
  const lane = x => bits === 32 ? Number(x) : x;
  for (let i = 0; i < patterns.length; i++) {
    const inputs = Array.from({length: lanes}, (_, k) => patterns[(i + k) % patterns.length]);
    a.set(inputs.map(lane));
    checkedValue(() => probe(left, right, dest), inputs.map(x => lane(x ^ sign)), output);
  }
} else {
  const View = type === 'f32' ? Float32Array : Int32Array;
  const a = new View(memory.buffer, left, lanes), b = new View(memory.buffer, right, lanes);
  const Output = op === 'cast_to_i32' ? Int32Array : View;
  const output = new Output(memory.buffer, dest, lanes);
  a.set(type === 'f32' ? [9.5, -9.5, 3.25, -0.5] : [2147483647, -9, 3, 14]);
  b.set([3, 3, 2, 1]);
  const oracle = {
    cast_to_i32: x => Math.trunc(x) | 0, floor: Math.floor,
    saturating_add: (x, y) => Math.max(-2147483648, Math.min(2147483647, x + y)),
    shl: (x, y) => x << y, shr: (x, y) => x >> y, rem: (x, y) => x % y | 0,
  };
  const evaluate = oracle[op.replace(/_assign$/, '')];
  checkedValue(() => probe(left, right, dest), Array.from(a, (x, k) => evaluate(x, b[k])), output);
}
console.log(JSON.stringify({value_cases: values, lanes_checked: values * lanes, trap_cases: traps}));
