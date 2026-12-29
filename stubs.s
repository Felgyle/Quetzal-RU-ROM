.syntax unified
.cpu arm7tdmi
.thumb
.section .text.stubs, "ax", %progbits

@ ---------------------------------------------------------------------------
@ 1. RenderText char fetch hook (replaces 0x08005A4C..0x08005A57)
@    Entry: r6 = struct TextPrinter *
@    Exit:  if 0xF5/0xF6 -> r2 = 0x200|b2 or 0x300|b2, jump 0x08005D49
@           else          -> r0 = r2 - 0xF8, jump 0x08005A59
@ ---------------------------------------------------------------------------
.global hook_render_fetch
.thumb_func
hook_render_fetch:
    ldr  r0, [r6]
    ldrb r2, [r0]
    adds r0, #1
    str  r0, [r6]
    cmp  r2, #0xF5
    beq  .Lfetch_f5
    cmp  r2, #0xF6
    beq  .Lfetch_f6
    adds r0, r2, #0
    subs r0, #0xF8
    ldr  r3, =0x08005A59
    bx   r3
.Lfetch_f5:
    ldrb r3, [r0]
    adds r0, #1
    str  r0, [r6]
    movs r0, #2
    lsls r0, r0, #8
    movs r2, r3
    orrs r2, r0
    ldr  r3, =0x08005D49
    bx   r3
.Lfetch_f6:
    ldrb r3, [r0]
    adds r0, #1
    str  r0, [r6]
    movs r0, #3
    lsls r0, r0, #8
    movs r2, r3
    orrs r2, r0
    ldr  r3, =0x08005D49
    bx   r3

@ ---------------------------------------------------------------------------
@ 2. RenderText glyph decompressor hook (replaces 0x08005D48..0x08005D51)
@    Entry: r2 = currChar (0..0x3FF), r5 = printer+0x14, r6 = printer, r7 = state
@    If r2 >= 0x200 -> call ext_decompress_glyph(r2, fontId), jump 0x08005E15
@    Else execute original fontId switch (0x08005D52..0x08005D5B)
@ ---------------------------------------------------------------------------
.global hook_render_decomp
.thumb_func
hook_render_decomp:
    ldr  r0, [r5]
    lsls r0, r0, #28
    lsrs r0, r0, #28      @ r0 = fontId (0..15)
    movs r1, #2
    lsls r1, r1, #8       @ 0x200
    cmp  r2, r1
    bhs  .Ldecomp_ext
    cmp  r0, #0x0D
    bhi  .Ldecomp_done
    lsls r0, r0, #2
    ldr  r1, =0x08005D60
    adds r0, r0, r1
    ldr  r0, [r0]
    mov  pc, r0
.Ldecomp_ext:
    mov  r3, lr
    push {r3, r4, r5, r6, r7}
    adds r1, r0, #0       @ arg1 = fontId
    adds r0, r2, #0       @ arg0 = glyphId
    bl   ext_decompress_glyph
    pop  {r3, r4, r5, r6, r7}
    mov  lr, r3
.Ldecomp_done:
    ldr  r3, =0x08005E15
    bx   r3

@ ---------------------------------------------------------------------------
@ 3. GetStringWidth main loop hook (replaces 0x0800617C..0x08006183)
@    Entry: r4 = const u8 *str, r8 = GetGlyphWidth_* fn ptr
@ ---------------------------------------------------------------------------
.global hook_width_loop
.thumb_func
hook_width_loop:
    ldrb r1, [r4]
    cmp  r1, #0xF5
    beq  .Lwl_f5
    cmp  r1, #0xF6
    beq  .Lwl_f6
    adds r0, r1, #0
    subs r0, #0xF7
    cmp  r0, #7
    bls  .Lwl_ctrl
    ldr  r3, =0x08006345
    bx   r3
.Lwl_ctrl:
    ldr  r3, =0x08006189
    bx   r3
.Lwl_f5:
    adds r4, #1
    ldrb r0, [r4]
    movs r1, #2
    lsls r1, r1, #8
    orrs r0, r1
    b    .Lwl_ext
.Lwl_f6:
    adds r4, #1
    ldrb r0, [r4]
    movs r1, #3
    lsls r1, r1, #8
    orrs r0, r1
.Lwl_ext:
    mov  r2, lr
    push {r2}
    mov  r1, r8
    bl   ext_glyph_width_by_fn
    pop  {r2}
    mov  lr, r2
    ldr  r3, =0x0800632F
    bx   r3

@ ---------------------------------------------------------------------------
@ 4. GetStringWidth 0xFD placeholder loop hook (replaces 0x08006204..0x0800620D)
@    Entry: r6 = placeholder str, r8 = widthFn, r9 = isJapanese
@ ---------------------------------------------------------------------------
.global hook_width_fd
.thumb_func
hook_width_fd:
    ldrb r0, [r6]
    adds r6, #1
    cmp  r0, #0xF5
    beq  .Lwfd_f5
    cmp  r0, #0xF6
    beq  .Lwfd_f6
    mov  r2, lr
    push {r2}
    mov  r1, r9
    bl   .Lcall_r8
    pop  {r2}
    mov  lr, r2
    ldr  r3, =0x0800620F
    bx   r3
.Lwfd_f5:
    ldrb r1, [r6]
    adds r6, #1
    movs r2, #2
    lsls r2, r2, #8
    orrs r1, r2
    adds r0, r1, #0
    b    .Lwfd_ext
.Lwfd_f6:
    ldrb r1, [r6]
    adds r6, #1
    movs r2, #3
    lsls r2, r2, #8
    orrs r1, r2
    adds r0, r1, #0
.Lwfd_ext:
    mov  r2, lr
    push {r2}
    mov  r1, r8
    bl   ext_glyph_width_by_fn
    pop  {r2}
    mov  lr, r2
    ldr  r3, =0x0800620F
    bx   r3
.Lcall_r8:
    bx   r8

@ ---------------------------------------------------------------------------
@ 5. Naming Screen SetCursorPos column X hook (replaces 0x081593F0..0x08159403)
@    Entry: r6 = column (0..7)
@    Exit:  r0 = col * 16 + 0x26, jump 0x0815941B
@ ---------------------------------------------------------------------------
.global hook_ns_col_x
.thumb_func
hook_ns_col_x:
    lsls r0, r6, #4
    adds r0, #0x26
    ldr  r3, =0x0815941B
    bx   r3

.pool
