"""Isolate source expressions rejected before ordinary Wasm instruction selection."""

import json, os, re, subprocess
from pathlib import Path

here = Path(__file__).resolve().parent
repo = Path(os.environ["VX_REPO"])
compiler = os.environ.get("VXC", "vxc")
dir = here / "results" / "probes"
dir.mkdir(parents=True, exist_ok=True)
probes = [
    ("shl", "i32", "x << y"),
    ("shr", "i32", "x >> y"),
    ("rem", "i32", "x % y"),
    ("intdiv", "i32", "x / y"),
    ("neg", "f32", "-x"),
    ("neg", "i32", "-x"),
    ("floor", "f32", "x.floor()"),
    ("saturating_add", "i32", "x.saturating_add(y)"),
    ("cast_to_i32", "f32", "x as <4 x i32>"),
]
results = []
for op, t, expr in probes:
    name = f"{t}_{op}"
    source = dir / (name + ".vx")
    out_type = "i32" if op == "cast_to_i32" else t
    source.write_text(
        f"""import core::simd;\npub extern fn probe(a : *const <4 x {t}>, b : *const <4 x {t}>, out : *mut <4 x {out_type}>) -> void {{\n  unsafe {{ let x = *a; let y = *b; *out = {expr}; }}\n}}\n"""
    )
    for mode, flags in [("flat", []), ("legacy", ["--legacy-codegen"])]:
        dst = dir / (name + "." + mode)
        obj = str(dst) + ".o"
        wasm = str(dst) + ".wasm"
        r = subprocess.run(
            [
                compiler,
                *flags,
                "--host",
                repo / "fleet/host-wasm32-simd128.vx",
                "-O3",
                "-c",
                source,
                "-o",
                obj,
            ],
            text=True,
            capture_output=True,
            env={**os.environ, "VX_NO_AST_FALLBACK": "1", "VX_SOLVER": "z3"},
        )
        log = r.stdout + r.stderr
        Path(str(dst) + ".log").write_text(log)
        row = {"probe": name, "generator": mode, "exit": r.returncode}
        if r.returncode:
            reason = next(
                (
                    ln
                    for ln in log.splitlines()
                    if (
                        "Error at " in ln
                        or "Error[" in ln
                        or "emit declined" in ln
                        or "error:" in ln
                    )
                ),
                log.splitlines()[-1],
            )
            row["result"] = reason
        else:
            subprocess.run(
                ["wasm-ld", "--no-entry", "--export=probe", obj, "-o", wasm], check=True
            )
            asm = subprocess.check_output(
                ["llvm-objdump", "-d", "--no-show-raw-insn", wasm], text=True
            )
            Path(str(dst) + ".asm").write_text(asm)
            row["result"] = "built"
            row["opcodes"] = re.findall(r"^\s*[a-f0-9]+:\s+([\w.]+)", asm, re.M)
            script = """const fs=require('fs');const {memory,probe}=new WebAssembly.Instance(new WebAssembly.Module(fs.readFileSync(process.argv[1]))).exports; const addr=memory.grow(1)*65536;const A=process.argv[2]==='f32'?Float32Array:Int32Array;const R=process.argv[3]==='f32'?Float32Array:Int32Array; const a=new A(memory.buffer,addr,4),b=new A(memory.buffer,addr+16,4);a.set([9,-9,3,14]);b.set([3,3,2,-3]);probe(addr,addr+16,addr+32);console.log(JSON.stringify([...new R(memory.buffer,addr+32,4)]));"""
            got = json.loads(
                subprocess.check_output(
                    ["node", "-e", script, wasm, t, out_type], text=True
                )
            )
            row["got"] = got
            expected = {
                "intdiv": [3, -3, 1, -4],
                "neg": [-9, 9, -3, -14],
                "cast_to_i32": [9, -9, 3, 14],
                "floor": [9, -9, 3, 14],
            }.get(op)
            row["expected"] = expected
            row["passes_example"] = got == expected if expected else None
        results.append(row)
(here / "results" / "probes.json").write_text(json.dumps(results, indent=2) + "\n")
