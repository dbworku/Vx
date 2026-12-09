import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const here = path.dirname(fileURLToPath(import.meta.url));
const [file, log] = process.argv.slice(2);
const mod = new WebAssembly.Module(fs.readFileSync(file));
const spec = JSON.parse(fs.readFileSync(path.join(here,'spec.json')));
const view = {i8:Int8Array, u8:Uint8Array, i16:Int16Array, u16:Uint16Array,
  i32:Int32Array, u32:Uint32Array, i64:BigInt64Array, u64:BigUint64Array,
  f32:Float32Array, f64:Float64Array, bool:Uint8Array};
// Multiply and add exact binary64 significands, then round *once* to the
// destination precision. Used only for explicitly linked Wasm libm imports.
const bits = new DataView(new ArrayBuffer(8));
function binary(x) {
  bits.setFloat64(0,x); const v=bits.getBigUint64(0);
  const exp=Number(v>>52n & 2047n), raw=v & ((1n<<52n)-1n);
  return [(v>>63n ? -1n : 1n) * (exp ? raw+(1n<<52n) : raw), exp ? exp-1075 : -1074];
}
function fused(a,b,c,p) {
  if (![a,b,c].every(Number.isFinite) || a===0 || b===0 || c===0) {
    const v=a*b+c; return p===24 ? Math.fround(v) : v;
  }
  const [aa,ae]=binary(a),[bb,be]=binary(b),[cc,ce]=binary(c);
  const exponent=Math.min(ae+be,ce);
  const total=((aa*bb)<<BigInt(ae+be-exponent))+(cc<<BigInt(ce-exponent));
  if (!total) return 0;
  const sign=total<0n ? -1 : 1, magnitude=sign===1?total:-total;
  const cut=Math.max(0,magnitude.toString(2).length-p,(p===24?-149:-1074)-exponent);
  const shift=BigInt(cut); let q=magnitude>>shift;
  if (cut) { const rem=magnitude-(q<<shift), half=1n<<(shift-1n);
    if(rem>half || (rem===half && (q&1n))) ++q; }
  return sign*Number(q)*2**(exponent+cut);
}
const imports=WebAssembly.Module.imports(mod);
const env={fma:(a,b,c)=>fused(a,b,c,53), fmaf:(a,b,c)=>fused(a,b,c,24)};
for (const d of imports) if (d.module!=='env' || !Object.hasOwn(env,d.name)) throw Error(`Unexpected import ${JSON.stringify(d)}`);
const instance=new WebAssembly.Instance(mod,{env}); const {memory,...vx}=instance.exports;
const base=memory.grow(1)*65536;
function vectors(t,n,trial) {
  const fp=t[0]==='f', signed=t[0]==='i', width=+t.slice(1);
  function value(i,j) {const k=i*19+j*47+trial*7;
    if (fp && trial===3) return [-0,0][(i+j)%2];
    if (fp && trial===4) { const eps=2**(t==='f32'?-23:-52);return [1+eps,1-eps,-1][j]; }
    if (fp) return trial===2 ? [NaN,-0,0,Infinity,-Infinity,1.5,-2.75,4][(i+j)%8]
      : ((k%39)-17)/8;
    if (trial===2) { const max=(1n<<BigInt(width))-1n; return [0n,max,max>>1n,(max>>1n)+1n,1n,17n][(i+j)%6]; }
    return BigInt(signed ? k%53-24 : k%251);
  }
  return [0,1,2].map(j=>{const a=new view[t](memory.buffer,base+j*256,n);
    for(let i=0;i<n;i++){let v=value(i,trial===1 && j===1 ? 0 : j);
      a[i]=!fp&&width!==64 ? Number(v):v;} return Array.from(a);});
}
const comparison={eq:(a,b)=>a===b,ne:(a,b)=>a!==b,lt:(a,b)=>a<b,le:(a,b)=>a<=b,gt:(a,b)=>a>b,ge:(a,b)=>a>=b};
function reference({op,t,lanes,scalar},[a,b,c]) {
  const fp=t[0]==='f', p=t==='f32'?24:53, cast=fp?x=>x:x=>BigInt(x);
  if (op in comparison) return [a.reduce((mask,x,i)=>comparison[op](x,b[i])?mask|1n<<BigInt(i):mask,0n)];
  if (op==='any'||op==='all') return [Number(a[op==='any'?'some':'every']((v,i)=>v===b[i]))];
  if(op==='sum') return [a.reduce((sum,v)=>sum+v,-0)];
  if(op==='getlane') return [a[1]];
  return a.map((v,i)=>{const x=cast(v),y=cast(b[i]),z=cast(c[i]);
    switch(op){case 'add':return x+y;case 'sub':return x-y;case 'mul':return x*y;case 'div':return x/y;
    case 'bitand':return x&y;case 'bitor':return x|y;case 'bitxor':return x^y;
    case 'int_min':return x<y?x:y;case 'int_max':return x>y?x:y;case 'int_abs':return x<0n?-x:x;
    case 'not_bits':return ~x;case 'andnot':return x&~y;case 'bitselect':return (x&z)|(y&~z);
    case 'splat':return a[0];case 'setlane':return i===1?b[0]:v;case 'reverse':return a[lanes-1-i];
    case 'select':return x<y?x:z;case 'lookup':return a[Number(y)&15];case 'lookup_or_zero':return y>=128?0:a[Number(y)&15];
    case 'abs':return Math.abs(x);case 'sqrt':return Math.sqrt(x);case 'min':return Math.min(x,y);case 'max':return Math.max(x,y);
    case 'rsqrt_approx':return 1/Math.sqrt(x);case 'rsqrt_estimate':return 1/(p===24?Math.fround(Math.sqrt(x)):Math.sqrt(x));case 'mul_add':return fused(x,y,z,p);
    }throw Error(op);});
}
const failures=[];let checks=0;
for(const s of spec){for(let trial=0;trial<8;trial++){
  const inputs=vectors(s.t,s.lanes,trial);const type=s.scalar||s.t;
  const expected=new view[type](reference(s,inputs).map(v=>{
    if(type==='i64'||type==='u64')return BigInt(v);
    if(typeof v==='bigint' && /^[ui]/.test(type)) return Number(BigInt.asUintN(+type.slice(1),v));
    return Number(v);
  }));
  const out=new view[type](memory.buffer,base+768,expected.length);
  new Uint8Array(memory.buffer,base+768,96).fill(0xa5);
  vx[s.name](base,base+256,base+512,base+768);
  for(let i=0;i<expected.length;i++){const ref=expected[i],got=out[i];++checks;
    if(Object.is(ref,got) || (Number.isNaN(ref)&&Number.isNaN(got))) continue;
    if(s.op==='rsqrt_approx' && Number.isFinite(ref)&&ref>0&&Math.abs(got-ref)<=Math.abs(ref)*(s.t==='f32'?1e-7:3e-12)) continue;
    failures.push({name:s.name,trial,lane:i,expected:Object.is(ref,-0)?'-0':String(ref),got:Object.is(got,-0)?'-0':String(got)});
  }
  if(new Uint8Array(memory.buffer,base+768+expected.byteLength,8).some(v=>v!==0xa5)) throw Error(`overstore ${s.name}`);
}}
fs.writeFileSync(log,JSON.stringify({kernels:spec.length,trials:8,checks,imports,failures},null,2)+'\n');
console.log(`${spec.length} kernels, ${checks} lane/results, ${failures.length} mismatches`);
if(failures.length) process.exitCode=1;
