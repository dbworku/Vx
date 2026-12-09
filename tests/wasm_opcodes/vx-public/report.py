"""Map function-bounded disassembly back to the Vx source operation."""

import collections, csv, json, os, re
from pathlib import Path

here = Path(__file__).resolve().parent
out = here / "results"
spec = json.loads((here / "spec.json").read_text())
canonical = {
    r["opcode"] for r in json.loads((here.parent / "spec/opcodes.json").read_text())
}
coverage = {}
rows = []
bodies = {}
checks = {}
for profile in ("strict", "relaxed"):
    for frontend in ("flat", "legacy"):
        mode = frontend + ("" if profile == "strict" else ".relaxed")
        asm = (out / (mode + ".asm")).read_text()
        assert "<unknown>" not in asm, f"{mode} contains an undecoded instruction"
        blocks = dict(
            re.findall(
                r"^[a-f0-9]+ func\[\d+\] <(k_\w+)>:\n(.*?)(?=^[a-f0-9]+ func\[|\Z)", asm, re.M | re.S
            )
        )
        assert len(blocks) == len(spec), (mode, len(blocks), len(spec))
        runtime = json.loads((out / (mode + ".runtime.json")).read_text())
        bad = collections.Counter(x["name"] for x in runtime["failures"])
        seen = set()
        bodies[mode] = {}
        checks[mode] = {
            "kernels": len(blocks),
            "lane_checks": runtime["checks"],
            "failures": len(runtime["failures"]),
        }
        for case in spec:
            name = case["name"]
            op = case["op"]
            ops = re.findall(r"^\s*[a-f0-9]+:[^|\n]+\|[ \t]*([\w.]+)", blocks[name], re.M)
            bodies[mode][name] = ops
            tokens = [op for op in ops if re.match(r"^(v128|[if]\d+x\d+)\.", op)]
            counts = collections.Counter(tokens)
            assert set(counts) <= canonical, (mode, set(counts) - canonical)
            seen.update(tokens)
            if bad[name]:
                kind = "runtime mismatch"
            elif "call" in ops:
                kind = "scalar libm calls"
            elif (
                any(o in ("i64.lt_u", "i64.gt_u", "i64.ge_u", "i64.le_u") for o in ops)
                and "i64x2.extract_lane" in ops
            ):
                kind = "scalar lane comparisons"
            elif op == "getlane":
                kind = "constant lane folded into scalar memory access"
            elif case["lanes"] * int(case["t"][1:]) > 128:
                kind = "multiple v128 chunks"
            else:
                kind = "SIMD instruction or sequence"
            rows.append(
                [
                    mode,
                    name,
                    case["t"],
                    case["lanes"],
                    op,
                    kind,
                    bad[name],
                    ops.count("call"),
                    ", ".join(f"{k} ×{v}" if v > 1 else k for k, v in counts.items()),
                ]
            )
        coverage[mode] = sorted(seen)
with (out / "kernels.tsv").open("w") as f:
    w = csv.writer(f, delimiter="\t")
    w.writerow(
        [
            "build",
            "function",
            "element",
            "lane_count",
            "operation",
            "code_shape",
            "failed_lane_checks",
            "call_instructions",
            "SIMD_mnemonics",
        ]
    )
    w.writerows(rows)
summary = {
    "counts": checks,
    "unique_simd_mnemonics": {m: len(s) for m, s in coverage.items()},
    "coverage": coverage,
    "classification": {
        m: dict(collections.Counter(row[5] for row in rows if row[0] == m))
        for m in coverage
    },
    "flat_legacy_body_differences": [
        k for k in bodies["flat"] if bodies["flat"][k] != bodies["legacy"][k]
    ],
    "strict_relaxed_body_differences": [
        k for k in bodies["flat"] if bodies["flat"][k] != bodies["flat.relaxed"][k]
    ],
}
(out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
print(json.dumps({k: v for k, v in summary.items() if k != "coverage"}, indent=2))
raise SystemExit(int(any(m["failures"] for m in checks.values())))
