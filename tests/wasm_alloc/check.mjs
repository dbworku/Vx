import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const calls = [];
let next;
let bytes;
let lastAddress;
function allocate(size, alignment = 16) {
  // Keep large requests observable without growing several GiB of test memory.
  if (size > 1024 || alignment > 256) return 0;
  const ptr = Math.ceil(next / alignment) * alignment;
  next = ptr + Math.max(size, 1);
  assert.ok(next <= bytes.length);
  lastAddress = ptr;
  return ptr;
}
const allocator = {
  malloc(n) {
    n >>>= 0;
    calls.push(["malloc", n]);
    return allocate(n);
  },
  calloc(n, size) {
    n >>>= 0;
    size >>>= 0;
    calls.push(["calloc", n, size]);
    if (n * size > 1024) return 0;
    const ptr = allocate(n * size);
    bytes.fill(0, ptr, ptr + n * size);
    return ptr;
  },
  realloc(ptr, n) {
    n >>>= 0;
    calls.push(["realloc", ptr, n]);
    return allocate(n);
  },
  aligned_alloc(alignment, n) {
    alignment >>>= 0;
    n >>>= 0;
    calls.push(["aligned_alloc", alignment, n]);
    return allocate(n, alignment);
  },
  free(ptr) {
    calls.push(["free", ptr]);
  },
};
const { instance } = await WebAssembly.instantiate(readFileSync(process.argv[2]), { allocator });
const vx = instance.exports;
next = vx.memory.grow(1) * 65536;
bytes = new Uint8Array(vx.memory.buffer);
bytes.fill(0xa5, next);
const max = 0xffffffffn;

function observed(expected, fn) {
  const start = calls.length;
  const result = fn();
  assert.deepEqual(calls.slice(start), expected);
  return result;
}
function rejectsSize(fn) {
  assert.equal(observed([], fn), 0);
}
function trapsBeforeAllocation(fn) {
  observed([], () => assert.throws(fn, WebAssembly.RuntimeError));
}

for (const malloc of [vx.take_malloc, vx.indirect_malloc]) {
  for (const n of [0n, 17n, max]) {
    const p = observed([["malloc", Number(n)]], () => malloc(n));
    assert.equal(p, n === max ? 0 : lastAddress);
  }
  for (const n of [max + 1n, max + 2n, -1n]) rejectsSize(() => malloc(n));
}

const p = observed([["calloc", 4, 3]], () => vx.take_calloc(4n, 3n));
assert.ok(p);
assert.deepEqual([...bytes.slice(p, p + 12)], Array(12).fill(0));
assert.equal(observed([["calloc", Number(max), 2]], () => vx.take_calloc(max, 2n)), 0);
rejectsSize(() => vx.take_calloc(max + 1n, 1n));
rejectsSize(() => vx.take_calloc(1n, max + 1n));

bytes[p] = 0x3c;
assert.equal(observed([["realloc", p, Number(max)]], () => vx.take_realloc(p, max)), 0);
rejectsSize(() => vx.take_realloc(p, max + 1n));
assert.equal(bytes[p], 0x3c);
const fresh = observed([["realloc", 0, 8]], () => vx.take_realloc(0, 8n));
assert.equal(fresh, lastAddress);
observed([["free", p]], () => vx.take_free(p));

const aligned = observed([["aligned_alloc", 64, 64]], () => vx.take_aligned(64n, 64n));
assert.equal(aligned, lastAddress);
assert.equal(aligned % 64, 0);
rejectsSize(() => vx.take_aligned(max + 1n, 64n));
rejectsSize(() => vx.take_aligned(64n, max + 1n));

assert.ok(observed([["malloc", 7]], () => vx.take_heap(7n, 16n)));
rejectsSize(() => vx.take_heap(max + 1n, 16n));
rejectsSize(() => vx.take_heap(7n, max + 1n));
const old = observed([["aligned_alloc", 64, 64]], () => vx.take_heap(17n, 64n));
assert.equal(old, lastAddress);
const contents = Array.from({ length: 17 }, (_, i) => i);
bytes.set(contents, old);
// A representable request may still fail in the allocator; the old bytes survive.
assert.equal(observed([["aligned_alloc", 64, 2048]],
  () => vx.take_grow(old, 17n, 2048n, 64n)), 0);
assert.deepEqual([...bytes.slice(old, old + 17)], contents);
const grown = observed([["aligned_alloc", 64, 128], ["free", old]],
  () => vx.take_grow(old, 17n, 80n, 64n));
assert.equal(grown, lastAddress);
assert.deepEqual([...bytes.slice(grown, grown + 17)], contents);
assert.equal(bytes[grown + 17], 0xa5);
rejectsSize(() => vx.take_grow(grown, 80n, max + 1n, 64n));
assert.deepEqual([...bytes.slice(grown, grown + 17)], contents);
rejectsSize(() => vx.take_heap(max, 64n)); // Rounded size is 2**32.
rejectsSize(() => vx.take_heap(-1n, 64n)); // Adding padding would wrap even in i64.

// Independent dynamic dimensions and the element width both contribute to bytes.
assert.equal(vx.tensor_sum(2n, 3n), 3);
trapsBeforeAllocation(() => vx.tensor_sum(32768n, 32768n));
trapsBeforeAllocation(() => vx.tensor_sum(max + 2n, 1n));
