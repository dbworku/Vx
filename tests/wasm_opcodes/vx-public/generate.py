"""Generate ordinary Vx kernels; the harness uses the same names for its scalar oracle."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SHAPES = [
    ("i8", 16),
    ("u8", 16),
    ("i16", 8),
    ("u16", 8),
    ("i32", 4),
    ("u32", 4),
    ("i64", 2),
    ("u64", 2),
    ("f32", 4),
    ("f64", 2),
]
SYMBOLS = dict(
    add="+",
    sub="-",
    mul="*",
    div="/",
    rem="%",
    bitand="&",
    bitor="|",
    bitxor="^",
    eq="==",
    ne="!=",
    gt=">",
    ge=">=",
    lt="<",
    le="<=",
)
cases = []
source = ["import core::simd;\n"]


def emit(t, n, op, expr, result=None, local=""):
    vec = f"<{n} x {t}>"
    name = f"k_{t}_{n}_{op}"
    out = result or vec
    loads = "\n    ".join(
        f"let {var} = *{ptr};"
        for var, ptr in zip("xyz", "abc")
        if re.search(rf"\b{var}\b", expr + " " + local)
    )
    param = {ptr: (ptr if "*" + ptr + ";" in loads else "_" + ptr) for ptr in "abc"}
    source.append(f"""pub extern fn {name}({param["a"]} : *const {vec}, {param["b"]} : *const {vec}, {param["c"]} : *const {vec}, out : *mut {out}) -> void {{
  unsafe {{
    {loads}
    {local}
    *out = {expr};
  }}
}}
""")
    cases.append(dict(name=name, op=op, t=t, lanes=n, scalar=result))


for t, n in SHAPES:
    fp = t.startswith("f")
    for op in (
        "add",
        "sub",
        "mul",
        *(["div"] if fp else []),
        *([] if fp else ["bitand", "bitor", "bitxor"]),
    ):
        emit(t, n, op, f"x {SYMBOLS[op]} y")
    for cmp in ("eq", "ne", "lt", "le", "gt", "ge"):
        emit(t, n, cmp, f"(x {SYMBOLS[cmp]} y).to_bitmask()", "u64")
    for op in ["any", "all"]:
        emit(t, n, op, f"(x == y).{op}()", "bool")
    emit(t, n, "splat", "splat(x[0])")
    emit(t, n, "getlane", "x[1]", t)
    emit(t, n, "setlane", "v", local="let mut v = x; v[1] = y[0];")
    if t in ("i32", "i64", "f32", "f64", "u8"):
        emit(t, n, "reverse", "x.reverse()")
        emit(t, n, "select", "(x < y).select(x, z)")
    if t in ("i32", "i64", "u8"):
        emit(t, n, "int_min", "(x < y).select(x, y)")
        emit(t, n, "int_max", "(x > y).select(x, y)")
        if t.startswith("i"):
            emit(t, n, "int_abs", f"(x < splat(0{t})).select(splat(0{t}) - x, x)")
    if t == "u8":
        emit(t, n, "not_bits", "x ^ splat(255u8)")
        emit(t, n, "andnot", "x & (y ^ splat(255u8))")
        emit(t, n, "bitselect", "(x & z) | (y & (z ^ splat(255u8)))")
        for op in ("lookup", "lookup_or_zero"):
            emit(t, n, op, f"x.{op}(y)")
    if fp:
        for op in ("abs", "sqrt", "rsqrt_estimate", "rsqrt_approx"):
            emit(t, n, op, f"x.{op}()")
        for op in ("min", "max"):
            emit(t, n, op, f"x.{op}(y)")
        emit(t, n, "mul_add", "x.mul_add(y, z)")
        emit(t, n, "sum", "x.sum()", t)
for t, n in [("f32", 8), ("f32", 16), ("f64", 4), ("i32", 8)]:
    emit(t, n, "add", "x + y")

(ROOT / "spec.json").write_text(json.dumps(cases, indent=2) + "\n")
(ROOT / "public.vx").write_text("\n".join(source))
