;; The upstream relaxed_trunc script exports four operations without invoking
;; them. This supplement checks fixed results for fractions, representable
;; boundaries, and zero-filled lanes. Exceptional inputs use the direct Wasm
;; operation as the implementation-specific oracle in the differential runner.
(module
  (func (export "i32x4.relaxed_trunc_f32x4_s") (param v128) (result v128)
    (i32x4.relaxed_trunc_f32x4_s (local.get 0)))
  (func (export "i32x4.relaxed_trunc_f32x4_u") (param v128) (result v128)
    (i32x4.relaxed_trunc_f32x4_u (local.get 0)))
  (func (export "i32x4.relaxed_trunc_f64x2_s_zero") (param v128) (result v128)
    (i32x4.relaxed_trunc_f64x2_s_zero (local.get 0)))
  (func (export "i32x4.relaxed_trunc_f64x2_u_zero") (param v128) (result v128)
    (i32x4.relaxed_trunc_f64x2_u_zero (local.get 0))))

(assert_return (invoke "i32x4.relaxed_trunc_f32x4_s"
  (v128.const f32x4 -5.875 5.875 -0.0 0.0)) (v128.const i32x4 -5 5 0 0))
(assert_return (invoke "i32x4.relaxed_trunc_f32x4_s"
  (v128.const f32x4 -2147483648 2147483520 -0x1p-149 0x1p-149))
  (v128.const i32x4 -2147483648 2147483520 0 0))
(assert_return (invoke "i32x4.relaxed_trunc_f32x4_u"
  (v128.const f32x4 -0.875 5.875 2147483648 4294967040))
  (v128.const i32x4 0 5 2147483648 4294967040))
(assert_return (invoke "i32x4.relaxed_trunc_f32x4_u"
  (v128.const f32x4 -0.0 0.0 0x1p-149 -0x1p-149)) (v128.const i32x4 0 0 0 0))
(assert_return (invoke "i32x4.relaxed_trunc_f64x2_s_zero"
  (v128.const f64x2 -2147483648.875 2147483647.875))
  (v128.const i32x4 -2147483648 2147483647 0 0))
(assert_return (invoke "i32x4.relaxed_trunc_f64x2_s_zero"
  (v128.const f64x2 -5.875 5.875)) (v128.const i32x4 -5 5 0 0))
(assert_return (invoke "i32x4.relaxed_trunc_f64x2_u_zero"
  (v128.const f64x2 -0.875 4294967295.875)) (v128.const i32x4 0 4294967295 0 0))
(assert_return (invoke "i32x4.relaxed_trunc_f64x2_u_zero"
  (v128.const f64x2 2147483648 5.875)) (v128.const i32x4 2147483648 5 0 0))
