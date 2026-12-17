import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// Compare unsigned C arguments and catch any unexpected calls, including frees.
export const calls = [];
export async function load(functions) {
  const allocator = {};
  for (const [name, fn] of Object.entries(functions)) {
    allocator[name] = (...args) => {
      const sizes = args.map(x => x >>> 0);
      calls.push([name, ...sizes]);
      return fn(...sizes);
    };
  }
  const { instance } = await WebAssembly.instantiate(readFileSync(process.argv[2]), { allocator });
  return instance.exports;
}
export function request(fn, args, ...expected) {
  const result = fn(...args);
  assert.deepEqual(calls.splice(0), expected);
  return result;
}
