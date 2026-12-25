(module
  (memory (export "memory") 16)
  (global (export "__heap_base") i32 (i32.const 1048576))
  (func (export "decode_frame")
    (param $words i32) (param $offsets i32) (param $rows i32)
    (param $pixels i32) (param $width i32) (param $height i32)
    (local $y i32) (local $row i32) (local $p i32) (local $end i32)
    (local $out i32) (local $w i32) (local $n i32) (local $j i32)
    (local $fg i32) (local $bg i32) (local $color i32)
    (local $v v128) (local $bits v128) (local $pair v128)
    (local $fv v128) (local $bv v128)
    (local.set $bits (v128.const i8x16 1 2 4 8 16 32 64 128 1 2 4 8 16 32 64 128))
    (block $done
      (loop $row_loop
        (br_if $done (i32.ge_u (local.get $y) (local.get $height)))
        (local.set $row (i32.add (local.get $offsets) (i32.shl (i32.load (i32.add (local.get $rows) (i32.shl (local.get $y) (i32.const 2)))) (i32.const 2))))
        (local.set $p (i32.add (local.get $words) (i32.shl (i32.load (local.get $row)) (i32.const 2))))
        (local.set $end (i32.add (local.get $words) (i32.shl (i32.load offset=4 (local.get $row)) (i32.const 2))))
        (local.set $out (i32.add (local.get $pixels) (i32.mul (local.get $y) (local.get $width))))
        (local.set $fg (i32.const 0))
        (local.set $bg (i32.const 0))
        (block $row_done
          (loop $dispatch
            (br_if $row_done (i32.ge_u (local.get $p) (local.get $end)))
            (local.set $w (i32.load (local.get $p)))
            (local.set $p (i32.add (local.get $p) (i32.const 4)))
            (block $mask
              (block $colors
                (block $run
                  (block $literal
                    (br_table $literal $run $colors $mask (i32.shr_u (local.get $w) (i32.const 30))))
                  ;; LITERAL: copy four adjacent words when all are literals.
                  (if (i32.ge_u (i32.sub (local.get $end) (local.get $p)) (i32.const 12))
                    (then
                      (local.set $v (v128.load align=1 (i32.sub (local.get $p) (i32.const 4))))
                      (if (i32.eqz (v128.any_true (v128.and (local.get $v) (v128.const i32x4 0xc0000000 0xc0000000 0xc0000000 0xc0000000))))
                        (then
                          (v128.store align=1 (local.get $out) (local.get $v))
                          (local.set $out (i32.add (local.get $out) (i32.const 16)))
                          (local.set $p (i32.add (local.get $p) (i32.const 12)))
                          (br $dispatch)))))
                  (i32.store align=1 (local.get $out) (local.get $w))
                  (local.set $out (i32.add (local.get $out) (i32.const 4)))
                  (br $dispatch))
                ;; RUN: vector stores followed by word and byte tails.
                (local.set $n (i32.and (i32.shr_u (local.get $w) (i32.const 8)) (i32.const 65535)))
                (local.set $color (i32.and (local.get $w) (i32.const 255)))
                (local.set $v (i8x16.splat (local.get $color)))
                (block $run16_done (loop $run16
                  (br_if $run16_done (i32.lt_u (local.get $n) (i32.const 16)))
                  (v128.store align=1 (local.get $out) (local.get $v))
                  (local.set $out (i32.add (local.get $out) (i32.const 16)))
                  (local.set $n (i32.sub (local.get $n) (i32.const 16)))
                  (br $run16)))
                (block $run4_done (loop $run4
                  (br_if $run4_done (i32.lt_u (local.get $n) (i32.const 4)))
                  (i32.store align=1 (local.get $out) (i32.mul (local.get $color) (i32.const 0x01010101)))
                  (local.set $out (i32.add (local.get $out) (i32.const 4)))
                  (local.set $n (i32.sub (local.get $n) (i32.const 4)))
                  (br $run4)))
                (block $run1_done (loop $run1
                  (br_if $run1_done (i32.eqz (local.get $n)))
                  (i32.store8 (local.get $out) (local.get $color))
                  (local.set $out (i32.add (local.get $out) (i32.const 1)))
                  (local.set $n (i32.sub (local.get $n) (i32.const 1)))
                  (br $run1)))
                (br $dispatch))
              ;; SET_COLORS
              (local.set $fg (i32.and (i32.shr_u (local.get $w) (i32.const 8)) (i32.const 255)))
              (local.set $bg (i32.and (local.get $w) (i32.const 255)))
              (br $dispatch))
            ;; MASK: specialized expansion for lengths up to 24.
            (local.set $n (i32.and (i32.shr_u (local.get $w) (i32.const 24)) (i32.const 63)))
            (local.set $j (i32.const 0))
            (if (i32.ge_u (local.get $n) (i32.const 8))
              (then
                (local.set $fv (i8x16.splat (local.get $fg)))
                (local.set $bv (i8x16.splat (local.get $bg)))
                (local.set $pair (i16x8.splat (local.get $w)))
                (local.set $v (v128.bitselect (local.get $fv) (local.get $bv)
                  (i8x16.eq (v128.and (i8x16.shuffle 0 0 0 0 0 0 0 0 1 1 1 1 1 1 1 1 (local.get $pair) (local.get $pair)) (local.get $bits)) (local.get $bits))))
                (if (i32.ge_u (local.get $n) (i32.const 16))
                  (then
                    (v128.store align=1 (local.get $out) (local.get $v))
                    (local.set $out (i32.add (local.get $out) (i32.const 16)))
                    (local.set $j (i32.const 16))
                    (if (i32.eq (local.get $n) (i32.const 24))
                      (then
                        (local.set $v (v128.bitselect (local.get $fv) (local.get $bv)
                          (i8x16.eq (v128.and (i8x16.splat (i32.shr_u (local.get $w) (i32.const 16))) (local.get $bits)) (local.get $bits))))
                        (v128.store64_lane align=1 0 (local.get $out) (local.get $v))
                        (local.set $out (i32.add (local.get $out) (i32.const 8)))
                        (local.set $j (i32.const 24)))))
                  (else
                    (v128.store64_lane align=1 0 (local.get $out) (local.get $v))
                    (local.set $out (i32.add (local.get $out) (i32.const 8)))
                    (local.set $j (i32.const 8))))))
            (block $tail_done (loop $tail
              (br_if $tail_done (i32.ge_u (local.get $j) (local.get $n)))
              (i32.store8 (local.get $out)
                (i32.xor (local.get $bg) (i32.and (i32.sub (i32.const 0) (i32.and (i32.shr_u (local.get $w) (local.get $j)) (i32.const 1))) (i32.xor (local.get $fg) (local.get $bg)))))
              (local.set $out (i32.add (local.get $out) (i32.const 1)))
              (local.set $j (i32.add (local.get $j) (i32.const 1)))
              (br $tail)))
            (br $dispatch)))
        (local.set $y (i32.add (local.get $y) (i32.const 1)))
        (br $row_loop)))))
