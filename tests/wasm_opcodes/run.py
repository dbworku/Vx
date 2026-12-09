"""Compile every standard Wasm SIMD opcode through Vx and check its linked function."""

import argparse
import csv
import os
import json
from pathlib import Path
import re
import subprocess

import float_ops
import int_ops
import lane_ops
import relaxed_ops

HERE = Path(__file__).resolve().parent
ARGS = "abc"
ROOTS = [int_ops, float_ops, lane_ops, relaxed_ops]


def vx_type(t):
    if t.startswith("vector<"):
        return re.sub(r"vector<(\d+)x([if]\d+)>", r"<\1 x \2>", t)
    return "*mut u8" if t == "!llvm.ptr" else t


def mlir_type(t):
    return re.sub(r"vector<(\d+)x([if]\d+)>", r"vector<\1 x \2>", t)


def wasm_type(t):
    if t.startswith("vector"):
        return "v128"
    return "i32" if t == "!llvm.ptr" else t


def symbol(op):
    return op.replace(".", "_")


def function(row):
    op, args, result, body = row
    params = ", ".join(f"{arg} : {vx_type(t)}" for arg, t in zip(ARGS, args))
    bindings = ", ".join(
        f"%{arg} = {arg} : {mlir_type(t)}" for arg, t in zip(ARGS, args)
    )
    options = [f"inputs : ({bindings})"] if bindings else []
    if result != "void":
        options.append(f"returns : {vx_type(result)}")
    options.append('dialects : ["llvm", "arith", "vector", "math"]')
    start = "return " if result != "void" else ""
    end = f" %r : {mlir_type(result)}" if result != "void" else ""
    return (
        f"pub extern fn {symbol(op)}({params}) -> {vx_type(result)} {{\n"
        f"  {start}unsafe {{ mlir!({', '.join(options)}) {{\n{body}\n"
        f"  macro.yield{end}\n  }} }};\n}}\n"
    )


def wrapper(row, reference):
    op, args, result, _ = row
    name = symbol(op)
    params = " ".join("(param " + wasm_type(t) + ")" for t in args)
    ret = "" if result == "void" else "(result " + wasm_type(result) + ")"
    imp = f'(import "kernels" "{name}" (func ${name} {params} {ret}))'
    locals_ = [f"(local ${a} {wasm_type(t)})" for a, t in zip(ARGS, args)]
    lines = []
    for i, (a, t) in enumerate(zip(ARGS, args)):
        val = (
            "(local.get $ptr)"
            if t == "!llvm.ptr"
            else f"({wasm_type(t)}.load offset={16 * i} align=1 (local.get $base))"
        )
        lines.append(f"(local.set ${a} {val})")
    operands = " ".join(f"(local.get ${a})" for a in ARGS[: len(args)])
    expr = (
        (lane_ops.ref_expr.get(op) or f"({op} {operands})")
        if reference
        else f"(call ${name} {operands})"
    )
    if result != "void":
        expr = (
            f"({wasm_type(result)}.store offset=256 align=1 (local.get $base) {expr})"
        )
    lines.append(expr)
    wrapped = (
        f'(func (export "{name}") (param $base i32) (param $ptr i32) '
        + " ".join(locals_ + lines)
        + ")"
    )
    return imp, wrapped


def run(cmd, **kwargs):
    subprocess.run(list(map(str, cmd)), check=True, **kwargs)


def prepare_work(out, rows, group):
    source = out / f"{group}.vx"
    source.write_text("\n".join(map(function, rows)))
    features = "simd128, relaxed-simd" if group == "relaxed" else "simd128"
    host = out / f"{group}-host.vx"
    host.write_text(
        "Topology Host { arch: wasm32, features: ["
        + features
        + "], memory: Memory::CPU_DRAM, visible: [Memory::CPU_DRAM] }\n"
    )
    for kind in ["reference", "adapter"]:
        wat = out / f"{group}-{kind}.wat"
        iw = [wrapper(row, kind == "reference") for row in rows]
        imports = ['(import "env" "memory" (memory 1))']
        if kind == "adapter":
            imports.extend(i for i, _ in iw)
        wat.write_text("(module\n" + "\n".join(imports + [w for _, w in iw]) + "\n)")
        run(["wat2wasm", "--enable-relaxed-simd", wat, "-o", wat.with_suffix(".wasm")])
    return source, host


