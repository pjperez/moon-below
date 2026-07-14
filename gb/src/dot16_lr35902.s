; Exact fixed 24-element signed int16 dot product for attention scores.
; Legacy stack: +2 left pointer, +4 right pointer. Returns oldcall HLDE.

        .module dot16_lr35902
        .area _DATA
dot16_left:       .ds 2
dot16_right:      .ds 2
dot16_acc:        .ds 4
dot16_count:      .ds 1
mul16_mcand:      .ds 4
mul16_mplier:     .ds 2
mul16_product:    .ds 4
mul16_sign:       .ds 1
mul16_count:      .ds 1

        .area _CODE
        .globl _dot24_i16_lr35902
_dot24_i16_lr35902::
        ldhl    sp,#2
        ld      a,(hl+)
        ld      (dot16_left),a
        ld      a,(hl+)
        ld      (dot16_left+1),a
        ld      a,(hl+)
        ld      (dot16_right),a
        ld      a,(hl)
        ld      (dot16_right+1),a
        xor     a,a
        ld      (dot16_acc),a
        ld      (dot16_acc+1),a
        ld      (dot16_acc+2),a
        ld      (dot16_acc+3),a
        ld      a,#24
        ld      (dot16_count),a
dot16_loop:
        ld      a,(dot16_left)
        ld      l,a
        ld      a,(dot16_left+1)
        ld      h,a
        ld      e,(hl)
        inc     hl
        ld      d,(hl)
        inc     hl
        ld      a,l
        ld      (dot16_left),a
        ld      a,h
        ld      (dot16_left+1),a
        ld      a,(dot16_right)
        ld      l,a
        ld      a,(dot16_right+1)
        ld      h,a
        ld      c,(hl)
        inc     hl
        ld      b,(hl)
        inc     hl
        ld      a,l
        ld      (dot16_right),a
        ld      a,h
        ld      (dot16_right+1),a
        call    mul16_signed

        ld      hl,#dot16_acc
        ld      a,(mul16_product)
        add     a,(hl)
        ld      (hl+),a
        ld      a,(mul16_product+1)
        adc     a,(hl)
        ld      (hl+),a
        ld      a,(mul16_product+2)
        adc     a,(hl)
        ld      (hl+),a
        ld      a,(mul16_product+3)
        adc     a,(hl)
        ld      (hl),a
        ld      hl,#dot16_count
        dec     (hl)
        jr      nz,dot16_loop

        ld      hl,#dot16_acc
        ld      e,(hl)
        inc     hl
        ld      d,(hl)
        inc     hl
        ld      a,(hl+)
        ld      h,(hl)
        ld      l,a
        ret

; DE * BC -> mul16_product, signed exact via a fixed 16-bit shift/add.
mul16_signed:
        xor     a,a
        ld      (mul16_sign),a
        bit     7,d
        jr      z,left_positive
        inc     a
        ld      (mul16_sign),a
        xor     a,a
        sub     a,e
        ld      e,a
        ld      a,#0
        sbc     a,d
        ld      d,a
left_positive:
        bit     7,b
        jr      z,right_positive
        ld      a,(mul16_sign)
        xor     a,#1
        ld      (mul16_sign),a
        xor     a,a
        sub     a,c
        ld      c,a
        ld      a,#0
        sbc     a,b
        ld      b,a
right_positive:
        ld      a,e
        ld      (mul16_mcand),a
        ld      a,d
        ld      (mul16_mcand+1),a
        xor     a,a
        ld      (mul16_mcand+2),a
        ld      (mul16_mcand+3),a
        ld      a,c
        ld      (mul16_mplier),a
        ld      a,b
        ld      (mul16_mplier+1),a
        xor     a,a
        ld      (mul16_product),a
        ld      (mul16_product+1),a
        ld      (mul16_product+2),a
        ld      (mul16_product+3),a
        ld      a,#16
        ld      (mul16_count),a
mul16_loop:
        ld      a,(mul16_mplier)
        rra
        jr      nc,no_add
        ld      hl,#mul16_product
        ld      a,(mul16_mcand)
        add     a,(hl)
        ld      (hl+),a
        ld      a,(mul16_mcand+1)
        adc     a,(hl)
        ld      (hl+),a
        ld      a,(mul16_mcand+2)
        adc     a,(hl)
        ld      (hl+),a
        ld      a,(mul16_mcand+3)
        adc     a,(hl)
        ld      (hl),a
no_add:
        ld      hl,#mul16_mplier+1
        srl     (hl)
        dec     hl
        rr      (hl)
        ld      hl,#mul16_mcand
        sla     (hl)
        inc     hl
        rl      (hl)
        inc     hl
        rl      (hl)
        inc     hl
        rl      (hl)
        ld      hl,#mul16_count
        dec     (hl)
        jr      nz,mul16_loop
        ld      a,(mul16_sign)
        or      a,a
        ret     z
        ld      hl,#mul16_product
        xor     a,a
        sub     a,(hl)
        ld      (hl+),a
        ld      a,#0
        sbc     a,(hl)
        ld      (hl+),a
        ld      a,#0
        sbc     a,(hl)
        ld      (hl+),a
        ld      a,#0
        sbc     a,(hl)
        ld      (hl),a
        ret
