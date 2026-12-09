"""Fixed-width SIMD float, numeric conversion and logical operation probes."""


def rows():
    cases = []
    i8x16 = "vector<16xi8>"
    i32x4 = "vector<4xi32>"
    f32x4 = "vector<4xf32>"
    f64x2 = "vector<2xf64>"

    for bits, lanes in [(32, 4), (64, 2)]:
        name = f"f{bits}x{lanes}"
        t = f"vector<{lanes}xf{bits}>"
        mask = f"vector<{lanes}xi1>"
        out = f"vector<{lanes}xi{bits}>"
        for mnemonic, op in [
            ("abs", "math.absf"),
            ("neg", "arith.negf"),
            ("sqrt", "math.sqrt"),
            ("ceil", "math.ceil"),
            ("floor", "math.floor"),
            ("trunc", "math.trunc"),
            ("nearest", "math.roundeven"),
        ]:
            cases.append((f"{name}.{mnemonic}", [t], t, f"%r = {op} %a : {t}"))
        for mnemonic, op in [
            ("add", "arith.addf"),
            ("sub", "arith.subf"),
            ("mul", "arith.mulf"),
            ("div", "arith.divf"),
        ]:
            cases.append((f"{name}.{mnemonic}", [t, t], t, f"%r = {op} %a, %b : {t}"))
        # Keep IEEE minimum/maximum visible through Vx's arith-expand passes.
        for mnemonic, intr in [("min", "minimum"), ("max", "maximum")]:
            cases.append(
                (
                    f"{name}.{mnemonic}",
                    [t, t],
                    t,
                    f'%r = llvm.call_intrinsic "llvm.{intr}"(%a, %b) : ({t}, {t}) -> {t}',
                )
            )
        # Keep the first operand for a tie or an unordered comparison.
        for mnemonic, pred in [("pmin", "olt"), ("pmax", "ogt")]:
            cases.append(
                (
                    f"{name}.{mnemonic}",
                    [t, t],
                    t,
                    f"%p = arith.cmpf {pred}, %b, %a : {t}\n"
                    f"%r = arith.select %p, %b, %a : {mask}, {t}",
                )
            )
        # Ordered FP comparisons except ne, for which a NaN produces true.
        # Extend the predicates to an all-ones or all-zero integer lane.
        for mnemonic, pred in [
            ("eq", "oeq"),
            ("ne", "une"),
            ("lt", "olt"),
            ("gt", "ogt"),
            ("le", "ole"),
            ("ge", "oge"),
        ]:
            cases.append(
                (
                    f"{name}.{mnemonic}",
                    [t, t],
                    out,
                    f"%p = arith.cmpf {pred}, %a, %b : {t}\n"
                    f"%r = arith.extsi %p : {mask} to {out}",
                )
            )

    for signed, convert, sat in [
        ("s", "arith.sitofp", "llvm.fptosi.sat"),
        ("u", "arith.uitofp", "llvm.fptoui.sat"),
    ]:
        i32x2 = "vector<2xi32>"
        cases.append(
            (
                f"f32x4.convert_i32x4_{signed}",
                [i32x4],
                f32x4,
                f"%r = {convert} %a : {i32x4} to {f32x4}",
            )
        )
        cases.append(
            (
                f"f64x2.convert_low_i32x4_{signed}",
                [i32x4],
                f64x2,
                f"%lo = vector.shuffle %a, %a [0, 1] : {i32x4}, {i32x4}\n"
                f"%r = {convert} %lo : {i32x2} to {f64x2}",
            )
        )
        cases.append(
            (
                f"i32x4.trunc_sat_f32x4_{signed}",
                [f32x4],
                i32x4,
                f'%r = llvm.call_intrinsic "{sat}"(%a) : ({f32x4}) -> {i32x4}',
            )
        )
        cases.append(
            (
                f"i32x4.trunc_sat_f64x2_{signed}_zero",
                [f64x2],
                i32x4,
                f'%lo = llvm.call_intrinsic "{sat}"(%a) : ({f64x2}) -> {i32x2}\n'
                f"%zero = arith.constant dense<0> : {i32x2}\n"
                f"%r = vector.shuffle %lo, %zero [0, 1, 2, 3] : {i32x2}, {i32x2}",
            )
        )

    cases.append(
        (
            "f64x2.promote_low_f32x4",
            [f32x4],
            f64x2,
            f"%lo = vector.shuffle %a, %a [0, 1] : {f32x4}, {f32x4}\n"
            f"%r = arith.extf %lo : vector<2xf32> to {f64x2}",
        )
    )
    cases.append(
        (
            "f32x4.demote_f64x2_zero",
            [f64x2],
            f32x4,
            f"%lo = arith.truncf %a : {f64x2} to vector<2xf32>\n"
            "%zero = arith.constant dense<0.0> : vector<2xf32>\n"
            "%r = vector.shuffle %lo, %zero [0, 1, 2, 3] : vector<2xf32>, vector<2xf32>",
        )
    )

    for name in ["and", "or", "xor"]:
        cases.append(
            (
                f"v128.{name}",
                [i8x16, i8x16],
                i8x16,
                f"%r = arith.{name}i %a, %b : {i8x16}",
            )
        )
    ones = f"%ones = arith.constant dense<-1> : {i8x16}"
    cases.append(
        ("v128.not", [i8x16], i8x16, f"{ones}\n%r = arith.xori %a, %ones : {i8x16}")
    )
    cases.append(
        (
            "v128.andnot",
            [i8x16, i8x16],
            i8x16,
            f"{ones}\n%inv = arith.xori %b, %ones : {i8x16}\n"
            f"%r = arith.andi %a, %inv : {i8x16}",
        )
    )
    cases.append(
        (
            "v128.any_true",
            [i8x16],
            "i32",
            f"%zero = arith.constant dense<0> : {i8x16}\n"
            f"%p = arith.cmpi ne, %a, %zero : {i8x16}\n"
            "%v = vector.reduction <or>, %p : vector<16xi1> into i1\n"
            "%r = arith.extui %v : i1 to i32",
        )
    )
    cases.append(
        (
            "v128.bitselect",
            [i32x4] * 3,
            i32x4,
            f"%ones = arith.constant dense<-1> : {i32x4}\n"
            f"%inv = arith.xori %c, %ones : {i32x4}\n"
            f"%lhs = arith.andi %a, %c : {i32x4}\n"
            f"%rhs = arith.andi %b, %inv : {i32x4}\n"
            f"%r = arith.ori %lhs, %rhs : {i32x4}",
        )
    )
    return cases
