; Column-major fixed matrix kernel for narrow D24/F32-or-F40 release models.
; One signed activation table is built per input column and reused by all
; output rows. The bank-4 C wrapper selects weights/biases and requantizes.

        .module fixed_matrix_lr35902
        .area _DATA
        .globl _fixed_weights, _fixed_biases, _fixed_input
        .globl _fixed_accumulators, _fixed_n_out, _fixed_n_in
_fixed_weights:       .ds 2
_fixed_biases:        .ds 2
_fixed_input:         .ds 2
_fixed_n_out:         .ds 1
_fixed_n_in:          .ds 1
_fixed_accumulators:  .ds 160
fixed_low_products:   .ds 64
fixed_step:           .ds 4
fixed_high_step:      .ds 4
fixed_product:        .ds 4
fixed_write:          .ds 2
fixed_acc_ptr:        .ds 2
fixed_input_count:    .ds 1
fixed_output_count:   .ds 1
fixed_weight_byte:    .ds 1

        .area _CODE_4
        .globl _fixed_matrix_lr35902
_fixed_matrix_lr35902::
        ; Copy packed little-endian int32 biases into the accumulator array.
        ld      a,(_fixed_biases)
        ld      l,a
        ld      a,(_fixed_biases+1)
        ld      h,a
        ld      de,#_fixed_accumulators
        ld      a,(_fixed_n_out)
        add     a,a
        add     a,a
        ld      b,a
init_bias_loop:
        ld      a,(hl+)
        ld      (de),a
        inc     de
        dec     b
        jr      nz,init_bias_loop

        ld      a,(_fixed_n_in)
        ld      (fixed_input_count),a
input_loop:
        ; Sign-extend the next int16 activation to fixed_step.
        ld      a,(_fixed_input)
        ld      l,a
        ld      a,(_fixed_input+1)
        ld      h,a
        ld      a,(hl+)
        ld      (fixed_step),a
        ld      a,(hl+)
        ld      (fixed_step+1),a
        rlca
        sbc     a,a
        ld      (fixed_step+2),a
        ld      (fixed_step+3),a
        ld      a,l
        ld      (_fixed_input),a
        ld      a,h
        ld      (_fixed_input+1),a

        ; high_step = step << 4, used for the signed upper nibble.
        ld      a,(fixed_step)
        swap    a
        and     a,#0xf0
        ld      (fixed_high_step),a
        ld      a,(fixed_step)
        swap    a
        and     a,#0x0f
        ld      b,a
        ld      a,(fixed_step+1)
        swap    a
        and     a,#0xf0
        or      a,b
        ld      (fixed_high_step+1),a
        ld      a,(fixed_step+1)
        swap    a
        and     a,#0x0f
        ld      b,a
        ld      a,(fixed_step+2)
        swap    a
        and     a,#0xf0
        or      a,b
        ld      (fixed_high_step+2),a
        ld      a,(fixed_step+2)
        swap    a
        and     a,#0x0f
        ld      b,a
        ld      a,(fixed_step+3)
        swap    a
        and     a,#0xf0
        or      a,b
        ld      (fixed_high_step+3),a

        ; low_products[k] = step*k for k=0..15.
        xor     a,a
        ld      (fixed_product),a
        ld      (fixed_product+1),a
        ld      (fixed_product+2),a
        ld      (fixed_product+3),a
        ld      hl,#fixed_low_products
        ld      (hl+),a
        ld      (hl+),a
        ld      (hl+),a
        ld      (hl+),a
        ld      a,l
        ld      (fixed_write),a
        ld      a,h
        ld      (fixed_write+1),a
        ld      c,#15
