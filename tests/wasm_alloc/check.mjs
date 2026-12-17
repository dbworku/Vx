import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// Record the actual unsigned C arguments. Give each small allocation a fresh,
// aligned 1 KiB slot so a failed grow cannot overwrite the old block.
const calls = [];
function observe(name, allocate) {
  return (...args) => {
    const sizes = args.map(x => x >>> 0);
    calls.push([name, ...sizes]);
    return allocate(...sizes);
  };
}
function slot(n) {
  if (n > 1024) return 0;
  next += 1024;
  assert.ok(next + 1024 <= bytes.length);
  return next;
}
const allocator = {
  malloc: observe("malloc", slot),
  calloc: observe("calloc", (n, size) => {
    const p = slot(n * size);
    if (p) bytes.fill(0, p, p + n * size);
    return p;
  }),
  realloc: observe("realloc", (p, n) => slot(n)),
  aligned_alloc: observe("aligned_alloc", (align, n) => align <= 1024 ? slot(n) : 0),
  free: observe("free", () => {}),
  // Like C's write, a bad address gives -1.
  write: observe("write", (fd, p, n) => p === 0 ? -1 : n),
};
const { instance } = await WebAssembly.instantiate(readFileSync(process.argv[2]), { allocator });
const vx = instance.exports;
let next = vx.memory.grow(1) * 65536;
const bytes = new Uint8Array(vx.memory.buffer);
bytes.fill(0xa5, next);
const max = 0xffffffffn, overflow = max + 1n;

function request(fn, args, ...expected) {
  const p = fn(...args);
  assert.deepEqual(calls.splice(0), expected);
  return p;
}
function reject(fn, ...args) {
  assert.equal(request(fn, args), 0);
}
for (const malloc of [vx.take_malloc, vx.indirect_malloc]) {
  for (const n of [0n, 17n, max])
    assert.equal(request(malloc, [n], ["malloc", Number(n)]), n === max ? 0 : next);
  for (const n of [overflow, overflow + 1n, -1n]) reject(malloc, n);
}
for (const fn of [vx.take_calloc, vx.take_aligned, vx.take_heap]) {
  reject(fn, overflow, 64n);
  reject(fn, 64n, overflow);
}
const p = request(vx.take_calloc, [4n, 3n], ["calloc", 4, 3]);
assert.equal(p, next);
assert.deepEqual([...bytes.slice(p, p + 12)], Array(12).fill(0));
assert.equal(request(vx.take_calloc, [max, 2n], ["calloc", Number(max), 2]), 0);
bytes[p] = 0x3c;
assert.equal(request(vx.take_realloc, [p, max], ["realloc", p, Number(max)]), 0);
reject(vx.take_realloc, p, overflow);
reject(vx.take_grow, p, 12n, overflow, 16n);
assert.equal(bytes[p], 0x3c);
assert.equal(request(vx.take_realloc, [0, 8n], ["realloc", 0, 8]), next);
request(vx.take_free, [p], ["free", p]);

assert.equal(request(vx.take_aligned, [64n, 64n], ["aligned_alloc", 64, 64]), next);
assert.equal(request(vx.take_heap, [7n, 16n], ["malloc", 7]), next);
reject(vx.take_heap, overflow, 16n);
reject(vx.take_heap, max, 64n); // Rounding reaches 2**32.
reject(vx.take_heap, -1n, 64n); // Even the 64-bit addition would wrap.
const old = request(vx.take_heap, [17n, 64n], ["aligned_alloc", 64, 64]);
assert.equal(old, next);
const contents = Array.from({ length: 17 }, (_, i) => i);
bytes.set(contents, old);
assert.equal(request(vx.take_grow, [old, 17n, 2048n, 64n], ["aligned_alloc", 64, 2048]), 0);
assert.deepEqual([...bytes.slice(old, old + 17)], contents);
const grown = request(vx.take_grow, [old, 17n, 80n, 64n], ["aligned_alloc", 64, 128], ["free", old]);
assert.equal(grown, next);
assert.deepEqual([...bytes.slice(grown, grown + 17)], contents);
assert.equal(bytes[grown + 17], 0xa5);
reject(vx.take_grow, grown, 80n, overflow, 64n);
assert.deepEqual([...bytes.slice(grown, grown + 17)], contents);

assert.equal(request(vx.take_write, [old, 17n], ["write", 1, old, 17]), 17n);
assert.equal(request(vx.take_write, [0, 17n], ["write", 1, 0, 17]), -1n);
for (const n of [overflow, overflow + 17n, -1n])
  assert.equal(request(vx.take_write, [old, n]), -1n);

assert.equal(vx.tensor_sum(2n, 3n), 3);
calls.length = 0;
for (const [n, m] of [[32768n, 32768n], [overflow + 1n, 1n], [overflow, overflow], [-1n, 1n]]) {
  assert.throws(() => vx.tensor_sum(n, m), WebAssembly.RuntimeError);
  // The program writes one error message and does not allocate.
  const [[name, fd, text, length], ...rest] = calls.splice(0);
  assert.deepEqual([name, fd, rest], ["write", 2, []]);
  const message = Buffer.from(bytes.slice(text, text + length)).toString();
  assert.match(message, /tensor .*\n$/);
}
