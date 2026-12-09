"""Strict WebAssembly SIMD integer lane operations for Vx end-to-end fixtures."""


def vector(width):
    return f"vector<{128 // width}xi{width}>"


def rows():
    cases = []

    def add(name, args, result, body):
        cases.append((name, list(args), result, body))

    def intrinsic(name, llvm_name, args, result):
        operands = ", ".join(("%a", "%b", "%c")[: len(args)])
        inputs = ", ".join(args)
        add(
            name,
            args,
            result,
            f'%r = llvm.call_intrinsic "llvm.{llvm_name}"({operands}) : ({inputs}) -> {result}',
        )

    for width in [8, 16, 32, 64]:
        lanes = 128 // width
        prefix = f"i{width}x{lanes}."
        ty = vector(width)
        v2 = [ty, ty]
        mask = f"vector<{lanes}xi1>"
        const_zero = f"%zero = llvm.mlir.constant(dense<0> : {ty}) : {ty}"
        for op in ["add", "sub"] + (["mul"] if width != 8 else []):
            add(prefix + op, v2, ty, f"%r = llvm.{op} %a, %b : {ty}")
        add(prefix + "neg", [ty], ty, f"{const_zero}\n%r = llvm.sub %zero, %a : {ty}")
        add(
            prefix + "abs",
            [ty],
            ty,
            "%flag = llvm.mlir.constant(false) : i1\n"
            f'%r = llvm.call_intrinsic "llvm.abs"(%a, %flag) : ({ty}, i1) -> {ty}',
        )
        for pred in ["eq", "ne", "slt", "sgt", "sle", "sge"] + (
            ["ult", "ugt", "ule", "uge"] if width != 64 else []
        ):
            op = pred if len(pred) == 2 else f"{pred[1:]}_{pred[0]}"
            add(
                prefix + op,
                v2,
                ty,
                f'%cmp = llvm.icmp "{pred}" %a, %b : {ty}\n'
                f"%r = llvm.sext %cmp : {mask} to {ty}",
            )

        for op, llvm_op in [("shl", "shl"), ("shr_s", "ashr"), ("shr_u", "lshr")]:
            # Wasm masks shift counts, whereas LLVM shifts by >= lane width are poison.
            body = [
                f"%mask = llvm.mlir.constant({width - 1} : i32) : i32",
                "%count = llvm.and %b, %mask : i32",
            ]
            count = "%count"
            if width != 32:
                cast = "trunc" if width < 32 else "zext"
                body.append(f"%lane = llvm.{cast} %count : i32 to i{width}")
                count = "%lane"
            body.extend(
                [
                    f"%empty = llvm.mlir.poison : {ty}",
                    "%idx = llvm.mlir.constant(0 : i32) : i32",
                    f"%first = llvm.insertelement {count}, %empty[%idx : i32] : {ty}",
                    f"%splat = llvm.shufflevector %first, %empty {[0] * lanes} : {ty}",
                    f"%r = llvm.{llvm_op} %a, %splat : {ty}",
                ]
            )
            add(prefix + op, [ty, "i32"], ty, "\n".join(body))
        intrinsic(prefix + "all_true", "wasm.alltrue", [ty], "i32")
        intrinsic(prefix + "bitmask", "wasm.bitmask", [ty], "i32")
        if width <= 32:
            for sign in "su":
                for op in ["min", "max"]:
                    intrinsic(prefix + f"{op}_{sign}", sign + op, v2, ty)
        if width <= 16:
            intrinsic(prefix + "avgr_u", "wasm.avgr.unsigned", v2, ty)
            for sign, spelling in [("s", "signed"), ("u", "unsigned")]:
                for op in ["add", "sub"]:
                    intrinsic(prefix + f"{op}_sat_{sign}", f"{sign}{op}.sat", v2, ty)
                wide = vector(width * 2)
                intrinsic(
                    prefix + f"narrow_i{width * 2}x{lanes // 2}_{sign}",
                    f"wasm.narrow.{spelling}",
                    [wide, wide],
                    ty,
                )
        if width >= 16:
            small_width = width // 2
            narrow = vector(small_width)
            half = f"vector<{lanes}xi{small_width}>"
            src_name = f"i{small_width}x{lanes * 2}"
            for sign, spelling in [("s", "signed"), ("u", "unsigned")]:
                if width <= 32:
                    intrinsic(
                        prefix + f"extadd_pairwise_{src_name}_{sign}",
                        f"wasm.extadd.pairwise.{spelling}",
                        [narrow],
                        ty,
                    )
                cast = "sext" if sign == "s" else "zext"
                for part, start in [("low", 0), ("high", lanes)]:
                    indices = list(range(start, start + lanes))

                    def extend(arg, out):
                        return (
                            f"%{arg}half = llvm.shufflevector %{arg}, %{arg} {indices} : {narrow}\n"
                            f"%{out} = llvm.{cast} %{arg}half : {half} to {ty}"
                        )

                    suffix = f"{part}_{src_name}_{sign}"
                    add(prefix + "extend_" + suffix, [narrow], ty, extend("a", "r"))
                    add(
                        prefix + "extmul_" + suffix,
                        [narrow, narrow],
                        ty,
                        "\n".join(
                            [
                                extend("a", "awide"),
                                extend("b", "bwide"),
                                f"%r = llvm.mul %awide, %bwide : {ty}",
                            ]
                        ),
                    )
    byte, word, dword = map(vector, [8, 16, 32])
    intrinsic("i8x16.popcnt", "ctpop", [byte], byte)
    intrinsic("i16x8.q15mulr_sat_s", "wasm.q15mulr.sat.signed", [word, word], word)
    intrinsic("i32x4.dot_i16x8_s", "wasm.dot", [word, word], dword)
    return cases
