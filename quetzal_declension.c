#include "quetzal_declension.h"

/* Plain 1-byte Russian PCS3 codes (matching tools/validate_translations.py) */
#define PCS3_SPACE  0x00u
#define PCS3_HYPHEN 0xAEu
#define PCS3_END    0xFFu

/* Uppercase Cyrillic (33 letters, homoglyphs share Latin PCS3 codes) */
#define CYR_UP_A    0xBBu /* А */
#define CYR_UP_B    0x5Eu /* Б */
#define CYR_UP_V    0xBCu /* В */
#define CYR_UP_G    0x5Fu /* Г */
#define CYR_UP_D    0x60u /* Д */
#define CYR_UP_E    0xBFu /* Е */
#define CYR_UP_YO   0x61u /* Ё */
#define CYR_UP_ZH   0x62u /* Ж */
#define CYR_UP_Z    0x63u /* З */
#define CYR_UP_I    0x64u /* И */
#define CYR_UP_J    0x65u /* Й */
#define CYR_UP_K    0xC5u /* К */
#define CYR_UP_L    0x66u /* Л */
#define CYR_UP_M    0xC7u /* М */
#define CYR_UP_N    0xC2u /* Н */
#define CYR_UP_O    0xC9u /* О */
#define CYR_UP_P    0x67u /* П */
#define CYR_UP_R    0xCAu /* Р */
#define CYR_UP_S    0xBDu /* С */
#define CYR_UP_T    0xCEu /* Т */
#define CYR_UP_U    0x69u /* У */
#define CYR_UP_F    0x6Au /* Ф */
#define CYR_UP_KH   0xD2u /* Х */
#define CYR_UP_TS   0x6Bu /* Ц */
#define CYR_UP_CH   0x6Cu /* Ч */
#define CYR_UP_SH   0x6Du /* Ш */
#define CYR_UP_SHC  0x6Eu /* Щ */
#define CYR_UP_HRD  0x70u /* Ъ */
#define CYR_UP_Y    0x71u /* Ы */
#define CYR_UP_SFT  0x72u /* Ь */
#define CYR_UP_EH   0x73u /* Э */
#define CYR_UP_YU   0x74u /* Ю */
#define CYR_UP_YA   0x75u /* Я */

/* Lowercase Cyrillic (33 letters, homoglyphs share Latin PCS3 codes) */
#define CYR_LO_A    0xD5u /* а */
#define CYR_LO_B    0x76u /* б */
#define CYR_LO_V    0x78u /* в */
#define CYR_LO_G    0x88u /* г */
#define CYR_LO_D    0x89u /* д */
#define CYR_LO_E    0xD9u /* е */
#define CYR_LO_YO   0x8Au /* ё */
#define CYR_LO_ZH   0x8Bu /* ж */
#define CYR_LO_Z    0x8Cu /* з */
#define CYR_LO_I    0x8Du /* и */
#define CYR_LO_J    0x8Eu /* й */
#define CYR_LO_K    0x8Fu /* к */
#define CYR_LO_L    0x90u /* л */
#define CYR_LO_M    0x91u /* м */
#define CYR_LO_N    0x92u /* н */
#define CYR_LO_O    0xE3u /* о */
#define CYR_LO_P    0x93u /* п */
#define CYR_LO_R    0xE4u /* р */
#define CYR_LO_S    0xD7u /* с */
#define CYR_LO_T    0x94u /* т */
#define CYR_LO_U    0xEDu /* у */
#define CYR_LO_F    0x95u /* ф */
#define CYR_LO_KH   0xECu /* х */
#define CYR_LO_TS   0x96u /* ц */
#define CYR_LO_CH   0x97u /* ч */
#define CYR_LO_SH   0x98u /* ш */
#define CYR_LO_SHC  0x99u /* щ */
#define CYR_LO_HRD  0x9Au /* ъ */
#define CYR_LO_Y    0x9Bu /* ы */
#define CYR_LO_SFT  0x9Cu /* ь */
#define CYR_LO_EH   0x9Du /* э */
#define CYR_LO_YU   0x9Eu /* ю */
#define CYR_LO_YA   0x9Fu /* я */

/* Short aliases for readable PCS3 exception byte literals */
#define _a  CYR_LO_A
#define _b  CYR_LO_B
#define _v  CYR_LO_V
#define _g  CYR_LO_G
#define _d  CYR_LO_D
#define _e  CYR_LO_E
#define _yo CYR_LO_YO
#define _zh CYR_LO_ZH
#define _z  CYR_LO_Z
#define _i  CYR_LO_I
#define _j  CYR_LO_J
#define _k  CYR_LO_K
#define _l  CYR_LO_L
#define _m  CYR_LO_M
#define _n  CYR_LO_N
#define _o  CYR_LO_O
#define _p  CYR_LO_P
#define _r  CYR_LO_R
#define _s  CYR_LO_S
#define _t  CYR_LO_T
#define _u  CYR_LO_U
#define _f  CYR_LO_F
#define _kh CYR_LO_KH
#define _ts CYR_LO_TS
#define _ch CYR_LO_CH
#define _sh CYR_LO_SH
#define _sc CYR_LO_SHC
#define _hd CYR_LO_HRD
#define _y  CYR_LO_Y
#define _sf CYR_LO_SFT
#define _eh CYR_LO_EH
#define _yu CYR_LO_YU
#define _ya CYR_LO_YA

