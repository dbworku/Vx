"""Prepare Wasm-to-Wasm calls: JS cannot pass v128 directly across its ABI."""

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json, re, subprocess

ROOT = Path(__file__).resolve().parent
ops = {r["opcode"]: r for r in json.loads((ROOT / "opcodes.json").read_text())}
sigs = set()
all_modules = []
for suite in sorted((ROOT / "build").glob("*/suite.json")):
    for c in json.loads(suite.read_text())["commands"]:
        if c["type"] == "module":
            all_modules.append(suite.parent / c["filename"])
        if c["type"] in ("assert_return", "assert_trap"):
            args = tuple(a["type"] for a in c["action"]["args"])
            results = c.get("expected", c.get("either", []))
            ret = results[0]["type"] if results else None
            sigs.add((args, ret))
adapters = ROOT / "build" / "adapters"
adapters.mkdir(exist_ok=True)
for args, ret in sigs:
    name = "_".join([*args, "to", ret or "void"])
    sig = "".join(f" (param {ty})" for ty in args) + (f" (result {ret})" if ret else "")
    call = (
        "(call $fn "
        + " ".join(f"({t}.load (i32.const {16 * i}))" for i, t in enumerate(args))
        + ")"
    )
    body = f"({ret}.store (i32.const 80) {call})" if ret else call
    wat = f'(module (import "m" "mem" (memory 1)) (import "m" "fn" (func $fn{sig})) (func (export "invoke") {body}))'
    subprocess.run(
        ["wat2wasm", "-", "-o", str(adapters / (name + ".wasm"))],
        input=wat,
        text=True,
        check=True,
    )


def inspect(path):
    text = subprocess.check_output(["wasm2wat", "--enable-all", str(path)], text=True)
    if re.search(r"^  \(memory \(;0;\)", text, re.M):
        # Give the replay harness a read-only snapshot source for each module's
        # private linear memory. The original functions and initializers survive.
        marked = text.rstrip()[:-1] + ' (export "__spec_replay_memory" (memory 0)))'
        subprocess.run(
            [
                "wat2wasm",
                "--enable-all",
                "-",
                "-o",
                str(path.with_suffix(".memory.wasm")),
            ],
            input=marked,
            text=True,
            check=True,
        )
    funcs = {}
    for match in re.finditer(
        r"^  \(func \(;(\d+);\)([^\n]*)(\n(?:    [^\n]*\n?)*)", text, re.M
    ):
        num, head, body = match.groups()
        params = re.findall(r"\(param ([^)]+)\)", head)
        n = len(params[0].split()) if params else 0
        code = [l.strip().rstrip(")") for l in body.strip().splitlines()]
        if len(code) != n + 1 or code[:-1] != [f"local.get {i}" for i in range(n)]:
            continue
        last = code[-1].split()
        if not last or last[0] not in ops:
            continue
        funcs[num] = {"opcode": last[0], "instruction": code[-1]}
    direct = {
        name: funcs[idx]
        for name, idx in re.findall(r'\(export "([^"]+)" \(func (\d+)\)\)', text)
        if idx in funcs
    }
    return (str(path.relative_to(ROOT / "build")), direct)


with ThreadPoolExecutor(4) as pool:
    direct = dict(pool.map(inspect, all_modules))
(ROOT / "direct-functions.json").write_text(json.dumps(direct, indent=2) + "\n")
print(f"{len(all_modules)} upstream modules and {len(sigs)} ABI adapters")
