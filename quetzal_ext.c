#include <stdint.h>
#include "quetzal_declension.h"

/* Fixed ROM address of our generated extended font & keyboard header */
#define EXT_DATA_BASE  0x09FFA400u

typedef struct {
    u16 idx;
    u16 off;
} F1MapEntry;

#ifdef QUETZAL_HOST_TEST
#define ExtHeader HostExtHeader
#define EXT_HDR (&host_ext_hdr)
#else
typedef struct {
    u16 num_f9;
    u16 num_pages;
    u32 f9_offsets_addr;
    u32 f9_blob_addr;
    u32 f1_map_addr;
    u32 f1_blob_addr;
    u32 kb_pages_addr;     /* u16[num_pages][32] */
    u32 kb_names_addr;     /* u8[num_pages][28]  */
    u32 dte_offsets_addr;  /* u16[dte_num_entries] */
    u32 dte_blob_addr;     /* compact 0xFF-terminated PCS3 entries */
    u16 dte_num_entries;
    u16 dte_reserved;
    u16 glyph_u16_intersex;  /* ⚥ U+26A5 (0x2xx -> 0xF5 lo, 0x3xx -> 0xF6 lo) */
    u16 glyph_u16_nonbinary; /* 🜬 U+1F72C */
} ExtHeader;

#define EXT_HDR ((const ExtHeader *)EXT_DATA_BASE)
#endif

/* Per-window DTE expansion state in verified unused EWRAM (0x0203FE00..0x0203FEFF, 256 B) */
typedef struct {
    const u8 *orig_next;
    const u8 *dict_ptr;
} DteWindowState;

#ifdef QUETZAL_HOST_TEST
static DteWindowState host_dte_state[32];
#define DTE_STATE_BASE       (host_dte_state)
#else
#define DTE_STATE_BASE       ((DteWindowState *)0x0203FE00u)
#endif
#define DTE_1BYTE_COUNT      65u
#define DTE_2BYTE_PER_PREFIX 241u /* args 0x01..0xF1 */
#define PRINTER_CUR_PTR(p)   ((const u8 **)(p))
#define PRINTER_WIN_ID(p)    (((const u8 *)(p))[4] & 31u)
#ifdef QUETZAL_HOST_TEST
#define CALL_WIDTH_FN(fn, ch, jpn) ((void)(fn), (void)(ch), (void)(jpn), 6u)
#else
#define CALL_WIDTH_FN(fn, ch, jpn) (((u32 (*)(u32, u32))(fn))((ch), (jpn)))
#endif

/* Quetzal ROM functions & globals */
#ifdef QUETZAL_HOST_TEST
static u8 host_glyph_pixels[128];
static u8 host_glyph_width;
static u8 host_glyph_height;
u8 host_f4_widths[256];
static u16 host_new_keys;
static u8 host_kb_col[3];

#define gGlyphInfo_pixels  (host_glyph_pixels)
#define gGlyphInfo_width   (host_glyph_width)
#define gGlyphInfo_height  (host_glyph_height)

#define DecompressGlyphTile host_noop_decomp
#define FillWindowPixelBuffer host_noop_u8_u8
#define CopyWindowToVram   host_noop_u8_u8
#define PutWindowTilemap   host_noop_u8
#define AddTextPrinterParameterized3 host_noop_printer3
#define AddTextPrinterParameterized  host_add_text_printer_param
#define PlaySE host_noop_u16
#define ScheduleBgCopyTilemapToVram host_noop_u8
#define GetSpeciesName host_get_species_name
#define GetExpandedPlaceholder host_get_expanded_placeholder
#define call_orig_battle_str_expand host_orig_battle_str_expand

#define sNamingScreen (host_ns_buf)
#define gMain_newKeys (host_new_keys)
#define gStringVar1   (host_string_var1)

#define NS_STATE(ns)       (*(u8 *)((ns) + 0x1E10u))
#define NS_BG0_WIN(ns)     (*(u8 *)((ns) + 0x1E11u))
#define NS_BG1_WIN(ns)     (*(u8 *)((ns) + 0x1E12u))
#define NS_INPUT_WIN(ns)   (*(u8 *)((ns) + 0x1E13u))
#define NS_TITLE_WIN(ns)   (*(u8 *)((ns) + 0x1E14u))
#define NS_TOPBAR_WIN(ns)  (*(u8 *)((ns) + 0x1E15u))
#define NS_NAME_LEFT_OFF(ns) (*(const u16 *)((ns) + 0x1E16u))
#define NS_CUR_PAGE(ns)    (*(u8 *)((ns) + 0x1E22u))
#define NS_TEMPLATE(ns)    (host_ns_template)
#define NS_TEMPLATE_TITLE(ns) (host_ns_title_ptr)
#define NS_SPECIES(ns)     (*(const u16 *)((ns) + 0x1E34u))
#define NS_MAX_CHARS(ns)   (NS_TEMPLATE(ns)[1])
#define NS_TEXT_BUF(ns)    ((u8 *)((ns) + 0x1800u))

#define NS_GetCursorPos    host_noop_s16p_s16p
#define NS_SetCursorPos    host_noop_s16_s16
#define NS_GetCursorArea   host_zero_void
#define NS_SelectPressed   host_zero_void
#define NS_BounceButton    host_noop_u8
#define NS_UpdateDoneBtn   host_noop_void
#define NS_SetCursorAnim   host_noop_u8_3
#define NS_PrintUnderscores host_noop_void
#define NS_OrigState2      host_zero_void

#define F4_WIDTH_TABLE     (host_f4_widths)
#define KB_BG_FILL         0xDDu
#define KB_TEXT_COLOR      (host_kb_col)
#define TOPBAR_TEXT_COLOR  (host_kb_col)

#define gBattleMons_base      (host_battle_mons)
#define gBattlerAttacker_val  (host_battler_attacker)
#define gBattlerTarget_val    (host_battler_target)
#define gEffectBattler_val    (host_effect_battler)
#define gBattleScripting_base (host_battle_scripting)
#define gSaveBlock2Ptr_val    (host_save_block2_ptr)
#define gSpeciesInfo_base     (host_species_info)
#else
extern u32 call_orig_battle_str_expand(const u8 *src, u8 *dst);
extern void call_orig_pokedex_stats_task(u8 taskId);
extern void call_orig_buy_menu_task(u8 taskId);

#define gGlyphInfo_pixels  ((u8 *)0x03003330u)
#define gGlyphInfo_width   (*(volatile u8 *)0x030033B0u)
#define gGlyphInfo_height  (*(volatile u8 *)0x030033B1u)

#define DecompressGlyphTile ((void (*)(const u16 *, u8 *))0x08004CE9u)
#define FillWindowPixelBuffer ((void (*)(u8, u8))0x08003D09u)
#define CopyWindowToVram   ((void (*)(u8, u8))0x08003719u)
#define PutWindowTilemap   ((void (*)(u8))0x0800384Du)
#define AddTextPrinterParameterized3 ((void (*)(u8, u8, u8, u8, const u8 *, s8, const u8 *))0x0821A605u)
#define AddTextPrinterParameterized  ((void (*)(u8, u8, const u8 *, u8, u8, u8, void *))0x080046ADu)
#define PlaySE ((void (*)(u16))0x080F3DA5u)
#define ScheduleBgCopyTilemapToVram ((void (*)(u8))0x0800242Du)
#define GetSpeciesName ((const u8 *(*)(u16))0x080A5599u)
#define GetExpandedPlaceholder ((const u8 *(*)(u32))0x0800A19Du)

#define sNamingScreen (*(u8 **)0x0203BAE8u)
#define gMain_newKeys (*(volatile u16 *)(0x03002660u + 0x2Eu))
#define gMain_repKeys (*(volatile u16 *)(0x03002660u + 0x30u))
#define gStringVar1   ((u8 *)0x02021CC4u)
#define gStringVar4   ((u8 *)0x02021FC4u)
#define gWindows_base ((const u8 *)0x02020004u)
#define gTasks_base   ((u8 *)0x03005640u)
#define F0_WIDTH_TABLE ((const u8 *)0x0930D5D0u)
#define DexScreen_PrintInfoText_Q ((void (*)(const u8 *, u8, u8))0x08281941u)
#define DexScreen_PrintInfoText_V ((void (*)(const u8 *, u8, u8))0x0811B279u)
#define DexStats_PrintText        ((void (*)(u8, const u8 *, u8, u8))0x08281A99u)
#define DexStats_PrintAbilName    ((void (*)(u8, const u8 *, u8, u8))0x08281B3Du)
#define GetAbilityName_fn         ((const u8 *(*)(u16))0x080A564Du)
#define DexStats_PrepSpecies_fn   ((u16 (*)(u16))0x08282699u)
#define BuyMenuPrint              ((void (*)(u8, const u8 *, u8, u8, s8, u8))0x081535D1u)

#define NS_STATE(ns)       (*(u8 *)((ns) + 0x1E10u))
#define NS_BG0_WIN(ns)     (*(u8 *)((ns) + 0x1E11u))
#define NS_BG1_WIN(ns)     (*(u8 *)((ns) + 0x1E12u))
#define NS_INPUT_WIN(ns)   (*(u8 *)((ns) + 0x1E13u))
#define NS_TITLE_WIN(ns)   (*(u8 *)((ns) + 0x1E14u))
#define NS_TOPBAR_WIN(ns)  (*(u8 *)((ns) + 0x1E15u))
#define NS_NAME_LEFT_OFF(ns) (*(const u16 *)((ns) + 0x1E16u))
#define NS_CUR_PAGE(ns)    (*(u8 *)((ns) + 0x1E22u))
#define NS_TEMPLATE(ns)    (*(const u8 **)((ns) + 0x1E28u))
#define NS_TEMPLATE_TITLE(ns) (*(const u8 *const *)(NS_TEMPLATE(ns) + 8u))
#define NS_SPECIES(ns)     (*(const u16 *)((ns) + 0x1E34u))
#define NS_MAX_CHARS(ns)   (NS_TEMPLATE(ns)[1])
#define NS_TEXT_BUF(ns)    ((u8 *)((ns) + 0x1800u))

#define NS_GetCursorPos    ((void (*)(s16 *, s16 *))0x0815943Du)
#define NS_SetCursorPos    ((void (*)(s16, s16))0x081593B9u)
#define NS_GetCursorArea   ((u8 (*)(void))0x08159571u)
#define NS_SelectPressed   ((u8 (*)(void))0x08159545u)
#define NS_BounceButton    ((void (*)(u8))0x08159C85u)
#define NS_UpdateDoneBtn   ((void (*)(void))0x08159519u)
#define NS_SetCursorAnim   ((void (*)(u8, u8, u8))0x08158F89u)
#define NS_PrintUnderscores ((void (*)(void))0x08159FDDu)

#define F4_WIDTH_TABLE     ((const u8 *)0x09325BD0u)
#define KB_BG_FILL         0xDDu                   /* PAL10[13] = classic blue */
#define KB_TEXT_COLOR      ((const u8 *)0x0920CD44u) /* {13, 1, 2} white on blue */
#define TOPBAR_TEXT_COLOR  ((const u8 *)0x0920CD6Cu) /* {15, 1, 2} white on blue bar */
#define gSprites           ((u8 *)0x02020630u)
#define NS_UpdateModeTab   ((void (*)(u8, void *, void *))0x081597F9u)
#define NS_OrigState2      ((u8 (*)(void))0x08159AFDu)

/* Verified battle & save RAM anchors (tools/rom_anchors.py BATTLE_RAM) */
#define gBattleMons_base      ((const u8 *)0x0202305Cu)
#define gBattlerAttacker_val  (*(const volatile u8 *)0x02023204u)
#define gBattlerTarget_val    (*(const volatile u8 *)0x02023205u)
#define gEffectBattler_val    (*(const volatile u8 *)0x02023207u)
#define gBattleScripting_base ((const u8 *)0x020234F0u)
#define gSaveBlock2Ptr_val    (*(const u8 *const *)0x030055C0u)
#define gSpeciesInfo_base     ((const u8 *)0x085520A8u)
#endif

#define BATTLE_MON_STRIDE       0x60u
#define BATTLE_MON_SPECIES_OFF  0x00u
#define BATTLE_MON_PID_OFF      0x4Cu
#define BATTLE_SCRIPT_BATTLER   0x17u
#define SAVEBLOCK2_GENDER_OFF   0x08u
#define SAVEBLOCK2_PRONOUN_OFF  0x0Eu /* 2-byte ARM alignment padding before u32 playTimeHours @ 0x10 */
#define SPECIES_INFO_STRIDE     0x24u
#define SPECIES_INFO_RATIO_OFF  0x12u
#define QUETZAL_MAX_SPECIES     1530u

static inline int is_small_font_id(u32 fontId) {
    return (fontId == 0u || fontId == 8u || fontId == 11u);
}

static inline int is_small_width_fn(u32 fn) {
    /* fontId 0 = 0x08006851, fontId 8 = 0x08006A21, fontId 11 = 0x08006E35 */
    return (fn == 0x08006851u || fn == 0x08006A21u || fn == 0x08006E35u);
}

static const u8 *lookup_glyph_record(u32 glyphId, int wantSmall) {
    const ExtHeader *hdr = EXT_HDR;
    u32 idx;
    if (glyphId >= 0x300u)
        idx = 254u + (glyphId & 0xFFu) - 1u;
    else if (glyphId >= 0x200u)
        idx = (glyphId & 0xFFu) - 1u;
    else
        return 0;

    if (idx >= hdr->num_f9)
        return 0;

    if (wantSmall) {
        const F1MapEntry *mp = (const F1MapEntry *)hdr->f1_map_addr;
        while (mp->idx != 0xFFFFu) {
            if (mp->idx == idx)
                return ((const u8 *)hdr->f1_blob_addr) + mp->off;
            mp++;
        }
    }
    const u16 *offs = (const u16 *)hdr->f9_offsets_addr;
    return ((const u8 *)hdr->f9_blob_addr) + offs[idx];
}

u32 ext_glyph_width_by_fn(u32 glyphId, u32 widthFn) {
    const u8 *rec = lookup_glyph_record(glyphId, is_small_width_fn(widthFn));
    if (!rec) return 5u;
    return rec[0];
}

/* ========================= DTE + 3-PREFIX COMPRESSION ENGINE ========================= */

static inline int dte_1byte_idx(u8 b) {
    if (b >= 0x01u && b <= 0x1Au) return (int)(b - 0x01u);
    if (b >= 0x1Cu && b <= 0x29u) return (int)(b - 0x1Cu + 26u);
    if (b >= 0x37u && b <= 0x4Fu) return (int)(b - 0x37u + 40u);
    return -1;
}

static inline int dte_2byte_idx(u8 pfx, u8 arg) {
    if (pfx < 0xF2u || pfx > 0xF4u) return -1;
    if (arg < 0x01u || arg > 0xF1u) return -1;
    return (int)(DTE_1BYTE_COUNT + (u32)(pfx - 0xF2u) * DTE_2BYTE_PER_PREFIX + (u32)(arg - 0x01u));
}

static const u8 *lookup_dte_entry(int idx) {
    const ExtHeader *hdr = EXT_HDR;
    if (idx < 0 || (u32)idx >= (u32)hdr->dte_num_entries)
        return 0;
    const u16 *offs = (const u16 *)hdr->dte_offsets_addr;
    return ((const u8 *)hdr->dte_blob_addr) + offs[idx];
}

