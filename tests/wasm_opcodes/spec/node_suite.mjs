import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const root=path.dirname(fileURLToPath(import.meta.url));
const build=path.join(root,'build');
const read=p=>JSON.parse(fs.readFileSync(p));
const modules=read(path.join(root,'direct-functions.json'));
const ops=Object.fromEntries(read(path.join(root,'opcodes.json')).map(r=>[r.opcode,r]));
const variant=process.argv[2]||'upstream';
const vxDir=process.argv[3]||path.join(root,'..','out');
const embedded=variant.endsWith('-embedded');
const frontend=variant.replace('-embedded','');
const vx={}, vxMem={}, compiled={};
if(variant!=='upstream') {
  for(const feature of ['simd','relaxed']) {
    const wasm=path.join(vxDir,frontend+'-'+feature+'.wasm');
    if(!fs.existsSync(wasm))throw Error('missing compiled kernel module '+wasm);
    compiled[feature]=new WebAssembly.Module(fs.readFileSync(wasm));
    const instance=new WebAssembly.Instance(compiled[feature]);
    Object.assign(vx,instance.exports);
    for(const key of Object.keys(instance.exports))vxMem[key]=instance.exports.memory;
  }
}
const scratch=new WebAssembly.Memory({initial:1});
const data=new DataView(scratch.buffer);
const moduleCache=new Map();
const callCache=new WeakMap();
const counts={}, byOpcode={}, bySuite={}, failures=[], runtimeCalls={};
const bump=(o,k)=>{o[k]=(o[k]||0)+1};
function adapter(fn,args,ret) {
  const key=[...args.map(a=>a.type),'to',ret||'void'].join('_');
  if(!moduleCache.has(key))moduleCache.set(key,new WebAssembly.Module(fs.readFileSync(path.join(build,'adapters',key+'.wasm'))));
  if(!callCache.has(fn))callCache.set(fn,new Map());
  const cache=callCache.get(fn);
  if(!cache.has(key))cache.set(key,new WebAssembly.Instance(moduleCache.get(key),{m:{mem:scratch,fn}}).exports.invoke);
  return cache.get(key);
}
function lanes(a){return a.type==='v128'?[+a.lane_type.slice(1),a.value]:[+a.type.slice(1),[a.value]];}
function load(offset,width){
  let n=0n;
  for(let j=width/8-1;j>=0;j--)n=n*256n+BigInt(data.getUint8(offset+j));
  return n;
}
function writeArgs(args){
  args.forEach((a,i)=>{
    const [width,vs]=lanes(a);
    for(let j=0;j<vs.length;j++) {
      let n=BigInt(vs[j]);for(let k=0;k<width/8;k++) {
        data.setUint8(i*16+j*(width/8)+k,Number(n&255n)); n>>=8n;
      }
    }
  });
}
function match(a) {
  const [width,vs]=lanes(a);
  return vs.every((s,i)=>{
    const v=load(80+i*(width/8),width);
    if(!s.startsWith('nan:'))return v===BigInt(s);
    const abs=v&((1n<<BigInt(width-1))-1n);
    const canonical=width===32?0x7fc00000n:0x7ff8000000000000n;
    return s==='nan:canonical'?abs===canonical:(abs&canonical)===canonical;
  });
}
for(const name of fs.readdirSync(build).sort()){
  const jp=path.join(build,name,'suite.json');
  if(!fs.existsSync(jp))continue;
  const stats=bySuite[name]={};
  const inc=k=>{bump(stats,k);bump(counts,k)};
  const names={},imports={};
  let cur;
  for(const c of read(jp).commands) {
    try {
      if(c.type==='module'){
        const original=path.join(build,name,c.filename);
        const marked=original.replace(/\.wasm$/,'.memory.wasm');
        const wired=original.replace(/\.wasm$/,'.vx.wasm');
        let chosen=variant!=='upstream'&&fs.existsSync(marked)?marked:original;
        if(embedded&&fs.existsSync(wired)){
          // A fresh kernel memory for this upstream module keeps data segments,
          // stores and byte-accurate bounds checks in the original address space.
          const base=new WebAssembly.Instance(compiled.simd).exports;
          const relaxed=new WebAssembly.Instance(compiled.relaxed).exports;
          imports.kernels={...base,...relaxed,memory:base.memory};
          chosen=wired;
        }
        const bytes=fs.readFileSync(chosen);
        cur={key:name+'/'+c.filename,instance:new WebAssembly.Instance(new WebAssembly.Module(bytes),imports)};
        cur.counters=Object.entries(cur.instance.exports).filter(([k])=>k.startsWith('__calls.'));
        if(c.name)names[c.name]=cur;
        if(variant==='upstream')inc('module');
        continue;
      }
      if(c.type==='register'){imports[c.as]=(c.name?names[c.name]:cur).instance.exports; if(variant==='upstream')inc('register');continue;}
      if(c.type==='assert_malformed'||c.type==='assert_invalid'){
        if(variant!=='upstream')continue;
        if(c.module_type==='text'){inc('text_validation_wabt_only');continue;}
        const b=fs.readFileSync(path.join(build,name,c.filename));
        if(WebAssembly.validate(b))throw Error('invalid binary accepted');
        inc('invalid_binary');continue;
      }
      if(!['assert_return','assert_trap'].includes(c.type))throw Error('unknown command '+c.type);
      const {field,args,module}=c.action;
      const target=module?names[module]:cur;
      const original=target.instance.exports[field];
      let fn=original;
      const direct=modules[target.key][field];
      const sourceMemory=target.instance.exports.__spec_replay_memory;
      const symbol=direct?.opcode.replace('.','_');
      const kernelMemory=vxMem[symbol];
      const before=embedded?target.counters.map(([,g])=>g.value):[];
      if(variant!=='upstream'&&!embedded){
        // Execute every upstream helper, even when it has no matching Vx
        // kernel, so stores and setup actions take effect for later checks.
        if(direct&&ops[direct.opcode].access_bytes&&sourceMemory&&kernelMemory){
          if(kernelMemory.buffer.byteLength<sourceMemory.buffer.byteLength)
            kernelMemory.grow((sourceMemory.buffer.byteLength-kernelMemory.buffer.byteLength)/65536);
          new Uint8Array(kernelMemory.buffer).set(new Uint8Array(sourceMemory.buffer));
        }
        const resultType=(c.expected??c.either)[0]?.type;
        writeArgs(args);
        try{adapter(original,args,resultType)();}
        catch(error){if(c.type!=='assert_trap'||!(error instanceof WebAssembly.RuntimeError))throw error;}
        if(!direct){inc('omit_composite');continue;}
        const op=direct.opcode;
        let immediate=direct.instruction.split(' ').slice(1);
        if(ops[op].access_bytes){
          if(!sourceMemory||!kernelMemory||sourceMemory.buffer.byteLength!==kernelMemory.buffer.byteLength){
            inc('omit_module_memory');continue;
          }
          immediate=immediate.filter(x=>!x.startsWith('align='));
          if(immediate.some(x=>x.startsWith('offset='))){inc('omit_other_immediate');continue;}
          if(op.endsWith('_lane')){
            const lane=128/Number(op.match(/(?:load|store)(\d+)/)[1])-1;
            if(immediate.length!==1||Number(immediate[0])!==lane){inc('omit_other_immediate');continue;}
            immediate=[];
          }
        }
        if(immediate.length){
          // VX fixtures pin extract/replace to the last lane. Constant and shuffle
          // fixtures are exercised separately with their specified immediates.
          const laneCount=Number(op.match(/x(\d+)\./)?.[1]);
          if(!/\.(extract|replace)_lane/.test(op)||immediate[0]!==String(laneCount-1)){
            inc('omit_other_immediate');continue;
          }
        }
        fn=vx[op.replace('.','_')];
        if(!fn){inc('omit_missing_export');continue;}
      }
      const results=c.expected??c.either;
      const ret=results[0]?.type;
      const invoke=adapter(fn,args,ret);
      writeArgs(args);
      if(c.type==='assert_trap'){
        let error; try{invoke();}catch(e){error=e;}
        if(!(error instanceof WebAssembly.RuntimeError)||!/(out of bounds|bounds)/i.test(error.message))throw Error('expected memory bounds trap: '+error);
      }else{
        invoke();
        if(results.length&&!results.some(match))throw Error('incorrect result for '+field+': '+Buffer.from(scratch.buffer,80,16).toString('hex'));
      }
      if(variant!=='upstream'&&!embedded&&direct.opcode.startsWith('v128.store')){
        if(!Buffer.from(kernelMemory.buffer).equals(Buffer.from(sourceMemory.buffer)))throw Error('memory state mismatch: '+field);
      }
      if(embedded){
        let calls=0;
        target.counters.forEach(([key,g],i)=>{
          const delta=g.value-before[i];
          if(delta){
            const op=key.slice('__calls.'.length);
            bump(byOpcode,op);
            runtimeCalls[op]=(runtimeCalls[op]||0)+delta;
            calls+=delta;
          }
        });
        inc(calls?c.type:'upstream_only_'+c.type);
      }else{
        inc(c.type);
        if(direct)bump(byOpcode,direct.opcode);
      }
    }catch(error){inc('failed');failures.push({suite:name,line:c.line,error:String(error)});}
  }
}
const summary={variant,node:process.version,v8:process.versions.v8,counts,byOpcode,bySuite,runtimeCalls,failures};
fs.writeFileSync(path.join(root,'node-'+variant+'-results.json'),JSON.stringify(summary,null,2)+'\n');
console.log({variant,counts,opcodes:Object.keys(byOpcode).length,failures:failures.slice(0,6)});
process.exitCode=failures.length?1:0;
