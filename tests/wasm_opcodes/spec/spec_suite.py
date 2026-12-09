"""Pin the SIMD instruction index, run matching official WAST files under WABT."""

import argparse
import collections
import csv
import json
import pathlib
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent
STANDARD = "9d36019973201a19f9c9ebb0f10828b2fe2374aa"
TESTS = "9caf65f18b7769027564a44649a3c54ed7488d40"


def inventory(header):
    binary = (
        ROOT / "standard/specification/wasm-3.0/5.3-binary.instructions.spectec"
    ).read_text()
    assigned = set(map(int, re.findall(r"\| 0xFD (\d+):", binary)))
    decode = (
        (ROOT / "standard/interpreter/binary/decode.ml")
        .read_text()
        .split("\n  | 0xfd ->\n")[1]
    )
    decoder = decode.split("| n -> illegal2")[0]
    rows = []
    for line in header.read_text().splitlines():
        if not line.startswith("WABT_OPCODE("):
            continue
        cols = [c.strip() for c in line[12:-1].split(",")]
        if cols[5] != "0xfd":
            continue
        code = int(cols[6], 16)
        name = cols[8].strip('"')
        section = re.search(
            rf"\| 0x{code:02x}l ->(.*?)(?=\n\s*\||\Z)", decoder, re.S
        ).group(1)
        assert re.search(r"\b" + name.replace(".", "_") + r"\b", section), (code, name)
        rows.append(
            dict(
                opcode=name,
                subopcode=code,
                feature="relaxed-simd" if code >= 256 else "simd128",
                params=[c.lower() for c in cols[1:4] if c != "___"],
                result=None if cols[0] == "___" else cols[0].lower(),
                access_bytes=int(cols[4]),
            )
        )
    assert (
        len(rows) == len(assigned) == 256 and {r["subopcode"] for r in rows} == assigned
    )
    return rows


def run_wabt(path):
    dest = ROOT / "build" / path.stem
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / "suite.json"
    proc = subprocess.run(
        ["wast2json", "--enable-all", str(path), "-o", str(out)],
        capture_output=True,
        text=True,
    )
    if proc.returncode:
        (dest / "wast2json.log").write_text(proc.stderr)
        return dict(file=path.name, stage="assemble-error", error=proc.stderr[:700])
    proc = subprocess.run(
        ["spectest-interp", "--enable-all", str(out)], capture_output=True, text=True
    )
    log = proc.stdout + proc.stderr
    (dest / "interp.log").write_text(log)
    count = re.search(r"(\d+)/(\d+) tests passed", log)
    assert count, (path, log[-1000:])
    commands = json.loads(out.read_text())["commands"]
    return dict(
        file=path.name,
        stage="ran",
        passed=int(count[1]),
        tests=int(count[2]),
        status=proc.returncode,
        commands=dict(collections.Counter(c["type"] for c in commands)),
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument(
        "--header",
        type=pathlib.Path,
        default=pathlib.Path("/usr/include/wabt/opcode.def"),
    )
    args = p.parse_args()
    for repo, commit in [("standard", STANDARD), ("testsuite", TESTS)]:
        assert (
            subprocess.check_output(
                ["git", "-C", str(ROOT / repo), "rev-parse", "HEAD"], text=True
            ).strip()
            == commit
        )
    rows = inventory(args.header)
    (ROOT / "opcodes.json").write_text(json.dumps(rows, indent=2) + "\n")
    files = sorted(
        p
        for p in (ROOT / "testsuite").glob("*.wast")
        if p.name.startswith("simd_") or "relaxed" in p.name
    )
    with ThreadPoolExecutor(4) as ex:
        results = list(ex.map(run_wabt, files))
    (ROOT / "wabt-results.json").write_text(json.dumps(results, indent=2) + "\n")
    print(
        dict(
            files=len(files),
            passed=sum(r.get("passed", 0) for r in results),
            tests=sum(r.get("tests", 0) for r in results),
            failures=[
                (r["file"], r.get("error", "")[:90])
                for r in results
                if r.get("status", 1)
            ],
        )
    )


if __name__ == "__main__":
    main()