u32 ext_render_fetch_next(u8 *printer) {
    const u8 **pCur = PRINTER_CUR_PTR(printer);
    u8 winId = PRINTER_WIN_ID(printer) & 31u;
    DteWindowState *st = &DTE_STATE_BASE[winId];
    const u8 *cur = *pCur;

    /* Continue active DTE expansion only while printer->currentChar matches saved orig_next */
    if (st->dict_ptr != 0 && st->orig_next == cur) {
        u8 ch = *st->dict_ptr++;
        if (*st->dict_ptr == 0xFFu)
            st->dict_ptr = 0;
        return (u32)ch;
    }

    st->dict_ptr = 0;

    u8 b = *cur++;
    *pCur = cur;

    /* Extended 2-byte glyphs (0xF5 / 0xF6) */
    if (b == 0xF5u || b == 0xF6u) {
        u8 lo = *cur++;
        *pCur = cur;
        return ((u32)(b == 0xF5u ? 2u : 3u) << 8) | (u32)lo;
    }

    /* 2-byte DTE dictionary token (0xF2 / 0xF3 / 0xF4 + 0x01..0xF1) */
    if (b >= 0xF2u && b <= 0xF4u) {
        u8 arg = *cur;
        int idx = dte_2byte_idx(b, arg);
        const u8 *entry = lookup_dte_entry(idx);
        if (entry && entry[0] != 0xFFu) {
            cur++;
            *pCur = cur;
            if (entry[1] != 0xFFu) {
                st->orig_next = cur;
                st->dict_ptr = entry + 1;
            }
            return (u32)entry[0];
        }
        return (u32)b;
    }

    /* 1-byte DTE bigram/phrase token */
    int idx = dte_1byte_idx(b);
    if (idx >= 0) {
        const u8 *entry = lookup_dte_entry(idx);
        if (entry && entry[0] != 0xFFu) {
            if (entry[1] != 0xFFu) {
                st->orig_next = cur;
                st->dict_ptr = entry + 1;
            }
            return (u32)entry[0];
        }
    }

    return (u32)b;
}

u32 ext_measure_dte_width(u32 token, u32 widthFn) {
    int idx;
    if (token >= 0x100u)
        idx = dte_2byte_idx((u8)(token >> 8), (u8)(token & 0xFFu));
    else
        idx = dte_1byte_idx((u8)token);
    const u8 *entry = lookup_dte_entry(idx);
    if (!entry) {
        if (token >= 0x100u)
            return CALL_WIDTH_FN(widthFn, (token >> 8) & 0xFFu, 0u)
                 + CALL_WIDTH_FN(widthFn, token & 0xFFu, 0u);
        return CALL_WIDTH_FN(widthFn, token & 0xFFu, 0u);
    }
    u32 total = 0u;
    while (*entry != 0xFFu) {
        total += CALL_WIDTH_FN(widthFn, (u32)(*entry++), 0u);
    }
    return total;
}

static u32 ext_glyph_adv_f4(u16 code) {
    if (code >= 0x200u) {
        const u8 *rec = lookup_glyph_record(code, 0);
        return rec ? rec[0] : 6u;
    }
    return F4_WIDTH_TABLE[code & 0xFFu];
}

/* Decode 1bpp glyph + compute Quetzal 3-dir shadow -> 2bpp 4-tile -> DecompressGlyphTile */
void ext_decompress_glyph(u32 glyphId, u32 fontId) {
    int small = is_small_font_id(fontId);
    const u8 *rec = lookup_glyph_record(glyphId, small);
    u16 fg[16];
    u16 sh[16];
    for (int y = 0; y < 16; y++) fg[y] = 0;

    u8 adv = 5;
    if (rec) {
        adv = rec[0];
        u8 y0 = rec[1] >> 4;
        u8 h  = rec[1] & 0x0Fu;
        u8 wide = rec[2];
        const u8 *rows = rec + 3;
        for (int dy = 0; dy < h; dy++) {
            u16 mask;
            if (wide) {
                mask = (u16)(rows[0] | ((u16)rows[1] << 8));
                rows += 2;
            } else {
                mask = rows[0];
                rows += 1;
            }
            if (y0 + dy < 16)
                fg[y0 + dy] = mask;
        }
    }

    for (int y = 0; y < 16; y++) {
        u16 s = (u16)(fg[y] << 1);
        if (y > 0)
            s |= (u16)(fg[y - 1] | (fg[y - 1] << 1));
        sh[y] = (u16)(s & ~fg[y]);
    }

    u16 tile[8];
    for (int t = 0; t < 4; t++) {
        int tx = (t & 1) * 8;
        int ty = (t >> 1) * 8;
        for (int ry = 0; ry < 8; ry++) {
            u16 row = 0;
            u16 fgr = fg[ty + ry];
            u16 shr = sh[ty + ry];
            for (int rx = 0; rx < 8; rx++) {
                int x = tx + (7 - rx);
                u16 bit = (u16)(1u << x);
                u16 v = 3u;
                if (fgr & bit) v = 1u;
                else if (shr & bit) v = 2u;
                row |= (u16)(v << (rx * 2));
            }
            tile[ry] = row;
        }
        DecompressGlyphTile(tile, gGlyphInfo_pixels + t * 32);
    }
    gGlyphInfo_width = adv;
    gGlyphInfo_height = small ? 13u : 15u;
}

/* ========================= NAMING SCREEN HOOKS ========================= */

static inline u8 clamp_page(u8 p) {
    u16 n = EXT_HDR->num_pages;
    if (p >= n) return 0;
    return p;
}

u8 ext_ns_get_page(void) {
    return clamp_page(NS_CUR_PAGE(sNamingScreen));
}

u8 ext_ns_get_col_count(void) {
    return 8u;
}

static u16 get_char_at_raw(u8 page, u16 x, u16 y) {
    if (x >= 8u || y >= 4u) return 0x0000u;
    const u16 *pages = (const u16 *)EXT_HDR->kb_pages_addr;
    return pages[(u32)clamp_page(page) * 32u + (u32)y * 8u + x];
}

u16 ext_ns_get_char_at(u16 x, u16 y) {
    return get_char_at_raw(NS_CUR_PAGE(sNamingScreen), x, y);
}

static int get_buf_byte_len(const u8 *buf, int maxChars) {
    int i = 0;
    while (i < maxChars && buf[i] != 0xFFu) i++;
    return i;
}

void ext_ns_print_buf(void);

void draw_top_bar_for_page(u8 page) {
    u8 *ns = sNamingScreen;
    u8 win = NS_TOPBAR_WIN(ns);
    FillWindowPixelBuffer(win, 0xFFu);
    /* Left: compact controls hint (A OK  B -) */
    static const u8 left_hint[] = {
        0xF8, 0x00, 0xC9, 0xC5, 0x00,       /* (A)OK */
        0xF8, 0x01, 0xAE, 0xFF              /* (B)-  */
    };
    AddTextPrinterParameterized3(win, 1u, 4u, 2u, TOPBAR_TEXT_COLOR, 0, left_hint);
    /* Right: page badge e.g. "L< 1/21 АБВ >R" */
    const u8 *pname = ((const u8 *)EXT_HDR->kb_names_addr) + (u32)clamp_page(page) * 28u;
    AddTextPrinterParameterized3(win, 1u, 80u, 2u, TOPBAR_TEXT_COLOR, 0, pname);
    PutWindowTilemap(win);
    CopyWindowToVram(win, 3u);
    ScheduleBgCopyTilemapToVram(0u);
}

void ext_ns_print_top_bar(void) {
    draw_top_bar_for_page(NS_CUR_PAGE(sNamingScreen));
}

u8 ext_ns_get_caret_pos(void) {
    u8 *ns = sNamingScreen;
    u8 maxChars = NS_MAX_CHARS(ns);
    const u8 *buf = NS_TEXT_BUF(ns);
    u8 i = 0u;
    u8 glyphs = 0u;
    while (i < maxChars && buf[i] != 0xFFu) {
        u8 b = buf[i];
        if ((b == 0xF5u || b == 0xF6u) && (i + 1u < maxChars) && buf[i + 1u] != 0xFFu)
            i += 2u;
        else
            i += 1u;
        glyphs++;
    }
    if (maxChars == 0u) return 0u;
    if (glyphs >= maxChars) return (u8)(maxChars - 1u);
    return glyphs;
}

void ext_ns_print_buf(void) {
    u8 *ns = sNamingScreen;
    u8 win = NS_INPUT_WIN(ns);
    u8 maxChars = NS_MAX_CHARS(ns);
    const u8 *buf = NS_TEXT_BUF(ns);
    static const u8 dark_col[3] = { 1u, 2u, 3u }; /* white bg, dark gray fg, light shadow */

    FillWindowPixelBuffer(win, 0x11u);

    int x = (int)(NS_NAME_LEFT_OFF(ns) - 64u);
    int i = 0;
    u8 tmp[4];
    while (i < maxChars && buf[i] != 0xFFu) {
        u8 b = buf[i];
        u16 code;
        if ((b == 0xF5u || b == 0xF6u) && (i + 1 < maxChars) && buf[i + 1] != 0xFFu) {
            tmp[0] = b;
            tmp[1] = buf[i + 1];
            tmp[2] = 0xFFu;
            code = (u16)(((u16)(b == 0xF5u ? 2u : 3u) << 8) | buf[i + 1]);
            i += 2;
        } else {
            tmp[0] = b;
            tmp[1] = 0xFFu;
            code = b;
            i += 1;
        }
        u32 adv = ext_glyph_adv_f4(code);
        int pad = (adv <= 4u) ? 2 : ((adv <= 6u) ? 1 : 0);
        AddTextPrinterParameterized3(win, 1u, (u8)(x + pad), 1u, dark_col, 0, tmp);
        x += (adv > 8u) ? (int)adv : 8;
    }
    NS_PrintUnderscores();
    CopyWindowToVram(win, 2u);
    PutWindowTilemap(win);
    ScheduleBgCopyTilemapToVram(3u);
}

void ext_ns_draw_kb_page(u8 winId, u8 page) {
    u8 p = clamp_page(page);
    FillWindowPixelBuffer(winId, KB_BG_FILL);
    u8 line[64];

    /* Check 0x15A492: AddTextPrinterParameterized3 uses fontId=1 (F4_NORM_DLG 9px) */
    for (u32 row = 0; row < 4u; row++) {
        int pos = 0;
        line[pos++] = 0xFCu;
        line[pos++] = 0x11u;
        line[pos++] = 11u;
        for (u32 col = 0; col < 8u; col++) {
            u16 ch = get_char_at_raw(p, (u16)col, (u16)row);
            if (ch == 0xFFFFu) ch = 0x0000u;
            if (ch >= 0x100u) {
                u8 pfx = (ch >= 0x300u) ? 0xF6u : 0xF5u;
                u8 lo = (u8)(ch & 0xFFu);
                line[pos++] = pfx;
                line[pos++] = lo;
            } else {
                line[pos++] = (u8)(ch & 0xFFu);
            }
            if (col < 7u) {
                u32 cw = ext_glyph_adv_f4(ch);
                int gap = 16 - (int)cw;
                if (gap < 1) gap = 1;
                line[pos++] = 0xFCu;
                line[pos++] = 0x11u;
                line[pos++] = (u8)gap;
            }
        }
        line[pos++] = 0xFFu;
        AddTextPrinterParameterized3(winId, 1u, 0u, (u8)(row * 16u + 1u), KB_TEXT_COLOR, 0, line);
    }
    PutWindowTilemap(winId);
    CopyWindowToVram(winId, 3u);
    draw_top_bar_for_page(p);
}

u8 ext_ns_add_char(void) {
    u8 *ns = sNamingScreen;
    u8 maxChars = NS_MAX_CHARS(ns);
    u8 *buf = NS_TEXT_BUF(ns);
    s16 cx = 0, cy = 0;
    NS_GetCursorPos(&cx, &cy);
    u16 ch = ext_ns_get_char_at((u16)cx, (u16)cy);
    int need = (ch >= 0x100u) ? 2 : 1;
    int len = get_buf_byte_len(buf, maxChars);

    if (ch != 0xFFFFu && len + need <= maxChars) {
        if (need == 2) {
            buf[len] = (ch >= 0x300u) ? 0xF6u : 0xF5u;
            buf[len + 1] = (u8)(ch & 0xFFu);
        } else {
            buf[len] = (u8)(ch & 0xFFu);
        }
        if (len + need < maxChars)
            buf[len + need] = 0xFFu;
        ext_ns_print_buf();
        ScheduleBgCopyTilemapToVram(3u);
        PlaySE(5u);
    } else {
        PlaySE(0x16u); /* buzzer if 2-byte glyph won't fit */
    }
    return (get_buf_byte_len(buf, maxChars) >= maxChars) ? 1u : 0u;
}

void ext_ns_del_char(void) {
    u8 *ns = sNamingScreen;
    u8 maxChars = NS_MAX_CHARS(ns);
    u8 *buf = NS_TEXT_BUF(ns);
    int i = 0;
    int last = -1;
    while (i < maxChars && buf[i] != 0xFFu) {
        last = i;
        u8 b = buf[i];
        if ((b == 0xF5u || b == 0xF6u) && (i + 1 < maxChars) && buf[i + 1] != 0xFFu)
            i += 2;
        else
            i += 1;
    }
    if (last >= 0) {
        for (int j = last; j < maxChars; j++)
            buf[j] = 0xFFu;
        ext_ns_print_buf();
        ScheduleBgCopyTilemapToVram(3u);
    }
    u8 area = NS_GetCursorArea();
    if (area == 0u || area == 2u)
        NS_SetCursorAnim(1u, 0u, 1u);
    PlaySE(0x17u);
}

static void step_page(int dir) {
    u8 *ns = sNamingScreen;
    int n = (int)EXT_HDR->num_pages;
    int p = (int)NS_CUR_PAGE(ns) + dir;
    while (p < 0) p += n;
    while (p >= n) p -= n;
    NS_CUR_PAGE(ns) = (u8)p;
    /* Redraw both keyboard windows cleanly without entering vanilla state 4 vertical scroll */
    ext_ns_draw_kb_page(NS_BG0_WIN(ns), (u8)p);
    ext_ns_draw_kb_page(NS_BG1_WIN(ns), (u8)p);
    ScheduleBgCopyTilemapToVram(1u);
    ScheduleBgCopyTilemapToVram(2u);
    NS_STATE(ns) = 2u;
#ifndef QUETZAL_HOST_TEST
    {
        /* Update right-side mode tab sprite: 0=АБВ (tag 4), 2=абв (tag 5), 1=СИМ (tag 6).
         * Pages 0/3 are Russian/Latin uppercase (АБВ/ABC -> 0u); pages 1/4 are lowercase
         * (абв/abc -> 2u); all remaining pages are digits/symbols/extra scripts (-> 1u).
         * Args: mode, spr[2] (24x8 label text sprite), spr[3] (button frame bg palette). */
        u8 tab_mode = (p == 0 || p == 3) ? 0u : ((p == 1 || p == 4) ? 2u : 1u);
        NS_UpdateModeTab(tab_mode, gSprites + 2u * 0x44u, gSprites + 3u * 0x44u);
    }
#endif
    PlaySE(5u);
}

void ext_ns_trigger_swap(void) {
    /* Vanilla 0x159468 = MoveCursorToOKButton (START / max-length jump to OK) */
    NS_SetCursorPos((s16)ext_ns_get_col_count(), 2);
}

u8 ext_ns_select_page_swap(void) {
    step_page(1);
    return 0u;
}

u8 ext_ns_state2_input(void) {
    u16 nk = gMain_newKeys;
    if (nk & 0x0100u) {                 /* R -> next page */
        step_page(1);
        return 0u;
    }
    if (nk & 0x0200u) {                 /* L -> prev page */
        step_page(-1);
        return 0u;
    }
    return NS_OrigState2();
}

/* ========================= DECLENSION, BATTLE SEX & PLACEHOLDER HOOKS ========================= */

static __attribute__((noinline)) u32 fc_arg_count(u8 sub) {
    if (sub == 0x04u) return 3u;
    if (sub == 0x0Bu || sub == 0x10u) return 2u;
    if (sub == 0x07u || sub == 0x09u || sub == 0x0Au || sub == 0x0Fu
        || (sub >= 0x15u && sub <= 0x19u)) {
        return 0u;
    }
    /* includes RU_TAG_CASE_EXT (0x1B) which takes 1 byte case_id */
    return 1u;
}

/* Expand 1-byte and 2-byte (0xF2..0xF4) DTE tokens into plain PCS3 bytes.
 * Leaves 0xF5/0xF6 2-byte glyphs and 0xFC/0xFD/0xF7..0xFB control sequences intact.
 * Always writes a 0xFF terminator when dst_cap > 0; returns written byte count (excl. 0xFF). */
