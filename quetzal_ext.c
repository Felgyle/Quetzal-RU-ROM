#include <stdint.h>

typedef uint8_t  u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef int8_t   s8;
typedef int16_t  s16;

/* Fixed ROM address of our generated extended font & keyboard header */
#define EXT_DATA_BASE  0x09FF6400u

typedef struct {
    u16 idx;
    u16 off;
} F1MapEntry;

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
} ExtHeader;

#define EXT_HDR ((const ExtHeader *)EXT_DATA_BASE)

/* Per-window DTE expansion state in verified unused EWRAM (0x0203FE00..0x0203FEFF, 256 B) */
typedef struct {
    const u8 *orig_next;
    const u8 *dict_ptr;
} DteWindowState;

#define DTE_STATE_BASE       ((DteWindowState *)0x0203FE00u)
#define DTE_1BYTE_COUNT      65u
#define DTE_2BYTE_PER_PREFIX 241u /* args 0x01..0xF1 */
#define PRINTER_CUR_PTR(p)   ((const u8 **)(p))
#define PRINTER_WIN_ID(p)    (((const u8 *)(p))[4] & 31u)
#define CALL_WIDTH_FN(fn, ch, jpn) (((u32 (*)(u32, u32))(fn))((ch), (jpn)))

/* Quetzal ROM functions & globals */
#define gGlyphInfo_pixels  ((u8 *)0x03003330u)
#define gGlyphInfo_width   (*(volatile u8 *)0x030033B0u)
#define gGlyphInfo_height  (*(volatile u8 *)0x030033B1u)

#define DecompressGlyphTile ((void (*)(const u16 *, u8 *))0x08004CE9u)
#define FillWindowPixelBuffer ((void (*)(u8, u8))0x08003D09u)
#define CopyWindowToVram   ((void (*)(u8, u8))0x08003719u)
#define PutWindowTilemap   ((void (*)(u8))0x0800384Du)
#define AddTextPrinterParameterized3 ((void (*)(u8, u8, u8, u8, const u8 *, s8, const u8 *))0x0821A605u)
#define PlaySE ((void (*)(u16))0x080F3DA5u)
#define ScheduleBgCopyTilemapToVram ((void (*)(u8))0x0800242Du)

#define sNamingScreen (*(u8 **)0x0203BAE8u)
#define gMain_newKeys (*(volatile u16 *)(0x03002660u + 0x2Eu))

#define NS_STATE(ns)       (*(u8 *)((ns) + 0x1E10u))
#define NS_BG0_WIN(ns)     (*(u8 *)((ns) + 0x1E11u))
#define NS_BG1_WIN(ns)     (*(u8 *)((ns) + 0x1E12u))
#define NS_INPUT_WIN(ns)   (*(u8 *)((ns) + 0x1E13u))
#define NS_TOPBAR_WIN(ns)  (*(u8 *)((ns) + 0x1E15u))
#define NS_NAME_LEFT_OFF(ns) (*(const u16 *)((ns) + 0x1E16u))
#define NS_CUR_PAGE(ns)    (*(u8 *)((ns) + 0x1E22u))
#define NS_TEMPLATE(ns)    (*(const u8 **)((ns) + 0x1E28u))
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
#define NS_OrigState2      ((u8 (*)(void))0x08159AFDu)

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
    u8 winId = PRINTER_WIN_ID(printer);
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
    /* Keep BOTH front and back keyboard buffers synced to active page (zero 1-page lag!) */
    ext_ns_draw_kb_page(NS_BG0_WIN(ns), (u8)p);
    ext_ns_draw_kb_page(NS_BG1_WIN(ns), (u8)p);
    ScheduleBgCopyTilemapToVram(1u);
    ScheduleBgCopyTilemapToVram(2u);
}

void ext_ns_trigger_swap(void) {
    step_page(1);
    NS_SetCursorPos((s16)ext_ns_get_col_count(), 2);
}

u8 ext_ns_select_page_swap(void) {
    step_page(1);
    NS_STATE(sNamingScreen) = 4u;
    return 1u;
}

u8 ext_ns_state2_input(void) {
    u16 nk = gMain_newKeys;
    if (nk & 0x0100u) {                 /* R -> next page */
        step_page(1);
        NS_STATE(sNamingScreen) = 4u;
        return 0u;
    }
    if (nk & 0x0200u) {                 /* L -> prev page */
        step_page(-1);
        NS_STATE(sNamingScreen) = 4u;
        return 0u;
    }
    return NS_OrigState2();
}
