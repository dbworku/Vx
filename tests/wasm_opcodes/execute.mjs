// Compare each exported Vx function to an independently assembled Wasm instruction.
import assert from "node:assert/strict";
import { readFileSync, writeFileSync } from "node:fs";
import path from "node:path";

const [out, group, generator] = process.argv.slice(2);
const read = name => readFileSync(path.join(out, name));
const names = JSON.parse(read(group + ".json"));
const name = generator + "-" + group;
const compiled = new WebAssembly.Module(read(name + ".wasm"));
assert.deepEqual(WebAssembly.Module.imports(compiled), []);
const kernels = new WebAssembly.Instance(compiled).exports;
const actualMemory = kernels.memory;
const pages = actualMemory.grow(1) + 1;
const referenceMemory = new WebAssembly.Memory({initial: pages});
const base = (pages - 1) * 65536;
function instantiate(filename, memory) {
  const module = new WebAssembly.Module(read(filename));
  return new WebAssembly.Instance(module, {env: {memory}, kernels}).exports;
}
const actual = instantiate(group + "-adapter.wasm", actualMemory);
const reference = instantiate(group + "-reference.wasm", referenceMemory);
const physical = new Uint8Array(actualMemory.buffer);
const expected = new Uint8Array(referenceMemory.buffer);

function makeSeed(index) {
  const bytes = new Uint8Array(512);
  let state = ((index + 1) * 0x9e3779b1) >>> 0;
  for (let i = 0; i < bytes.length; i++) {
    state ^= state << 13; state ^= state >>> 17; state ^= state << 5;
    bytes[i] = state & 255;
  }
  // Include integer extrema, selectors inside/outside the table, arithmetic
  // and signaling NaNs, subnormals, infinities, both zeros and rounding ties.
  const words = [0,0x80000000,0x7fffffff,0xffffffff,0x7fc01234,0x7f801234,
    0x7f800000,0xff800000,1,0x007fffff,0x3f000000,0xbf000000,0x3fc00000,
    0xbfc00000,0x7f807f80,0x0f107fff,0x4f000000,0xcf000000,0x4f800000,0x5555aaaa];
  const wide = [0n,0x8000000000000000n,0x7ff0000000000000n,0xfff0000000000000n,
    0x7ff8000000000001n,0x7ff0000000000001n,1n,0x3fe0000000000000n,
    0x3ff8000000000000n,0xbff8000000000000n,0x41f0000000000000n,0x41e0000000000000n];
  const dv = new DataView(bytes.buffer);
  if (index < 8) bytes.fill([0,1,15,16,127,128,254,255][index],0,48);
  else if (index < 32) {
    for (let k=0;k<12;k++) dv.setUint32(k*4, words[(index+k*7)%words.length],true);
  } else if (index < 48) {
    for (let k=0;k<6;k++) dv.setBigUint64(k*8,wide[(index+k*5)%wide.length],true);
  }
  return bytes;
}

function capture(fn, ptr) {
  try { fn(base,ptr); return false; }
  catch (e) { if (e instanceof WebAssembly.RuntimeError) return true; throw e; }
}
const seeds=Array.from({length: 96}, (_, i) => makeSeed(i));
const results = {};
for (const {opcode, symbol, access_bytes: width} of names) {
  let passed=0, failed=0, traps=0, firstFailure;
  const cases=seeds.map((seed,i)=>[seed,base+128+i%16, false]);
  if (width) {
    cases.push([seeds[21],physical.length-width,false], [seeds[53],physical.length-width+1,true]);
  }
  for (let i=0;i<cases.length;i++) {
    const [seed,ptr,shouldTrap]=cases[i];
    for (const mem of [physical,expected]) {
      mem.set(seed,base);
      mem.set(seed.subarray(0,32),mem.length-32);
    }
    const a = capture(actual[symbol],ptr);
    const r = capture(reference[symbol],ptr);
    assert.equal(r,shouldTrap,opcode+" reference trap mismatch");
    if(r) traps++;
    const same = a===r && Buffer.compare(physical.subarray(base,base+512),expected.subarray(base,base+512))===0
      && Buffer.compare(physical.subarray(-32),expected.subarray(-32))===0;
    if (same) passed++;
    else {
      failed++;
      firstFailure ??= {case:i, actualTrap:a, referenceTrap:r,
        actualOut:Buffer.from(physical.subarray(base+256,base+272)).toString('hex'),
        referenceOut:Buffer.from(expected.subarray(base+256,base+272)).toString('hex')};
    }
  }
  results[opcode]={passed,failed,traps,...(firstFailure?{firstFailure}:{})};
}
writeFileSync(path.join(out,name+"-execution.json"),JSON.stringify(results,null,2)+"\n");