static u32 ext_expand_dte_to_plain(const u8 *src, u8 *dst, u32 dst_cap) {
    if (dst_cap == 0u) return 0u;
    u32 max_out = dst_cap - 1u;
    u32 out = 0u;

    while (*src != 0xFFu && out < max_out) {
        u8 b = *src++;
        /* 2-byte extended glyphs (0xF5 / 0xF6) */
        if (b == 0xF5u || b == 0xF6u) {
            if (*src == 0xFFu) break;
            if (out + 2u > max_out) break;
            dst[out++] = b;
            dst[out++] = *src++;
            continue;
        }
        /* 2-byte DTE dictionary token (0xF2..0xF4 + 0x01..0xF1) */
        if (b >= 0xF2u && b <= 0xF4u) {
            u8 arg = *src;
            int idx = dte_2byte_idx(b, arg);
            const u8 *entry = lookup_dte_entry(idx);
            if (entry && entry[0] != 0xFFu) {
                src++;
                while (*entry != 0xFFu && out < max_out) {
                    dst[out++] = *entry++;
                }
                continue;
            }
            dst[out++] = b;
            continue;
        }
        /* Control codes 0xF7..0xFE copied atomically with their arg bytes */
        if (b >= 0xF7u) {
            if (b == 0xFCu) {
                if (*src == 0xFFu) break;
                u8 sub = *src++;
                if (sub == RU_TAG_GENDER_MF) {
                    if (src[0] == 0xFFu || src[1] == 0xFFu || src[2] == 0xFFu) break;
                    u8 ctx = src[0], mlen = src[1], flen = src[2];
                    u32 total = 5u + (u32)mlen + (u32)flen;
                    if (out + total > max_out) break;
                    dst[out++] = b;
                    dst[out++] = sub;
                    dst[out++] = ctx;
                    dst[out++] = mlen;
                    dst[out++] = flen;
                    src += 3;
                    for (u32 k = 0u; k < (u32)mlen + (u32)flen && *src != 0xFFu; k++) {
                        dst[out++] = *src++;
                    }
                    continue;
                }
                u32 nargs = fc_arg_count(sub);
                if (out + 2u + nargs > max_out) break;
                dst[out++] = b;
                dst[out++] = sub;
                for (u32 k = 0u; k < nargs && *src != 0xFFu; k++) {
                    dst[out++] = *src++;
                }
            } else if (b == 0xFDu || b == 0xF7u || b == 0xF8u || b == 0xF9u) {
                if (*src == 0xFFu) break;
                if (out + 2u > max_out) break;
                dst[out++] = b;
                dst[out++] = *src++;
            } else {
                dst[out++] = b;
            }
            continue;
        }
        /* 1-byte DTE dictionary token */
        int idx = dte_1byte_idx(b);
        if (idx >= 0) {
            const u8 *entry = lookup_dte_entry(idx);
            if (entry && entry[0] != 0xFFu) {
                while (*entry != 0xFFu && out < max_out) {
                    dst[out++] = *entry++;
                }
                continue;
            }
        }
        dst[out++] = b;
    }
    dst[out] = 0xFFu;
    return out;
}

static u8 lookup_battler_is_female(u8 battler) {
    if (battler >= 4u) return 0u;
    const u8 *mon = gBattleMons_base + (u32)battler * BATTLE_MON_STRIDE;
    u16 species = (u16)((u16)mon[BATTLE_MON_SPECIES_OFF] | ((u16)mon[BATTLE_MON_SPECIES_OFF + 1u] << 8));
    if (species == 0u || species >= QUETZAL_MAX_SPECIES) return 0u;
    u8 ratio = gSpeciesInfo_base[(u32)species * SPECIES_INFO_STRIDE + SPECIES_INFO_RATIO_OFF];
    if (ratio == 0xFFu || ratio == 0x00u) return 0u; /* genderless -> masculine fallback; all-male -> 0 */
    if (ratio == 0xFEu) return 1u;                   /* all-female */
    u8 pid_lo = mon[BATTLE_MON_PID_OFF];
    return (pid_lo < ratio) ? 1u : 0u;
}

/* Player pronoun stored in verified SaveBlock2+0x0E padding byte:
 *   0 = legacy/unset -> fall back to SaveBlock2->playerGender (0 -> ♂, 1 -> ♀)
 *   1 = ♂ (RU_PRONOUN_MASC), 2 = ♀ (RU_PRONOUN_FEM), 3 = ⚥ (RU_PRONOUN_PLUR), 4 = 🜬 (RU_PRONOUN_INDECL) */
u8 ext_get_player_pronoun(void) {
    const u8 *sb2 = gSaveBlock2Ptr_val;
    if (!sb2) return RU_PRONOUN_MASC;
    u8 raw = sb2[SAVEBLOCK2_PRONOUN_OFF];
    if (raw >= 1u && raw <= 4u) return (u8)(raw - 1u);
    return (sb2[SAVEBLOCK2_GENDER_OFF] == 1u) ? RU_PRONOUN_FEM : RU_PRONOUN_MASC;
}

u8 ext_player_decl_mode(void) {
    u8 p = ext_get_player_pronoun();
    if (p == RU_PRONOUN_FEM) return RU_DECL_MODE_FEM;
    if (p == RU_PRONOUN_INDECL) return RU_DECL_MODE_INDECL;
    return RU_DECL_MODE_DEFAULT;
}

/* Biological-sex / trainer-gender resolver for TAG_GENDER_MF.
 * Returns 1u iff female, 0u for male / genderless / unknown / out-of-bounds. */
u8 ext_get_context_gender(u8 context) {
    switch (context) {
    case RU_GENDER_CTX_ATTACKER:
        return lookup_battler_is_female(gBattlerAttacker_val);
    case RU_GENDER_CTX_TARGET:
        return lookup_battler_is_female(gBattlerTarget_val);
    case RU_GENDER_CTX_EFFECT:
        return lookup_battler_is_female(gEffectBattler_val);
    case RU_GENDER_CTX_SCRIPTING:
        return lookup_battler_is_female(gBattleScripting_base[BATTLE_SCRIPT_BATTLER]);
    case RU_GENDER_CTX_PLAYER:
        return (ext_get_player_pronoun() == RU_PRONOUN_FEM) ? 1u : 0u;
    case RU_GENDER_CTX_RIVAL: {
        const u8 *sb2 = gSaveBlock2Ptr_val;
        if (!sb2) return 0u;
        return (sb2[SAVEBLOCK2_GENDER_OFF] == 0u) ? 1u : 0u;
    }
    case RU_GENDER_CTX_OPPONENT1: {
#ifndef QUETZAL_HOST_TEST
        const u8 *pos = (const u8 *)0x0202304Eu;
        u8 cnt = *(const u8 *)0x02023044u;
        if (cnt > 4u) cnt = 4u;
        for (u8 i = 0u; i < cnt; i++) {
            if (pos[i] == 1u) return lookup_battler_is_female(i);
        }
#endif
        return lookup_battler_is_female(1u);
    }
    default:
        return 0u;
    }
}

static inline int is_2byte_token(u8 b) {
    return (b >= 0xF2u && b <= 0xF9u);
}

/* Collect a literal TAG_CASE_GEN phrase up to 0xFF or control byte >= 0xFA into buf (0xFF-terminated).
 * Checks 2-byte token fit BEFORE advancing *psrc so truncation never orphans a 2nd byte. */
static void collect_case_gen_phrase(const u8 **psrc, u8 *buf, u32 cap) {
    if (cap == 0u) return;
    const u8 *s = *psrc;
    u32 rpos = 0u;
    u32 max_len = cap - 1u;
    while (*s != 0xFFu && *s < 0xFAu && rpos < max_len) {
        u8 c = *s;
        if (is_2byte_token(c)) {
            if (s[1] == 0xFFu) break;
            if (rpos + 2u > max_len) break;
            buf[rpos++] = s[0];
            buf[rpos++] = s[1];
            s += 2;
        } else {
            buf[rpos++] = c;
            s += 1;
        }
    }
    buf[rpos] = 0xFFu;
    *psrc = s;
}

/* Parse TAG_GENDER_MF payload (<ctx> <mlen> <flen> <male...> <female...>),
 * advance *psrc safely without reading past 0xFF, and write selected branch to dst. */
static __attribute__((noinline)) u32 emit_gender_tag(const u8 **psrc, u8 *dst, u32 rem_cap, u8 active_ctx) {
    const u8 *s = *psrc;
    if (*s == 0xFFu) return 0u;
    u8 ctx = *s++;
    if (*s == 0xFFu) { *psrc = s; return 0u; }
    u8 mlen = *s++;
    if (*s == 0xFFu) { *psrc = s; return 0u; }
    u8 flen = *s++;

    const u8 *male = s;
    u32 actual_m = 0u;
    while (actual_m < (u32)mlen && s[actual_m] != 0xFFu) actual_m++;
    s += actual_m;

    const u8 *female = s;
    u32 actual_f = 0u;
    while (actual_f < (u32)flen && s[actual_f] != 0xFFu) actual_f++;
    s += actual_f;
    *psrc = s;

    u8 raw_branch[64];
    u8 eff_ctx = (ctx == RU_GENDER_CTX_ACTIVE) ? active_ctx : ctx;
    u8 is_female = ext_get_context_gender(eff_ctx);
    ru_select_gender_branch(male, actual_m, female, actual_f, is_female, raw_branch, sizeof(raw_branch));
    return ext_expand_dte_to_plain(raw_branch, dst, rem_cap);
}

/* Map a BattleStringExpandPlaceholders 0xFD placeholder ID to its biological-sex/trainer context.
 * Verified against Quetzal ROM jump table @ 0x1D6190.
 * Returns fallback_ctx for non-battler placeholders (moves, items, buffers) to preserve last_ctx. */
static u8 battle_pid_to_gender_ctx(u8 pid, u8 fallback_ctx) {
    switch (pid) {
    case 0x06u:
        return RU_GENDER_CTX_OPPONENT1;
    case 0x0Eu:
    case 0x0Fu:
    case 0x18u:
        return RU_GENDER_CTX_ATTACKER;
    case 0x10u:
    case 0x19u:
        return RU_GENDER_CTX_TARGET;
    case 0x11u:
    case 0x1Bu:
        return RU_GENDER_CTX_EFFECT;
    case 0x13u:
    case 0x16u:
    case 0x1Au:
    case 0x22u:
    case 0x26u:
        return RU_GENDER_CTX_SCRIPTING;
    case 0x23u:
        return RU_GENDER_CTX_PLAYER;
    default:
        return fallback_ctx;
    }
}

static __attribute__((noinline)) u32 resolve_nested_case(const u8 **psrc, u8 case_id, u8 *dst, u32 rem_cap) {
    u8 seg_raw[96];
    u8 seg_plain[96];
    collect_case_gen_phrase(psrc, seg_raw, sizeof(seg_raw));
    u32 plen = ext_expand_dte_to_plain(seg_raw, seg_plain, sizeof(seg_plain));
    return ru_decline_case(seg_plain, plen, case_id, dst, rem_cap);
}

/* Resolve nested TAG_GENDER_MF / TAG_CASE_GEN (and optionally DTE tokens when expand_dte != 0)
 * inside an already-expanded placeholder buffer, enforcing dst_cap and writing a 0xFF terminator.
 * Returns written byte count excluding 0xFF. */
static u32 resolve_nested_tags_and_dte(const u8 *src, u8 *dst, u32 dst_cap, u8 active_ctx, int expand_dte) {
    if (dst_cap == 0u) return 0u;
    u32 max_out = dst_cap - 1u;
    u32 out = 0u;

    while (*src != 0xFFu && out < max_out) {
        u8 b = *src++;
        if (b == 0xF5u || b == 0xF6u) {
            if (*src == 0xFFu || out + 2u > max_out) break;
            dst[out++] = b;
            dst[out++] = *src++;
            continue;
        }
        if (b >= 0xF2u && b <= 0xF4u) {
            u8 arg = *src;
            if (arg == 0xFFu) break;
            if (expand_dte) {
                int idx = dte_2byte_idx(b, arg);
                const u8 *entry = lookup_dte_entry(idx);
                if (entry && entry[0] != 0xFFu) {
                    src++;
                    while (*entry != 0xFFu && out < max_out) {
                        dst[out++] = *entry++;
                    }
                    continue;
                }
            }
            if (out + 2u > max_out) break;
            dst[out++] = b;
            dst[out++] = *src++;
            continue;
        }
        if (b == RU_TAG_PREFIX) {
            if (*src == 0xFFu) break;
            u8 sub = *src++;
            if (sub == RU_TAG_GENDER_MF) {
                out += emit_gender_tag(&src, dst + out, max_out - out + 1u, active_ctx);
                continue;
            }
            if (sub == RU_TAG_CASE_GEN) {
                out += resolve_nested_case(&src, RU_CASE_GEN, dst + out, max_out - out + 1u);
                continue;
            }
            if (sub == RU_TAG_CASE_EXT) {
                if (*src == 0xFFu) break;
                u8 cid = *src++;
                out += resolve_nested_case(&src, cid, dst + out, max_out - out + 1u);
                continue;
            }
            u32 nargs = fc_arg_count(sub);
            if (out + 2u + nargs > max_out) break;
            dst[out++] = b;
            dst[out++] = sub;
            for (u32 k = 0u; k < nargs && *src != 0xFFu; k++) {
                dst[out++] = *src++;
            }
            continue;
        }
        if (b == 0xFDu || b == 0xF7u || b == 0xF8u || b == 0xF9u) {
            if (*src == 0xFFu || out + 2u > max_out) break;
            dst[out++] = b;
            dst[out++] = *src++;
            continue;
        }
        if (expand_dte) {
            int idx = dte_1byte_idx(b);
            if (idx >= 0) {
                const u8 *entry = lookup_dte_entry(idx);
                if (entry && entry[0] != 0xFFu) {
                    while (*entry != 0xFFu && out < max_out) {
                        dst[out++] = *entry++;
                    }
                    continue;
                }
            }
        }
        dst[out++] = b;
    }
    dst[out] = 0xFFu;
    return out;
}

u8 *ext_str_expand_cap(u8 *dest, const u8 *src, u32 cap, u8 depth);

/* Isolated noinline helper keeps recursive ext_str_expand_cap stack frames tiny (~32 B). */
static __attribute__((noinline)) u32 str_expand_case(
    const u8 **psrc, u8 case_id, u8 *out, u32 rem, u8 *p_last_ctx, u8 depth
) {
    u8 raw_tmp[96];
    u8 plain_tmp[128];
    const u8 *src = *psrc;
    u8 pctx = *p_last_ctx;
    int is_player_fd = 0;
    if (*src == 0xFDu && src[1] != 0xFFu) {
        src++;
        u8 pid = *src++;
        if (pid == 0x01u) { pctx = RU_GENDER_CTX_PLAYER; is_player_fd = 1; }
        else if (pid == 0x06u) pctx = RU_GENDER_CTX_RIVAL;
        *p_last_ctx = pctx;
        if (depth < 4u) {
            const u8 *pstr = GetExpandedPlaceholder((u32)pid);
            ext_str_expand_cap(raw_tmp, pstr, sizeof(raw_tmp), (u8)(depth + 1u));
        } else {
            raw_tmp[0] = 0xFFu;
        }
        *psrc = src;
    } else {
        collect_case_gen_phrase(psrc, raw_tmp, sizeof(raw_tmp));
    }
    u32 plen = resolve_nested_tags_and_dte(raw_tmp, plain_tmp, sizeof(plain_tmp), pctx, 1);
    u8 dmode = is_player_fd ? ext_player_decl_mode() : RU_DECL_MODE_DEFAULT;
    return ru_decline_case_with_mode(plain_tmp, plen, case_id, dmode, out, rem);
}

/* Bounded StringExpandPlaceholders supporting TAG_CASE_GEN (0xFC 0x19), TAG_CASE_EXT (0xFC 0x1B <case>)
 * and TAG_GENDER_MF (0xFC 0x1A). Returns pointer to the terminating 0xFF byte written inside dest. */
