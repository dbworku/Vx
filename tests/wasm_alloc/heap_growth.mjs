import assert from "node:assert/strict";
import { load, request } from "./observe.mjs";

// Give each successful allocation a fresh, aligned block.
function slot(n) {
  if (n > 1024) return 0;
  next += 1024;
  assert.ok(next + 1024 <= bytes.length);
  return next;
}
const vx = await load({
  get_block: slot, resize: (p, n) => slot(n), release: () => {},
  get_aligned: (align, n) => align <= 1024 ? slot(n) : 0,
});
let next = vx.memory.grow(1) * 65536;
const bytes = new Uint8Array(vx.memory.buffer);
bytes.fill(0xa5, next);
const max = 0xffffffffn, overflow = max + 1n;
const reject = (fn, ...args) => assert.equal(request(fn, args), 0);
reject(vx.take_heap, overflow, 64n);
reject(vx.take_heap, 64n, overflow);
const small = request(vx.take_heap, [7n, 16n], ["get_block", 7]);
assert.equal(small, next);
bytes[small] = 0x3c;
reject(vx.take_grow, small, 7n, overflow, 16n);
assert.equal(bytes[small], 0x3c);
reject(vx.take_heap, overflow, 16n);
reject(vx.take_heap, max, 64n); // Rounding reaches 2**32.
reject(vx.take_heap, -1n, 64n); // Even the 64-bit addition would wrap.
const old = request(vx.take_heap, [17n, 64n], ["get_aligned", 64, 64]);
assert.equal(old, next);
const contents = Array.from({ length: 17 }, (_, i) => i);
bytes.set([...contents, 0x5a], old); // An extra byte copied would replace 0xa5.
assert.equal(request(vx.take_grow, [old, 17n, 2048n, 64n], ["get_aligned", 64, 2048]), 0);
assert.deepEqual([...bytes.slice(old, old + 17)], contents);
const grown = request(vx.take_grow, [old, 17n, 80n, 64n], ["get_aligned", 64, 128], ["release", old]);
assert.equal(grown, next);
assert.deepEqual([...bytes.slice(grown, grown + 17)], contents);
assert.equal(bytes[grown + 17], 0xa5);
reject(vx.take_grow, grown, 80n, overflow, 64n);
assert.deepEqual([...bytes.slice(grown, grown + 17)], contents);
