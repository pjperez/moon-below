; Exact signed int8 x int16 multiplication using a ROM0 quarter-square table.
; GBDK ABI: weight in A, activation in DE, result in DEBC.

        .module multiply_quarter_lr35902
        .area   _CODE
        .globl  _macmul_lr35902_quarter
        .globl  _macmul_u8_i16_lr35902_quarter
        .globl  _quarter_square_table

_macmul_lr35902_quarter::
        ld      c,#0x00
        bit     7,a
        jr      z,1$
        inc     c
        cpl
        inc     a
1$:
        ld      b,a
        bit     7,d
        jr      z,2$
        ld      a,c
        xor     a,#0x01
        ld      c,a
        xor     a,a
        sub     a,e
        ld      e,a
        ld      a,#0x00
        sbc     a,d
        ld      d,a
2$:
        push    bc
        push    de
        ld      c,e
        call    mul8_quarter
        pop     de
        pop     bc
        push    hl
        push    bc
        ld      c,d
        call    mul8_quarter
        pop     bc
        pop     de
        ld      a,c
        push    af

        ld      c,e
        ld      a,d
        add     a,l
        ld      b,a
        ld      a,h
        adc     a,#0x00
        ld      e,a
        ld      d,#0x00

        pop     af
        or      a,a
        ret     z
        xor     a,a
        sub     a,c
        ld      c,a
        ld      a,#0x00
        sbc     a,b
        ld      b,a
        ld      a,#0x00
        sbc     a,e
        ld      e,a
        ld      a,#0x00
        sbc     a,d
        ld      d,a
        ret

; Exact unsigned int8 x signed int16 for softmax probabilities. The expanded
; quarter-square table covers sums through 510, so A does not need narrowing.
_macmul_u8_i16_lr35902_quarter::
        ld      c,#0x00
        ld      b,a
        bit     7,d
        jr      z,20$
        inc     c
        xor     a,a
        sub     a,e
        ld      e,a
        ld      a,#0x00
        sbc     a,d
        ld      d,a
20$:
        push    bc
        push    de
        ld      c,e
        call    mul8_quarter
        pop     de
        pop     bc
        push    hl
        push    bc
        ld      c,d
        call    mul8_quarter
        pop     bc
        pop     de
        ld      a,c
        push    af

        ld      c,e
        ld      a,d
        add     a,l
        ld      b,a
        ld      a,h
        adc     a,#0x00
        ld      e,a
        ld      d,#0x00

        pop     af
        or      a,a
        ret     z
        xor     a,a
        sub     a,c
        ld      c,a
        ld      a,#0x00
        sbc     a,b
        ld      b,a
        ld      a,#0x00
        sbc     a,e
        ld      e,a
        ld      a,#0x00
        sbc     a,d
        ld      d,a
        ret

; B*C = floor((B+C)^2/4) - floor((B-C)^2/4), returned in HL.
mul8_quarter:
        ld      a,b
        sub     a,c
        jr      nc,10$
        cpl
        inc     a
10$:    push    af             ; |B-C|
        ld      a,b
        add     a,c
        ld      l,a
        ld      h,#0x00
        jr      nc,11$
        inc     h              ; ninth sum bit
11$:    add     hl,hl
        ld      bc,#_quarter_square_table
        add     hl,bc
        ld      a,(hl+)
        ld      e,a
        ld      d,(hl)

        pop     af
        ld      l,a
        ld      h,#0x00
        add     hl,hl
        ld      bc,#_quarter_square_table
        add     hl,bc
        ld      a,(hl+)
        ld      c,a
        ld      b,(hl)
        ld      a,e
        sub     a,c
        ld      l,a
        ld      a,d
        sbc     a,b
        ld      h,a
        ret