u8 *ext_str_expand_cap(u8 *dest, const u8 *src, u32 cap, u8 depth) {
    if (cap == 0u) return dest;
    u8 *out = dest;
    u8 *limit = dest + (cap - 1u);
    u8 last_ctx = RU_GENDER_CTX_PLAYER;

    while (*src != 0xFFu && out < limit) {
        u8 b = *src++;
        if (is_2byte_token(b)) {
            if (*src == 0xFFu) break;
            if ((u32)(limit - out) < 2u) break;
            *out++ = b;
            *out++ = *src++;
            continue;
        }
        if (b == RU_TAG_PREFIX) {
            if (*src == 0xFFu) break;
            u8 sub = *src++;
            if (sub == RU_TAG_CASE_GEN) {
                u32 rem = (u32)(limit - out) + 1u;
                out += str_expand_case(&src, RU_CASE_GEN, out, rem, &last_ctx, depth);
                continue;
            }
            if (sub == RU_TAG_CASE_EXT) {
                if (*src == 0xFFu) break;
                u8 cid = *src++;
                u32 rem = (u32)(limit - out) + 1u;
                out += str_expand_case(&src, cid, out, rem, &last_ctx, depth);
                continue;
            }
            if (sub == RU_TAG_GENDER_MF) {
                u32 rem = (u32)(limit - out) + 1u;
                out += emit_gender_tag(&src, out, rem, last_ctx);
                continue;
            }
            u32 nargs = fc_arg_count(sub);
            if ((u32)(limit - out) < 2u + nargs) break;
            *out++ = b;
            *out++ = sub;
            for (u32 k = 0u; k < nargs && *src != 0xFFu; k++) {
                *out++ = *src++;
            }
            continue;
        }
        if (b == 0xFDu) {
            if (*src == 0xFFu) break;
            u8 pid = *src++;
            if (pid == 0x01u) last_ctx = RU_GENDER_CTX_PLAYER;
            else if (pid == 0x06u) last_ctx = RU_GENDER_CTX_RIVAL;
            if (depth < 4u) {
                const u8 *pstr = GetExpandedPlaceholder((u32)pid);
                u32 rem = (u32)(limit - out) + 1u;
                out = ext_str_expand_cap(out, pstr, rem, (u8)(depth + 1u));
            }
            continue;
        }
        *out++ = b;
    }
    *out = 0xFFu;
    return out;
}

#ifdef QUETZAL_HOST_TEST
static u8 host_battle_raw_tmp[1024];
#define BATTLE_RAW_TMP host_battle_raw_tmp
#else
/* 1024 B dedicated EWRAM scratch buffer (0x0203F800..0x0203FBFF, verified unused above 0x0203F3D0
 * and below EXT_OTHER_STATE @ 0x0203FC80) so long trainer defeat speeches never overflow GBA stack. */
#define BATTLE_RAW_TMP ((u8 *)0x0203F800u)
#endif

static u32 infer_dest_cap(const u8 *dest) {
#ifdef QUETZAL_HOST_TEST
    (void)dest;
    return 512u;
#else
    u32 a = (u32)dest;
    if (a >= 0x02021CC4u && a < 0x02021DC4u) return 0x02021DC4u - a; /* gStringVar1 */
    if (a >= 0x02021DC4u && a < 0x02021EC4u) return 0x02021EC4u - a; /* gStringVar2 */
    if (a >= 0x02021EC4u && a < 0x02021FC4u) return 0x02021FC4u - a; /* gStringVar3 */
    if (a >= 0x02021FC4u && a < 0x020223ACu) return 0x020223ACu - a; /* gStringVar4 */
    if (a >= 0x02022D84u && a < 0x02022F14u) return 0x02022F14u - a; /* gDisplayedStringBattle */
    if (a >= 0x02022F26u && a < 0x02022FBCu) return 0x02022FBCu - a; /* gBattleTextBuff dest */
    if (a >= 0x0203F800u && a < 0x0203FC00u) return 0x0203FC00u - a; /* BATTLE_RAW_TMP */
    return 512u;
#endif
}

u8 *ext_str_expand(u8 *dest, const u8 *src) {
    return ext_str_expand_cap(dest, src, infer_dest_cap(dest), 0u);
}

/* Return 1 iff src contains any 0xFD placeholder (which may expand shared Foe/Wild prefixes
 * carrying TAG_GENDER_MF) or any top-level TAG_CASE_GEN / TAG_GENDER_MF tag. */
static int src_needs_battle_hook(const u8 *src) {
    while (*src != 0xFFu) {
        u8 b = *src++;
        if (is_2byte_token(b)) {
            if (*src == 0xFFu) break;
            src++;
            continue;
        }
        if (b == 0xFDu) {
            return 1;
        }
        if (b == RU_TAG_PREFIX) {
            if (*src == 0xFFu) break;
            u8 sub = *src++;
            if (sub == RU_TAG_CASE_GEN || sub == RU_TAG_CASE_EXT || sub == RU_TAG_GENDER_MF) return 1;
            u32 nargs = fc_arg_count(sub);
            for (u32 k = 0u; k < nargs && *src != 0xFFu; k++) src++;
        }
    }
    return 0;
}

/* Isolated noinline helpers keep ext_battle_str_expand stack frame minimal and prevent
 * scratch buffers for TAG_CASE_GEN and plain 0xFD from coexisting on GBA IWRAM stack. */
static __attribute__((noinline)) u32 battle_expand_case(
    const u8 **psrc, u8 case_id, u8 *out, u32 rem, u8 *p_last_ctx
) {
    u8 *raw_tmp = BATTLE_RAW_TMP;
    u8 plain_tmp[128];
    const u8 *src = *psrc;
    u8 pctx = *p_last_ctx;
    int is_player_fd = 0;
    if (*src == 0xFDu && src[1] != 0xFFu) {
        u8 mini[3];
        src++;
        u8 pid = *src++;
        pctx = battle_pid_to_gender_ctx(pid, *p_last_ctx);
        if (pid == 0x23u) is_player_fd = 1;
        *p_last_ctx = pctx;
        mini[0] = 0xFDu;
        mini[1] = pid;
        mini[2] = 0xFFu;
        call_orig_battle_str_expand(mini, raw_tmp);
        *psrc = src;
    } else {
        collect_case_gen_phrase(psrc, raw_tmp, 128u);
    }
    u32 plen = resolve_nested_tags_and_dte(raw_tmp, plain_tmp, sizeof(plain_tmp), pctx, 1);
    u8 dmode = is_player_fd ? ext_player_decl_mode() : RU_DECL_MODE_DEFAULT;
    return ru_decline_case_with_mode(plain_tmp, plen, case_id, dmode, out, rem);
}

static __attribute__((noinline)) u32 battle_expand_plain_fd(
    u8 pid, u8 *out, u32 rem, u8 *p_last_ctx
) {
    u8 mini[3];
    u8 *raw_tmp = BATTLE_RAW_TMP;
    u8 pctx = battle_pid_to_gender_ctx(pid, *p_last_ctx);
    *p_last_ctx = pctx;
    mini[0] = 0xFDu;
    mini[1] = pid;
    mini[2] = 0xFFu;
    call_orig_battle_str_expand(mini, raw_tmp);
    return resolve_nested_tags_and_dte(raw_tmp, out, rem, pctx, 0);
}

/* Hook for BattleStringExpandPlaceholdersToDisplayedString(const u8 *src, u8 *dst).
 * Fast-paths only strings with neither 0xFD placeholders nor RU tags.
 * Expands each 0xFD placeholder via vanilla expander, maps its placeholder ID to active_ctx
 * (so shared Foe/Wild prefixes using RU_GENDER_CTX_ACTIVE resolve to the exact battler's sex),
 * resolves any nested TAG_GENDER_MF / TAG_CASE_GEN + DTE before ru_decline_gen, and never leaks
 * raw tag bytes into dst. */
u32 ext_battle_str_expand(const u8 *src, u8 *dst) {
    if (!src_needs_battle_hook(src)) {
        return call_orig_battle_str_expand(src, dst);
    }

    u32 cap = infer_dest_cap(dst);
    u8 *out = dst;
    u8 *limit = dst + (cap - 1u);
    u8 last_ctx = RU_GENDER_CTX_ATTACKER;

    while (*src != 0xFFu && out < limit) {
        u8 b = *src++;
        if (is_2byte_token(b)) {
            if (*src == 0xFFu) break;
            if ((u32)(limit - out) < 2u) break;
            *out++ = b;
            *out++ = *src++;
            continue;
        }
        if (b == RU_TAG_PREFIX) {
            if (*src == 0xFFu) break;
            u8 sub = *src++;
            if (sub == RU_TAG_CASE_GEN) {
                u32 rem = (u32)(limit - out) + 1u;
                out += battle_expand_case(&src, RU_CASE_GEN, out, rem, &last_ctx);
                continue;
            }
            if (sub == RU_TAG_CASE_EXT) {
                if (*src == 0xFFu) break;
                u8 cid = *src++;
                u32 rem = (u32)(limit - out) + 1u;
                out += battle_expand_case(&src, cid, out, rem, &last_ctx);
                continue;
            }
            if (sub == RU_TAG_GENDER_MF) {
                u32 rem = (u32)(limit - out) + 1u;
                out += emit_gender_tag(&src, out, rem, last_ctx);
                continue;
            }
            u32 nargs = fc_arg_count(sub);
            if ((u32)(limit - out) < 2u + nargs) break;
            *out++ = b;
            *out++ = sub;
            for (u32 k = 0u; k < nargs && *src != 0xFFu; k++) {
                *out++ = *src++;
            }
            continue;
        }
        if (b == 0xFDu) {
            if (*src == 0xFFu) break;
            u8 pid = *src++;
            u32 rem = (u32)(limit - out) + 1u;
            out += battle_expand_plain_fd(pid, out, rem, &last_ctx);
            continue;
        }
        *out++ = b;
    }
    *out++ = 0xFFu;
    return (u32)(out - dst);
}

/* Hook for NamingScreen_PrintPokemonTitle @ 0x159F3C.
 * Fixes vanilla StringCopy(species) + StringAppendN(template->title) which produced "РиолуКличка ?".
 * Works both with current "Кличка {FD:02}?" and Task 6 "Кличка {CASE:gen}{FD:02}?" without double-declining. */
void ext_ns_print_title(void) {
    u8 *ns = sNamingScreen;
    const u8 *sp = GetSpeciesName(NS_SPECIES(ns));
    const u8 *tmpl = NS_TEMPLATE_TITLE(ns);

    u8 sp_plain[32];
    u32 sp_len = ext_expand_dte_to_plain(sp, sp_plain, sizeof(sp_plain));

    u8 tmpl_plain[48];
    u32 tmpl_len = ext_expand_dte_to_plain(tmpl, tmpl_plain, sizeof(tmpl_plain));

    int has_fd = 0;
    int has_gen_tag = 0;
    for (u32 i = 0u; i < tmpl_len; i++) {
        if (tmpl_plain[i] == 0xFDu) has_fd = 1;
        if (tmpl_plain[i] == RU_TAG_PREFIX && (i + 1u) < tmpl_len && tmpl_plain[i + 1u] == RU_TAG_CASE_GEN) {
            has_gen_tag = 1;
        }
    }

    u8 buf[64];
    if (has_fd) {
        u8 saved_sv1[32];
        for (u32 i = 0u; i < 32u; i++) saved_sv1[i] = gStringVar1[i];

        if (has_gen_tag) {
            u32 n = sp_len < 31u ? sp_len : 31u;
            for (u32 i = 0u; i < n; i++) gStringVar1[i] = sp_plain[i];
            gStringVar1[n] = 0xFFu;
        } else {
            ru_decline_gen(sp_plain, sp_len, gStringVar1, 32u);
        }

        ext_str_expand_cap(buf, tmpl_plain, sizeof(buf), 0u);

        for (u32 i = 0u; i < 32u; i++) gStringVar1[i] = saved_sv1[i];
    } else {
        /* Fallback: "Кличка <GEN(species)>?" */
        static const u8 klichka_pfx[7] = { 0xC5u, 0x90u, 0x8Du, 0x97u, 0x8Fu, 0xD5u, 0x00u };
        u32 pos = 0u;
        for (u32 i = 0u; i < 7u; i++) buf[pos++] = klichka_pfx[i];
        pos += ru_decline_gen(sp_plain, sp_len, buf + pos, sizeof(buf) - pos - 2u);
        buf[pos++] = 0xACu; /* '?' */
        buf[pos] = 0xFFu;
    }

    u8 win = NS_TITLE_WIN(ns);
    FillWindowPixelBuffer(win, 0x11u);
    AddTextPrinterParameterized(win, 1u, buf, 8u, 1u, 0u, (void *)0);
    PutWindowTilemap(win);
}

/* ========================= POKÉDEX METRIC HEIGHT/WEIGHT & STATS SCROLL ========================= */

/* Format native ROM decimeters (is_weight==0) or hectograms (is_weight!=0) into decimal-dot
 * Russian PCS3 metric string (e.g. 7 -> "0.7 м", 202 -> "20.2 кг"; 0 -> "??.? м" / "???.? кг").
 * Division-free so freestanding Thumb-1 requires zero libgcc helpers. */
u32 ext_format_metric_value(u16 tenths, int is_weight, u8 *dst, u32 dst_cap) {
    if (dst == (u8 *)0 || dst_cap == 0u) return 0u;
    u32 max_out = dst_cap - 1u;
    u32 pos = 0u;

    if (tenths == 0u) {
        static const u8 kUnkH[6] = { 0xACu, 0xACu, 0xADu, 0xACu, 0x00u, 0x91u };          /* ??.? м */
        static const u8 kUnkW[8] = { 0xACu, 0xACu, 0xACu, 0xADu, 0xACu, 0x00u, 0x8Fu, 0x88u }; /* ???.? кг */
        const u8 *u = is_weight ? kUnkW : kUnkH;
        u32 ulen = is_weight ? 8u : 6u;
        for (u32 i = 0u; i < ulen && pos < max_out; i++) dst[pos++] = u[i];
        dst[pos] = 0xFFu;
        return pos;
    }

    static const u16 kPow10[5] = { 10000u, 1000u, 100u, 10u, 1u };
    u8 digits[5];
    u32 rem = (u32)tenths;
    for (u32 i = 0u; i < 5u; i++) {
        u8 d = 0u;
        u32 step = kPow10[i];
        while (rem >= step) {
            rem -= step;
            d++;
        }
        digits[i] = d;
    }

    int started = 0;
    for (u32 i = 0u; i < 4u; i++) {
        if (digits[i] != 0u || i == 3u) started = 1;
        if (started && pos < max_out) dst[pos++] = (u8)(0xA1u + digits[i]);
    }
    if (pos < max_out) dst[pos++] = 0xADu; /* '.' */
    if (pos < max_out) dst[pos++] = (u8)(0xA1u + digits[4]);
    if (pos < max_out) dst[pos++] = 0x00u; /* ' ' */
    if (is_weight) {
        if (pos < max_out) dst[pos++] = 0x8Fu; /* 'к' */
        if (pos < max_out) dst[pos++] = 0x88u; /* 'г' */
    } else {
        if (pos < max_out) dst[pos++] = 0x91u; /* 'м' */
    }
    dst[pos] = 0xFFu;
    return pos;
}

static u32 glyph_px_w(const u8 *widths, u8 b) {
    u32 w = widths[b];
    return (w != 0u) ? w : 5u;
}

/* Internal word-wrap pass: splits flattened plain PCS3 into lines fitting max_px (reserving
 * bottom_reserve px on the last line of each page when bottom_reserve > 0).
 * Writes sliced page lines into out_buf if out_buf != NULL; returns total line count. */
