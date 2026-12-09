import fs from 'node:fs';
import assert from 'node:assert/strict';
const [file,casesPath,out] = process.argv.slice(2);
const cases=JSON.parse(fs.readFileSync(casesPath)); const mod=new WebAssembly.Module(fs.readFileSync(file));
const imports=WebAssembly.Module.imports(mod);
const env={}, expectedAbort=new Error('slice range failed'); let diagnostics=0;
for (const i of imports) {
  assert.equal(i.module,'env'); assert.equal(i.kind,'function');
  if(i.name==='abort') env.abort=()=>{throw expectedAbort;};
  else if(['vx_print_to_stderr','vx_print_str','vx_print_i32','vx_println'].includes(i.name)) env[i.name]=()=>{diagnostics++;return 0;};
  else throw Error(`unexpected import ${i.name}`);
}
const vx=new WebAssembly.Instance(mod,{env}).exports;
const base=vx.memory.grow(1)*65536;const dst=base+2048;
const types={u8:Uint8Array,i32:Int32Array,i64:BigInt64Array,f32:Float32Array,f64:Float64Array};let lanes=0,rejections=0;
for(const {name,t,n} of cases){
  const C=types[t],len=n+7,src=base+C.BYTES_PER_ELEMENT;
  const input=new C(vx.memory.buffer,src,len),output=new C(vx.memory.buffer,dst,n);
  for(let k=0;k<len;k++) input[k]=t==='i64'?BigInt(k*791-47):(t[0]==='f'?(k*71-9)/8:k*23+9);
  const sentry=new Uint8Array(vx.memory.buffer,dst-16,16+output.byteLength+16);
  for(const i of [0,1,3,len-n]){
    sentry.fill(0xa5);const before=diagnostics;
    vx[name](src,len,i,dst);assert.deepEqual([...output],[...input.slice(i,i+n)]);
    assert.equal(diagnostics,before);assert.ok(sentry.slice(0,16).every(v=>v===0xa5));assert.ok(sentry.slice(-16).every(v=>v===0xa5));lanes+=n;
  }
  for(const [count,index] of [[n-1,0],[len,-1],[len,len-n+1],[len,2147483647],[len,-2147483648]]){
    sentry.fill(0xa5);const before=diagnostics;
    assert.throws(()=>vx[name](src,count,index,dst),err=>err===expectedAbort);
    assert.ok(diagnostics>before);assert.ok(sentry.every(v=>v===0xa5));rejections++;
  }
}
fs.writeFileSync(out,JSON.stringify({methods:cases.length,lanes_checked:lanes,invalid_ranges_rejected:rejections,imports},null,2)+'\n');
