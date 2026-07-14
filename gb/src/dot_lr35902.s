; Fused fixed-size dot products. Legacy calling convention stack:
; +2 weights pointer, +4 values pointer, +6 little-endian bias pointer.
; Returns int32 in legacy HLDE. Uses 9 bytes of persistent WRAM scratch.

        .module dot_lr35902
        .area _DATA
dot_values:     .ds 2
dot_weights:    .ds 2
dot_acc:        .ds 4
dot_count:      .ds 1

        .area _CODE
        .globl _dot24_lr35902
        .globl _dot32_lr35902
        .globl _macmul_lr35902_quarter

_dot24_lr35902::
        ld      a,#24
        jr      dot_start
_dot32_lr35902::
        ld      a,#32
dot_start:
        ld      (dot_count),a
        ldhl    sp,#2
        ld      a,(hl+)
        ld      (dot_weights),a
        ld      a,(hl+)
        ld      (dot_weights+1),a
        ld      a,(hl+)
        ld      (dot_values),a
        ld      a,(hl+)
        ld      (dot_values+1),a
        ld      a,(hl+)
        ld      e,(hl)
        ld      l,a
        ld      h,e            ; HL = bias pointer
        ld      de,#dot_acc
        ld      a,(hl+)
        ld      (de),a
        inc     de
        ld      a,(hl+)
        ld      (de),a
        inc     de
        ld      a,(hl+)
        ld      (de),a
        inc     de
        ld      a,(hl)
        ld      (de),a

dot_loop:
        ld      a,(dot_weights)
        ld      l,a
        ld      a,(dot_weights+1)
        ld      h,a
        ld      a,(hl+)
        ld      c,a
        ld      a,l
        ld      (dot_weights),a
        ld      a,h
        ld      (dot_weights+1),a
        ld      a,c
        push    af
        ld      a,(dot_values)
        ld      l,a
        ld      a,(dot_values+1)
        ld      h,a
        ld      e,(hl)
        inc     hl
        ld      d,(hl)
        inc     hl
        ld      a,l
        ld      (dot_values),a
        ld      a,h
        ld      (dot_values+1),a
        pop     af
        call    _macmul_lr35902_quarter ; DEBC product

        ld      hl,#dot_acc
        ld      a,(hl)
        add     a,c
        ld      (hl+),a
        ld      a,(hl)
        adc     a,b
        ld      (hl+),a
        ld      a,(hl)
        adc     a,e
        ld      (hl+),a
        ld      a,(hl)
        adc     a,d
        ld      (hl),a
        ld      hl,#dot_count
        dec     (hl)
        jr      nz,dot_loop

        ld      hl,#dot_acc
        ld      e,(hl)
        inc     hl
        ld      d,(hl)
        inc     hl
        ld      a,(hl+)
        ld      h,(hl)
        ld      l,a            ; oldcall return HLDE
        ret