static __attribute__((noinline)) u32 wrap_lines_pass(
    const u8 *src,
    const u8 *widths,
    u32 max_px,
    u32 bottom_reserve,
    u8 lines_per_page,
    u32 want_first,
    u32 want_last,
    u8 *out_buf,
    u32 out_cap
) {
    u32 line_no = 0u;
    u32 in_page = 0u;
    u32 out_pos = 0u;
    u32 out_max = (out_buf && out_cap > 0u) ? (out_cap - 1u) : 0u;
    u32 space_w = glyph_px_w(widths, 0x00u);
    const u8 *p = src;

    while (*p != 0xFFu) {
        while (*p == 0x00u || *p == 0xFEu || *p == 0xFAu || *p == 0xFBu) p++;
        if (*p == 0xFFu) break;

        u32 limit_px = max_px;
        if (bottom_reserve > 0u && lines_per_page > 0u
            && in_page + 1u == (u32)lines_per_page
            && max_px > bottom_reserve) {
            limit_px = max_px - bottom_reserve;
        }

        int emit = (out_buf != (u8 *)0 && line_no >= want_first && line_no < want_last);
        if (emit && line_no > want_first && out_pos < out_max) {
            out_buf[out_pos++] = 0xFEu;
        }

        u32 cur_px = 0u;
        int has_word = 0;

        while (*p != 0xFFu) {
            const u8 *ws = p;
            u32 w_px = 0u;
            u32 w_len = 0u;
            while (ws[w_len] != 0xFFu && ws[w_len] != 0x00u
                   && ws[w_len] != 0xFEu && ws[w_len] != 0xFAu && ws[w_len] != 0xFBu) {
                u8 c = ws[w_len];
                if (c == 0xF5u || c == 0xF6u) {
                    if (ws[w_len + 1u] == 0xFFu) break;
                    w_px += 6u;
                    w_len += 2u;
                } else {
                    w_px += glyph_px_w(widths, c);
                    w_len += 1u;
                }
            }
            if (w_len == 0u) {
                p++;
                continue;
            }
            u32 need = has_word ? (space_w + w_px) : w_px;
            if (cur_px + need <= limit_px) {
                if (has_word) {
                    if (emit && out_pos < out_max) out_buf[out_pos++] = 0x00u;
                    cur_px += space_w;
                }
                if (emit) {
                    for (u32 k = 0u; k < w_len && out_pos < out_max; k++) out_buf[out_pos++] = ws[k];
                }
                cur_px += w_px;
                p = ws + w_len;
                has_word = 1;
                while (*p == 0x00u || *p == 0xFEu || *p == 0xFAu || *p == 0xFBu) p++;
            } else if (!has_word) {
                /* Defer intact word to next full-width line when it only exceeded the shortened R:1/2 bottom line */
                if (lines_per_page > 1u && limit_px < max_px && w_px <= max_px) {
                    break;
                }
                /* Single unbroken word exceeds full max_px: break cleanly at last fitting glyph */
                u32 k = 0u;
                while (k < w_len) {
                    u32 step = (ws[k] == 0xF5u || ws[k] == 0xF6u) ? 2u : 1u;
                    u32 gw = (step == 2u) ? 6u : glyph_px_w(widths, ws[k]);
                    if (k > 0u && cur_px + gw > limit_px) break;
                    if (emit) {
                        for (u32 j = 0u; j < step && out_pos < out_max; j++) out_buf[out_pos++] = ws[k + j];
                    }
                    cur_px += gw;
                    k += step;
                }
                p = ws + (k > 0u ? k : 1u);
                break;
            } else {
                break;
            }
        }
        line_no++;
        in_page++;
        if (in_page >= (u32)lines_per_page) in_page = 0u;
    }

    if (out_buf != (u8 *)0 && out_cap > 0u) {
        out_buf[out_pos] = 0xFFu;
    }
    return line_no;
}

/* Pixel-exact word-wrapper and multi-page slicer for fixed UI description windows.
 * Returns total page count (>= 1). When total_pages > 1, reserves 24 px at the right end of
 * each page's bottom line so a compact "1/2" page indicator never overlaps text. */
u8 ext_wrap_and_slice_page(
    const u8 *plain_src,
    const u8 *font_widths,
    u32 max_line_px,
    u8 lines_per_page,
    u8 page_idx,
    u8 *out_buf,
    u32 out_cap
) {
    if (out_buf == (u8 *)0 || out_cap == 0u) return 1u;
    if (lines_per_page == 0u) lines_per_page = 1u;

    u32 lines1 = wrap_lines_pass(plain_src, font_widths, max_line_px, 0u, lines_per_page, 0u, 0u, (u8 *)0, 0u);
    if (lines1 <= (u32)lines_per_page) {
        wrap_lines_pass(plain_src, font_widths, max_line_px, 0u, lines_per_page, 0u, (u32)lines_per_page, out_buf, out_cap);
        return 1u;
    }

    u32 lines2 = wrap_lines_pass(plain_src, font_widths, max_line_px, 36u, lines_per_page, 0u, 0u, (u8 *)0, 0u);
    u32 pages = 0u;
    u32 rem_ln = lines2;
    while (rem_ln > 0u) {
        pages++;
        if (rem_ln <= (u32)lines_per_page) break;
        rem_ln -= (u32)lines_per_page;
    }
    if (pages == 0u) pages = 1u;
    if (pages > 9u) pages = 9u;
    u32 eff_page = ((u32)page_idx < pages) ? (u32)page_idx : 0u;
    u32 first_ln = eff_page * (u32)lines_per_page;
    wrap_lines_pass(
        plain_src, font_widths, max_line_px, 36u, lines_per_page,
        first_ln, first_ln + (u32)lines_per_page, out_buf, out_cap
    );
    return (u8)pages;
}

/* Shift Pokédex metric value X right by 6 px so Russian "РОСТ" (~23 px vs English "HT" 12 px)
 * has clean breathing room while max "999.9 кг" (~44 px) stays well inside the info box. */
u8 ext_pokedex_metric_x(u8 orig_x) {
    return (orig_x <= 249u) ? (u8)(orig_x + 6u) : orig_x;
}

#ifndef QUETZAL_HOST_TEST
void ext_pokedex_print_height_q(u16 dm, u8 x, u8 y) {
    u8 buf[16];
    ext_format_metric_value(dm, 0, buf, sizeof(buf));
    DexScreen_PrintInfoText_Q(buf, ext_pokedex_metric_x(x), y);
}

void ext_pokedex_print_weight_q(u16 hg, u8 x, u8 y) {
    u8 buf[16];
    ext_format_metric_value(hg, 1, buf, sizeof(buf));
    DexScreen_PrintInfoText_Q(buf, ext_pokedex_metric_x(x), y);
}

void ext_pokedex_print_height_v(u16 dm, u8 x, u8 y) {
    u8 buf[16];
    ext_format_metric_value(dm, 0, buf, sizeof(buf));
    DexScreen_PrintInfoText_V(buf, ext_pokedex_metric_x(x), y);
}

void ext_pokedex_print_weight_v(u16 hg, u8 x, u8 y) {
    u8 buf[16];
    ext_format_metric_value(hg, 1, buf, sizeof(buf));
    DexScreen_PrintInfoText_V(buf, ext_pokedex_metric_x(x), y);
}

static void format_r_page_ind(u8 *ind, u8 cur_page, u8 total_pages) {
    u8 p = (cur_page < 9u) ? (u8)(cur_page + 1u) : 9u;
    u8 t = (total_pages <= 9u) ? total_pages : 9u;
    ind[0] = 0xCCu; /* 'R' (crisp high-contrast text on white boxes) */
    ind[1] = 0xF0u; /* ':' */
    ind[2] = (u8)(0xA1u + p);
    ind[3] = 0xBAu; /* '/' */
    ind[4] = (u8)(0xA1u + t);
    ind[5] = 0xFFu;
}

static void draw_page_indicator(u8 winId, u32 win_px, u8 y, u8 cur_page, u8 total_pages) {
    u8 ind[6];
    format_r_page_ind(ind, cur_page, total_pages);
    u8 x = (win_px > 34u) ? (u8)(win_px - 32u) : 0u;
    DexStats_PrintText(winId, ind, x, y);
}

static u32 get_window_px(u8 winId) {
    u32 w = (u32)gWindows_base[(u32)winId * 12u + 3u] * 8u;
    return (w >= 48u && w <= 240u) ? w : 136u;
}

static s16 *task_data_ptr(u8 taskId) {
    return (s16 *)(gTasks_base + (u32)taskId * 0x28u + 8u);
}

void ext_pokedex_stats_print_move_desc(u8 taskId) {
    const u8 *dex_mem = *(const u8 *const *)0x0203EAECu;
    u16 move_idx = *(const u16 *)(dex_mem + 0x1048u);
    u16 move_id = ((const u16 *)0x0203EAF8u)[move_idx];
    s16 *td = task_data_ptr(taskId);
    const u8 *raw_desc;
    if (td[5] == 0) {
        const u8 *const *move_descs = (const u8 *const *)0x092EBF98u;
        raw_desc = (move_id > 0u) ? move_descs[move_id - 1u] : (const u8 *)0;
    } else {
        const u8 *contest_moves = (const u8 *)0x0920D07Cu;
        const u8 *const *contest_descs = (const u8 *const *)0x09203110u;
        u8 eff = contest_moves[(u32)move_id * 8u];
        raw_desc = contest_descs[eff];
    }
    if (!raw_desc) {
        td[12] = 0;
        return;
    }

    u8 plain[256];
    ext_expand_dte_to_plain(raw_desc, plain, sizeof(plain));

    u32 win_px = get_window_px(7u);
    s16 move_key = (s16)((move_id & 0x7FFFu) | ((td[5] != 0) ? 0x8000u : 0u));
    u8 cur_page = (td[14] == move_key) ? (u8)((u16)td[12] & 0xFFu) : 0u;
    td[14] = move_key;
    u8 total = ext_wrap_and_slice_page(plain, F0_WIDTH_TABLE, win_px - 10u, 2u, cur_page, gStringVar4, 256u);
    if (cur_page >= total) cur_page = 0u;
    td[12] = (s16)((u16)cur_page | ((u16)total << 8));

    DexStats_PrintText(7u, gStringVar4, 5u, 5u);
    if (total > 1u) {
        draw_page_indicator(7u, win_px, 18u, cur_page, total);
    }
}

void ext_pokedex_stats_print_abilities(u8 taskId) {
    u16 species = *(const u16 *)(*(const u8 *const *)0x0203EAF4u);
    DexStats_PrepSpecies_fn(species);
    const u8 *dex_mem = *(const u8 *const *)0x0203EAECu;
    const u8 *const *ab_descs = (const u8 *const *)0x08540674u;
    s16 *td = task_data_ptr(taskId);
    u32 win_px = get_window_px(9u);
    s16 ab_key = (s16)((species & 0x7FFFu) | ((td[5] != 0) ? 0x8000u : 0u));
    u8 cur_page = (td[15] == ab_key) ? (u8)((u16)td[13] & 0xFFu) : 0u;
    td[15] = ab_key;
    u8 max_pages = 1u;
    u8 plain[192];

    if (td[5] == 0) {
        u16 ab1 = *(const u16 *)(dex_mem + 0x1072u);
        u16 ab2 = *(const u16 *)(dex_mem + 0x1074u);
        int has_two = (ab2 != 0u && ab2 != ab1);
        u8 lpp = has_two ? 1u : 2u;

        DexStats_PrintAbilName(9u, GetAbilityName_fn(ab1), 5u, 3u);
        ext_expand_dte_to_plain(ab_descs[ab1], plain, sizeof(plain));
        u8 p1 = ext_wrap_and_slice_page(plain, F0_WIDTH_TABLE, win_px - 10u, lpp, cur_page, gStringVar4, 192u);
        DexStats_PrintText(9u, gStringVar4, 5u, 0x11u);
        if (p1 > 1u) {
            u8 cp = (cur_page < p1) ? cur_page : 0u;
            draw_page_indicator(9u, win_px, has_two ? 0x11u : 0x1Eu, cp, p1);
        }
        if (p1 > max_pages) max_pages = p1;

        if (has_two) {
            DexStats_PrintAbilName(9u, GetAbilityName_fn(ab2), 5u, 0x21u);
            ext_expand_dte_to_plain(ab_descs[ab2], plain, sizeof(plain));
            u8 p2 = ext_wrap_and_slice_page(plain, F0_WIDTH_TABLE, win_px - 10u, 1u, cur_page, gStringVar4, 192u);
            DexStats_PrintText(9u, gStringVar4, 5u, 0x2Fu);
            if (p2 > 1u) {
                u8 cp = (cur_page < p2) ? cur_page : 0u;
                draw_page_indicator(9u, win_px, 0x2Fu, cp, p2);
            }
            if (p2 > max_pages) max_pages = p2;
        }
    } else {
        u16 abh = *(const u16 *)(dex_mem + 0x1076u);
        DexStats_PrintAbilName(9u, GetAbilityName_fn(abh), 5u, 3u);
        ext_expand_dte_to_plain(ab_descs[abh], plain, sizeof(plain));
        u8 ph = ext_wrap_and_slice_page(plain, F0_WIDTH_TABLE, win_px - 10u, 2u, cur_page, gStringVar4, 192u);
        DexStats_PrintText(9u, gStringVar4, 5u, 0x11u);
        if (ph > 1u) {
            u8 cp = (cur_page < ph) ? cur_page : 0u;
            draw_page_indicator(9u, win_px, 0x1Eu, cp, ph);
        }
        max_pages = ph;
    }

    if (cur_page >= max_pages) cur_page = 0u;
    td[13] = (s16)((u16)cur_page | ((u16)max_pages << 8));
}

void ext_pokedex_stats_task(u8 taskId) {
    s16 *td = task_data_ptr(taskId);
    u16 nk = gMain_newKeys;

    /* Clear cached page state when exiting STATS or switching Pokédex tabs (B / LEFT / RIGHT) */
    if (nk & 0x0032u) {
        td[12] = 0;
        td[13] = 0;
        td[14] = 0;
        td[15] = 0;
        call_orig_pokedex_stats_task(taskId);
        return;
    }

    /* L (0x200) / R (0x100) / SELECT (0x004) scroll overflowing move & ability descriptions */
    if (nk & 0x0304u) {
        u8 m_cur = (u8)((u16)td[12] & 0xFFu);
        u8 m_tot = (u8)(((u16)td[12] >> 8) & 0xFFu);
        u8 a_cur = (u8)((u16)td[13] & 0xFFu);
        u8 a_tot = (u8)(((u16)td[13] >> 8) & 0xFFu);
        int back = (nk & 0x0200u) != 0u;
        int did = 0;

        if (m_tot > 1u) {
            m_cur = back ? (u8)((m_cur == 0u) ? (m_tot - 1u) : (m_cur - 1u))
                         : (u8)((m_cur + 1u < m_tot) ? (m_cur + 1u) : 0u);
            td[12] = (s16)((u16)m_cur | ((u16)m_tot << 8));
            FillWindowPixelBuffer(7u, 0u);
            ext_pokedex_stats_print_move_desc(taskId);
            CopyWindowToVram(7u, 2u);
            did = 1;
        }
        if (a_tot > 1u) {
            a_cur = back ? (u8)((a_cur == 0u) ? (a_tot - 1u) : (a_cur - 1u))
                         : (u8)((a_cur + 1u < a_tot) ? (a_cur + 1u) : 0u);
            td[13] = (s16)((u16)a_cur | ((u16)a_tot << 8));
            FillWindowPixelBuffer(9u, 0u);
            ext_pokedex_stats_print_abilities(taskId);
            CopyWindowToVram(9u, 2u);
            did = 1;
        }
        if (did) {
            PlaySE(5u);
            return;
        }
    }

    call_orig_pokedex_stats_task(taskId);
}

/* ========================= POKÉ MART ITEM DESCRIPTION WRAP & PAGING ========================= */

typedef struct {
    const u8 *cur_desc;
    u8 cur_page;
    u8 total_pages;
    u16 pad;
} BuyMenuScrollState;

#define BUY_MENU_SCROLL ((BuyMenuScrollState *)0x0203FDF0u)

static void buy_menu_render_current_page(void) {
    BuyMenuScrollState *st = BUY_MENU_SCROLL;
    if (!st->cur_desc) return;

    u8 plain[256];
    ext_expand_dte_to_plain(st->cur_desc, plain, sizeof(plain));

    u32 win_px = get_window_px(2u);
    u32 max_px = (win_px > 8u) ? (win_px - 8u) : 104u;
    u8 total = ext_wrap_and_slice_page(plain, F4_WIDTH_TABLE, max_px, 3u, st->cur_page, gStringVar4, 256u);
    if (st->cur_page >= total) st->cur_page = 0u;
    st->total_pages = total;

    FillWindowPixelBuffer(2u, 0u);
    BuyMenuPrint(2u, gStringVar4, 3u, 1u, 0, 0u);
    if (total > 1u) {
        u8 ind[6];
        format_r_page_ind(ind, st->cur_page, total);
        u8 ix = (win_px > 38u) ? (u8)(win_px - 36u) : 0u;
        BuyMenuPrint(2u, ind, ix, 33u, 0, 0u);
    }
    CopyWindowToVram(2u, 2u);
}

void ext_buy_menu_print_desc(const u8 *raw_desc) {
    BuyMenuScrollState *st = BUY_MENU_SCROLL;
    if (st->cur_desc != raw_desc) {
        st->cur_desc = raw_desc;
        st->cur_page = 0u;
    }
    buy_menu_render_current_page();
}

