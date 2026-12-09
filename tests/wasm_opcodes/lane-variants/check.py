"""Exercise all lane immediates and a sample of two-table byte shuffle masks."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
SUITE = HERE.parent
sys.path.insert(0, str(SUITE))
import lane_ops
import run as h


def variants():
    """Return distinct exports plus their original opcode, lane/mask, and WAT."""
    masks = {
        "identity_left": range(16),
        "identity_right": range(16, 32),
        "reverse_left": reversed(range(16)),
        "rotate_left": [*range(1, 16), 0],
        "splat_left": [3] * 16,
        "splat_right": [21] * 16,
        "cross_table_slide": range(9, 25),
        "interleave": [i + offset for i in range(8) for offset in (0, 16)],
        "mixed_repeat": [31, 0, 16, 16, 7, 23, 2, 10, 31, 1, 15, 8, 9, 9, 25, 4],
    }
    for op, args, result, body in lane_ops.rows():
        wat = lane_ops.ref_expr[op]
        if "_lane" in op:
            index = re.search(r"%k = llvm.mlir.constant\((\d+) : i32\)", body)
            highest = int(index[1])
            for lane in range(highest + 1):
                new = body[: index.start(1)] + str(lane) + body[index.end(1) :]
                ref, n = re.subn(r" \d+ (?=\(local.get)", f" {lane} ", wat)
                assert n == 1
                yield (f"{op}_{lane}", args, result, new), op, lane, ref
        elif op == "i8x16.shuffle":
            for label, selector in masks.items():
                mask = list(selector)
                new, n = re.subn(r"\[.*?\]", str(mask), body)
                assert n == 1 and len(mask) == 16
                ref = f"({op} {' '.join(map(str, mask))} (local.get $a) (local.get $b))"
                yield (f"{op}_{label}", args, result, new), op, mask, ref


def disassemble(wasm):
    text = subprocess.check_output(["wasm-objdump", "-d", wasm], text=True)
    bodies = {}
    for line in text.splitlines():
        if label := re.search(r"func\[\d+\] <([^>]+)>:", line):
            current = bodies.setdefault(label[1], [])
        elif instruction := re.search(r"\| (\S.*?)\s*$", line):
            current.append(instruction[1])
    return bodies


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--vxc", default="vxc")
    p.add_argument("--out", type=Path, default=HERE / "output")
    opts = p.parse_args()
    out = opts.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    probes = list(variants())
    rows = [row for row, _, _, _ in probes]
    # The main suite resolves hand-written WAT through this dictionary. The
    # extra export-to-expression bindings exist only for this invocation.
    lane_ops.ref_expr.update({row[0]: ref for row, _, _, ref in probes})
    widths = {
        e["opcode"]: e["access_bytes"]
        for e in json.loads((SUITE / "spec/opcodes.json").read_text())
    }
    group = "lane_variants"
    source, host = h.prepare_work(out, rows, group)
    manifest = [
        dict(
            opcode=row[0],
            symbol=h.symbol(row[0]),
            types=row[1],
            access_bytes=widths[op],
        )
        for row, op, _, _ in probes
    ]
    (out / (group + ".json")).write_text(json.dumps(manifest))
    results = {}
    for generator in ("flat", "legacy"):
        name = f"{generator}-{group}"
        flags = ["--legacy-codegen"] if generator == "legacy" else []
        h.run(
            [
                opts.vxc,
                *flags,
                "--host",
                host,
                "-O3",
                "-c",
                source,
                "-o",
                out / f"{name}.o",
            ],
            env=dict(os.environ, VX_NO_AST_FALLBACK="1"),
        )
        wasm = out / f"{name}.wasm"
        h.run(
            [
                "wasm-ld",
                "--fatal-warnings",
                "--no-entry",
                *["--export=" + h.symbol(row[0]) for row in rows],
                out / f"{name}.o",
                "-o",
                wasm,
            ]
        )
        h.run(["node", SUITE / "execute.mjs", out, group, generator])
        cases = json.loads((out / f"{name}-execution.json").read_text())
        bodies = disassemble(wasm)
        details = {}
        for row, op, imm, _ in probes:
            key = row[0]
            instructions = bodies[h.symbol(key)]
            exact_lane = None
            if isinstance(imm, int):
                exact_lane = any(
                    i.split()[0] == op and int(i.split()[-1]) == imm
                    for i in instructions
                )
            details[key] = dict(
                opcode=op,
                immediate=imm,
                instructions=instructions,
                exact_lane=exact_lane,
                **cases[key],
            )
        results[generator] = details
        print(
            generator,
            len(details),
            "functions,",
            sum(v["passed"] for v in details.values()),
            "passed,",
            sum(v["failed"] for v in details.values()),
            "failed,",
            flush=True,
        )
    (out / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    assert all(v["failed"] == 0 for table in results.values() for v in table.values())
    missing_lanes = [
        (g, key)
        for g, table in results.items()
        for key, r in table.items()
        if r["exact_lane"] is False
    ]
    assert not missing_lanes, missing_lanes
    for key, r in results["flat"].items():
        if r["opcode"] == "i8x16.shuffle":
            print(key, " / ".join(r["instructions"]))


if __name__ == "__main__":
    main()
