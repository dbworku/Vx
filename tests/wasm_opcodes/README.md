# Freestanding wasm32 SIMD validation

The inventory covers the 236 SIMD128 instructions and 20 relaxed SIMD instructions in WebAssembly 3.0. The suite checks two different paths through Vx.

- The opcode probes compile Vx functions containing inline MLIR. Each function takes dynamic Wasm arguments. The suite requires exactly the requested SIMD instruction in that linked function and rejects extra SIMD instructions, calls and loops. A separately assembled WAT function computes the reference result.
- The public Vx probes use ordinary expressions, library methods and slice operations. They measure which instructions Vx selects and compare actual results with scalar expectations. A public operation can legally use several instructions.

The uploaded reference used shorthand names for some instructions. The non-accumulating relaxed byte dot product has an i16x8 result. Relaxed lane select has four lane-specific opcodes. The disassembler names and encoded subopcodes in [the inventory](spec/opcodes.json) identify each test.

## Run on a compiler revision

Build vxc in the source checkout under test. Use its matching stdlib. Put LLVM/MLIR 22, wasm-ld, WABT (including wat2wasm and wasm-objdump), Node with relaxed SIMD support, Python 3 and z3 on PATH. This suite was exercised on Linux with LLVM 22.1.8, WABT 1.0.36 and Node 24.19.0. Set VX_REPO to the absolute path of the source checkout and VXC to its compiler executable.

From this directory run the following commands. OUT can point to a temporary directory.

```bash
export VX_SOLVER=z3
OUT=$(mktemp -d)
python3 run.py --vxc "$VXC" --out "$OUT"
python3 lane-variants/check.py --vxc "$VXC" --out "$OUT/lanes"
wast2json --enable-relaxed-simd relaxed_check/trunc.wast -o "$OUT/trunc.json"
node relaxed_check/check.mjs "$OUT" "$OUT/trunc.json"
bash vx-public/run.sh
VX="$VX_REPO" bash float-minmax-repro/run.sh
```

The main run builds separate standard and relaxed modules with the flat and legacy code generators at -O3. The Node tests compare result bytes, memory changes and traps. They exercise bit-pattern edge cases and random data, including unaligned memory and accesses at the end of linear memory. For relaxed operations the WAT oracle uses the same engine, which keeps permitted implementation choices consistent. The run writes a TSV with one row per opcode and generator, JSON results, linked modules, generated Vx sources, reference WAT, and per-function disassembly.

The lane supplement tests every legal immediate on lane loads, stores, extracts and replacements, and nine representative two-input shuffle masks. Identity shuffles may fold away. The public suite returns a failing status for incorrect results. Its strict FMA probes link explicit fma/fmaf imports.

## Replay the official tests

Set WABT_HEADER to the path of the WABT opcode.def header. These commands fetch two pinned public revisions and prepare their specification tests.

```bash
bash spec/fetch.sh
python3 spec/spec_suite.py --header "$WABT_HEADER"
python3 spec/node_inputs.py
python3 spec/instrument.py
node spec/node_suite.mjs upstream "$OUT"
node spec/node_suite.mjs flat-embedded "$OUT"
node spec/node_suite.mjs legacy-embedded "$OUT"
```

The embedded runs replace matching instructions in upstream Wasm functions with calls into the Vx-generated exports. Runtime call counts distinguish assertions that exercised Vx from assertions that ran wholly upstream. The oracle accepts the documented NaN classes and alternative results. Some cases use different immediates or contain validation-only modules. The upstream control also records the WABT interpreter's result independently of Vx and Node.

## PR #5 review head

On [`7e9dd98`](https://github.com/dbworku/Vx/commit/7e9dd989be91ec023deb23b873026dbfd92c3235), both the flat and legacy generators emitted the expected instruction in every linked opcode probe. This covers all 236 standard SIMD128 instructions and all 20 relaxed instructions. The 512 function checks passed 49,240 runtime comparisons, including 44 expected memory traps. The lane-immediate and shuffle supplement passed 31,920 additional comparisons. The official suite passed 23,755 assertions that entered Vx functions per generator, exercising 250 opcodes. The direct probes cover all 256.

All 209 ordinary Vx kernels passed 6,976 lane and scalar checks for each generator on each SIMD profile. Across these profiles the corpus exercised 116 distinct SIMD mnemonics. Standard and relaxed execution both preserved the required results. The arithmetic supplement checked 31,944 lane values and 400 expected language aborts in 60 linked modules. The additional slice tests covered valid lanes and bounds failures. The compiler's own fixtures also exercised 32- and 64-lane masks, early exits, all 65,536 half-precision bit patterns for f16 and bf16 negation, and single-lane consumers.

[Opcode matrix](reports/pr5-coverage.tsv) · [Function-level public Vx disassembly inventory](reports/pr5-public-kernels.tsv) · [Toolchain and runtime counts](reports/pr5-run.json) · [Flat specification replay](reports/pr5-flat-spec.json) · [Legacy specification replay](reports/pr5-legacy-spec.json)

## Recorded pre-merge run

The first run used a local integration of fork main at 3be201d and PR heads 699fc79 (#1), 66496e7 (#4) and 5afd852 (#5). For all 256 opcode probes both generators produced one matching SIMD instruction. All 49,240 linked runtime comparisons passed, including 44 expected memory traps. The separate lane-immediate and shuffle run passed 31,920 comparisons. In the upstream replay each generator passed 23,755 assertions that called Vx, covering 250 opcodes. Four relaxed truncations and the fixture-specific shuffle and constant were covered separately. WABT's interpreter disagreed with three relaxed dot-product expectations on the original upstream modules. Node passed those cases with both original and Vx code.

On these original heads the public Vx corpus emitted 114 distinct instructions. Its strict floating-point min/max probes found signed-zero failures. Separate signalling-NaN probes reproduced a quiet-bit failure at both widths. The recorded evidence is specific to those heads. Rerun on the reviewed or merged revision before drawing a conclusion about a newer compiler.

[Opcode matrix](reports/premerge-coverage.tsv) · [Original public API findings](reports/premerge-public.json) · [Flat specification replay](reports/premerge-flat-spec.json) · [Legacy specification replay](reports/premerge-legacy-spec.json)