void ext_task_buy_menu(u8 taskId) {
    BuyMenuScrollState *st = BUY_MENU_SCROLL;
    u16 nk = gMain_newKeys;

    /* Reset scroll state when exiting buy menu (B); preserve on A so cancelling quantity keeps paging */
    if (nk & 0x0002u) {
        st->cur_desc = (const u8 *)0;
        st->cur_page = 0u;
        st->total_pages = 0u;
        call_orig_buy_menu_task(taskId);
        return;
    }

    /* L (0x200) / R (0x100) / SELECT (0x004) flip pages on multi-page item descriptions */
    if ((nk & 0x0304u) && st->cur_desc != (const u8 *)0 && st->total_pages > 1u) {
        int back = (nk & 0x0200u) != 0u;
        u8 cur = st->cur_page;
        u8 tot = st->total_pages;
        st->cur_page = back ? (u8)((cur == 0u) ? (tot - 1u) : (cur - 1u))
                            : (u8)((cur + 1u < tot) ? (cur + 1u) : 0u);
        buy_menu_render_current_page();
        PlaySE(5u);
        return;
    }

    call_orig_buy_menu_task(taskId);
}
#endif

/* ========================= POKÉDEX SIZE BANNER & BIRCH PRONOUN PICKER ========================= */

/* Verified 1-byte Russian PCS3 static fragments */
static const u8 kStr_ROST_SP[]    = { 0xCAu, 0xE3u, 0xD7u, 0x94u, 0x00u, 0xFFu }; /* "Рост " */
static const u8 kStr_PO_SRAVN[]   = { 0x00u, 0x93u, 0xE3u, 0x00u, 0xD7u, 0xE4u, 0xD5u, 0x78u, 0x92u, 0xD9u, 0x92u, 0x8Du, 0x9Eu, 0x00u, 0xD7u, 0x00u, 0xFFu }; /* " по сравнению с " */
static const u8 kStr_V_SRAVN[]    = { 0x00u, 0x78u, 0x00u, 0xD7u, 0xE4u, 0xD5u, 0x78u, 0x92u, 0xADu, 0x00u, 0xD7u, 0x00u, 0xFFu }; /* " в сравн. с " */
static const u8 kStr_SRAVN_ROST[] = { 0xBDu, 0xE4u, 0xD5u, 0x78u, 0x92u, 0xD9u, 0x92u, 0x8Du, 0xD9u, 0x00u, 0xE4u, 0xE3u, 0xD7u, 0x94u, 0xD5u, 0x00u, 0xD7u, 0x00u, 0xFFu }; /* "Сравнение роста с " */
static const u8 kStr_SRAVN_S[]    = { 0xBDu, 0xE4u, 0xD5u, 0x78u, 0x92u, 0xD9u, 0x92u, 0x8Du, 0xD9u, 0x00u, 0xD7u, 0x00u, 0xFFu }; /* "Сравнение с " */

static u32 append_pcs3(u8 *dst, u32 pos, u32 max_out, const u8 *src) {
    while (*src != 0xFFu && pos < max_out) {
        dst[pos++] = *src++;
    }
    return pos;
}

static u32 measure_plain_f4_px(const u8 *s) {
    u32 px = 0u;
    while (*s != 0xFFu) {
        u8 b = *s++;
        if (b == 0xF5u || b == 0xF6u) {
            if (*s == 0xFFu) break;
            s++;
            px += 7u;
        } else {
            u8 w = F4_WIDTH_TABLE[b];
            px += (w != 0u) ? (u32)w : 5u;
        }
    }
    return px;
}

static u32 build_size_banner(
    const u8 *p0, const u8 *p1, const u8 *p2, const u8 *p3, u8 *dst, u32 cap
) {
    u32 max_out = cap - 1u;
    u32 pos = 0u;
    if (p0) pos = append_pcs3(dst, pos, max_out, p0);
    if (p1) pos = append_pcs3(dst, pos, max_out, p1);
    if (p2) pos = append_pcs3(dst, pos, max_out, p2);
    if (p3) pos = append_pcs3(dst, pos, max_out, p3);
    dst[pos] = 0xFFu;
    return pos;
}

/* Format Pokédex РАЗМ banner with genitive species & pronoun-aware instrumental player name,
 * gracefully falling back to compact wording if the full line would exceed 232 px. */
u32 ext_pokedex_size_format_buf(
    const u8 *species_name,
    const u8 *player_name,
    u8 pronoun,
    u8 *dst,
    u32 dst_cap
) {
    if (!dst || dst_cap == 0u) return 0u;
    u8 pl_plain[32];
    u8 pl_ins[40];
    if (player_name && player_name[0] != 0xFFu) {
        u32 plen = ext_expand_dte_to_plain(player_name, pl_plain, sizeof(pl_plain));
        u8 dmode = (pronoun == RU_PRONOUN_FEM) ? RU_DECL_MODE_FEM
                 : (pronoun == RU_PRONOUN_INDECL) ? RU_DECL_MODE_INDECL
                 : RU_DECL_MODE_DEFAULT;
        ru_decline_case_with_mode(pl_plain, plen, RU_CASE_INS, dmode, pl_ins, sizeof(pl_ins));
    } else {
        pl_ins[0] = 0xFFu;
    }

    if (!species_name || species_name[0] == 0xFFu) {
        u32 n = build_size_banner(kStr_SRAVN_ROST, pl_ins, (const u8 *)0, (const u8 *)0, dst, dst_cap);
        if (measure_plain_f4_px(dst) > 232u) {
            n = build_size_banner(kStr_SRAVN_S, pl_ins, (const u8 *)0, (const u8 *)0, dst, dst_cap);
        }
        return n;
    }

    u8 sp_plain[32];
    u8 sp_gen[40];
    u32 slen = ext_expand_dte_to_plain(species_name, sp_plain, sizeof(sp_plain));
    ru_decline_case_with_mode(sp_plain, slen, RU_CASE_GEN, RU_DECL_MODE_DEFAULT, sp_gen, sizeof(sp_gen));

    u32 n = build_size_banner(kStr_ROST_SP, sp_gen, kStr_PO_SRAVN, pl_ins, dst, dst_cap);
    if (measure_plain_f4_px(dst) > 232u) {
        n = build_size_banner(kStr_ROST_SP, sp_gen, kStr_V_SRAVN, pl_ins, dst, dst_cap);
        if (measure_plain_f4_px(dst) > 232u) {
            n = build_size_banner(kStr_SRAVN_S, pl_ins, (const u8 *)0, (const u8 *)0, dst, dst_cap);
        }
    }
    return n;
}

#ifndef QUETZAL_HOST_TEST
void ext_pokedex_size_format_q(u8 *buf, const u8 *player_name) {
    u16 species = *(const u16 *)(*(const u8 *const *)0x0203EAF4u);
    const u8 *sp_name = (species > 0u && species < QUETZAL_MAX_SPECIES) ? GetSpeciesName(species) : (const u8 *)0;
    ext_pokedex_size_format_buf(sp_name, player_name, ext_get_player_pronoun(), buf, 64u);
}

void ext_pokedex_size_format_v(u8 *buf) {
    const u8 *sb2 = gSaveBlock2Ptr_val;
    ext_pokedex_size_format_buf((const u8 *)0, sb2, ext_get_player_pronoun(), buf, 64u);
}

/* Birch intro pronoun picker (inserted right after BOY/GIRL @ 0x0802E234 / 0x0802E288).
 * Uses Birch's existing win2 (0x084E3A64: 9x10 tiles, pal=15 @ 0x04E3A9C with pink/blue/purple/gray slots)
 * and unused EWRAM @ 0x0203FD40..0x0203FDDF for the 4 dynamically encoded menu labels + MenuAction table. */
#define Birch_IsTextActive    ((u16 (*)(void))0x082177F9u)
#define Birch_DrawWinFrame    ((void (*)(const void *, u8))0x0803281Du)
#define Birch_PrintMenuTable  ((void (*)(u8, u8, const void *))0x08219D11u)
#define Birch_InitMenuCursor  ((void (*)(u8, u8, u8))0x08219CC9u)
#define Birch_MenuProcessIn   ((s8 (*)(void))0x080324F1u)
#define Birch_ClearStdWin     ((void (*)(u8, u8))0x08032A11u)
#define Birch_LoadPalette     ((void (*)(const void *, u16, u16))0x080F198Du)

typedef struct {
    u8 labels[4][32];
    const u8 *actions[4 * 2]; /* MenuAction[4]: { text, func } */
} BirchPronounRam;

#define BIRCH_PRONOUN_RAM ((BirchPronounRam *)0x0203FD40u)

typedef struct {
    u8 ids[12];
    u8 mode;           /* 0=ПРОЧЕЕ, 1=СМЕНИТЬ, 2=МЕСТОИМЕНИЯ */
    u8 win_menu;
    u8 win_prompt;
    u8 in_skin_picker; /* 1 when Birch gender+long-skin screen was launched from СМЕНИТЬ */
    u16 saved_pal[6];
} ExtOtherState;

#define EXT_OTHER_STATE ((ExtOtherState *)0x0203FC80u)

static const u8 kStr_PROMPT[]  = { 0xBCu, 0x9Bu, 0x76u, 0xD9u, 0xE4u, 0x8Du, 0x00u, 0x91u, 0xD9u, 0xD7u, 0x94u, 0xE3u, 0x8Du, 0x91u, 0xD9u, 0x92u, 0x8Du, 0x9Fu, 0xF0u, 0xFFu }; /* "Выбери местоимения:" */
static const u8 kStr_ON_EGO[]  = { 0x00u, 0xC9u, 0x92u, 0xBAu, 0xD9u, 0x88u, 0xE3u, 0xFFu }; /* " Он/его" */
static const u8 kStr_ONA_EE[]  = { 0x00u, 0xC9u, 0x92u, 0xD5u, 0xBAu, 0xD9u, 0x8Au, 0xFFu }; /* " Она/её" */
static const u8 kStr_ONI_IH[]  = { 0x00u, 0xC9u, 0x92u, 0x8Du, 0xBAu, 0x8Du, 0xECu, 0xFFu }; /* " Они/их" */
static const u8 kStr_IMENNOE[] = { 0x00u, 0x64u, 0x91u, 0xD9u, 0x92u, 0x92u, 0xE3u, 0xD9u, 0xFFu }; /* " Именное" */

static void build_pronoun_label(u8 *dst, u8 fg_col, u8 sh_col, u16 sym_u16, const u8 *text) {
    u32 p = 0u;
    dst[p++] = 0xFCu; dst[p++] = 0x01u; dst[p++] = fg_col;
    dst[p++] = 0xFCu; dst[p++] = 0x03u; dst[p++] = sh_col;
    if (sym_u16 >= 0x300u) {
        dst[p++] = 0xF6u; dst[p++] = (u8)(sym_u16 & 0xFFu);
    } else if (sym_u16 >= 0x200u) {
        dst[p++] = 0xF5u; dst[p++] = (u8)(sym_u16 & 0xFFu);
    } else {
        dst[p++] = (u8)(sym_u16 & 0xFFu);
    }
    dst[p++] = 0xFCu; dst[p++] = 0x01u; dst[p++] = 0x02u; /* restore dark text */
    dst[p++] = 0xFCu; dst[p++] = 0x03u; dst[p++] = 0x03u; /* restore light shadow */
    p = append_pcs3(dst, p, 31u, text);
    dst[p] = 0xFFu;
}

void ext_birch_pronoun_input(u8 taskId) {
    s8 res = Birch_MenuProcessIn();
    if (res >= 0 && res <= 3) {
        PlaySE(5u);
        u8 *sb2 = *(u8 **)0x030055C0u;
        sb2[SAVEBLOCK2_PRONOUN_OFF] = (u8)(res + 1);
        Birch_ClearStdWin(2u, 1u);
        Birch_ClearStdWin(0u, 1u);
        u32 next_fn = (sb2[SAVEBLOCK2_GENDER_OFF] == 0u) ? 0x0802E291u : 0x0802E4EDu;
        *(u32 *)(gTasks_base + (u32)taskId * 0x28u) = next_fn;
    }
}

static __attribute__((noinline)) void init_pronoun_ram(void) {
    BirchPronounRam *ram = BIRCH_PRONOUN_RAM;
    const ExtHeader *hdr = EXT_HDR;
    build_pronoun_label(ram->labels[0], 8u,  9u,  0x00B5u,                  kStr_ON_EGO);  /* ♂ blue */
    build_pronoun_label(ram->labels[1], 10u, 11u, 0x00B6u,                  kStr_ONA_EE);  /* ♀ pink */
    build_pronoun_label(ram->labels[2], 12u, 13u, hdr->glyph_u16_intersex,  kStr_ONI_IH);  /* ⚥ purple */
    build_pronoun_label(ram->labels[3], 14u, 15u, hdr->glyph_u16_nonbinary, kStr_IMENNOE); /* 🜬 gray */
    for (u32 i = 0u; i < 4u; i++) {
        ram->actions[i * 2u]      = ram->labels[i];
        ram->actions[i * 2u + 1u] = (const u8 *)0;
    }
}

void ext_birch_pronoun_init(u8 taskId) {
    if (Birch_IsTextActive() != 0u) return;

    /* When launched from ПРОЧЕЕ -> СМЕНИТЬ -> ПОЛ ПЕРСОНАЖА, skip pronouns & go straight to long skin list */
    if (EXT_OTHER_STATE->in_skin_picker != 0u) {
        Birch_ClearStdWin(0u, 1u);
        const u8 *sb2 = gSaveBlock2Ptr_val;
        u32 next_fn = (sb2 && sb2[SAVEBLOCK2_GENDER_OFF] == 0u) ? 0x0802E291u : 0x0802E4EDu;
        *(u32 *)(gTasks_base + (u32)taskId * 0x28u) = next_fn;
        return;
    }

    /* Load patched pink (♀), purple (⚥), gray (🜬) slots 10..15 from 0x084E3A9C+20 into BG PAL 15 */
    Birch_LoadPalette((const void *)0x084E3AB0u, 0xFAu, 12u);

    init_pronoun_ram();
    BirchPronounRam *ram = BIRCH_PRONOUN_RAM;

    /* Framed prompt in Birch's bottom dialog window (win0 @ 0x084E3A54) */
    Birch_DrawWinFrame((const void *)0x084E3A54u, 0xF3u);
    FillWindowPixelBuffer(0u, 0x11u);
    AddTextPrinterParameterized(0u, 1u, kStr_PROMPT, 0u, 1u, 0u, (void *)0);
    PutWindowTilemap(0u);
    CopyWindowToVram(0u, 3u);

    /* 4-option pronoun menu in Birch's win2 (left=3, top=2, w=9, h=10, pal=15) */
    const u8 *sb2 = gSaveBlock2Ptr_val;
    u8 init_pos = (sb2 && sb2[SAVEBLOCK2_GENDER_OFF] == 1u) ? 1u : 0u;
    Birch_DrawWinFrame((const void *)0x084E3A64u, 0xF3u);
    FillWindowPixelBuffer(2u, 0x11u);
    Birch_PrintMenuTable(2u, 4u, ram->actions);
    Birch_InitMenuCursor(2u, 4u, init_pos);
    PutWindowTilemap(2u);
    CopyWindowToVram(2u, 3u);

    *(u32 *)(gTasks_base + (u32)taskId * 0x28u) = ((u32)&ext_birch_pronoun_input) | 1u;
}

/* ========================= START MENU "ПРОЧЕЕ" -> "СМЕНИТЬ" ========================= */

extern u8 call_orig_other_menu_task(void);

