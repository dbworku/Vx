"""Wasm's twenty standardized relaxed SIMD operations via LLVM intrinsics."""


def rows():
    """Each operation has one v128 result and no instruction immediates."""
    i8 = "vector<16xi8>"
    i16 = "vector<8xi16>"
    i32 = "vector<4xi32>"
    i64 = "vector<2xi64>"
    f32 = "vector<4xf32>"
    f64 = "vector<2xf64>"
    operations = []

    def add(opcode, intrinsic, inputs, result):
        operands = ", ".join(("%a", "%b", "%c")[: len(inputs)])
        signature = ", ".join(inputs)
        body = (
            f'%r = llvm.call_intrinsic "llvm.wasm.relaxed.{intrinsic}"'
            f"({operands}) : ({signature}) -> {result}"
        )
        operations.append((opcode, inputs, result, body))

    add("i8x16.relaxed_swizzle", "swizzle", [i8, i8], i8)
    for signedness, tag in (("signed", "s"), ("unsigned", "u")):
        add(f"i32x4.relaxed_trunc_f32x4_{tag}", f"trunc.{signedness}", [f32], i32)
        add(
            f"i32x4.relaxed_trunc_f64x2_{tag}_zero",
            f"trunc.{signedness}.zero",
            [f64],
            i32,
        )
    for shape, ty in (("f32x4", f32), ("f64x2", f64)):
        for op in ("madd", "nmadd", "min", "max"):
            inputs = [ty] * (3 if op in ("madd", "nmadd") else 2)
            add(f"{shape}.relaxed_{op}", op, inputs, ty)
    for shape, ty in (("i8x16", i8), ("i16x8", i16), ("i32x4", i32), ("i64x2", i64)):
        add(f"{shape}.relaxed_laneselect", "laneselect", [ty, ty, ty], ty)
    add("i16x8.relaxed_q15mulr_s", "q15mulr.signed", [i16, i16], i16)
    add("i16x8.relaxed_dot_i8x16_i7x16_s", "dot.i8x16.i7x16.signed", [i8, i8], i16)
    add(
        "i32x4.relaxed_dot_i8x16_i7x16_add_s",
        "dot.i8x16.i7x16.add.signed",
        [i8, i8, i32],
        i32,
    )
    return operations
