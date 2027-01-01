.syntax unified
.cpu arm7tdmi
.thumb
.section .text.stubs, "ax", %progbits

@ ---------------------------------------------------------------------------
@ 1. RenderText char fetch hook (replaces 0x08005A4C..0x08005A57)
@    Entry: r6 = struct TextPrinter *
@    Calls: ext_render_fetch_next(r6) -> handles sDte[32] DTE + 0xF5/0xF6
@    Exit:  if ret >= 0x200 -> r2 = ret, jump 0x08005D49 (extended glyph)
@           else            -> r2 = ret, r0 = ret - 0xF8, jump 0x08005A59
@ ---------------------------------------------------------------------------
.global hook_render_fetch
.thumb_func
hook_render_fetch:
    mov  r2, lr
    push {r2}
    adds r0, r6, #0
    bl   ext_render_fetch_next
    pop  {r3}
    mov  lr, r3
    adds r2, r0, #0
    movs r1, #2
    lsls r1, r1, #8       @ 0x200
    cmp  r2, r1
    bhs  .Lfetch_ext
    subs r0, #0xF8
    ldr  r3, =0x08005A59
    bx   r3
.Lfetch_ext:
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
@    Handles: 0xF5/0xF6 extended glyphs, 0xF2..0xF4 2-byte DTE, 1-byte DTE
@ ---------------------------------------------------------------------------
.global hook_width_loop
.thumb_func
hook_width_loop:
    ldrb r1, [r4]
    cmp  r1, #0xF5
    beq  .Lwl_f5
    cmp  r1, #0xF6
    beq  .Lwl_f6
    cmp  r1, #0xF2
    blo  .Lwl_not_pfx
    cmp  r1, #0xF4
    bls  .Lwl_dte2
.Lwl_not_pfx:
    adds r0, r1, #0
    subs r0, #0xF7
    cmp  r0, #7
    bls  .Lwl_ctrl
    cmp  r1, #0x50
    bhs  .Lwl_normal
    cmp  r1, #0x00
    beq  .Lwl_normal
    cmp  r1, #0x1B
    beq  .Lwl_normal
    cmp  r1, #0x2A
    blo  .Lwl_dte1
    cmp  r1, #0x37
    bhs  .Lwl_dte1
.Lwl_normal:
    ldr  r3, =0x08006345
    bx   r3
.Lwl_ctrl:
    ldr  r3, =0x08006189
    bx   r3