#define Other_CheckUnkA       ((u8 (*)(void))0x082B504Du)
#define Other_CheckUnkB       ((u8 (*)(void))0x082A1249u)
#define Other_SyncUnk         ((void (*)(void))0x082B6EA5u)
#define Other_HasTeleport     ((u8 (*)(void))0x08262DF1u)
#define Other_HasTravelOrNew  ((u16 (*)(u8))0x082B6351u)
#define Other_GetCheatsMode   ((u8 (*)(void))0x082644FDu)
#define Other_HasAbandon      ((u8 (*)(void))0x082B5551u)
#define Other_HasDelete       ((u8 (*)(void))0x082B5351u)
#define Other_MultichoiceDraw ((void (*)(u8, u8, u16, u8, u8, const void *, u32))0x08155409u)
#define Other_ClearWin        ((void (*)(u8, u8))0x08217A09u)
#define Other_AddWindow       ((u8 (*)(const void *))0x08003441u)
#define Other_RemoveWindow    ((void (*)(u8))0x08003635u)
#define Other_DrawStdFrame    ((void (*)(u8, u8))0x08217E29u)
#define Other_FreezeObjs      ((void (*)(void))0x080DB619u)
#define Other_UnfreezeObjs    ((void (*)(void))0x080DB729u)
#define Other_LockControls    ((void (*)(void))0x080DE29Du)
#define Other_UnlockControls  ((void (*)(void))0x080DE2A9u)
#define Other_SetMainCB2      ((void (*)(void *))0x0800055Du)
#define Other_DoNamingScreen  ((void (*)(u8, u8 *, u16, u16, u32, void *))0x081583B9u)
#define Birch_SetupScreen     ((void (*)(void))0x0803187Du)
#define Birch_PrepWin0        ((void (*)(u8))0x08032A49u)
#define FreeAllWindowBuffers  ((void (*)(void))0x080036C5u)
#define Birch_ResetPicSprites ((void (*)(void))0x0820C6ADu)
#define DestroyTask           ((void (*)(u8))0x080FAEBDu)
#define CB2_RetField_Pre      ((void (*)(void))0x080C3AC9u)
#define CB2_RetField_Post     ((void (*)(void))0x080C2EB5u)
#define FieldCB_ReturnToField ((void (*)(void))0x081029C5u)
#define GetPlayerGfxId        ((u16 (*)(u8, u8))0x080CC8C5u)
#define RemapPlayerGfx        ((u16 (*)(u16))0x082A0AADu)
#define ObjEvent_SetGfxId     ((void (*)(u8 *, u16))0x08261691u)
#define gFieldCallback_ptr    (*(volatile u32 *)0x030055E8u)
#define gPlayerAvatar_ptr     ((u8 *)0x02039070u)
#define gObjectEvents_ptr     ((u8 *)0x02038D10u)
#define gPalFadeActive        (*(const volatile u8 *)(0x02039ABCu + 7u))

#define sOtherMenuIds         ((u8 *)0x03001270u)
#define sOtherMenuCount       (*(u8 *)0x03001278u)
#define sOtherSubmenuState    (*(u8 *)0x0300127Fu)
#define sOtherMenuFlag85      (*(u8 *)0x03001285u)
#define gSpecialVar_Result    (*(volatile u16 *)0x020390CCu)
#define gPlttUnfaded_Pal15_10 ((const u16 *)0x020393F0u)
/* Read original BuildOtherMenu literal pool so 2-pass repointed Russian strings are always used! */
#define OTHER_STR_PTR(pool_addr) (*(const u8 *const *)(pool_addr))
#define OTHER_STR_TELEPORT    OTHER_STR_PTR(0x0815707Cu)
#define OTHER_STR_TRAVEL      OTHER_STR_PTR(0x08157084u)
#define OTHER_STR_PC          OTHER_STR_PTR(0x08157088u)
#define OTHER_STR_EGGS        OTHER_STR_PTR(0x0815708Cu)
#define OTHER_STR_STATS       OTHER_STR_PTR(0x08157090u)
#define OTHER_STR_CHEATS      OTHER_STR_PTR(0x08157094u)
#define OTHER_STR_NEWREG      OTHER_STR_PTR(0x08157098u)
#define OTHER_STR_ABANDON     OTHER_STR_PTR(0x0815709Cu)
#define OTHER_STR_DELETE      OTHER_STR_PTR(0x081570A0u)
#define OTHER_STR_CANCEL      OTHER_STR_PTR(0x081570A4u)

#define OTHER_ID_CANCEL       9u
#define OTHER_ID_CHANGE       10u

typedef struct {
    u8 bg;
    u8 left;
    u8 top;
    u8 width;
    u8 height;
    u8 pal;
    u16 baseBlock;
} SimpleWinTmpl;

static const u8 kStr_SMENIT[]      = { 0xBDu, 0xC7u, 0xBFu, 0xC2u, 0x64u, 0xCEu, 0x72u, 0xFFu }; /* "СМЕНИТЬ" */
static const u8 kStr_MESTOIM[]     = { 0xC7u, 0xBFu, 0xBDu, 0xCEu, 0xC9u, 0x64u, 0xC7u, 0xBFu, 0xC2u, 0x64u, 0x75u, 0xFFu }; /* "МЕСТОИМЕНИЯ" */
static const u8 kStr_POL[]         = { 0x67u, 0xC9u, 0x66u, 0x00u, 0x67u, 0xBFu, 0xCAu, 0xBDu, 0xC9u, 0xC2u, 0xBBu, 0x62u, 0xBBu, 0xFFu }; /* "ПОЛ ПЕРСОНАЖА" */
static const u8 kStr_NIK[]         = { 0xC2u, 0x64u, 0xC5u, 0xC2u, 0xBFu, 0x65u, 0xC7u, 0xFFu }; /* "НИКНЕЙМ" */
static const u8 kStr_BOY_OR_GIRL[] = { 0xC7u, 0xD5u, 0x90u, 0x9Cu, 0x97u, 0x8Du, 0x8Fu, 0x00u, 0x8Du, 0x90u, 0x8Du, 0x00u, 0x89u, 0xD9u, 0x78u, 0xE3u, 0x97u, 0x8Fu, 0xD5u, 0xACu, 0xFFu }; /* "Мальчик или девочка?" */

static void open_change_submenu(void) {
    const u8 *actions[8];
    Other_FreezeObjs();
    Other_LockControls();
    actions[0] = kStr_MESTOIM; actions[1] = (const u8 *)0;
    actions[2] = kStr_POL;     actions[3] = (const u8 *)0;
    actions[4] = kStr_NIK;     actions[5] = (const u8 *)0;
    actions[6] = OTHER_STR_CANCEL;
    actions[7] = (const u8 *)0;
    Other_MultichoiceDraw(0u, 0u, 0u, 0u, 0u, actions, 4u);
    gSpecialVar_Result = 4u;
    sOtherMenuCount = 4u;
    EXT_OTHER_STATE->mode = 1u;
}

static void open_other_picker(u8 count, u8 win_h, u8 init_pos, const u8 *prompt) {
    ExtOtherState *st = EXT_OTHER_STATE;
    BirchPronounRam *ram = BIRCH_PRONOUN_RAM;
    for (u32 i = 0u; i < 6u; i++) st->saved_pal[i] = gPlttUnfaded_Pal15_10[i];
    Birch_LoadPalette((const void *)0x084E3AB0u, 0xFAu, 12u);

    SimpleWinTmpl wt_m = { 0u, 2u, 2u, 11u, win_h, 15u, 0x0080u };
    SimpleWinTmpl wt_p = { 0u, 2u, 15u, 26u, 4u, 15u, 0x0194u };
    u8 wm = Other_AddWindow(&wt_m);
    u8 wp = Other_AddWindow(&wt_p);
    st->win_menu = wm;
    st->win_prompt = wp;

    Other_DrawStdFrame(wp, 0u);
    FillWindowPixelBuffer(wp, 0x11u);
    AddTextPrinterParameterized(wp, 1u, prompt, 0u, 1u, 0u, (void *)0);
    PutWindowTilemap(wp);
    CopyWindowToVram(wp, 3u);

    Other_DrawStdFrame(wm, 0u);
    FillWindowPixelBuffer(wm, 0x11u);
    Birch_PrintMenuTable(wm, count, ram->actions);
    Birch_InitMenuCursor(wm, count, init_pos);
    PutWindowTilemap(wm);
    CopyWindowToVram(wm, 3u);
}

static void close_other_picker(void) {
    ExtOtherState *st = EXT_OTHER_STATE;
    Birch_LoadPalette(st->saved_pal, 0xFAu, 12u);
    Other_ClearWin(st->win_menu, 1u);
    Other_RemoveWindow(st->win_menu);
    Other_ClearWin(st->win_prompt, 1u);
    Other_RemoveWindow(st->win_prompt);
}

static void open_pronoun_picker(void) {
    Other_FreezeObjs();
    Other_LockControls();
    init_pronoun_ram();
    open_other_picker(4u, 8u, ext_get_player_pronoun(), kStr_PROMPT);
    EXT_OTHER_STATE->mode = 2u;
}

static void ext_field_cb_refresh_player(void) {
    const u8 *sb2 = gSaveBlock2Ptr_val;
    if (sb2) {
        u8 new_g = sb2[SAVEBLOCK2_GENDER_OFF];
        u8 *pav = gPlayerAvatar_ptr;
        pav[7] = new_g;
        u8 flags = pav[0];
        u8 state = 0u;
        if (flags & 0x02u)      state = 1u;
        else if (flags & 0x04u) state = 2u;
        else if (flags & 0x08u) state = 3u;
        else if (flags & 0x10u) state = 4u;
        u16 gfx = GetPlayerGfxId(state, new_g);
        if ((sb2[0x2C7u] & 0x40u) == 0u) {
            gfx = RemapPlayerGfx(gfx);
        }
        u8 obj_id = (u8)(pav[5] & 0x7Fu);
        ObjEvent_SetGfxId(gObjectEvents_ptr + (u32)obj_id * 0x24u, gfx);
    }
    FieldCB_ReturnToField();
}

static void ext_cb2_return_to_field_refresh(void) {
    CB2_RetField_Pre();
    gFieldCallback_ptr = ((u32)&ext_field_cb_refresh_player) | 1u;
    CB2_RetField_Post();
}

static void ext_skin_picker_gender_init(u8 taskId) {
    if ((gPalFadeActive & 0x80u) != 0u) return;
    Birch_LoadPalette((const void *)0x084E3AB0u, 0xFAu, 12u);
    Birch_DrawWinFrame((const void *)0x084E3A54u, 0xF3u);
    FillWindowPixelBuffer(0u, 0x11u);
    AddTextPrinterParameterized(0u, 1u, kStr_BOY_OR_GIRL, 0u, 1u, 0u, (void *)0);
    PutWindowTilemap(0u);
    CopyWindowToVram(0u, 3u);
    *(u32 *)(gTasks_base + (u32)taskId * 0x28u) = 0x0802E181u;
}

static void ext_skin_picker_start(void) {
    EXT_OTHER_STATE->in_skin_picker = 1u;
    EXT_OTHER_STATE->mode = 0u;
    FreeAllWindowBuffers();
    Birch_SetupScreen();
    for (u32 t = 0u; t < 16u; t++) {
        u32 *fn = (u32 *)(gTasks_base + t * 0x28u);
        if (*fn == 0x08032D4Du) {
            *fn = ((u32)&ext_skin_picker_gender_init) | 1u;
            break;
        }
    }
}

void ext_birch_after_skins(u8 taskId) {
    if (EXT_OTHER_STATE->in_skin_picker != 0u) {
        EXT_OTHER_STATE->in_skin_picker = 0u;
        Birch_ClearStdWin(0u, 1u);
        Birch_ClearStdWin(1u, 1u);
        FreeAllWindowBuffers();
        Birch_ResetPicSprites();
        DestroyTask(taskId);
        Other_SetMainCB2((void *)(((u32)&ext_cb2_return_to_field_refresh) | 1u));
        return;
    }
    Birch_PrepWin0(0u);
    *(u32 *)(gTasks_base + (u32)taskId * 0x28u) = 0x08031381u;
}

static void push_other_item(const u8 **actions, u8 *cnt, const u8 *txt, u8 id) {
    u8 c = *cnt;
    actions[(u32)c * 2u]      = txt;
    actions[(u32)c * 2u + 1u] = (const u8 *)0;
    EXT_OTHER_STATE->ids[c]   = id;
    if (c < 8u) sOtherMenuIds[c] = id;
    *cnt = (u8)(c + 1u);
}

void ext_other_menu_build(void) {
    const u8 *actions[24];
    u8 cnt = 0u;
    Other_FreezeObjs();
    Other_LockControls();
    sOtherMenuFlag85 = 0u;
    sOtherSubmenuState = 0u;
    sOtherMenuCount = 0u;
    EXT_OTHER_STATE->mode = 0u;
    EXT_OTHER_STATE->in_skin_picker = 0u;

    if (Other_CheckUnkA() != Other_CheckUnkB()) {
        Other_SyncUnk();
    }
    if (Other_HasTeleport() != 0u) {
        push_other_item(actions, &cnt, OTHER_STR_TELEPORT, 0u);
    }
    if (Other_HasTravelOrNew(0u) != 0u) {
        push_other_item(actions, &cnt, OTHER_STR_TRAVEL, 8u);
    }
    push_other_item(actions, &cnt, OTHER_STR_PC, 1u);
    push_other_item(actions, &cnt, OTHER_STR_EGGS, 2u);
    push_other_item(actions, &cnt, OTHER_STR_STATS, 3u);
    if (Other_GetCheatsMode() == 1u) {
        push_other_item(actions, &cnt, OTHER_STR_CHEATS, 4u);
    }
    if (Other_HasTravelOrNew(1u) != 0u) {
        push_other_item(actions, &cnt, OTHER_STR_NEWREG, 5u);
    }
    if (Other_HasAbandon() != 0u) {
        push_other_item(actions, &cnt, OTHER_STR_ABANDON, 6u);
    }
    if (Other_HasDelete() != 0u) {
        push_other_item(actions, &cnt, OTHER_STR_DELETE, 7u);
    }
    push_other_item(actions, &cnt, kStr_SMENIT, OTHER_ID_CHANGE);
    push_other_item(actions, &cnt, OTHER_STR_CANCEL, OTHER_ID_CANCEL);

    Other_MultichoiceDraw(0u, 0u, 0u, 0u, 0u, actions, (u32)cnt);
    gSpecialVar_Result = cnt;
    sOtherMenuCount = cnt;
}

u32 ext_sync_player_ot_names(const u8 *sb2, u8 *party, u8 *sb1);

void ext_other_rename_done(void) {
    const u8 *sb2 = *(const u8 *const *)0x030055C0u;
    u8 *sb1 = *(u8 *const *)0x030055BCu;
    ext_sync_player_ot_names(sb2, (u8 *)0x020235CCu, sb1);
    ((void (*)(void))0x080C30E5u)();
}

u8 ext_other_menu_task(void) {
    ExtOtherState *st = EXT_OTHER_STATE;
    u8 mode = st->mode;

    if (mode == 0u) {
        if (sOtherSubmenuState == 0u && sOtherMenuFlag85 == 0u) {
            u16 res = gSpecialVar_Result;
            u8 cnt = sOtherMenuCount;
            if (res == cnt) return 0u;
            if (res < cnt) {
                u8 id = st->ids[res];
                if (id == OTHER_ID_CHANGE) {
                    Other_ClearWin(0u, 0u);
                    open_change_submenu();
                    return 0u;
                }
                if (id == OTHER_ID_CANCEL) {
                    Other_ClearWin(0u, 0u);
                    Other_UnfreezeObjs();
                    Other_UnlockControls();
                    return 1u;
                }
            }
        }
        return call_orig_other_menu_task();
    }

    if (mode == 1u) {
        Other_LockControls();
        u16 res = gSpecialVar_Result;
        if (res == 4u) return 0u;
        Other_FreezeObjs();
        Other_LockControls();
        Other_ClearWin(0u, 0u);
        if (res == 0u) {
            open_pronoun_picker();
            return 0u;
        }
        if (res == 1u) {
            ext_skin_picker_start();
            return 1u;
        }
        if (res == 2u) {
            u8 *sb2 = *(u8 **)0x030055C0u;
            st->mode = 0u;
            st->in_skin_picker = 0u;
            Other_DoNamingScreen(0u, sb2, sb2 ? sb2[SAVEBLOCK2_GENDER_OFF] : 0u, 0u, 0u, (void *)ext_other_rename_done);
            return 1u;
        }
        ext_other_menu_build();
        return 0u;
    }

    Other_LockControls();
    s8 pick = Birch_MenuProcessIn();
    if (pick == -2) return 0u;
    PlaySE(5u);
    close_other_picker();
    if (pick >= 0 && pick <= 3) {
        u8 *sb2 = *(u8 **)0x030055C0u;
        if (sb2) sb2[SAVEBLOCK2_PRONOUN_OFF] = (u8)(pick + 1);
    }
    open_change_submenu();
    return 0u;
}

