"""Baseline Wasm SIMD loads, stores, constants, permutations and lane access."""

PTR = "!llvm.ptr"
V8 = "vector<16xi8>"


def make_rows():
    operations = []
    refs = {}

    def add(op, inputs, result, body, wat):
        operations.append((op, inputs, result, "\n".join(body)))
        refs[op] = wat

    def load(name, ty):
        return f"{name} = llvm.load %a {{alignment = 1 : i64}} : {PTR} -> {ty}"

    def store(name, ty):
        return f"llvm.store {name}, %a {{alignment = 1 : i64}} : {ty}, {PTR}"

    def const_index(k):
        return f"%k = llvm.mlir.constant({k} : i32) : i32"

    def insert(result, scalar, vector, vec_ty):
        return f"{result} = llvm.insertelement {scalar}, {vector}[%k : i32] : {vec_ty}"

    def extract(result, vector, vec_ty):
        return f"{result} = llvm.extractelement {vector}[%k : i32] : {vec_ty}"

    def splat(scalar, vec_ty, lanes):
        mask = ", ".join(["0"] * lanes)
        return [
            const_index(0),
            f"%empty = llvm.mlir.poison : {vec_ty}",
            insert("%first", scalar, "%empty", vec_ty),
            f"%r = llvm.shufflevector %first, %empty [{mask}] : {vec_ty}",
        ]

    get_a = "(local.get $a)"
    get_b = "(local.get $b)"
    add("v128.load", [PTR], V8, [load("%r", V8)], f"(v128.load align=1 {get_a})")
    add(
        "v128.store",
        [PTR, V8],
        "void",
        [store("%b", V8)],
        f"(v128.store align=1 {get_a} {get_b})",
    )

    for bits in (8, 16, 32):
        lanes = 64 // bits
        narrow = f"vector<{lanes}xi{bits}>"
        wide = f"vector<{lanes}xi{bits * 2}>"
        for sign, extend in [("s", "sext"), ("u", "zext")]:
            op = f"v128.load{bits}x{lanes}_{sign}"
            add(
                op,
                [PTR],
                wide,
                [
                    load("%half", narrow),
                    f"%r = llvm.{extend} %half : {narrow} to {wide}",
                ],
                f"({op} align=1 {get_a})",
            )

    for bits in (8, 16, 32, 64):
        scalar = f"i{bits}"
        lanes = 128 // bits
        ty = f"vector<{lanes}x{scalar}>"
        lane = lanes - 1
        op = f"v128.load{bits}_splat"
        add(
            op,
            [PTR],
            ty,
            [load("%value", scalar), *splat("%value", ty, lanes)],
            f"({op} align=1 {get_a})",
        )
        if bits >= 32:
            op = f"v128.load{bits}_zero"
            add(
                op,
                [PTR],
                ty,
                [
                    load("%value", scalar),
                    const_index(0),
                    f"%zeros = llvm.mlir.zero : {ty}",
                    insert("%r", "%value", "%zeros", ty),
                ],
                f"({op} align=1 {get_a})",
            )
        op = f"v128.load{bits}_lane"
        add(
            op,
            [PTR, ty],
            ty,
            [
                load("%value", scalar),
                const_index(lane),
                insert("%r", "%value", "%b", ty),
            ],
            f"({op} align=1 {lane} {get_a} {get_b})",
        )
        op = f"v128.store{bits}_lane"
        add(
            op,
            [PTR, ty],
            "void",
            [const_index(lane), extract("%value", "%b", ty), store("%value", scalar)],
            f"({op} align=1 {lane} {get_a} {get_b})",
        )

    const_lanes = [1, 12, -3, 74, 5, -6, 47, 8, -9, 10, -111, 12, 23, -14, 95, 16]
    literal = ", ".join(map(str, const_lanes))
    add(
        "v128.const",
        [],
        V8,
        [f"%r = llvm.mlir.constant(dense<[{literal}]> : {V8}) : {V8}"],
        "(v128.const i8x16 " + " ".join(map(str, const_lanes)) + ")",
    )

    # Interleave distinct input lanes from both tables so neither a permutation of
    # one input nor a constant copy of the second input can implement the op.
    shuffle = [0, 31, 4, 18, 7, 28, 2, 25, 15, 20, 5, 21, 12, 22, 10, 16]
    mask = ", ".join(map(str, shuffle))
    add(
        "i8x16.shuffle",
        [V8, V8],
        V8,
        [f"%r = llvm.shufflevector %a, %b [{mask}] : {V8}"],
        "(i8x16.shuffle " + " ".join(map(str, shuffle)) + f" {get_a} {get_b})",
    )
    add(
        "i8x16.swizzle",
        [V8, V8],
        V8,
        [
            f'%r = llvm.call_intrinsic "llvm.wasm.swizzle"(%a, %b) : ({V8}, {V8}) -> {V8}'
        ],
        f"(i8x16.swizzle {get_a} {get_b})",
    )

    for scalar, lanes in [
        ("i8", 16),
        ("i16", 8),
        ("i32", 4),
        ("i64", 2),
        ("f32", 4),
        ("f64", 2),
    ]:
        shape = f"{scalar}x{lanes}"
        ty = f"vector<{lanes}x{scalar}>"
        is_narrow = scalar in ("i8", "i16")
        external = "i32" if is_narrow else scalar
        lane = lanes - 1

        op = f"{shape}.splat"
        trunc = [f"%value = llvm.trunc %a : i32 to {scalar}"] if is_narrow else []
        add(
            op,
            [external],
            ty,
            trunc + splat("%value" if is_narrow else "%a", ty, lanes),
            f"({op} {get_a})",
        )
        op = f"{shape}.replace_lane"
        trunc = [f"%value = llvm.trunc %b : i32 to {scalar}"] if is_narrow else []
        add(
            op,
            [ty, external],
            ty,
            trunc
            + [
                const_index(lane),
                insert("%r", "%value" if is_narrow else "%b", "%a", ty),
            ],
            f"({op} {lane} {get_a} {get_b})",
        )
        if is_narrow:
            for sign, extend in [("s", "sext"), ("u", "zext")]:
                op = f"{shape}.extract_lane_{sign}"
                add(
                    op,
                    [ty],
                    "i32",
                    [
                        const_index(lane),
                        extract("%value", "%a", ty),
                        f"%r = llvm.{extend} %value : {scalar} to i32",
                    ],
                    f"({op} {lane} {get_a})",
                )
        else:
            op = f"{shape}.extract_lane"
            add(
                op,
                [ty],
                scalar,
                [const_index(lane), extract("%r", "%a", ty)],
                f"({op} {lane} {get_a})",
            )
    return operations, refs


_operations, ref_expr = make_rows()


def rows():
    return _operations
