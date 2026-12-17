import assert from "node:assert/strict";
import { load, request } from "./observe.mjs";

const vx = await load({
  get_zeroed(n, size) {
    if (n * size > 1024) return 0;
    bytes.fill(0, next, next + n * size);
    return next;
  },
  resize: (p, n) => n > 1024 ? 0 : next + 1024,
  get_aligned: () => next + 2048, release: () => {},
});
const next = vx.memory.grow(1) * 65536;
const bytes = new Uint8Array(vx.memory.buffer);
bytes.fill(0xa5, next);
const max = 0xffffffffn, overflow = max + 1n;
for (const fn of [vx.take_calloc, vx.take_aligned]) {
  assert.equal(request(fn, [overflow, 64n]), 0);
  assert.equal(request(fn, [64n, overflow]), 0);
}
const p = request(vx.take_calloc, [4n, 3n], ["get_zeroed", 4, 3]);
assert.equal(p, next);
assert.deepEqual([...bytes.slice(p, p + 12)], Array(12).fill(0));
assert.equal(request(vx.take_calloc, [max, 2n], ["get_zeroed", Number(max), 2]), 0);
bytes[p] = 0x3c;
assert.equal(request(vx.take_realloc, [p, max], ["resize", p, Number(max)]), 0);
assert.equal(request(vx.take_realloc, [p, overflow]), 0);
assert.equal(bytes[p], 0x3c);
assert.equal(request(vx.take_realloc, [0, 8n], ["resize", 0, 8]), next + 1024);
request(vx.take_free, [p], ["release", p]);

assert.equal(request(vx.take_aligned, [64n, 64n], ["get_aligned", 64, 64]), next + 2048);
