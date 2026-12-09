"""Compile ordinary Vx expressions with each generator and check linked Wasm execution."""

import json
import os
import re
import subprocess
from pathlib import Path

here = Path(__file__).resolve().parent
repo = Path(os.environ["VX_REPO"]).resolve()
compiler = os.environ.get("VXC", "vxc")
out = here / "results" / "probes"
out.mkdir(parents=True, exist_ok=True)

# Cover exactly one 128-bit vector in each shape. Division has no Wasm SIMD
# opcode: correctness depends on the signedness and guards of every lane.
required = [
    (op, t, stmt)
    for t in ("i8", "u8", "i16", "u16", "i32", "u32", "i64", "u64")
    for op, stmt in (("intdiv", "*out = x / y;"), ("div_assign", "x /= y; *out = x;"))
] + [("neg", t, "*out = -x;") for t in ("i8", "i16", "i32", "i64", "f32", "f64")]
# Optimizing away the quotient must preserve observable division errors.
required.extend(("div_discard", t, "let q = x / y; *out = x;") for t in ("i16", "u32"))
# Variable assignment follows a separate path from a binary expression.
compound = {"add": "+=", "sub": "-=", "mul": "*=", "and": "&=", "or": "|=", "xor": "^="}
required.extend((op + "_assign", "u32", f"x {symbol} y; *out = x;") for op, symbol in compound.items())
optional = [
    ("shl", "i32", "*out = x << y;"),
    ("shr", "i32", "*out = x >> y;"),
    ("rem", "i32", "*out = x % y;"),
    ("shl_assign", "i32", "x <<= y; *out = x;"),
    ("shr_assign", "i32", "x >>= y; *out = x;"),
    ("rem_assign", "i32", "x %= y; *out = x;"),
    ("floor", "f32", "*out = x.floor();"),
    ("saturating_add", "i32", "*out = x.saturating_add(y);"),
    ("cast_to_i32", "f32", "*out = x as <4 x i32>;"),
]
results = []
errors = []
for op, t, stmt in required + optional:
    name = f"{t}_{op}"
    lanes = 128 // int(t[1:])
    vector = f"<{lanes} x {t}>"
    dest = "<4 x i32>" if op == "cast_to_i32" else vector
    mut = "mut " if op.endswith("_assign") else ""
    source = out / f"{name}.vx"
    source.write_text(
        f"""import core::simd;
pub extern fn probe(a : *const {vector}, b : *const {vector}, out : *mut {dest}) -> void {{
  unsafe {{ let {mut}x = *a; let y = *b; {stmt} }}
}}
"""
    )
    for mode, flags in [("flat", []), ("legacy", ["--legacy-codegen"])]:
        prefix = out / f"{name}.{mode}"
        obj = f"{prefix}.o"
        wasm = f"{prefix}.wasm"
        compiled = subprocess.run(
            [
                compiler, *flags, "--host", repo / "fleet/host-wasm32-simd128.vx",
                "--std-path", repo / "stdlib", "-O3", "-c", source, "-o", obj,
            ],
            text=True,
            capture_output=True,
            env={**os.environ, "VX_NO_AST_FALLBACK": "1", "VX_SOLVER": "z3"},
        )
        log = compiled.stdout + compiled.stderr
        Path(f"{prefix}.log").write_text(log)
        row = {"probe": name, "generator": mode, "exit": compiled.returncode}
        results.append(row)
        if compiled.returncode:
            row["result"] = next(
                (line for line in log.splitlines() if re.search(r"Error at |Error\[|emit declined|error:", line)),
                log.strip() or "compiler returned without a diagnostic",
            )
            if (op, t, stmt) in required or not re.search(r"Error at |Error\[", log):
                errors.append(f"{name}.{mode}: {row['result']}")
            continue
        subprocess.run(
            ["wasm-ld", "--fatal-warnings", "--no-entry", "--export=probe",
             f"--allow-undefined-file={here / 'arithmetic-runtime.txt'}", obj, "-o", wasm],
            check=True,
        )
        subprocess.run(["wasm-validate", wasm], check=True)
        asm = subprocess.check_output(
            ["llvm-objdump", "--disassemble-symbols=probe", "--no-show-raw-insn", wasm], text=True
        )
        Path(f"{prefix}.asm").write_text(asm)
        row["result"] = "built"
        row["opcodes"] = re.findall(r"^\s*[a-f0-9]+:\s+([\w.]+)", asm, re.M)
        if op == "neg" and f"{t}x{lanes}.neg" not in row["opcodes"]:
            row["codegen_error"] = f"expected {t}x{lanes}.neg in linked probe"
            errors.append(f"{name}.{mode}: {row['codegen_error']}")
        checked = subprocess.run(
            ["node", here / "arithmetic.mjs", wasm, op, t],
            text=True,
            capture_output=True,
        )
        if checked.returncode:
            row["runtime_error"] = checked.stderr.strip()
            errors.append(f"{name}.{mode}: {row['runtime_error']}")
        else:
            row["runtime"] = json.loads(checked.stdout)

(here / "results" / "probes.json").write_text(json.dumps(results, indent=2) + "\n")
if errors:
    raise SystemExit("\n".join(errors))
checked = [r["runtime"] for r in results if "runtime" in r]
print(
    f"Ordinary Vx arithmetic passed in {len(checked)} linked modules: "
    f"{sum(r['lanes_checked'] for r in checked)} values, "
    f"{sum(r['trap_cases'] for r in checked)} expected aborts."
)