def check_code(out, name, rows, wasm):
    dump = subprocess.check_output(["wasm-objdump", "-d", wasm], text=True)
    (out / f"{name}.dump").write_text(dump)
    bodies = {}
    instructions = []
    for line in dump.splitlines():
        label = re.search(r"func\[\d+\] <([^>]+)>:", line)
        if label:
            instructions = bodies.setdefault(label[1], [])
        elif m := re.search(r"\|\s+(\S+)", line):
            instructions.append(m[1])
    checks = {}
    for op, *_ in rows:
        body = bodies.get(symbol(op), [])
        simd = [ins for ins in body if re.match(r"(?:v128|[if]\d+x\d+)\.", ins)]
        flow = [ins for ins in body if ins in {"call", "call_indirect", "loop"}]
        checks[op] = {
            "opcode_count": body.count(op),
            "simd": simd,
            "calls_or_loops": flow,
            "shape_ok": simd == [op] and not flow,
        }
    return checks


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--vxc", default="vxc")
    p.add_argument("--out", required=True, type=Path)
    args = p.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    instructions = json.loads((HERE / "spec/opcodes.json").read_text())
    inventory = {it["opcode"]: it for it in instructions}
    rows = [r for family in ROOTS for r in family.rows()]
    names = [r[0] for r in rows]
    assert len(names) == len(set(names)) == len(inventory) == 256 and set(names) == set(
        inventory
    )
    for op, ins, res, _ in rows:
        entry = inventory[op]
        assert list(map(wasm_type, ins)) == entry["params"], (op, ins, entry)
        assert (None if res == "void" else wasm_type(res)) == entry["result"], (
            op,
            res,
            entry,
        )
    results = {}
    for group in ["simd", "relaxed"]:
        feature = "simd128" if group == "simd" else "relaxed-simd"
        selected = [row for row in rows if inventory[row[0]]["feature"] == feature]
        source, host = prepare_work(out, selected, group)
        manifest = [
            dict(
                opcode=r[0],
                symbol=symbol(r[0]),
                types=r[1],
                **{"access_bytes": inventory[r[0]]["access_bytes"]},
            )
            for r in selected
        ]
        (out / f"{group}.json").write_text(json.dumps(manifest))
        for generator in ["flat", "legacy"]:
            name = f"{generator}-{group}"
            flags = ["--legacy-codegen"] if generator == "legacy" else []
            env = dict(os.environ, VX_NO_AST_FALLBACK="1")
            run(
                [
                    args.vxc,
                    *flags,
                    "--host",
                    host,
                    "-O3",
                    "--action",
                    "emit-obj",
                    source,
                    "-o",
                    out / f"{name}.o",
                ],
                env=env,
            )
            wasm = out / f"{name}.wasm"
            run(
                [
                    "wasm-ld",
                    "--fatal-warnings",
                    "--no-entry",
                    *["--export=" + symbol(r[0]) for r in selected],
                    out / f"{name}.o",
                    "-o",
                    wasm,
                ]
            )
            shapes = check_code(out, name, selected, wasm)
            run(["node", HERE / "execute.mjs", out, group, generator])
            cases = json.loads((out / f"{name}-execution.json").read_text())
            results[name] = {op: {**shape, **cases[op]} for op, shape in shapes.items()}
            print(
                name,
                "opcode hits",
                sum(s["shape_ok"] for s in shapes.values()),
                "/",
                len(selected),
                flush=True,
            )
    (out / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    with (out / "coverage.tsv").open("w", newline="") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow(
            [
                "opcode",
                "subopcode",
                "feature",
                "generator",
                "simd_body",
                "passed",
                "failed",
                "expected_traps",
            ]
        )
        for variant, entries in results.items():
            for op, row in sorted(
                entries.items(), key=lambda item: inventory[item[0]]["subopcode"]
            ):
                writer.writerow(
                    [
                        op,
                        hex(inventory[op]["subopcode"]),
                        inventory[op]["feature"],
                        variant.split("-")[0],
                        ",".join(row["simd"]),
                        row["passed"],
                        row["failed"],
                        row["traps"],
                    ]
                )
    bad = [
        (name, op, r)
        for name, table in results.items()
        for op, r in table.items()
        if not r["shape_ok"] or r["failed"]
    ]
    for name, op, r in bad:
        print(name, op, r)
    if bad:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
