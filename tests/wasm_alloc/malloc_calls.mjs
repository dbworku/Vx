import assert from "node:assert/strict";
import { load, request } from "./observe.mjs";

const vx = await load({ get_block: n => n <= 1024 ? next += 1024 : 0 });
let next = vx.memory.grow(1) * 65536;
const max = 0xffffffffn, overflow = max + 1n;
for (const malloc of [vx.take_malloc, vx.indirect_malloc]) {
  for (const n of [0n, 17n, max])
    assert.equal(request(malloc, [n], ["get_block", Number(n)]), n === max ? 0 : next);
  for (const n of [overflow, overflow + 1n, -1n])
    assert.equal(request(malloc, [n]), 0);
}
