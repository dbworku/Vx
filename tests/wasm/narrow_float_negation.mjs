import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";

for (const object of process.argv.slice(2)) {
  const file = object + ".wasm";
  execFileSync("wasm-ld", ["--fatal-warnings", "--no-entry",
    "--export=neg_f16", "--export=neg_bf16", "--export=neg_one", object, "-o", file]);
  const { instance } = await WebAssembly.instantiate(readFileSync(file));
  const base = instance.exports.memory.grow(1) * 65536;
  const input = new Uint16Array(instance.exports.memory.buffer, base, 8);
  const output = new Uint16Array(instance.exports.memory.buffer, base + 16, 8);

  for (const name of ["neg_f16", "neg_bf16"]) {
    const asm = execFileSync("llvm-objdump", ["-d", "--disassemble-symbols=" + name, file],
      { encoding: "utf8" });
    for (const instruction of ["v128.load", "v128.xor", "v128.store"])
      assert.ok(asm.includes(instruction), name + " missing " + instruction);
    assert.doesNotMatch(asm, /i32\.(?:load16|store16)|extract_lane|replace_lane/);

    // Exhaust both formats' bit patterns, including signaling NaNs and both zeros.
    for (let start = 0; start <= 0xffff; start += 8) {
      for (let i = 0; i < 8; ++i) input[i] = start + i;
      instance.exports[name](base, base + 16);
      for (let i = 0; i < 8; ++i) assert.equal(output[i], input[i] ^ 0x8000);
    }
  }
  const scalar = execFileSync("llvm-objdump", ["-d", "--disassemble-symbols=neg_one", file],
    { encoding: "utf8" });
  assert.match(scalar, /i32\.load16_u/);
  assert.doesNotMatch(scalar, /v128/);
  input[2] = 0x7c01;
  instance.exports.neg_one(base, base + 16);
  assert.equal(output[0], 0xfc01);
}