static const u8 kCyrUp[33] = {
    CYR_UP_A, CYR_UP_B, CYR_UP_V, CYR_UP_G, CYR_UP_D, CYR_UP_E, CYR_UP_YO,
    CYR_UP_ZH, CYR_UP_Z, CYR_UP_I, CYR_UP_J, CYR_UP_K, CYR_UP_L, CYR_UP_M,
    CYR_UP_N, CYR_UP_O, CYR_UP_P, CYR_UP_R, CYR_UP_S, CYR_UP_T, CYR_UP_U,
    CYR_UP_F, CYR_UP_KH, CYR_UP_TS, CYR_UP_CH, CYR_UP_SH, CYR_UP_SHC,
    CYR_UP_HRD, CYR_UP_Y, CYR_UP_SFT, CYR_UP_EH, CYR_UP_YU, CYR_UP_YA
};

static const u8 kCyrLo[33] = {
    CYR_LO_A, CYR_LO_B, CYR_LO_V, CYR_LO_G, CYR_LO_D, CYR_LO_E, CYR_LO_YO,
    CYR_LO_ZH, CYR_LO_Z, CYR_LO_I, CYR_LO_J, CYR_LO_K, CYR_LO_L, CYR_LO_M,
    CYR_LO_N, CYR_LO_O, CYR_LO_P, CYR_LO_R, CYR_LO_S, CYR_LO_T, CYR_LO_U,
    CYR_LO_F, CYR_LO_KH, CYR_LO_TS, CYR_LO_CH, CYR_LO_SH, CYR_LO_SHC,
    CYR_LO_HRD, CYR_LO_Y, CYR_LO_SFT, CYR_LO_EH, CYR_LO_YU, CYR_LO_YA
};

/* --- Compact exception table (lowercase PCS3 bytes) --- */
#define UNPACK(...) __VA_ARGS__
#define EXC_INDECL(name, ...) \
    static const u8 kExcNom_##name[] = { __VA_ARGS__ }
#define EXC_PAIR(name, nom_args, gen_args) \
    static const u8 kExcNom_##name[] = { UNPACK nom_args }; \
    static const u8 kExcGen_##name[] = { UNPACK gen_args }

/* Indeclinables (canonical names + -й/-ье overrides) */
EXC_INDECL(mey,       _m, _eh, _j);
EXC_INDECL(herdye,    _kh, _e, _r, _d, _sf, _e);
EXC_INDECL(eskavalye, _eh, _s, _k, _a, _v, _a, _l, _sf, _e);
EXC_INDECL(pikachu,   _p, _i, _k, _a, _ch, _u);
EXC_INDECL(riolu,     _r, _i, _o, _l, _u);
EXC_INDECL(ivi,       _i, _v, _i);
EXC_INDECL(togepi,    _t, _o, _g, _e, _p, _i);
EXC_INDECL(kvaksli,   _k, _v, _a, _k, _s, _l, _i);
EXC_INDECL(blyu,      _b, _l, _yu);
EXC_INDECL(myu,       _m, _sf, _yu);
EXC_INDECL(miyu,      _m, _i, _sf, _yu);

/* Fleeting-vowel & irregular stems */
EXC_PAIR(kamen,    (_k, _a, _m, _e, _n, _sf),     (_k, _a, _m, _n, _ya));
EXC_PAIR(koren,    (_k, _o, _r, _e, _n, _sf),     (_k, _o, _r, _n, _ya));
EXC_PAIR(ogon,     (_o, _g, _o, _n, _sf),         (_o, _g, _n, _ya));
EXC_PAIR(den,      (_d, _e, _n, _sf),             (_d, _n, _ya));
EXC_PAIR(kogot,    (_k, _o, _g, _o, _t, _sf),     (_k, _o, _g, _t, _ya));
EXC_PAIR(biven,    (_b, _i, _v, _e, _n, _sf),     (_b, _i, _v, _n, _ya));
EXC_PAIR(paren,    (_p, _a, _r, _e, _n, _sf),     (_p, _a, _r, _n, _ya));
EXC_PAIR(ugol,     (_u, _g, _o, _l, _sf),         (_u, _g, _l, _ya));
EXC_PAIR(uroven,   (_u, _r, _o, _v, _e, _n, _sf), (_u, _r, _o, _v, _n, _ya));
EXC_PAIR(lyod,     (_l, _yo, _d),                 (_l, _sf, _d, _a));
EXC_PAIR(pyos,     (_p, _yo, _s),                 (_p, _s, _a));
EXC_PAIR(lev,      (_l, _e, _v),                  (_l, _sf, _v, _a));
EXC_PAIR(son,      (_s, _o, _n),                  (_s, _n, _a));
EXC_PAIR(veter,    (_v, _e, _t, _e, _r),          (_v, _e, _t, _r, _a));
EXC_PAIR(oryol,    (_o, _r, _yo, _l),             (_o, _r, _l, _a));
EXC_PAIR(boets,    (_b, _o, _e, _ts),             (_b, _o, _j, _ts, _a));
EXC_PAIR(lovets,   (_l, _o, _v, _e, _ts),         (_l, _o, _v, _ts, _a));
EXC_PAIR(pepel,    (_p, _e, _p, _e, _l),          (_p, _e, _p, _l, _a));
EXC_PAIR(pinok,    (_p, _i, _n, _o, _k),          (_p, _i, _n, _k, _a));
EXC_PAIR(ryvok,    (_r, _y, _v, _o, _k),          (_r, _y, _v, _k, _a));
EXC_PAIR(tolchok,  (_t, _o, _l, _ch, _o, _k),     (_t, _o, _l, _ch, _k, _a));
EXC_PAIR(pryzhok,  (_p, _r, _y, _zh, _o, _k),     (_p, _r, _y, _zh, _k, _a));
EXC_PAIR(brosok,   (_b, _r, _o, _s, _o, _k),      (_b, _r, _o, _s, _k, _a));
EXC_PAIR(poroshok, (_p, _o, _r, _o, _sh, _o, _k), (_p, _o, _r, _o, _sh, _k, _a));

