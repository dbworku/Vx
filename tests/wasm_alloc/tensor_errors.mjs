import assert from "node:assert/strict";
import { calls, load, request } from "./observe.mjs";

const vx = await load({
  get_block: n => n <= 1024 ? old : 0, release: () => {},
  output: (fd, p, n) => p === 0 ? -1 : n,
});
const old = vx.memory.grow(1) * 65536;
const bytes = new Uint8Array(vx.memory.buffer);
const overflow = 2n ** 32n;
assert.equal(request(vx.take_write, [old, 17n], ["output", 1, old, 17]), 17n);
assert.equal(request(vx.take_write, [0, 17n], ["output", 1, 0, 17]), -1n);
for (const n of [overflow, overflow + 17n, -1n])
  assert.equal(request(vx.take_write, [old, n]), -1n);

assert.equal(vx.tensor_sum(2n, 3n), 3);
calls.length = 0;
for (const [n, m] of [[32768n, 32768n], [overflow + 1n, 1n], [overflow, overflow], [-1n, 1n]]) {
  assert.throws(() => vx.tensor_sum(n, m), WebAssembly.RuntimeError);
  // The program writes one error message and does not allocate.
  const [[name, fd, text, length], ...rest] = calls.splice(0);
  assert.deepEqual([name, fd, rest], ["output", 2, []]);
  const message = Buffer.from(bytes.slice(text, text + length)).toString();
  assert.match(message, /tensor .*\n$/);
}
