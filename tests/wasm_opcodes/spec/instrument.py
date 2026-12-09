"""Call the compiled Vx kernels from inside original upstream test functions.

Count calls at runtime. Leave different immediates, memory indices, constant
expressions outside function bodies, unsupported memory limits and ordinary
Wasm instructions exactly as supplied by upstream.
"""

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json, re, subprocess, sys

root = Path(__file__).resolve().parent
ops = {i["opcode"]: i for i in json.loads((root / "opcodes.json").read_text())}
sys.path.insert(0, str(root.parent))
from lane_ops import make_rows

refs = make_rows()[1]
fixed = {}
# Normalize the two encoded immediate payloads through WABT, so alternate WAT
# text forms compare by their emitted bits.
for op in ["v128.const", "i8x16.shuffle"]:
    params = "(param $a v128) (param $b v128)" if op == "i8x16.shuffle" else ""
    wat = f"(module (func {params} (result v128) {refs[op]}))"
    raw = subprocess.check_output(["wat2wasm", "-", "--output=-"], input=wat.encode())
    text = subprocess.check_output(["wasm2wat", "-"], input=raw).decode()
    fixed[op] = next(
        l.strip().rstrip(")")
        for l in text.splitlines()
        if l.strip().startswith(op + " ")
    )


def instrument(path):
    text = subprocess.check_output(
        ["wasm2wat", "--enable-all", "--generate-names", str(path)], text=True
    )
    memory = re.search(r"^  \(memory (\$[^ ]+) ([^)]*)\)", text, re.M)
    share = memory is not None and memory[2] == "1"
    used = set()
    lines = []
    in_func = False
    for line in text.rstrip().splitlines():
        if line.startswith("  ("):
            in_func = line.startswith("  (func ")
        if in_func and line.startswith("    "):
            item = line.strip().rstrip(")")
            if item:
                fields = item.split()
                op = fields[0]
                if op in ops:
                    immed = [v for v in fields[1:] if not v.startswith("align=")]
                    match = True
                    if ops[op]["access_bytes"] and not share:
                        match = False
                    if op in fixed:
                        match = match and item == fixed[op]
                    elif re.search(r"(?:extract|replace)_lane", op):
                        match = match and immed == [
                            str(int(op.split(".")[0].split("x")[1]) - 1)
                        ]
                    elif op.endswith("_lane"):
                        lane_width = int(re.search(r"(?:load|store)(\d+)", op)[1])
                        match = match and immed == [str(128 // lane_width - 1)]
                    else:
                        match = match and not immed
                    if match:
                        line = line.replace(item, "call $proxy_" + op)
                        used.add(op)
        lines.append(line)
    if not used:
        return {}
    text = "\n".join(lines).rstrip()[:-1]
    imports = []
    tail = []
    if share and any(ops[n]["access_bytes"] for n in used):
        imports.append(f'(import "kernels" "memory" (memory {memory[1]} 1))')
        # Original memory may carry active segments and exports. Retain them.
        text = text.replace(memory[0], "")
    for n in sorted(used):
        o = ops[n]
        params = "".join(f" (param {t})" for t in o["params"])
        ret = f" (result {o['result']})" if o["result"] else ""
        imports.append(
            f'(import "kernels" "{n.replace(".", "_")}" (func $vx_{n}{params}{ret}))'
        )
        counter = "$calls_" + n
        tail.append(
            f'(global {counter} (export "__calls.{n}") (mut i32) (i32.const 0))'
        )
        args = " ".join(f"(local.get {i})" for i in range(len(o["params"])))
        tail.append(
            f"(func $proxy_{n}{params}{ret} (global.set {counter} (i32.add (global.get {counter}) (i32.const 1))) (call $vx_{n} {args}))"
        )
    text = (
        text.replace("(module", "(module\n" + "\n".join(imports), 1)
        + "\n"
        + "\n".join(tail)
        + ")"
    )
    out = path.with_suffix(".vx.wasm")
    proc = subprocess.run(
        ["wat2wasm", "--enable-all", "-", "-o", str(out)],
        input=text,
        text=True,
        capture_output=True,
    )
    if proc.returncode:
        raise ValueError((path, proc.stderr[:1200]))
    return {n: True for n in sorted(used)}


if __name__ == "__main__":
    paths = [
        f.parent / c["filename"]
        for f in sorted((root / "build").glob("*/suite.json"))
        for c in json.loads(f.read_text())["commands"]
        if c["type"] == "module"
    ]
    with ThreadPoolExecutor(4) as pool:
        data = list(pool.map(instrument, paths))
    print(
        sum(bool(d) for d in data),
        "instrumented modules",
        len({n for d in data for n in d}),
        "referenced kernels",
    )