.Lwl_dte2:
    ldrb r0, [r4, #1]
    cmp  r0, #0x01
    blo  .Lwl_normal
    cmp  r0, #0xF1
    bhi  .Lwl_normal
    adds r4, #1
    lsls r1, r1, #8
    orrs r0, r1
    b    .Lwl_dte_call
.Lwl_dte1:
    adds r0, r1, #0
.Lwl_dte_call:
    mov  r2, lr
    push {r2}
    mov  r1, r8
    bl   ext_measure_dte_width
    pop  {r2}
    mov  lr, r2
    ldr  r3, =0x0800632F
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
@    Handles: 0xF5/0xF6 extended glyphs, 0xF2..0xF4 2-byte DTE, 1-byte DTE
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
    cmp  r0, #0xF2
    blo  .Lwfd_chk1
    cmp  r0, #0xF4
    bls  .Lwfd_dte2
.Lwfd_chk1:
    cmp  r0, #0x50
    bhs  .Lwfd_normal
    cmp  r0, #0x00
    beq  .Lwfd_normal
    cmp  r0, #0x1B
    beq  .Lwfd_normal
    cmp  r0, #0x2A
    blo  .Lwfd_dte1
    cmp  r0, #0x37
    bhs  .Lwfd_dte1
.Lwfd_normal:
    mov  r2, lr
    push {r2}
    mov  r1, r9
    bl   .Lcall_r8
    pop  {r2}
    mov  lr, r2
    ldr  r3, =0x0800620F
    bx   r3
.Lwfd_dte2:
    ldrb r1, [r6]
    cmp  r1, #0x01
    blo  .Lwfd_normal
    cmp  r1, #0xF1
    bhi  .Lwfd_normal
    adds r6, #1
    lsls r0, r0, #8
    orrs r0, r1
.Lwfd_dte1:
    mov  r2, lr
    push {r2}
    mov  r1, r8
    bl   ext_measure_dte_width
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

@ ---------------------------------------------------------------------------
@ 6. StringExpandPlaceholders hook (replaces 0x08009FDC..0x08009FE7)
@    Entry: r0 = u8 *dest, r1 = const u8 *src
@    Exit:  r0 = pointer to terminating 0xFF in dest
@ ---------------------------------------------------------------------------
.global hook_str_expand
.thumb_func
hook_str_expand:
    push {lr}
    bl   ext_str_expand
    pop  {r3}
    bx   r3

@ ---------------------------------------------------------------------------
@ 7. BattleStringExpandPlaceholdersToDisplayedString hook (0x081D612C..0x081D6135)
@    Entry: r0 = const u8 *src, r1 = u8 *dst
@    Exit:  r0 = expanded length including terminating 0xFF
@ ---------------------------------------------------------------------------
.global hook_battle_str_expand
.thumb_func
hook_battle_str_expand:
    push {lr}
    bl   ext_battle_str_expand
    pop  {r3}
    bx   r3

@ ---------------------------------------------------------------------------
@ 8. Trampoline back to original BattleStringExpandPlaceholders after prologue
@    Replays original 10-byte prologue @ 0x081D612C..0x081D6135 and jumps to 0x081D6137
@ ---------------------------------------------------------------------------
.global call_orig_battle_str_expand
.thumb_func
call_orig_battle_str_expand:
    push {r4, r5, r6, r7, lr}
    mov  r7, r9
    mov  r6, r8
    push {r6, r7}
    sub  sp, #32
    ldr  r3, =0x081D6137
    bx   r3

@ ---------------------------------------------------------------------------
@ 9. Trampoline back to original Task_StatsScreenInput after 8-byte prologue
@    Replays 0x08282FA8..0x08282FAF and jumps to 0x08282FB1
@ ---------------------------------------------------------------------------
.global call_orig_pokedex_stats_task
.thumb_func
call_orig_pokedex_stats_task:
    push {r4, r5, r6, lr}
    sub  sp, #8
    lsls r0, r0, #24
    lsrs r6, r0, #24
    ldr  r3, =0x08282FB1
    bx   r3

@ ---------------------------------------------------------------------------
@ 10. Poké Mart BuyMenu item description print hook (replaces 0x08153138..0x0815314F)
@     Entry: r4 = const u8 *raw_desc
@     Calls: ext_buy_menu_print_desc(r4), then jumps to epilogue 0x08153151
@ ---------------------------------------------------------------------------
.global hook_buy_menu_print_desc
.thumb_func
hook_buy_menu_print_desc:
    adds r0, r4, #0
    bl   ext_buy_menu_print_desc
    ldr  r3, =0x08153151
    bx   r3

@ ---------------------------------------------------------------------------
@ 11. Trampoline back to original Task_BuyMenu after 12-byte prologue
@     Replays 0x08153D7C..0x08153D87 and jumps to 0x08153D89
@ ---------------------------------------------------------------------------
.global call_orig_buy_menu_task
.thumb_func
call_orig_buy_menu_task:
    push {r4, r5, r6, r7, lr}
    mov  r7, r10
    mov  r6, r9
    mov  r5, r8
    push {r5, r6, r7}
    lsls r0, r0, #24
    ldr  r3, =0x08153D89
    bx   r3

@ ---------------------------------------------------------------------------
@ 12. Pokédex SIZE screen banner hooks (Quetzal @ 0x0287A7C, Vanilla @ 0x011C290)
@     Formats "Рост <species_gen> по сравнению с <player_ins_by_pronoun>"
@ ---------------------------------------------------------------------------
.global hook_dex_size_q
.thumb_func
hook_dex_size_q:
    add  r0, sp, #0x10
    adds r1, r2, #0
    bl   ext_pokedex_size_format_q
    ldr  r3, =0x08287A85
    bx   r3

.global hook_dex_size_v
.thumb_func
hook_dex_size_v:
    add  r0, sp, #0x4
    bl   ext_pokedex_size_format_v
    ldr  r3, =0x0811C29B
    bx   r3

@ ---------------------------------------------------------------------------
@ 13. Trampoline back to original Task_OtherMenu after 12-byte prologue
@     Replays 0x081578E4..0x081578EF and branches to 0x081578F1 or 0x081579A1
@ ---------------------------------------------------------------------------
.global call_orig_other_menu_task
.thumb_func
call_orig_other_menu_task:
    push {r4, r5, lr}
    ldr  r2, =0x0300127F
    ldrb r3, [r2]
    cmp  r3, #0
    beq  .Lomt_zero
    adds r4, r3, #0
    ldr  r3, =0x081578F1
    bx   r3
.Lomt_zero:
    ldr  r3, =0x081579A1
    bx   r3

@ ---------------------------------------------------------------------------
@ 14. Pokédex INFO & First-Capture description wrap + L/R/SELECT paging hooks
@ ---------------------------------------------------------------------------
.global hook_dex_info_desc_q
.thumb_func
hook_dex_info_desc_q:
    adds r0, r4, #0
    movs r1, #0
    bl   ext_dex_info_print_desc
    ldr  r3, =0x08281ECB
    bx   r3

.global hook_dex_info_desc_v
.thumb_func
hook_dex_info_desc_v:
    adds r0, r4, #0
    movs r1, #1
    bl   ext_dex_info_print_desc
    ldr  r3, =0x0811CCFB
    bx   r3

.global call_orig_dex_info_browse_q
.thumb_func
call_orig_dex_info_browse_q:
    push {r4, r5, lr}
    sub  sp, #4
    lsls r0, r0, #24
    lsrs r0, r0, #24
    ldr  r3, =0x08280F8D
    bx   r3

.global call_orig_dex_info_firstcap_q
.thumb_func
call_orig_dex_info_firstcap_q:
    push {r4, lr}
    sub  sp, #4
    lsls r0, r0, #24
    lsrs r4, r0, #24
    ldr  r3, =0x0828175D
    bx   r3

.global call_orig_dex_info_browse_v
.thumb_func
call_orig_dex_info_browse_v:
    push {r4, r5, r6, lr}
    sub  sp, #4
    lsls r0, r0, #24
    lsrs r0, r0, #24
    ldr  r3, =0x0811B7E9
    bx   r3

.global call_orig_dex_info_firstcap_v
.thumb_func
call_orig_dex_info_firstcap_v:
    push {r4, lr}
    sub  sp, #4
    lsls r0, r0, #24
    lsrs r4, r0, #24
    ldr  r3, =0x0811C9C1
    bx   r3

@ ---------------------------------------------------------------------------
@ 15. Trampoline back to original PrintStorageActionText @ 0x0812A3A0
@     Replays 8-byte prologue (0x12A3A0..0x12A3A7) and resumes at 0x0812A3A9
@ ---------------------------------------------------------------------------
.global call_orig_storage_action_text
.thumb_func
call_orig_storage_action_text:
    push {r4, r5, r6, lr}
    sub  sp, #12
    lsls r0, r0, #24
    lsrs r6, r0, #24
    ldr  r3, =0x0812A3A9
    bx   r3

.pool
