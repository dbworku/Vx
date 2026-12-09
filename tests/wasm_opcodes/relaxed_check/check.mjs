// Check fixed, nonexceptional vectors against explicit specification results.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import path from "node:path";

const [out, casesPath] = process.argv.slice(2);
const cases = JSON.parse(readFileSync(casesPath)).commands.filter(c => c.type === "assert_return");
assert.equal(cases.length, 8);
for (const generator of ["flat","legacy"]) {
  const load = name => new WebAssembly.Module(readFileSync(path.join(out,name+".wasm")));
  const kernels = new WebAssembly.Instance(load(generator+"-relaxed")).exports;
  const {memory} = kernels;
  const wrappers = new WebAssembly.Instance(load("relaxed-adapter"),{env:{memory},kernels}).exports;
  const base = memory.grow(1) * 65536;
  const data = new DataView(memory.buffer,base,16);
  for(const {action,expected} of cases) {
    const arg = action.args[0];
    arg.value.forEach((value,i) => {
      if(arg.lane_type==="f32") data.setUint32(i*4,Number(value),true);
      else data.setBigUint64(i*8,BigInt(value),true);
    });
    wrappers[action.field.replace(".", "_")](base,base+128);
    assert.deepEqual([...new Uint32Array(memory.buffer,base+256,4)],expected[0].value.map(Number),action.field);
  }
  console.log(generator, cases.length, "fixed relaxed conversion vectors passed");
}