u8 ext_summary_wrap(u8 *dst, const u8 *src, u8 fontId, u16 maxPx) {
    if (!dst) return 1u;
    if (!src || src[0] == 0xFFu) {
        dst[0] = 0xFFu;
        return 1u;
    }
    u8 *plain = BATTLE_RAW_TMP;
    ext_expand_dte_to_plain(src, plain, 512u);
    const u8 *widths = (fontId == 11u) ? (const u8 *)0x09335FD0u
                     : (fontId == 1u)  ? F4_WIDTH_TABLE
                                       : F0_WIDTH_TABLE;
    u32 lines = wrap_lines_pass(plain, widths, (u32)maxPx, 0u, 99u, 0u, 99u, dst, 512u);
    return (lines > 0u) ? (u8)lines : 1u;
}

/* ========================= POKÉDEX INFO & FIRST-CAPTURE WRAP + PAGING ========================= */

#define FillWindowPixelRect ((void (*)(u8, u8, u16, u16, u16, u16))0x08003C25u)

extern void call_orig_dex_info_browse_q(u8 taskId);
extern void call_orig_dex_info_firstcap_q(u8 taskId);
extern void call_orig_dex_info_browse_v(u8 taskId);
extern void call_orig_dex_info_firstcap_v(u8 taskId);

typedef struct {
    const u8 *raw_desc;
    u8 cur_page;
    u8 total_pages;
    u8 is_vanilla;
    u8 pad;
} DexInfoScrollState;

#define DEX_INFO_SCROLL ((DexInfoScrollState *)0x0203FCC0u)

static void dex_info_render_desc(void) {
    DexInfoScrollState *st = DEX_INFO_SCROLL;
    const u8 *raw = st->raw_desc;
    if (!raw || raw[0] == 0xFFu) {
        st->total_pages = 1u;
        return;
    }
    u8 plain[320];
    ext_expand_dte_to_plain(raw, plain, sizeof(plain));
    u8 total = ext_wrap_and_slice_page(plain, F4_WIDTH_TABLE, 212u, 4u, st->cur_page, gStringVar4, 256u);
    if (st->cur_page >= total) st->cur_page = 0u;
    st->total_pages = total;

    u8 y0 = st->is_vanilla ? 95u : 93u;
    if (st->is_vanilla) {
        DexScreen_PrintInfoText_V(gStringVar4, 14u, y0);
    } else {
        DexScreen_PrintInfoText_Q(gStringVar4, 14u, y0);
    }
    if (total > 1u) {
        u8 ind[6];
        format_r_page_ind(ind, st->cur_page, total);
        u8 iy = (u8)(y0 + 48u);
        if (st->is_vanilla) {
            DexScreen_PrintInfoText_V(ind, 192u, iy);
        } else {
            DexScreen_PrintInfoText_Q(ind, 192u, iy);
        }
    }
}

void ext_dex_info_print_desc(const u8 *raw_desc, u8 is_vanilla) {
    DexInfoScrollState *st = DEX_INFO_SCROLL;
    st->raw_desc = raw_desc;
    st->cur_page = 0u;
    st->total_pages = 1u;
    st->is_vanilla = is_vanilla;
    dex_info_render_desc();
}

static int dex_info_try_scroll(void) {
    DexInfoScrollState *st = DEX_INFO_SCROLL;
    if ((gPalFadeActive & 0x80u) != 0u) return 0;
    u16 nk = gMain_newKeys;
    if (st->total_pages > 1u && (nk & 0x0304u)) {
        u8 tot = st->total_pages;
        if (nk & 0x0200u) {
            st->cur_page = (st->cur_page == 0u) ? (u8)(tot - 1u) : (u8)(st->cur_page - 1u);
        } else {
            st->cur_page = (st->cur_page + 1u < tot) ? (u8)(st->cur_page + 1u) : 0u;
        }
        FillWindowPixelRect(0u, 0u, 8u, 93u, 224u, 64u);
        dex_info_render_desc();
        CopyWindowToVram(0u, 2u);
        PlaySE(5u);
        return 1;
    }
    return 0;
}

void ext_dex_info_browse_q(u8 taskId) {
    if (dex_info_try_scroll()) return;
    call_orig_dex_info_browse_q(taskId);
}

void ext_dex_info_firstcap_q(u8 taskId) {
    if (dex_info_try_scroll()) return;
    call_orig_dex_info_firstcap_q(taskId);
}

void ext_dex_info_browse_v(u8 taskId) {
    if (dex_info_try_scroll()) return;
    call_orig_dex_info_browse_v(taskId);
}

void ext_dex_info_firstcap_v(u8 taskId) {
    if (dex_info_try_scroll()) return;
    call_orig_dex_info_firstcap_v(taskId);
}
#endif

/* ========================= PC STORAGE SELL / SELL ALL PAYOUT DISPLAY ========================= */

static __attribute__((noinline)) u32 pc_sell_copy_str(u8 *dst, u32 pos, u32 max_out, const u8 *src) {
    if (!src) return pos;
    while (*src != 0xFFu && pos < max_out) {
        dst[pos++] = *src++;
    }
    return pos;
}

static __attribute__((noinline)) u32 pc_sell_u32_to_pcs3(u8 *num, u32 val) {
    static const u32 p10[9] = {
        100000000u, 10000000u, 1000000u, 100000u, 10000u, 1000u, 100u, 10u, 1u
    };
    u32 n = 0u;
    int started = 0;
    for (u32 i = 0u; i < 9u; i++) {
        u32 d = p10[i];
        u32 q = 0u;
        while (val >= d) {
            val -= d;
            q++;
        }
        if (q != 0u || started || i == 8u) {
            started = 1;
            num[n++] = (u8)(0xA1u + q);
        }
    }
    num[n] = 0xFFu;
    return n;
}

static __attribute__((noinline)) u32 pc_sell_append_payout(u8 *dst, u32 pos, u32 max_out, const u8 *num, int parens) {
    static const u8 OPEN[2][5] = {
        { 0xF0u, 0x00u, 0x2Eu, 0xB7u, 0xFFu }, /* ": +¥" */
        { 0x00u, 0x5Cu, 0x2Eu, 0xB7u, 0xFFu }, /* " (+¥" */
    };
    pos = pc_sell_copy_str(dst, pos, max_out, OPEN[parens ? 1 : 0]);
    pos = pc_sell_copy_str(dst, pos, max_out, num);
    if (parens && pos < max_out) dst[pos++] = 0x5Du; /* ')' */
    return pos;
}

/* Format dynamic PC Storage sell prompts (text_id 9/10) and actual payout results (11/12).
 * Fits PC winId=1 (18 tiles = 144 px, single line in F4_NORM_DLG). Returns byte count (excl. 0xFF),
 * or 0 if text_id is not a sell message. */
u32 ext_format_pc_sell_msg(
    u8 text_id,
    u8 is_egg_box,
    const u8 *mon_name,
    u32 earned,
    u8 *dst,
    u32 dst_cap
) {
    /* Exact PCS3 literals verified against F4_WIDTH_TABLE (all <= 144 px) */
    static const u8 PFX_SELL[] = { 0x67u, 0xE4u, 0xE3u, 0x89u, 0xD5u, 0x94u, 0x9Cu, 0x00u, 0xFFu }; /* "Продать " */
    static const u8 T_MON[]    = { 0x8Cu, 0xD5u, 0x00u, 0xB7u, 0xA6u, 0xA1u, 0xA1u, 0xACu, 0xFFu }; /* "за ¥500?" */
    static const u8 T_EGG[]    = { 0x9Fu, 0x8Eu, 0x96u, 0xE3u, 0x00u, 0x8Cu, 0xD5u, 0x00u, 0xB7u, 0xA6u, 0xA1u, 0xA1u, 0xA1u, 0xACu, 0xFFu }; /* "яйцо за ¥5000?" */
    static const u8 T_ALL[]    = { 0x78u, 0xD7u, 0xD9u, 0xECu, 0x00u, 0x93u, 0xE3u, 0x00u, 0xB7u, 0xA6u, 0xA1u, 0xA1u, 0xACu, 0xFFu }; /* "всех по ¥500?" */
    static const u8 T_ALLEGG[] = { 0x78u, 0xD7u, 0xD9u, 0x00u, 0x93u, 0xE3u, 0x00u, 0xB7u, 0xA6u, 0xA1u, 0xA1u, 0xA1u, 0xACu, 0xFFu }; /* "все по ¥5000?" */
    static const u8 SFX_SOLD[] = { 0x00u, 0x93u, 0xE4u, 0xE3u, 0x89u, 0xD5u, 0x92u, 0xFFu }; /* " продан" */
    static const u8 W_EGG[]    = { 0x75u, 0x8Eu, 0x96u, 0xE3u, 0xFFu }; /* "Яйцо" */
    static const u8 W_ALL[]    = { 0xBCu, 0xD7u, 0xD9u, 0xFFu }; /* "Все" */
    static const u8 W_EGGS[]   = { 0x75u, 0x8Eu, 0x96u, 0xD5u, 0xFFu }; /* "Яйца" */
    static const u8 W_ALLMON[] = { 0xBCu, 0xD7u, 0xD9u, 0x00u, 0x93u, 0xE3u, 0x8Fu, 0xD9u, 0x91u, 0xE3u, 0x92u, 0x9Bu, 0xFFu }; /* "Все покемоны" */
    static const u8 W_ALLEGG[] = { 0xBCu, 0xD7u, 0xD9u, 0x00u, 0x9Fu, 0x8Eu, 0x96u, 0xD5u, 0xFFu }; /* "Все яйца" */
    static const u8 FALLBACK[] = { 0x67u, 0xE3u, 0x8Fu, 0xD9u, 0x91u, 0xE3u, 0x92u, 0xFFu }; /* "Покемон" */

    if (!dst || dst_cap == 0u || text_id < 9u || text_id > 12u) return 0u;

    u32 max_out = dst_cap - 1u;
    u32 pos = 0u;
    u8 num[12];
    u32 nlen = (earned > 0u) ? pc_sell_u32_to_pcs3(num, earned) : 0u;

    int append_mode = -1; /* -1 = none, 0 = compact ": +¥", 1 = " (+¥)", 2 = "." */
    if (text_id <= 10u) {
        pos = pc_sell_copy_str(dst, pos, max_out, PFX_SELL);
        pos = pc_sell_copy_str(dst, pos, max_out, (text_id == 9u) ? (is_egg_box ? T_EGG : T_MON) : (is_egg_box ? T_ALLEGG : T_ALL));
    } else if (text_id == 11u) {
        const u8 *head = is_egg_box ? W_EGG : ((mon_name && mon_name[0] != 0xFFu) ? mon_name : FALLBACK);
        pos = pc_sell_copy_str(dst, pos, max_out, head);
        if (is_egg_box) {
            pos = pc_sell_copy_str(dst, pos, max_out, SFX_SOLD);
            if (pos < max_out) dst[pos++] = 0xE3u; /* 'о' */
            append_mode = (nlen > 0u) ? 1 : 2;
        } else if (nlen == 0u) {
            pos = pc_sell_copy_str(dst, pos, max_out, SFX_SOLD);
            append_mode = 2;
        } else {
            u32 name_px = 0u;
            for (const u8 *p = head; *p != 0xFFu; ) {
                if (*p == 0xF5u || *p == 0xF6u) { if (p[1] == 0xFFu) break; name_px += 6u; p += 2; }
                else { name_px += glyph_px_w(F4_WIDTH_TABLE, *p++); }
            }
            append_mode = (name_px + 60u + nlen * 6u <= 144u) ? 1 : 0;
            if (append_mode == 1) pos = pc_sell_copy_str(dst, pos, max_out, SFX_SOLD);
        }
    } else {
        pos = pc_sell_copy_str(dst, pos, max_out, (nlen == 0u) ? (is_egg_box ? W_ALLEGG : W_ALLMON) : (is_egg_box ? W_EGGS : W_ALL));
        pos = pc_sell_copy_str(dst, pos, max_out, SFX_SOLD);
        if (pos < max_out) dst[pos++] = 0x9Bu; /* 'ы' */
        append_mode = (nlen > 0u) ? 1 : 2;
    }

    if (append_mode == 2) {
        if (pos < max_out) dst[pos++] = 0xADu;
    } else if (append_mode >= 0) {
        pos = pc_sell_append_payout(dst, pos, max_out, num, append_mode);
    }

    dst[pos] = 0xFFu;
    return pos;
}

static u32 read_u32_le(const u8 *p) {
    return (u32)p[0] | ((u32)p[1] << 8) | ((u32)p[2] << 16) | ((u32)p[3] << 24);
}

static __attribute__((noinline)) u32 sync_mon_array_ot(
    u8 *base, u32 count, u32 stride, u32 player_otid, const u8 *new_name
) {
    u32 updated = 0u;
    for (u32 i = 0u; i < count; i++) {
        u8 *m = base + i * stride;
        u16 species = (u16)m[40] | ((u16)m[41] << 8);
        if (species == 0u) continue;
        if (read_u32_le(m + 4) != player_otid) continue;
        u32 k = 0u;
        while (k < 7u && new_name[k] != 0xFFu) {
            m[20u + k] = new_name[k];
            k++;
        }
        while (k < 7u) {
            m[20u + k] = 0xFFu;
            k++;
        }
        updated++;
    }
    return updated;
}

/* Sync OT/ (Original Trainer) name across all uncompressed player-owned Pokemon
 * (matching 32-bit otId) in live Party, SaveBlock1 party mirror, 6 breeding/daycare
 * slots (SB1+0x2334), and 6 extra BoxPokemon slots (SB1+0x27BC).
 * PC Boxes (gPokemonStoragePtr) already pull gSaveBlock2Ptr->playerName dynamically
 * inside all four Quetzal unpackers (0x0813401C/30B4/4898/387C). */
u32 ext_sync_player_ot_names(const u8 *sb2, u8 *party, u8 *sb1) {
    if (!sb2 || sb2[0] == 0xFFu || sb2[0] == 0x00u) return 0u;
    u32 player_otid = read_u32_le(sb2 + 10);
    u32 total = 0u;
    if (party) {
        total += sync_mon_array_ot(party, 6u, 104u, player_otid, sb2);
    }
    if (sb1) {
        total += sync_mon_array_ot(sb1 + 0x06A8u, 6u, 104u, player_otid, sb2);
        total += sync_mon_array_ot(sb1 + 0x2334u, 6u, 92u, player_otid, sb2);
        total += sync_mon_array_ot(sb1 + 0x27BCu, 6u, 88u, player_otid, sb2);
    }
    return total;
}

#ifndef QUETZAL_HOST_TEST
extern void call_orig_storage_action_text(u8 textId);

#define GetMoney_fn      ((u32 (*)(u32 *))0x0815A779u)
#define gSaveBlock1Ptr_v (*(u8 *const *)0x030055BCu)
#define gStoragePtr_v    (*(u8 *const *)0x0203B850u)

typedef struct {
    u32 saved_money;
    u8 armed;
    u8 pad[3];
} PcSellPayoutState;

#define PC_SELL_STATE ((PcSellPayoutState *)0x0203FCD0u)

void ext_storage_action_text(u8 textId) {
    if (textId < 9u || textId > 12u) {
        call_orig_storage_action_text(textId);
        return;
    }

    PcSellPayoutState *st = PC_SELL_STATE;
    u8 *sb1 = gSaveBlock1Ptr_v;
    u32 cur = sb1 ? GetMoney_fn((u32 *)(sb1 + 0x918u)) : 0u;
    u32 earned = 0u;
    if (textId <= 10u) {
        st->saved_money = cur;
        st->armed = 1u;
    } else if (st->armed) {
        if (cur >= st->saved_money) earned = cur - st->saved_money;
        st->armed = 0u;
    }

    call_orig_storage_action_text(textId);

    u8 *storage = gStoragePtr_v;
    if (!storage) return;
    u8 *action_text = storage + 0x2198u;
    if (ext_format_pc_sell_msg(textId, (storage[1] == 6u) ? 1u : 0u, storage + 0x21E8u, earned, action_text, 80u) > 0u) {
        FillWindowPixelBuffer(1u, 0x11u);
        AddTextPrinterParameterized(1u, 1u, action_text, 0u, 1u, 0xFFu, (void *)0);
        CopyWindowToVram(1u, 2u);
        if (textId >= 11u && earned > 0u) PlaySE(95u);
    }
}
#endif