/* Standalone feminine -ь nouns */
EXC_PAIR(ten,      (_t, _e, _n, _sf),             (_t, _e, _n, _i));
EXC_PAIR(pyl,      (_p, _y, _l, _sf),             (_p, _y, _l, _i));
EXC_PAIR(sol,      (_s, _o, _l, _sf),             (_s, _o, _l, _i));
EXC_PAIR(kost,     (_k, _o, _s, _t, _sf),         (_k, _o, _s, _t, _i));
EXC_PAIR(gryaz,    (_g, _r, _ya, _z, _sf),        (_g, _r, _ya, _z, _i));
EXC_PAIR(med,      (_m, _e, _d, _sf),             (_m, _e, _d, _i));
EXC_PAIR(bol,      (_b, _o, _l, _sf),             (_b, _o, _l, _i));
EXC_PAIR(metel,    (_m, _e, _t, _e, _l, _sf),     (_m, _e, _t, _e, _l, _i));
EXC_PAIR(maz,      (_m, _a, _z, _sf),             (_m, _a, _z, _i));
EXC_PAIR(stal,     (_s, _t, _a, _l, _sf),         (_s, _t, _a, _l, _i));
EXC_PAIR(krov,     (_k, _r, _o, _v, _sf),         (_k, _r, _o, _v, _i));
EXC_PAIR(pesn,     (_p, _e, _s, _n, _sf),         (_p, _e, _s, _n, _i));
EXC_PAIR(put,      (_p, _u, _t, _sf),             (_p, _u, _t, _i));

/* Common Russian neuter -о nouns (foreign -о defaults to indeclinable) */
EXC_PAIR(pero,     (_p, _e, _r, _o),              (_p, _e, _r, _a));
EXC_PAIR(yaytso,   (_ya, _j, _ts, _o),            (_ya, _j, _ts, _a));
EXC_PAIR(koltso,   (_k, _o, _l, _sf, _ts, _o),    (_k, _o, _l, _sf, _ts, _a));
EXC_PAIR(krylo,    (_k, _r, _y, _l, _o),          (_k, _r, _y, _l, _a));
EXC_PAIR(zhalo,    (_zh, _a, _l, _o),             (_zh, _a, _l, _a));
EXC_PAIR(zhelezo,  (_zh, _e, _l, _e, _z, _o),     (_zh, _e, _l, _e, _z, _a));
EXC_PAIR(zoloto,   (_z, _o, _l, _o, _t, _o),      (_z, _o, _l, _o, _t, _a));
EXC_PAIR(serebro,  (_s, _e, _r, _e, _b, _r, _o),  (_s, _e, _r, _e, _b, _r, _a));
EXC_PAIR(moloko,   (_m, _o, _l, _o, _k, _o),      (_m, _o, _l, _o, _k, _a));
EXC_PAIR(koleso,   (_k, _o, _l, _e, _s, _o),      (_k, _o, _l, _e, _s, _a));

