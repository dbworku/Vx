import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const { instance } = await WebAssembly.instantiate(readFileSync(process.argv[2]));
const wasm = instance.exports;
const x = wasm.memory.grow(1) * 65536;
const y = x + 16;
const inputs = new BigUint64Array(wasm.memory.buffer, x, 4);
const orders = [
  [wasm.order_lt, (a, b) => a < b],
  [wasm.order_le, (a, b) => a <= b],
  [wasm.order_gt, (a, b) => a > b],
  [wasm.order_ge, (a, b) => a >= b],
];

function check(a, b, c, d) {
  inputs.set([a, b, c, d]);
  for (const [order, compare] of orders) {
    const mask = Number(compare(a, c)) | (Number(compare(b, d)) << 1);
    assert.equal(order(x, y), BigInt(mask));
  }
  assert.equal(wasm.first_lane(x, y), Number(a < c));
}

const sign = 1n << 63n;
const max = 2n * sign - 1n;
const edges = [0n, 1n, (1n << 32n) - 1n, 1n << 32n, sign - 1n, sign,
  sign + 1n, max - 1n, max];
for (const a of edges) {
  for (const b of edges) {
    for (const c of edges) check(a, b, c, a);
  }
}

let state = 0x6a09e667f3bcc909n;
function random() {
  state = BigInt.asUintN(64, state * 6364136223846793005n + 1442695040888963407n);
  return state;
}
for (let i = 0; i < 4096; ++i) {
  const a = random();
  const b = random();
  check(a, b, i % 5 ? random() : a, i % 7 ? random() : b);
}