build_low_loop:
        ld      a,(fixed_step)
        ld      b,a
        ld      a,(fixed_product)
        add     a,b
        ld      (fixed_product),a
        ld      a,(fixed_step+1)
        ld      b,a
        ld      a,(fixed_product+1)
        adc     a,b
        ld      (fixed_product+1),a
        ld      a,(fixed_step+2)
        ld      b,a
        ld      a,(fixed_product+2)
        adc     a,b
        ld      (fixed_product+2),a
        ld      a,(fixed_step+3)
        ld      b,a
        ld      a,(fixed_product+3)
        adc     a,b
        ld      (fixed_product+3),a
        call    append_product
        dec     c
        jr      nz,build_low_loop

        ld      hl,#_fixed_accumulators
        ld      a,l
        ld      (fixed_acc_ptr),a
        ld      a,h
        ld      (fixed_acc_ptr+1),a
        ld      a,(_fixed_n_out)
        ld      (fixed_output_count),a
output_loop:
        ; Fetch the next column-major signed weight.
        ld      a,(_fixed_weights)
        ld      l,a
        ld      a,(_fixed_weights+1)
        ld      h,a
        ld      a,(hl+)
        ld      (fixed_weight_byte),a
        ld      a,l
        ld      (_fixed_weights),a
        ld      a,h
        ld      (_fixed_weights+1),a

        ; Add/subtract activation * magnitude low nibble. The compute-only
        ; tensor uses bit 7 as sign and bits 0..4 as exact magnitude.
        ld      a,(fixed_weight_byte)
        and     a,#0x0f
        jr      z,low_done
        add     a,a
        add     a,a
        ld      l,a
        ld      h,#0x00
        ld      de,#fixed_low_products
        add     hl,de
        call    load_acc_ptr
        ld      a,(fixed_weight_byte)
        bit     7,a
        jr      nz,negative_low
        call    add_product
        jr      low_done
negative_low:
        call    sub_product
low_done:

        ; Magnitude bit 4 contributes one signed high step when present.
        ld      a,(fixed_weight_byte)
        bit     4,a
        jr      z,high_done
        ld      hl,#fixed_high_step
        call    load_acc_ptr
        ld      a,(fixed_weight_byte)
        bit     7,a
        jr      z,positive_high
        call    sub_product
        jr      high_done
positive_high:
        ld      hl,#fixed_high_step
        call    load_acc_ptr
        call    add_product
high_done:
        ; Advance to the next int32 accumulator.
        ld      a,(fixed_acc_ptr)
        add     a,#4
        ld      (fixed_acc_ptr),a
        jr      nc,acc_no_carry
        ld      hl,#fixed_acc_ptr+1
        inc     (hl)
acc_no_carry:
        ld      hl,#fixed_output_count
        dec     (hl)
        jr      nz,output_loop
        ld      hl,#fixed_input_count
        dec     (hl)
        jp      nz,input_loop
        ret

; Append fixed_product to the current build table. Preserves C loop count.
append_product:
        ld      a,(fixed_write)
        ld      e,a
        ld      a,(fixed_write+1)
        ld      d,a
        ld      hl,#fixed_product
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
        inc     de
        ld      a,e
        ld      (fixed_write),a
        ld      a,d
        ld      (fixed_write+1),a
        ret

load_acc_ptr:
        ld      a,(fixed_acc_ptr)
        ld      e,a
        ld      a,(fixed_acc_ptr+1)
        ld      d,a
        ret

add_product:
        ld      a,(de)
        add     a,(hl)
        ld      (de),a
        inc     de
        inc     hl
        ld      a,(de)
        adc     a,(hl)
        ld      (de),a
        inc     de
        inc     hl
        ld      a,(de)
        adc     a,(hl)
        ld      (de),a
        inc     de
        inc     hl
        ld      a,(de)
        adc     a,(hl)
        ld      (de),a
        ret

sub_product:
        ld      a,(de)
        sub     a,(hl)
        ld      (de),a
        inc     de
        inc     hl
        ld      a,(de)
        sbc     a,(hl)
        ld      (de),a
        inc     de
        inc     hl
        ld      a,(de)
        sbc     a,(hl)
        ld      (de),a
        inc     de
        inc     hl
        ld      a,(de)
        sbc     a,(hl)
        ld      (de),a
        ret