#define ROW_INDECL(name) \
    { kExcNom_##name, (const u8 *)0, (u8)sizeof(kExcNom_##name), 0u }
#define ROW_PAIR(name) \
    { kExcNom_##name, kExcGen_##name, (u8)sizeof(kExcNom_##name), (u8)sizeof(kExcGen_##name) }

const DeclException kDeclExceptions[] = {
    ROW_INDECL(mey),
    ROW_INDECL(herdye),
    ROW_INDECL(eskavalye),
    ROW_INDECL(pikachu),
    ROW_INDECL(riolu),
    ROW_INDECL(ivi),
    ROW_INDECL(togepi),
    ROW_INDECL(kvaksli),
    ROW_INDECL(blyu),
    ROW_INDECL(myu),
    ROW_INDECL(miyu),
    ROW_PAIR(kamen),
    ROW_PAIR(koren),
    ROW_PAIR(ogon),
    ROW_PAIR(den),
    ROW_PAIR(kogot),
    ROW_PAIR(biven),
    ROW_PAIR(paren),
    ROW_PAIR(ugol),
    ROW_PAIR(uroven),
    ROW_PAIR(lyod),
    ROW_PAIR(pyos),
    ROW_PAIR(lev),
    ROW_PAIR(son),
    ROW_PAIR(veter),
    ROW_PAIR(oryol),
    ROW_PAIR(boets),
    ROW_PAIR(lovets),
    ROW_PAIR(pepel),
    ROW_PAIR(pinok),
    ROW_PAIR(ryvok),
    ROW_PAIR(tolchok),
    ROW_PAIR(pryzhok),
    ROW_PAIR(brosok),
    ROW_PAIR(poroshok),
    ROW_PAIR(ten),
    ROW_PAIR(pyl),
    ROW_PAIR(sol),
    ROW_PAIR(kost),
    ROW_PAIR(gryaz),
    ROW_PAIR(med),
    ROW_PAIR(bol),
    ROW_PAIR(metel),
    ROW_PAIR(maz),
    ROW_PAIR(stal),
    ROW_PAIR(krov),
    ROW_PAIR(pesn),
    ROW_PAIR(put),
    ROW_PAIR(pero),
    ROW_PAIR(yaytso),
    ROW_PAIR(koltso),
    ROW_PAIR(krylo),
    ROW_PAIR(zhalo),
    ROW_PAIR(zhelezo),
    ROW_PAIR(zoloto),
    ROW_PAIR(serebro),
    ROW_PAIR(moloko),
    ROW_PAIR(koleso),
};

const u32 kDeclExceptionsCount =
    (u32)(sizeof(kDeclExceptions) / sizeof(kDeclExceptions[0]));

/* Packed stop-words (len, bytes...) in lowercase PCS3 */
static const u8 kStopPacked[] = {
    2u, _o, _b,
    2u, _o, _t,
    2u, _i, _z,
    2u, _n, _a,
    2u, _p, _o,
    3u, _d, _l, _ya,
    3u, _p, _r, _i,
    0u
};

/* Indeclinable prefixes when followed by '-' (len, bytes...) in lowercase PCS3 */
static const u8 kHyphPfxPacked[] = {
    6u, _m, _a, _s, _t, _e, _r,
    6u, _u, _l, _sf, _t, _r, _a,
    5u, _s, _u, _p, _e, _r,
    0u
};

typedef struct {
    u8 *dst;
    u32 cap; /* max payload bytes = dst_cap - 1 */
    u32 pos;
} OutBuf;

static __attribute__((noinline)) int find_byte(const u8 *tbl, u32 n, u8 b) {
    for (u32 i = 0u; i < n; ++i) {
        if (tbl[i] == b) {
            return (int)i;
        }
    }
    return -1;
}

static int cyr_idx_up(u8 b) { return find_byte(kCyrUp, 33u, b); }
static int cyr_idx_lo(u8 b) { return find_byte(kCyrLo, 33u, b); }

static u8 pcs3_to_upper(u8 b) {
    int idx = cyr_idx_lo(b);
    return (idx >= 0) ? kCyrUp[idx] : b;
}

static int is_cyr_vowel_lo(u8 lo) {
    static const u8 kVowels[10] = { _a, _e, _yo, _i, _o, _u, _y, _eh, _yu, _ya };
    return find_byte(kVowels, 10u, lo) >= 0;
}

static int is_sibilant_lo(u8 lo) {
    return (lo == _zh || lo == _sh || lo == _ch || lo == _sc);
}

static int is_velar_or_sibilant_lo(u8 lo) {
    return (lo == _g || lo == _k || lo == _kh || is_sibilant_lo(lo));
}

static int bytes_eq(const u8 *a, const u8 *b, u32 len) {
    for (u32 i = 0u; i < len; ++i) {
        if (a[i] != b[i]) {
            return 0;
        }
    }
    return 1;
}

static void out_put(OutBuf *ob, u8 b) {
    if (ob->pos < ob->cap) {
        ob->dst[ob->pos++] = b;
    }
}

static __attribute__((noinline)) void out_put_raw(OutBuf *ob, const u8 *src, u32 len) {
    for (u32 i = 0u; i < len; ++i) {
        out_put(ob, src[i]);
    }
}

static void out_put_cased(OutBuf *ob, u8 lo, int upper) {
    out_put(ob, upper ? pcs3_to_upper(lo) : lo);
}

/* Emit stem w[0..stem_len-1] followed by 1..3 cased suffix bytes (0 = unused) */
static void emit_stem_suf(
    OutBuf *ob, const u8 *w, u32 stem_len,
    u8 s0, u8 s1, u8 s2, int all_upper
) {
    out_put_raw(ob, w, stem_len);
    if (s0 != 0u) out_put_cased(ob, s0, all_upper);
    if (s1 != 0u) out_put_cased(ob, s1, all_upper);
    if (s2 != 0u) out_put_cased(ob, s2, all_upper);
}

static int in_packed_list(const u8 *p, const u8 *lo, u32 len) {
    while (*p != 0u) {
        u32 slen = *p++;
        if (slen == len && bytes_eq(lo, p, slen)) {
            return 1;
        }
        p += slen;
    }
    return 0;
}

static int is_stop_word(const u8 *lo, u32 len) {
    if (len == 1u) {
        static const u8 kStop1[6] = { _s, _v, _k, _u, _o, _i };
        return find_byte(kStop1, 6u, lo[0]) >= 0;
    }
    return in_packed_list(kStopPacked, lo, len);
}

/* Emit exception entry in the requested case_id, deriving oblique forms from ex->gen stem. */
static void emit_exception_case(
    OutBuf *ob, const DeclException *ex, const u8 *orig_w, u32 wlen,
    u8 case_id, int first_upper, int all_upper
) {
    if (ex->gen == (const u8 *)0 || ex->gen_len == 0u) {
        out_put_raw(ob, orig_w, wlen);
        return;
    }
    if (case_id == RU_CASE_GEN) {
        for (u32 j = 0u; j < ex->gen_len; ++j) {
            out_put_cased(ob, ex->gen[j], all_upper || (j == 0u && first_upper));
        }
        return;
    }
    u8 glast = ex->gen[ex->gen_len - 1u];
    u32 slen = ex->gen_len - 1u;
    u8 nom_last = ex->nom[ex->nom_len - 1u];

    /* Feminine 3rd-declension -ь exceptions (gen ends in -и: тени, пыли, стали, крови...) */
    if (glast == _i) {
        if (case_id == RU_CASE_ACC) {
            out_put_raw(ob, orig_w, wlen);
            return;
        }
        if (case_id == RU_CASE_INS) {
            if (ex->nom_len == 4u && ex->nom[0] == _p && ex->nom[1] == _u
                && ex->nom[2] == _t && ex->nom[3] == _sf) {
                for (u32 j = 0u; j < slen; ++j) {
                    out_put_cased(ob, ex->gen[j], all_upper || (j == 0u && first_upper));
                }
                out_put_cased(ob, _yo, all_upper);
                out_put_cased(ob, _m, all_upper);
                return;
            }
            out_put_raw(ob, orig_w, wlen);
            out_put_cased(ob, _yu, all_upper);
            return;
        }
        /* DAT & PRE == GEN (-и) */
        for (u32 j = 0u; j < ex->gen_len; ++j) {
            out_put_cased(ob, ex->gen[j], all_upper || (j == 0u && first_upper));
        }
        return;
    }

    /* Neuter -о exceptions have inanimate ACC == NOM */
    if (case_id == RU_CASE_ACC && nom_last == _o) {
        out_put_raw(ob, orig_w, wlen);
        return;
    }

    /* Hard (-а) or soft (-я) oblique stem */
    int soft = (glast == _ya);
    for (u32 j = 0u; j < slen; ++j) {
        out_put_cased(ob, ex->gen[j], all_upper || (j == 0u && first_upper));
    }
    if (case_id == RU_CASE_DAT) {
        out_put_cased(ob, soft ? _yu : _u, all_upper);
    } else if (case_id == RU_CASE_ACC) {
        out_put_cased(ob, soft ? _ya : _a, all_upper);
    } else if (case_id == RU_CASE_INS) {
        out_put_cased(ob, soft ? _e : _o, all_upper);
        out_put_cased(ob, _m, all_upper);
    } else { /* RU_CASE_PRE */
        out_put_cased(ob, _e, all_upper);
    }
}

/* Decline a single non-hyphenated word into case_id (0=GEN,1=DAT,2=ACC,3=INS,4=PRE).
 * Returns 1 if a head noun or stop-word was encountered (caller stops declining),
 * or 0 if a leading adjective / abbreviation / non-Cyrillic token was emitted. */
static int decline_simple_word(
    const u8 *w, u32 wlen,
    u8 case_id,
    int prev_is_fem_adj,
    int has_next_word,
    OutBuf *ob,
    int *out_is_fem_adj
) {
    *out_is_fem_adj = 0;

    if (wlen == 0u) {
        return 0;
    }

    if (wlen == 1u) {
        int up_i = cyr_idx_up(w[0]);
        u8 lo0 = (up_i >= 0) ? kCyrLo[up_i] : w[0];
        out_put_raw(ob, w, 1u);
        return is_stop_word(&lo0, 1u) ? 1 : 0;
    }

    if (wlen > 32u) {
        out_put_raw(ob, w, wlen);
        return 1;
    }

    /* Verify all bytes are Cyrillic letters and at least one is a vowel */
    u8 lo[32];
    int has_vowel = 0;
    for (u32 i = 0u; i < wlen; ++i) {
        int up_i = cyr_idx_up(w[i]);
        int lo_i = (up_i >= 0) ? up_i : cyr_idx_lo(w[i]);
        if (lo_i < 0) {
            out_put_raw(ob, w, wlen);
            return 0;
        }
        lo[i] = kCyrLo[lo_i];
        if (is_cyr_vowel_lo(lo[i])) {
            has_vowel = 1;
        }
    }
    if (!has_vowel) {
        out_put_raw(ob, w, wlen);
        return 0;
    }

    int stop = is_stop_word(lo, wlen);
    if (stop || (has_next_word == 2 && in_packed_list(kHyphPfxPacked, lo, wlen))) {
        out_put_raw(ob, w, wlen);
        return stop;
    }
    if (has_next_word == 2) {
        has_next_word = 0;
    }

    int first_upper = (cyr_idx_up(w[0]) >= 0);
    int all_upper   = (cyr_idx_up(w[wlen - 1u]) >= 0);

    /* 1. Exception table lookup */
    for (u32 i = 0u; i < kDeclExceptionsCount; ++i) {
        const DeclException *ex = &kDeclExceptions[i];
        if (ex->nom_len == wlen && bytes_eq(lo, ex->nom, wlen)) {
            emit_exception_case(ob, ex, w, wlen, case_id, first_upper, all_upper);
            return 1;
        }
    }

    u8 last  = lo[wlen - 1u];
    u8 prev  = lo[wlen - 2u];
    u8 prev2 = (wlen >= 3u) ? lo[wlen - 3u] : 0u;

    /* 2. Adjective endings */
    if (wlen >= 4u) {
        /* Hard masc/neut: -ый / -ой (before noun) / -ое / -кий / -гий / -хий */
        if ((prev == _y && last == _j) ||
            (prev == _o && last == _j && has_next_word) ||
            (prev == _o && last == _e) ||
            (prev == _i && last == _j && (prev2 == _k || prev2 == _g || prev2 == _kh))) {
            if (case_id == RU_CASE_DAT) {
                emit_stem_suf(ob, w, wlen - 2u, _o, _m, _u, all_upper);
            } else if (case_id == RU_CASE_INS) {
                u8 v = (prev2 == _k || prev2 == _g || prev2 == _kh) ? _i : _y;
                emit_stem_suf(ob, w, wlen - 2u, v, _m, 0u, all_upper);
            } else if (case_id == RU_CASE_PRE) {
                emit_stem_suf(ob, w, wlen - 2u, _o, _m, 0u, all_upper);
            } else { /* GEN or animate ACC */
                emit_stem_suf(ob, w, wlen - 2u, _o, _g, _o, all_upper);
            }
            return 0;
        }
        /* Soft masc/neut: -ее / -ший / -жий / -чий / -щий / -ний */
        if ((prev == _e && last == _e) ||
            (prev == _i && last == _j && (is_sibilant_lo(prev2) || prev2 == _n))) {
            if (case_id == RU_CASE_DAT) {
                emit_stem_suf(ob, w, wlen - 2u, _e, _m, _u, all_upper);
            } else if (case_id == RU_CASE_INS) {
                emit_stem_suf(ob, w, wlen - 2u, _i, _m, 0u, all_upper);
            } else if (case_id == RU_CASE_PRE) {
                emit_stem_suf(ob, w, wlen - 2u, _e, _m, 0u, all_upper);
            } else {
                emit_stem_suf(ob, w, wlen - 2u, _e, _g, _o, all_upper);
            }
            return 0;
        }
        /* Feminine: -ая / -яя */
        if ((prev == _a && last == _ya && (has_next_word || wlen >= 5u)) ||
            (prev == _ya && last == _ya)) {
            if (case_id == RU_CASE_ACC) {
                emit_stem_suf(ob, w, wlen - 2u, (prev == _ya) ? _yu : _u, _yu, 0u, all_upper);
            } else {
                u8 v = (prev == _ya || is_sibilant_lo(prev2)) ? _e : _o;
                emit_stem_suf(ob, w, wlen - 2u, v, _j, 0u, all_upper);
            }
            *out_is_fem_adj = 1;
            return 0;
        }
    }

    /* 3. Noun endings */
    if (last == _i || last == _u || last == _yu || last == _eh || last == _y || last == _yo) {
        out_put_raw(ob, w, wlen);
        return 1;
    }

    if (last == _o) {
        if (wlen >= 5u && lo[wlen - 4u] == _s && lo[wlen - 3u] == _t && prev == _v) {
            if (case_id == RU_CASE_ACC) {
                out_put_raw(ob, w, wlen);
            } else if (case_id == RU_CASE_DAT) {
                emit_stem_suf(ob, w, wlen - 1u, _u, 0u, 0u, all_upper);
            } else if (case_id == RU_CASE_INS) {
                emit_stem_suf(ob, w, wlen - 1u, _o, _m, 0u, all_upper);
            } else if (case_id == RU_CASE_PRE) {
                emit_stem_suf(ob, w, wlen - 1u, _e, 0u, 0u, all_upper);
            } else {
                emit_stem_suf(ob, w, wlen - 1u, _a, 0u, 0u, all_upper);
            }
        } else {
            out_put_raw(ob, w, wlen);
        }
        return 1;
    }

    if (last == _e) {
        if (prev == _ts || prev == _i || prev == _sf) {
            int soft = (prev != _ts);
            if (case_id == RU_CASE_ACC) {
                out_put_raw(ob, w, wlen);
            } else if (case_id == RU_CASE_DAT) {
                emit_stem_suf(ob, w, wlen - 1u, soft ? _yu : _u, 0u, 0u, all_upper);
            } else if (case_id == RU_CASE_INS) {
                emit_stem_suf(ob, w, wlen - 1u, _e, _m, 0u, all_upper);
            } else if (case_id == RU_CASE_PRE) {
                emit_stem_suf(ob, w, wlen - 1u, (prev == _i) ? _i : _e, 0u, 0u, all_upper);
            } else {
                emit_stem_suf(ob, w, wlen - 1u, soft ? _ya : _a, 0u, 0u, all_upper);
            }
        } else {
            out_put_raw(ob, w, wlen);
        }
        return 1;
    }

    if (last == _a) {
        if (case_id == RU_CASE_GEN) {
            emit_stem_suf(ob, w, wlen - 1u, is_velar_or_sibilant_lo(prev) ? _i : _y, 0u, 0u, all_upper);
        } else if (case_id == RU_CASE_ACC) {
            emit_stem_suf(ob, w, wlen - 1u, _u, 0u, 0u, all_upper);
        } else if (case_id == RU_CASE_INS) {
            u8 v = (is_sibilant_lo(prev) || prev == _ts) ? _e : _o;
            emit_stem_suf(ob, w, wlen - 1u, v, _j, 0u, all_upper);
        } else { /* DAT & PRE */
            emit_stem_suf(ob, w, wlen - 1u, _e, 0u, 0u, all_upper);
        }
        return 1;
    }

    if (last == _ya) {
        if (case_id == RU_CASE_GEN) {
            emit_stem_suf(ob, w, wlen - 1u, _i, 0u, 0u, all_upper);
        } else if (case_id == RU_CASE_ACC) {
            emit_stem_suf(ob, w, wlen - 1u, _yu, 0u, 0u, all_upper);
        } else if (case_id == RU_CASE_INS) {
            emit_stem_suf(ob, w, wlen - 1u, _e, _j, 0u, all_upper);
        } else { /* DAT & PRE: -ия -> -ии, else -е */
            emit_stem_suf(ob, w, wlen - 1u, (prev == _i) ? _i : _e, 0u, 0u, all_upper);
        }
        return 1;
    }

    if (last == _j) {
        if (prev_is_fem_adj) {
            out_put_raw(ob, w, wlen);
            return 1;
        }
        if (case_id == RU_CASE_DAT) {
            emit_stem_suf(ob, w, wlen - 1u, _yu, 0u, 0u, all_upper);
        } else if (case_id == RU_CASE_INS) {
            emit_stem_suf(ob, w, wlen - 1u, _e, _m, 0u, all_upper);
        } else if (case_id == RU_CASE_PRE) {
            emit_stem_suf(ob, w, wlen - 1u, (prev == _i) ? _i : _e, 0u, 0u, all_upper);
        } else { /* GEN & animate ACC */
            emit_stem_suf(ob, w, wlen - 1u, _ya, 0u, 0u, all_upper);
        }
        return 1;
    }

    if (last == _sf) {
        int is_fem_soft = prev_is_fem_adj || is_sibilant_lo(prev) ||
            (wlen >= 5u && lo[wlen - 3u] == _s && prev == _t &&
             (lo[wlen - 4u] == _o || lo[wlen - 4u] == _e)) ||
            (wlen >= 4u && lo[wlen - 3u] == _z && prev == _n);
        if (is_fem_soft) {
            if (case_id == RU_CASE_ACC) {
                out_put_raw(ob, w, wlen);
            } else if (case_id == RU_CASE_INS) {
                emit_stem_suf(ob, w, wlen, _yu, 0u, 0u, all_upper);
            } else { /* GEN, DAT, PRE */
                emit_stem_suf(ob, w, wlen - 1u, _i, 0u, 0u, all_upper);
            }
        } else {
            if (case_id == RU_CASE_DAT) {
                emit_stem_suf(ob, w, wlen - 1u, _yu, 0u, 0u, all_upper);
            } else if (case_id == RU_CASE_INS) {
                emit_stem_suf(ob, w, wlen - 1u, _e, _m, 0u, all_upper);
            } else if (case_id == RU_CASE_PRE) {
                emit_stem_suf(ob, w, wlen - 1u, _e, 0u, 0u, all_upper);
            } else { /* GEN & animate ACC */
                emit_stem_suf(ob, w, wlen - 1u, _ya, 0u, 0u, all_upper);
            }
        }
        return 1;
    }

    /* Hard consonant: female name after feminine adjective stays unchanged */
    if (prev_is_fem_adj) {
        out_put_raw(ob, w, wlen);
        return 1;
    }

    if (case_id == RU_CASE_DAT) {
        emit_stem_suf(ob, w, wlen, _u, 0u, 0u, all_upper);
    } else if (case_id == RU_CASE_INS) {
        u8 v = (is_sibilant_lo(last) || last == _ts) ? _e : _o;
        emit_stem_suf(ob, w, wlen, v, _m, 0u, all_upper);
    } else if (case_id == RU_CASE_PRE) {
        emit_stem_suf(ob, w, wlen, _e, 0u, 0u, all_upper);
    } else { /* GEN & animate ACC */
        emit_stem_suf(ob, w, wlen, _a, 0u, 0u, all_upper);
    }
    return 1;
}

static int decline_token(
    const u8 *tok, u32 tlen,
    u8 case_id,
    int prev_is_fem_adj,
    int has_next_word,
    OutBuf *ob,
    int *out_is_fem_adj
) {
    if (find_byte(tok, tlen, PCS3_HYPHEN) < 0) {
        return decline_simple_word(tok, tlen, case_id, prev_is_fem_adj, has_next_word, ob, out_is_fem_adj);
    }

    int last_stopped = 0;
    int last_fem = 0;
    u32 pos = 0u;
    while (pos <= tlen) {
        u32 sub_start = pos;
        while (pos < tlen && tok[pos] != PCS3_HYPHEN) {
            ++pos;
        }
        u32 sub_len = pos - sub_start;
        if (sub_len > 0u) {
            int is_last_sub = (pos == tlen);
            int sub_fem = 0;
            last_stopped = decline_simple_word(
                tok + sub_start,
                sub_len,
                case_id,
                prev_is_fem_adj,
                is_last_sub ? has_next_word : 2,
                ob,
                &sub_fem
            );
            last_fem = sub_fem;
        }
        if (pos < tlen && tok[pos] == PCS3_HYPHEN) {
            out_put(ob, PCS3_HYPHEN);
            ++pos;
        } else {
            break;
        }
    }
    *out_is_fem_adj = last_fem;
    return last_stopped;
}

u32 ru_decline_case_with_mode(
    const u8 *src, u32 src_len, u8 case_id, u8 decl_mode, u8 *dst, u32 dst_cap
) {
    if (dst == (u8 *)0 || dst_cap == 0u) {
        return 0u;
    }

    OutBuf ob;
    ob.dst = dst;
    ob.cap = dst_cap - 1u;
    ob.pos = 0u;

    if (src == (const u8 *)0 || src_len == 0u) {
        dst[0] = PCS3_END;
        return 0u;
    }

    u32 eff_len = 0u;
    while (eff_len < src_len && src[eff_len] != PCS3_END) {
        ++eff_len;
    }

    if (case_id >= RU_CASE_COUNT || decl_mode == RU_DECL_MODE_INDECL) {
        out_put_raw(&ob, src, eff_len);
        dst[ob.pos] = PCS3_END;
        return ob.pos;
    }

    int head_done = 0;
    int prev_is_fem_adj = (decl_mode == RU_DECL_MODE_FEM) ? 1 : 0;
    u32 i = 0u;

    while (i < eff_len) {
        if (head_done) {
            out_put_raw(&ob, src + i, eff_len - i);
            break;
        }
        if (src[i] == PCS3_SPACE) {
            out_put(&ob, PCS3_SPACE);
            ++i;
            continue;
        }

        u32 tok_start = i;
        while (i < eff_len && src[i] != PCS3_SPACE) {
            ++i;
        }
        u32 tok_len = i - tok_start;

        u32 peek = i;
        while (peek < eff_len && src[peek] == PCS3_SPACE) {
            ++peek;
        }

        int tok_is_fem_adj = 0;
        if (decline_token(src + tok_start, tok_len, case_id, prev_is_fem_adj, (peek < eff_len), &ob, &tok_is_fem_adj)) {
            head_done = 1;
        }
        prev_is_fem_adj = tok_is_fem_adj;
    }

    dst[ob.pos] = PCS3_END;
    return ob.pos;
}

u32 ru_decline_case(const u8 *src, u32 src_len, u8 case_id, u8 *dst, u32 dst_cap) {
    return ru_decline_case_with_mode(src, src_len, case_id, RU_DECL_MODE_DEFAULT, dst, dst_cap);
}

u32 ru_decline_gen(const u8 *src, u32 src_len, u8 *dst, u32 dst_cap) {
    return ru_decline_case(src, src_len, RU_CASE_GEN, dst, dst_cap);
}

u32 ru_select_gender_branch(
    const u8 *male, u32 male_len,
    const u8 *female, u32 female_len,
    u8 is_female,
    u8 *dst, u32 dst_cap
) {
    if (dst == (u8 *)0 || dst_cap == 0u) {
        return 0u;
    }

    const u8 *chosen = (is_female == 1u) ? female : male;
    u32 chosen_len   = (is_female == 1u) ? female_len : male_len;
    u32 max_copy     = dst_cap - 1u;
    u32 pos          = 0u;

    if (chosen != (const u8 *)0) {
        while (pos < chosen_len && pos < max_copy && chosen[pos] != PCS3_END) {
            dst[pos] = chosen[pos];
            ++pos;
        }
    }

    dst[pos] = PCS3_END;
    return pos;
}
