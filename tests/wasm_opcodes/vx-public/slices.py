"""Compile the public checked Slice vector-read methods for each stamped shape."""
import json,os,re,subprocess
from pathlib import Path
here=Path(__file__).resolve().parent;d=here/'results'/'slices';d.mkdir(exist_ok=True,parents=True)
rows=[];functions=[]
for t,base in [('u8',16),('i32',4),('i64',2),('f32',4),('f64',2)]:
    for lanes in [base,2*base,4*base]:
        name=f'read_{t}_{lanes}'
        functions.append(f'''pub extern fn {name}(input : *const {t}, len : i32, i : i32, out : *mut <{lanes} x {t}>) -> void {{
  let s = unsafe {{ Slice<{t}>::from_raw_parts(input, len) }};
  unsafe {{ *out = s.lanes{lanes}(i); }}
}}''');rows.append(dict(name=name,t=t,n=lanes))
source=here/'slices.vx';source.write_text('import core::slice;\n\n'+'\n\n'.join(functions)+'\n');(d/'cases.json').write_text(json.dumps(rows,indent=2)+'\n')
for mode,flags in [('flat',[]),('legacy',['--legacy-codegen'])]:
    vxc=os.environ.get('VXC','/workspace/Vx-abi/target/debug/vxc');repo=Path(os.environ.get('VX_REPO','/workspace/Vx-combined-opcodes'))
    obj=d/(mode+'.o');wasm=d/(mode+'.wasm');p=subprocess.run([vxc,*flags,'-O3','--host',repo/'fleet/host-wasm32-simd128.vx','-c',source,'-o',obj],capture_output=True,text=True,env={**os.environ,'VX_NO_AST_FALLBACK':'1','VX_SOLVER':'z3'});(d/(mode+'.log')).write_text(p.stdout+p.stderr);p.check_returncode()
    subprocess.run(['wasm-ld','--no-entry','--fatal-warnings','--allow-undefined-file='+str(here/'slice-runtime.txt'),*[f"--export={r['name']}" for r in rows],obj,'-o',wasm],check=True)
    subprocess.run(['wasm-validate',wasm],check=True)
    asm=subprocess.check_output(['llvm-objdump','-d','--no-show-raw-insn',wasm],text=True);(d/(mode+'.asm')).write_text(asm)
    blocks=dict(re.findall(r'^\w+ <(\w+)>:\n(.*?)(?=^\w+ <|\Z)',asm,re.M|re.S));counts={}
    for r in rows:
        chunks=int(r['t'][1:])*r['n']//128; body=blocks[r['name']]
        loads=len(re.findall(r'\bv128\.load\b',body));stores=len(re.findall(r'\bv128\.store\b',body)); assert loads==stores==chunks,(r,loads,stores,chunks)
        counts[r['name']]={'v128.load':loads,'v128.store':stores}
    (d/(mode+'.opcodes.json')).write_text(json.dumps(counts,indent=2)+'\n')
    subprocess.run(['node',here/'slices.mjs',wasm,d/'cases.json',d/(mode+'.json')],check=True)
