#!/usr/bin/env python3
"""
Build NATIVE Russian + Full 585-Glyph Pokémon Quetzal Alpha 9v1 GBA ROM (NO Lua overlay!).

Features:
1. Original Quetzal English Alpha 9v1.zip (in this directory) is NEVER modified.
2. Injects 48 unique Russian 1-byte PCS3 glyphs into ALL 9 native Latin 2bpp ROM fonts
   (homoglyphs reuse native ROM Latin glyphs -> full 7-letter trainer & 10-letter Pokémon names!).
3. Packs ALL remaining glyphs from fonts_quetzal_extended.lua (9px) + F1 HP overrides
   (fonts_quetzal_hp_f1.lua, 7px) as compact 1bpp foreground bitmasks (~6.5 KB total!).
   Quetzal's exact 3-direction shadow (+1,0),(0,+1),(+1,+1) is generated dynamically on-the-fly
   in Thumb C (quetzal_ext.c + stubs.s), calling DecompressGlyphTile so ALL game colors work!
4. Assigns ALL extended glyphs to collision-free 2-byte prefixes:
     0xF5 0x01..0xFE (254 slots -> glyphId 0x201..0x2FE)
     0xF6 0x01..0xFE (254 slots -> glyphId 0x301..0x3FE)
   Zero conflict with native 0xF9 button/arrow icons or 0xFA..0xFF control codes!
5. Expands the in-game Naming Screen (trainer name, Pokémon nickname, Name Rater, box name)
   to 21 scrollable 4x8 pages covering 100% of all 585 glyphs (Russian, English, extra Cyrillic,
   Symbols, Latin Extended, Greek, Roman numerals, Hiragana, Katakana, Hangul)!
   - SELECT or R / side-button: next page
   - L: previous page
   - Top blue bar shows current page number & script name (e.g. "L< 01/21 АБВ >R")
   - Full 2-byte add/delete/render support respecting .sav byte limits!
6. Patches core UI, start/region menu, naming screen labels, Mom's dialog, and battle strings.
"""
import zipfile, struct, subprocess, os, sys, json
from extra_glyphs import EXTRA_F9_GLYPHS, EXTRA_F1_GLYPHS
from tools.apply_translations import is_skip_ui_entry
from tools.dte_codec import DteTable, build_dictionary, compress_pcs3, serialize_dte_table
from tools.rom_anchors import FREE_SPACE_CANDIDATES, HOOK_ADDRS, SECOND_TRAINER_TABLES
from tools.validate_translations import (
    CHAR_TO_PCS3,
    CYR_SLOT,
    SLOTS,
    UNIQUE_CYR,
    encode_pcs3_1byte,
    encode_pcs3_with_ctrl,
)

OUT_DIR  = os.path.dirname(os.path.abspath(__file__))
ORIG_ZIP = os.path.join(OUT_DIR, "Quetzal English Alpha 9v1.zip")
OUT_ROM  = os.path.join(OUT_DIR, "Pokemon_Quetzal_RU.gba")
LUA_F9   = os.path.join(OUT_DIR, "Quetzal-RU-Overlay", "fonts_quetzal_extended.lua")
LUA_F1   = os.path.join(OUT_DIR, "Quetzal-RU-Overlay", "fonts_quetzal_hp_f1.lua")

CODE_BASE   = 0x1FF5300
DATA_BASE   = 0x1FFA400
CODE_BUDGET = DATA_BASE - CODE_BASE
FREE_END    = 0x2000000

os.makedirs(OUT_DIR, exist_ok=True)

# 1. Load exact verified glyphs from our Lua font tables
def load_lua_font(path):
    code = f'''
local f = dofile("{path}")
for cp, g in pairs(f.glyphs) do
  print(cp .. "\\t" .. g.adv .. "\\t" .. g.y0 .. "\\t" .. g.w .. "\\t" .. table.concat(g.fg,",") .. "\\t" .. table.concat(g.sh,","))
end
'''
    out = subprocess.check_output(["lua", "-e", code], text=True)
    gm = {}
    for line in out.splitlines():
        cp, adv, y0, w, fg_s, sh_s = line.split("\t")
        cp, adv, y0, w = int(cp), int(adv), int(y0), int(w)
        fg_rows = [int(x) for x in fg_s.split(",")] if fg_s else []
        sh_rows = [int(x) for x in sh_s.split(",")] if sh_s else []
        fg, sh = set(), set()
        for dy, b in enumerate(fg_rows):
            for x in range(w):
                if b & (1 << x): fg.add((x, y0 + dy))
        for dy, b in enumerate(sh_rows):
            for x in range(w):
                if b & (1 << x): sh.add((x, y0 + dy))
        gm[cp] = {"adv": adv, "y0": y0, "w": w, "fg_rows": fg_rows, "fg": fg, "sh": sh}
    return gm

F9 = load_lua_font(LUA_F9)
F1 = load_lua_font(LUA_F1)
F9.update(EXTRA_F9_GLYPHS)
F1.update(EXTRA_F1_GLYPHS)
print(f"Loaded F9={len(F9)} glyphs, F1={len(F1)} glyphs")

# 2. Single-byte PCS3 mapping imported from tools.validate_translations (single source of truth)
assert len(SLOTS) == 48 and len(UNIQUE_CYR) == 48

# 3. Assign ALL remaining glyphs from F9 (not in verified 1-byte CHAR_TO_PCS3) to 0xF5/0xF6!
#    NOTE: We intentionally encode ASCII punct not in native PCS3 ("#$*@<>[\]^_`{|}~) via 0xF5/0xF6 too!
ext_cps = sorted(cp for cp in F9 if chr(cp) not in CHAR_TO_PCS3)
assert len(ext_cps) <= 508, f"Too many extended glyphs: {len(ext_cps)} > 508"

CHAR_TO_U16 = {ch: code for ch, code in CHAR_TO_PCS3.items()}
EXT_IDX = {}
for idx, cp in enumerate(ext_cps):
    if idx < 254:
        gid = 0x200 | (idx + 1)   # encoded as 0xF5 (idx+1)
    else:
        gid = 0x300 | (idx - 254 + 1)  # encoded as 0xF6 (idx-254+1)
    CHAR_TO_U16[chr(cp)] = gid
    EXT_IDX[cp] = idx

print(f"Encoding: {len(CHAR_TO_PCS3)} 1-byte chars + {len(ext_cps)} 2-byte extended glyphs (0xF5/0xF6)")
# Sanity check: EVERY SINGLE glyph in F9 is now encodable!
missing_f9 = [cp for cp in F9 if chr(cp) not in CHAR_TO_U16]
assert not missing_f9, f"Unmapped F9 glyphs: {missing_f9}"

def enc_bytes(s, add_end=True):
    out = bytearray()
    for ch in s:
        if ch == "\n": out.append(0xFE); continue
        if ch == "\f": out.append(0xFB); continue
        if ch == "\v": out.append(0xFA); continue
        v = CHAR_TO_U16[ch]
        if v >= 0x300:
            out.extend([0xF6, v & 0xFF])
        elif v >= 0x200:
            out.extend([0xF5, v & 0xFF])
        else:
            out.append(v)
    if add_end:
        out.append(0xFF)
    return bytes(out)

# 4. Pack 1bpp glyph records (f9_offsets + f9_blob + f1_map + f1_blob)
def encode_1bpp_rec(g):
    adv = max(2, min(16, g["adv"]))
    y0  = max(0, min(15, g["y0"]))
    rows = g["fg_rows"]
    h   = min(15, len(rows))
    wide = 1 if any(b > 255 for b in rows[:h]) else 0
    rec = bytearray([adv, (y0 << 4) | h, wide])
    for b in rows[:h]:
        if wide:
            rec.extend(struct.pack("<H", b & 0xFFFF))
        else:
            rec.append(b & 0xFF)
    return bytes(rec)

f9_offsets = []
f9_blob = bytearray()
for cp in ext_cps:
    f9_offsets.append(len(f9_blob))
    f9_blob.extend(encode_1bpp_rec(F9[cp]))

f1_map = bytearray()
f1_blob = bytearray()
f1_count = 0
for cp in ext_cps:
    if cp in F1:
        f1_map.extend(struct.pack("<HH", EXT_IDX[cp], len(f1_blob)))
        f1_blob.extend(encode_1bpp_rec(F1[cp]))
        f1_count += 1
f1_map.extend(struct.pack("<HH", 0xFFFF, 0))

print(f"1bpp packed: F9={len(f9_blob):,} B ({len(ext_cps)} glyphs) + offsets={len(f9_offsets)*2:,} B, F1={len(f1_blob):,} B ({f1_count} overrides)")

# 5. Build complete multi-page 4x8 keyboard covering 100% of ALL 585 F9 glyphs!
def chunk32(chars):
    return [chars[i:i+32] for i in range(0, len(chars), 32)]

raw_pages = []
def add_page(label, chars):
    assert len(chars) <= 32, f"Page {label} > 32 chars ({len(chars)})"
    padded = list(chars) + [" "] * (32 - len(chars))
    raw_pages.append((label, padded))

# Primary intuitive Russian + English pages first!
add_page("АБВ", list("АБВГДЕЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ"))
add_page("абв", list("абвгдежзийклмнопрстуфхцчшщъыьэюя"))
add_page("123+Ё", list("Ёё0123456789!?.,♂♀⚥🜬-/:&()…“”+=×"))
add_page("ABC", list("ABCDEFGHIJKLMNOPQRSTUVWXYZ.,!?'-"))
add_page("abc", list("abcdefghijklmnopqrstuvwxyz.,!?'-"))

# Categorize remaining F9 characters cleanly (ensuring 100% coverage of every single glyph!)
placed = set(ch for _, p in raw_pages for ch in p)
def remaining(pred):
    return [chr(cp) for cp in sorted(F9) if pred(cp) and chr(cp) not in placed]

# Extra Cyrillic (Ukrainian, Serbian, Macedonian, etc.)
cyr_extra = remaining(lambda cp: 0x0400 <= cp <= 0x04FF)
for i, ch in enumerate(chunk32(cyr_extra)):
    add_page("КИР+" if len(cyr_extra) <= 32 else f"КИР{i+1}", ch)
    placed.update(ch)

# Remaining ASCII punct + Symbols (skip space ' ' since padding/space is already on every page!)
ascii_sym = [c for c in remaining(lambda cp: 0x20 <= cp <= 0x7E) if c != " "]
gen_sym   = remaining(lambda cp: not (0x20 <= cp <= 0x7E or 0x00A0 <= cp <= 0x024F or 0x1E00 <= cp <= 0x1EFF or 0x0370 <= cp <= 0x03FF or 0x0400 <= cp <= 0x04FF or 0x1100 <= cp <= 0x11FF or 0x2160 <= cp <= 0x217F or 0x3040 <= cp <= 0x30FF))
sym_all = ascii_sym + gen_sym
placed.add(" ")
for i, ch in enumerate(chunk32(sym_all)):
    add_page("СИМ" if len(sym_all) <= 32 else f"СИМ{i+1}", ch)
    placed.update(ch)

# Latin Extended (accented European letters, ¡¢£¤¥§©®«»°±²³, ß/ẞ, etc.)
lat_ext = remaining(lambda cp: 0x00A0 <= cp <= 0x024F or 0x1E00 <= cp <= 0x1EFF)
for i, ch in enumerate(chunk32(lat_ext)):
    add_page(f"LAT{i+1}", ch)
    placed.update(ch)

# Greek (uppercase + lowercase + accents)
greek = remaining(lambda cp: 0x0370 <= cp <= 0x03FF)
for i, ch in enumerate(chunk32(greek)):
    add_page(f"GRK{i+1}", ch)
    placed.update(ch)

# Roman numerals (Ⅰ–Ⅻ, ⅰ–ⅻ)
roman = remaining(lambda cp: 0x2160 <= cp <= 0x217F)
# Hangul Jamo (15)
hangul = remaining(lambda cp: 0x1100 <= cp <= 0x11FF)
if roman:
    add_page("РИМ", roman)
    placed.update(roman)

# Japanese Hiragana (86)
hira = remaining(lambda cp: 0x3040 <= cp <= 0x309F)
for i, ch in enumerate(chunk32(hira)):
    add_page(f"ひら{i+1}", ch)
    placed.update(ch)

# Japanese Katakana (90)
kata = remaining(lambda cp: 0x30A0 <= cp <= 0x30FF)
for i, ch in enumerate(chunk32(kata)):
    add_page(f"カタ{i+1}", ch)
    placed.update(ch)

if hangul:
    add_page("ᄀᄂᄃ", hangul)
    placed.update(hangul)

# Catch-all for anything left over (should be empty!)
leftover = [chr(cp) for cp in sorted(F9) if chr(cp) not in placed]
if leftover:
    for i, ch in enumerate(chunk32(leftover)):
        add_page(f"ETC{i+1}", ch)
        placed.update(ch)

assert set(chr(cp) for cp in F9).issubset(placed), f"Missing from keyboard: {[hex(cp) for cp in F9 if chr(cp) not in placed]}"
NUM_PAGES = len(raw_pages)
print(f"Keyboard: {NUM_PAGES} pages covering ALL {len(F9)}/{len(F9)} F9 glyphs!")
for idx, (lbl, chs) in enumerate(raw_pages):
    nonsp = sum(1 for c in chs if c != " ")
    print(f"  Page {idx+1:2d}/{NUM_PAGES} [{lbl:5s}] ({nonsp:2d} glyphs): {''.join(chs[:16])} | {''.join(chs[16:])}")

# 6. Compile stubs.s + quetzal_ext.c + quetzal_declension.c -> raw binary at 0x09FF5300!
def build_hook_bin():
    stubs_s = os.path.join(OUT_DIR, "stubs.s")
    ext_c   = os.path.join(OUT_DIR, "quetzal_ext.c")
    decl_c  = os.path.join(OUT_DIR, "quetzal_declension.c")
    link_ld = os.path.join(OUT_DIR, "link.ld")
    o_stubs = "/tmp/q_stubs.o"
    o_ext   = "/tmp/q_ext.o"
    o_decl  = "/tmp/q_decl.o"
    elf     = "/tmp/q_hook.elf"
    binp    = "/tmp/q_hook.bin"

    subprocess.check_call([
        "clang", "--target=thumbv4t-none-eabi", "-mcpu=arm7tdmi", "-mthumb",
        "-c", stubs_s, "-o", o_stubs
    ])
    for src_c, obj_o in ((ext_c, o_ext), (decl_c, o_decl)):
        subprocess.check_call([
            "clang", "--target=thumbv4t-none-eabi", "-mcpu=arm7tdmi", "-mthumb",
            "-Os", "-ffreestanding", "-fno-builtin", "-fno-stack-protector",
            "-Wall", "-Wextra", "-Werror", "-c", src_c, "-o", obj_o
        ])
    subprocess.check_call([
        "ld.lld", "-T", link_ld, o_stubs, o_ext, o_decl, "-o", elf
    ])
    subprocess.check_call([
        "llvm-objcopy", "-O", "binary", elf, binp
    ])
    sym_out = subprocess.check_output(["llvm-objdump", "-t", elf], text=True)
    syms = {}
    for line in sym_out.splitlines():
        parts = line.split()
        if len(parts) >= 6 and parts[0] != "SYMBOL":
            try:
                addr = int(parts[0], 16)
                name = parts[-1]
                syms[name] = addr
            except ValueError:
                pass
    with open(binp, "rb") as f:
        code = f.read()
    print(f"Compiled Thumb hook binary: {len(code):,} bytes (fits in 0x{CODE_BUDGET:04X}={CODE_BUDGET:,} B)")
    assert len(code) <= CODE_BUDGET, f"Hook code too big ({len(code)} > 0x{CODE_BUDGET:04X})"
    return code, syms

hook_bin, syms = build_hook_bin()
for req in [
    "hook_render_fetch", "hook_render_decomp", "hook_width_loop", "hook_width_fd",
    "hook_str_expand", "hook_battle_str_expand", "ext_get_context_gender", "ext_ns_print_title",
    "ext_render_fetch_next", "ext_measure_dte_width",
    "hook_ns_col_x", "ext_ns_get_page", "ext_ns_get_col_count", "ext_ns_get_char_at",
    "ext_ns_get_caret_pos", "ext_ns_add_char", "ext_ns_del_char", "ext_ns_print_buf", "ext_ns_draw_kb_page",
    "ext_ns_trigger_swap", "ext_ns_select_page_swap", "ext_ns_state2_input", "ext_ns_print_top_bar",
    "ext_birch_pronoun_init", "hook_dex_size_q", "hook_dex_size_v",
    "ext_other_menu_build", "ext_other_menu_task", "ext_birch_after_skins",
    "ext_summary_wrap",
    "hook_dex_info_desc_q", "hook_dex_info_desc_v",
    "ext_dex_info_browse_q", "ext_dex_info_firstcap_q",
    "ext_dex_info_browse_v", "ext_dex_info_firstcap_v",
    "ext_storage_action_text",
]:
    assert req in syms, f"Missing symbol: {req}"
    print(f"  sym {req:22s} = 0x{syms[req]:08X}")

# 7. Load original ROM into mutable bytearray
with zipfile.ZipFile(ORIG_ZIP) as z:
    rom_name = [n for n in z.namelist() if n.lower().endswith(".gba")][0]
    rom = bytearray(z.read(rom_name))
print(f"\nLoaded {rom_name}: {len(rom):,} bytes")

# 8. Inject ALL 48 unique Russian 1-byte glyphs into ALL 9 Latin 2bpp ROM fonts!
def encode_glyph_2bpp(fg, sh):
    grid = [[3]*16 for _ in range(16)]
    for (x, y) in sh:
        if 0 <= x < 16 and 0 <= y < 16: grid[y][x] = 2
    for (x, y) in fg:
        if 0 <= x < 16 and 0 <= y < 16: grid[y][x] = 1
    buf = bytearray(64)
    for t in range(4):
        tx, ty = (t & 1) * 8, (t >> 1) * 8
        for ry in range(8):
            row = 0
            for rx in range(8):
                v = grid[ty + ry][tx + (7 - rx)]
                row |= (v << (rx * 2))
            struct.pack_into("<H", buf, t*16 + ry*2, row)
    return buf

ROM_FONTS = [
    ("F0_HP",       0x12FD3D0, 0x13053D0, F1),
    ("F1_SMNARROW", 0x13055D0, 0x130D5D0, F1),
    ("F2_MID",      0x130D7D0, 0x13157D0, F9),
    ("F3_NORM_UI",  0x13159D0, 0x131D9D0, F9),
    ("F4_NORM_DLG", 0x131DBD0, 0x1325BD0, F9),
    ("F5_NARROW",   0x1325DD0, 0x132DDD0, F9),
    ("F6_SMALL",    0x132DFD0, 0x1335FD0, F1),
    ("F7_SHORT",    0x13361D0, 0x133E1D0, F9),
    ("F8_NARROWER", 0x133E3D0, 0x13463D0, F9),
]
for fname, gbase, waddr, fsrc in ROM_FONTS:
    for ch, code in CYR_SLOT.items():
        g = fsrc[ord(ch)]
        adv = max(2, min(8, g["adv"]))
        off = gbase + code * 64
        rom[off:off+64] = encode_glyph_2bpp(g["fg"], g["sh"])
        rom[waddr + code] = adv
    # Also fix F0_HP '=' (0x35) width which was 0 in original ROM!
    if fname == "F0_HP" and rom[waddr + 0x35] == 0:
        rom[waddr + 0x35] = 5
print(f"Injected 48 unique Russian 1-byte glyphs into ALL 9 ROM font tables!")

# 9. Write compiled Thumb hook code @ 0x1FF5300
rom[CODE_BASE:CODE_BASE + len(hook_bin)] = hook_bin

# 10. Load all translated shard JSONs (if present), build shared DTE dictionary across entire Russian prose corpus!
import glob as _glob
from tools.patch_ui_graphics import patch_extended_ui_graphics, patch_ui_graphics

ORIG_ROM_COPY = bytes(rom)

MOM_DIALOGS = [
    (0x043DCA0, "Мама: …Верно.\nВсе мальчики уходят из дома.\vТак говорили по ТВ.\fАх да, проф. Оук рядом\nискал тебя.", "MOM (boy)"),
    (0x043DD10, "Мама: …Верно.\nВсе девочки мечтают о пути.\vТак говорили по ТВ.\fАх да, проф. Оук рядом\nискал тебя.", "MOM (girl)"),
]

RU_SHARD_FILES = [
    ("ui_battle", os.path.join(OUT_DIR, "translations", "strings_ui_battle_ru.json"), os.path.join(OUT_DIR, "translations", "extracted", "strings_ui_battle.json")),
    ("descriptions", os.path.join(OUT_DIR, "translations", "strings_descriptions_ru.json"), os.path.join(OUT_DIR, "translations", "extracted", "strings_descriptions.json")),
    ("pokedex", os.path.join(OUT_DIR, "translations", "strings_pokedex_ru.json"), os.path.join(OUT_DIR, "translations", "extracted", "strings_pokedex.json")),
]
for _sp in sorted(_glob.glob(os.path.join(OUT_DIR, "translations", "strings_scripts_*_ru.json"))):
    _ep = os.path.join(OUT_DIR, "translations", "extracted", os.path.basename(_sp).replace("_ru.json", ".json"))
    if os.path.exists(_ep):
        RU_SHARD_FILES.append((os.path.basename(_sp).replace(".json", ""), _sp, _ep))

_SECOND_TRAINER_RANGES = tuple((int(s["start"]), int(s["end"])) for s in SECOND_TRAINER_TABLES)

LOADED_SHARDS = []
dte_corpus = [enc_bytes(txt, add_end=True) for _, txt, _ in MOM_DIALOGS]
for _label, _rp, _ep in RU_SHARD_FILES:
    if os.path.exists(_rp) and os.path.exists(_ep):
        _ru_list = json.load(open(_rp, encoding="utf-8"))
        _ext_map = {e["addr"]: e for e in json.load(open(_ep, encoding="utf-8"))}
        _encoded = []
        _skipped_bin = 0
        for _e in _ru_list:
            _addr_int = int(_e["addr"], 16)
            if _label == "ui_battle" and is_skip_ui_entry(_addr_int, _e["en"]):
                _skipped_bin += 1
                continue
            if any(lo <= _addr_int < hi for lo, hi in _SECOND_TRAINER_RANGES):
                _skipped_bin += 1
                continue
            try:
                _bs = encode_pcs3_with_ctrl(_e["ru"], add_end=True, char_to_u16=CHAR_TO_U16)
            except ValueError as _exc:
                raise RuntimeError(f"Encode error in {_label} @ {_e['addr']}: {_exc} ({_e['ru']!r})")
            _ext = _ext_map[_e["addr"]]
            _encoded.append((_addr_int, int(_e["orig_len"]), _ext["refs"], _bs))
            if len(_bs) >= 4:
                dte_corpus.append(_bs)
        LOADED_SHARDS.append((_label, _encoded))
        _extra_note = f" (skipped {_skipped_bin} binary/ID entries)" if _skipped_bin else ""
        print(f"Loaded shard {_label:24s}: {len(_encoded):5d} strings{_extra_note}")

dte_table: DteTable = build_dictionary(dte_corpus)
dte_raw = serialize_dte_table(dte_table)

def align4(x): return (x + 3) & ~3

cur = DATA_BASE + 44  # sizeof(ExtHeader) = 44 bytes (2+2 + 8*4 + 4*2)

f9_offsets_off = align4(cur)
f9_offsets_bytes = struct.pack(f"<{len(f9_offsets)}H", *f9_offsets)
cur = f9_offsets_off + len(f9_offsets_bytes)

f9_blob_off = align4(cur)
cur = f9_blob_off + len(f9_blob)

f1_map_off = align4(cur)
cur = f1_map_off + len(f1_map)

f1_blob_off = align4(cur)
cur = f1_blob_off + len(f1_blob)

kb_pages_off = align4(cur)
kb_pages_bytes = bytearray()
for lbl, chs in raw_pages:
    for ch in chs:
        kb_pages_bytes.extend(struct.pack("<H", CHAR_TO_U16[ch]))
cur = kb_pages_off + len(kb_pages_bytes)

kb_names_off = align4(cur)
kb_names_bytes = bytearray()
for idx, (lbl, _) in enumerate(raw_pages):
    badge = f"L< {idx+1}/{NUM_PAGES} {lbl} >R"
    # Note: '<' and '>' are in F9! Check exact encoded length <= 27 + 0xFF
    bs = enc_bytes(badge, add_end=True)
    if len(bs) > 28:
        badge = f"L {idx+1}/{NUM_PAGES} {lbl} R"
        bs = enc_bytes(badge, add_end=True)
    assert len(bs) <= 28, f"Badge too long ({len(bs)} B): {badge}"
    kb_names_bytes.extend(bs + b"\xFF" * (28 - len(bs)))
cur = kb_names_off + len(kb_names_bytes)

dte_offsets_off = align4(cur)
dte_blob_off = dte_offsets_off + 2 * len(dte_table.entries)
cur = dte_offsets_off + len(dte_raw)

assert cur <= FREE_END, f"Overflowed 0x2000000! end=0x{cur:07X}"

# Write header + sections
hdr = struct.pack(
    "<HHIIIIIIIIHHHH",
    len(ext_cps), NUM_PAGES,
    0x08000000 + f9_offsets_off,
    0x08000000 + f9_blob_off,
    0x08000000 + f1_map_off,
    0x08000000 + f1_blob_off,
    0x08000000 + kb_pages_off,
    0x08000000 + kb_names_off,
    (0x08000000 + dte_offsets_off) if dte_table.entries else 0,
    (0x08000000 + dte_blob_off) if dte_table.entries else 0,
    len(dte_table.entries),
    0,
    CHAR_TO_U16["⚥"],
    CHAR_TO_U16["🜬"],
)
rom[DATA_BASE:DATA_BASE+44] = hdr
rom[f9_offsets_off:f9_offsets_off+len(f9_offsets_bytes)] = f9_offsets_bytes
rom[f9_blob_off:f9_blob_off+len(f9_blob)] = f9_blob
rom[f1_map_off:f1_map_off+len(f1_map)] = f1_map
rom[f1_blob_off:f1_blob_off+len(f1_blob)] = f1_blob
rom[kb_pages_off:kb_pages_off+len(kb_pages_bytes)] = kb_pages_bytes
rom[kb_names_off:kb_names_off+len(kb_names_bytes)] = kb_names_bytes
if dte_raw:
    rom[dte_offsets_off:dte_offsets_off+len(dte_raw)] = dte_raw

print(f"Wrote ExtData @ 0x{DATA_BASE:07X}..0x{cur:07X} ({cur - DATA_BASE:,} bytes; DTE={len(dte_table.entries)} entries, {len(dte_raw):,} B)")

# 11. Install clean Thumb trampoline hooks
#     Default (0-3 arg / mid-fn): ldr r3, [pc, #0]; bx r3; .word target|1  (clobbers r3)
#     preserve_r3=True (4-arg):   push {r3}; ldr r3, [pc, #...]; mov ip, r3; pop {r3}; bx ip; .word target|1
def write_jump_hook(rom_off, target_addr, total_bytes, label, preserve_r3=False):
    assert (rom_off & 1) == 0, f"{label} @ 0x{rom_off:06X} not 2-byte aligned!"
    if preserve_r3:
        if (rom_off & 3) == 2:
            assert total_bytes >= 14 and (total_bytes & 1) == 0
            patch = struct.pack("<HHHHHI", 0xB408, 0x4B01, 0x469C, 0xBC08, 0x4760, target_addr | 1)
            patch += struct.pack("<H", 0x46C0) * ((total_bytes - 14) // 2)
        else:
            assert total_bytes >= 16 and (total_bytes & 1) == 0
            patch = struct.pack("<HHHHHHI", 0xB408, 0x4B02, 0x469C, 0xBC08, 0x4760, 0x46C0, target_addr | 1)
            patch += struct.pack("<H", 0x46C0) * ((total_bytes - 16) // 2)
    elif (rom_off & 3) == 2:
        assert total_bytes >= 10 and (total_bytes & 1) == 0
        patch = struct.pack("<HHHI", 0x46C0, 0x4B00, 0x4718, target_addr | 1)
        patch += struct.pack("<H", 0x46C0) * ((total_bytes - 10) // 2)
    else:
        assert total_bytes >= 8 and (total_bytes & 1) == 0
        patch = struct.pack("<HHI", 0x4B00, 0x4718, target_addr | 1)
        patch += struct.pack("<H", 0x46C0) * ((total_bytes - 8) // 2)
    rom[rom_off:rom_off + total_bytes] = patch
    print(f"  [HOOK] {label:20s} @ 0x{rom_off:06X} -> 0x{target_addr|1:08X} ({total_bytes}B{' r3-safe' if preserve_r3 else ''})")

print("\nInstalling hooks:")
# Text rendering, width measurement, declension & battle gender placeholder expansion hooks
write_jump_hook(0x005A4C, syms["hook_render_fetch"],   12, "RenderText_fetch")
write_jump_hook(0x005D48, syms["hook_render_decomp"],  10, "RenderText_decomp")
write_jump_hook(0x00617C, syms["hook_width_loop"],      8, "GetStrWidth_loop")
write_jump_hook(0x006204, syms["hook_width_fd"],       10, "GetStrWidth_FD")
write_jump_hook(HOOK_ADDRS["str_expand"],        syms["hook_str_expand"],        12, "StrExpandPlaceh")
write_jump_hook(HOOK_ADDRS["battle_str_expand"], syms["hook_battle_str_expand"], 10, "BattleStrExpand")

# Naming Screen multi-page + 2-byte character support + Pokémon title prompt fix
write_jump_hook(0x158894, syms["ext_ns_get_page"],     18, "NS_GetCurPage")
write_jump_hook(0x1588B4, syms["ext_ns_get_page"],     18, "NS_GetPageOrder")
write_jump_hook(0x1589D8, syms["ext_ns_state2_input"],     16, "NS_State2_Input")
write_jump_hook(0x1593F0, syms["hook_ns_col_x"],           20, "NS_SetCursorColX")
write_jump_hook(0x159468, syms["ext_ns_trigger_swap"],     12, "NS_TriggerSwap")
write_jump_hook(0x1595B0, syms["ext_ns_get_col_count"],    12, "NS_GetColCount")
write_jump_hook(0x159C34, syms["ext_ns_select_page_swap"], 16, "NS_SelectSwap")
write_jump_hook(HOOK_ADDRS["ns_title_fn"], syms["ext_ns_print_title"], 12, "NS_PrintTitle")
write_jump_hook(0x15A07C, syms["ext_ns_get_char_at"],      12, "NS_GetCharAt")
write_jump_hook(0x15A0B0, syms["ext_ns_get_caret_pos"],    12, "NS_GetCaretPos")
write_jump_hook(0x15A148, syms["ext_ns_del_char"],         12, "NS_DelTextChar")
write_jump_hook(0x15A1A4, syms["ext_ns_add_char"],         12, "NS_AddTextChar")
write_jump_hook(0x15A374, syms["ext_ns_print_buf"],        12, "NS_PrintBuf")
write_jump_hook(0x15A448, syms["ext_ns_draw_kb_page"],     12, "NS_DrawKbPage")
write_jump_hook(0x15A554, syms["ext_ns_print_top_bar"],    12, "NS_PrintTopBar")

# Disable legacy English ’s / 'is' appender helper @ HOOK_ADDRS["legacy_apos_fn"]
_apos_off = HOOK_ADDRS["legacy_apos_fn"]
assert rom[_apos_off:_apos_off + 4] == b"\x30\xb5\x04\x1c", f"Unexpected bytes at legacy_apos_fn 0x{_apos_off:06X}"
rom[_apos_off:_apos_off + 4] = b"\x70\x47\xc0\x46"  # bx lr; nop
print(f"  [PATCH] LegacyApos_disable  @ 0x{_apos_off:06X} (bx lr; no more 's append)")

# Widen Start Menu window (AddStartMenuWindow @ 0x218120): left 22->21, width 7->8 (56px text budget)
_sm_off = HOOK_ADDRS["start_menu_win_tmpl"]
assert rom[_sm_off + 0x20:_sm_off + 0x22] == b"\x16\x21", "Unexpected Start Menu left opcode"
assert rom[_sm_off + 0x24:_sm_off + 0x26] == b"\x07\x23", "Unexpected Start Menu width opcode"
rom[_sm_off + 0x20:_sm_off + 0x22] = b"\x15\x21"  # movs r1, #21
rom[_sm_off + 0x24:_sm_off + 0x26] = b"\x08\x23"  # movs r3, #8
print(f"  [PATCH] StartMenu_widen     @ 0x{_sm_off:06X} (left=21, width=8 -> 64px / 56px text)")

# Shift New Game Setup menu left-column label X from 8 -> 4 px for extra Russian label headroom
assert rom[0x28B9F0:0x28B9F2] == b"\x08\x22" and rom[0x28BA18:0x28BA1A] == b"\x08\x22"
rom[0x28B9F0:0x28B9F2] = b"\x04\x22"  # movs r2, #4
rom[0x28BA18:0x28BA1A] = b"\x04\x22"  # movs r2, #4
print("  [PATCH] SetupMenu_leftX     @ 0x28B9F0/0x28BA18 (x=8 -> x=4 px)")

# NOP old (currentPage + 1) % 3 in HandlePageSwap (0x158CFE..0x158D17 = 26 bytes)
rom[0x158CFE:0x158D18] = struct.pack("<H", 0x46C0) * 13
print("  [PATCH] NS_PageSwap_mod     @ 0x158CFE (26B NOPs; ext_ns_handle_input/trigger_swap own page)")

# Always use clean blue tilemap[0] in SwapPage (0x15A508: ldrb r0, [r0] -> movs r0, #0)
assert rom[0x15A508:0x15A50A] == b"\x00\x78", f"Unexpected bytes at 0x15A508: {rom[0x15A508:0x15A50A].hex()}"
rom[0x15A508:0x15A50A] = b"\x00\x20"
print("  [PATCH] NS_SwapPage_bg      @ 0x15A508 (movs r0, #0 -> always clean blue tilemap)")

# Force SetCursorPos columnCount = 8 for ALL 21 pages (fixes OOB read of sColumnCounts[3] @ 0x120CC68
# where index 3 = 0 teleported the pink cursor sprite to x=0 on page 4/21 ABC!)
assert rom[0x1593E8:0x1593EC] == b"\x00\x19\x00\x78", f"Unexpected bytes at 0x1593E8: {rom[0x1593E8:0x1593EC].hex()}"
rom[0x1593E8:0x1593EC] = b"\x08\x20\xc0\x46"  # movs r0, #8; nop
print("  [PATCH] NS_SetCursor_colCnt @ 0x1593E8 (movs r0, #8; nop -> no OOB x=0 jump on page>=3)")

# Start ALL Naming Screens (Player, Box, Caught/Nickname, Walda) on Page 0 = Russian UPPERCASE ("АБВ")
# instead of vanilla KBPAGE_LETTERS_UPPER == 1 (which mapped to our Page 1 = lowercase "абв").
assert rom[0x1588EA:0x1588EC] == b"\x01\x21", f"Unexpected bytes at 0x1588EA: {rom[0x1588EA:0x1588EC].hex()}"
assert rom[0x158914:0x158916] == b"\x01\x21", f"Unexpected bytes at 0x158914: {rom[0x158914:0x158916].hex()}"
rom[0x1588EA:0x1588EC] = b"\x00\x21"  # movs r1, #0 -> sNamingScreen->currentPage = 0 (АБВ)
rom[0x158914:0x158916] = b"\x00\x21"  # movs r1, #0 -> draw Page 0 (АБВ) onto visible NS_BG1_WIN
for _tmpl_off in (0x120CD74, 0x120CD80, 0x120CD8C, 0x120CD98):
    assert rom[_tmpl_off] == 1, f"Unexpected initialPage at 0x{_tmpl_off:X}: {rom[_tmpl_off]}"
    rom[_tmpl_off] = 0
print("  [PATCH] NS_DefaultUpperPage @ 0x1588EA/0x158914 + templates (default Page 0 = АБВ uppercase)")

# Pokédex: native metric height/weight (dm/hg -> decimal-dot м/кг), remove hardcoded " ПОКЕМОН" suffix,
# and wire Pokédex STATS pixel-exact word-wrap + L/R/SELECT interactive paging.
write_jump_hook(HOOK_ADDRS["pokedex_print_height"],   syms["ext_pokedex_print_height_q"],      12, "Dex_PrintHeight_Q")
write_jump_hook(HOOK_ADDRS["pokedex_print_weight"],   syms["ext_pokedex_print_weight_q"],      12, "Dex_PrintWeight_Q")
write_jump_hook(HOOK_ADDRS["pokedex_vanilla_height"], syms["ext_pokedex_print_height_v"],      12, "Dex_PrintHeight_V")
write_jump_hook(HOOK_ADDRS["pokedex_vanilla_weight"], syms["ext_pokedex_print_weight_v"],      12, "Dex_PrintWeight_V")
write_jump_hook(HOOK_ADDRS["pokedex_stats_task"],     syms["ext_pokedex_stats_task"],           8, "DexStats_Task")
write_jump_hook(HOOK_ADDRS["pokedex_stats_move_desc"], syms["ext_pokedex_stats_print_move_desc"], 12, "DexStats_MoveDesc")
write_jump_hook(HOOK_ADDRS["pokedex_stats_abilities"], syms["ext_pokedex_stats_print_abilities"], 12, "DexStats_Abilities")
write_jump_hook(HOOK_ADDRS["buy_menu_print_desc"],     syms["hook_buy_menu_print_desc"],          24, "BuyMenu_PrintDesc")
write_jump_hook(HOOK_ADDRS["task_buy_menu"],           syms["ext_task_buy_menu"],                 12, "BuyMenu_Task")
write_jump_hook(HOOK_ADDRS["pokedex_size_q"],          syms["hook_dex_size_q"],                    8, "Dex_SizeBanner_Q")
write_jump_hook(HOOK_ADDRS["pokedex_size_v"],          syms["hook_dex_size_v"],                   10, "Dex_SizeBanner_V")
write_jump_hook(HOOK_ADDRS["other_menu_build"],        syms["ext_other_menu_build"],              12, "OtherMenu_Build")
write_jump_hook(HOOK_ADDRS["other_menu_task"],         syms["ext_other_menu_task"],               12, "OtherMenu_Task")
write_jump_hook(HOOK_ADDRS["birch_after_skins"],       syms["ext_birch_after_skins"],             12, "Birch_AfterSkins")
write_jump_hook(HOOK_ADDRS["summary_wrap"],            syms["ext_summary_wrap"],                  16, "Summary_Wrap", preserve_r3=True)
write_jump_hook(HOOK_ADDRS["dex_info_desc_q"],         syms["hook_dex_info_desc_q"],              24, "DexInfo_Desc_Q")
write_jump_hook(HOOK_ADDRS["dex_info_desc_v"],         syms["hook_dex_info_desc_v"],              24, "DexInfo_Desc_V")
write_jump_hook(HOOK_ADDRS["dex_info_browse_q"],       syms["ext_dex_info_browse_q"],              8, "DexInfo_Browse_Q")
write_jump_hook(HOOK_ADDRS["dex_info_firstcap_q"],     syms["ext_dex_info_firstcap_q"],            8, "DexInfo_FirstCap_Q")
write_jump_hook(HOOK_ADDRS["dex_info_browse_v"],       syms["ext_dex_info_browse_v"],              8, "DexInfo_Browse_V")
write_jump_hook(HOOK_ADDRS["dex_info_firstcap_v"],     syms["ext_dex_info_firstcap_v"],            8, "DexInfo_FirstCap_V")
write_jump_hook(HOOK_ADDRS["pc_storage_action_text"],  syms["ext_storage_action_text"],            8, "PC_StorageActionText")

# Birch intro: route BOY/GIRL confirmation to 4-pronoun selector (♂/♀/⚥/🜬) before character skin list
_birch_init_ptr = struct.pack("<I", syms["ext_birch_pronoun_init"] | 1)
assert rom[0x02E234:0x02E238] == struct.pack("<I", 0x0802E291)
assert rom[0x02E288:0x02E28C] == struct.pack("<I", 0x0802E4ED)
rom[0x02E234:0x02E238] = _birch_init_ptr
rom[0x02E288:0x02E28C] = _birch_init_ptr
print(f"  [PATCH] Birch_PronounMenu   @ 0x02E234 & 0x02E288 -> 0x{syms['ext_birch_pronoun_init']|1:08X}")

_cat_off = HOOK_ADDRS["pokedex_copy_category"] + 0x1A  # 0x25F8E2
assert rom[_cat_off:_cat_off + 4] == b"\x00\x21\x01\x70", f"Unexpected bytes at CopyMonCategoryText+0x1A: {rom[_cat_off:_cat_off + 4].hex()}"
rom[_cat_off:_cat_off + 4] = b"\x01\xbc\x00\x47"  # pop {r0}; bx r0 (return right after copying categoryName)
print(f"  [PATCH] Dex_NoCatSuffix     @ 0x{_cat_off:06X} (pop {{r0}}; bx r0 -> no trailing ' ПОКЕМОН')")

# 12. Patch core UI, start/region menu, naming screen labels, Mom's dialog, battle strings, and all 11 core tables
free_ptr = 0x1FF5190
overflow_start = align4(cur)
overflow_ptr = overflow_start

def alloc_small(bs):
    global free_ptr
    if free_ptr & 3: free_ptr = (free_ptr + 3) & ~3
    assert free_ptr + len(bs) <= CODE_BASE, "Small string pool overflow!"
    addr = free_ptr
    rom[addr:addr+len(bs)] = bs
    free_ptr += len(bs)
    return addr

def alloc_overflow(bs):
    global overflow_ptr
    if overflow_ptr & 3: overflow_ptr = (overflow_ptr + 3) & ~3
    assert overflow_ptr + len(bs) <= FREE_END, f"Overflow string pool exceeded 0x{FREE_END:07X}!"
    addr = overflow_ptr
    rom[addr:addr+len(bs)] = bs
    overflow_ptr += len(bs)
    return addr

def repoint_all(old_rom_off, new_rom_off):
    old_ptr = struct.pack("<I", 0x08000000 + old_rom_off)
    new_ptr = struct.pack("<I", 0x08000000 + new_rom_off)
    cnt, pos = 0, 0
    while True:
        idx = rom.find(old_ptr, pos)
        if idx == -1: break
        rom[idx:idx+4] = new_ptr
        cnt += 1
        pos = idx + 4
    return cnt

def patch_str(addr, ru_text, label, use_dte=False):
    end = ORIG_ROM_COPY.find(b"\xFF", addr)
    orig_len = (end - addr) + 1
    bs = enc_bytes(ru_text, add_end=True)
    if use_dte and dte_table.entries:
        bs = compress_pcs3(bs, dte_table)
    if len(bs) <= orig_len:
        rom[addr:addr+len(bs)] = bs
        for i in range(addr+len(bs), end+1): rom[i] = 0xFF
        print(f"  [IN-PLACE] {label:22s} @ 0x{addr:07X} ({len(bs)}/{orig_len} B)")
    else:
        new_addr = alloc_small(bs)
        refs = repoint_all(addr, new_addr)
        print(f"  [REPOINT]  {label:22s} 0x{addr:07X} -> 0x{new_addr:07X} ({len(bs)} B, {refs} refs)")

print("\nPatching core UI, naming screen, Mom's dialog, and battle strings:")

# 12b-first: Apply all 11 localized core tables from translations/tables_ru.json BEFORE 12a shards
# (uncompressed 1-byte Russian PCS3, full .sav compatibility, small ~2.4 KB overflow pool first!)
TABLES_RU_PATH = os.path.join(OUT_DIR, "translations", "tables_ru.json")
assert os.path.exists(TABLES_RU_PATH), f"Missing required {TABLES_RU_PATH}"
with open(TABLES_RU_PATH, encoding="utf-8") as f:
    tables_ru = json.load(f)

FIXED_TABLE_NAMES = (
    "gSpeciesNames",
    "gMoveNames",
    "gAbilityNames",
    "gItems",
    "gTypeNames",
    "gTrainerClassNames",
    "gTrainers",
)
PTR_TABLE_NAMES = (
    "gNatureNames",
    "gRegionMapEntries",
    "gRegionMapEntriesJohto",
    "gRegionMapSpecialAreas",
)

print("\nPatching core fixed-stride & pointer tables (translations/tables_ru.json):")
for tbl_name in FIXED_TABLE_NAMES:
    entries = tables_ru[tbl_name]["entries"]
    for e in entries:
        addr = int(e["addr"], 16)
        max_len = int(e["max_len"])
        bs = encode_pcs3_1byte(e["ru"], add_end=True)
        assert len(bs) <= max_len, f"{tbl_name}[{e['index']}] overflow: {len(bs)} > {max_len} ({e['ru']!r})"
        rom[addr:addr + len(bs)] = bs
        if len(bs) < max_len:
            rom[addr + len(bs):addr + max_len] = b"\x00" * (max_len - len(bs))
    print(f"  [FIXED]    {tbl_name:24s}: {len(entries):4d} entries patched in-place")

# Patch Quetzal's second trainer tables (gTrainers_Johto & gTrainers_Kanto, fixed-stride 1-byte PCS3)
_sec_tbls = tables_ru.get("second_trainer_tables", {})
for _spec in SECOND_TRAINER_TABLES:
    _tname = str(_spec["name"])
    _max_len = int(_spec["max_len"])
    _entries = _sec_tbls[_tname]["entries"]
    _patched_cnt = 0
    for _e in _entries:
        _addr = int(_e["addr"], 16)
        _bs = encode_pcs3_1byte(_e["ru"], add_end=True)
        assert len(_bs) <= _max_len, f"{_tname}[{_e['index']}] overflow: {len(_bs)} > {_max_len} ({_e['ru']!r})"
        rom[_addr:_addr + len(_bs)] = _bs
        if len(_bs) < _max_len:
            rom[_addr + len(_bs):_addr + _max_len] = b"\x00" * (_max_len - len(_bs))
        if _e["ru"]:
            _patched_cnt += 1
    print(f"  [2ND-TRN]  {_tname:24s}: {_patched_cnt:4d} nonempty / {len(_entries):4d} total patched in-place")

ptr_written = {}
for tbl_name in PTR_TABLE_NAMES:
    entries = tables_ru[tbl_name]["entries"]
    inplace_cnt = 0
    repoint_cnt = 0
    for e in entries:
        old_addr = int(e["addr"], 16)
        ptr_addr = int(e["ptr_addr"], 16)
        orig_len = int(e["orig_len"])
        bs = encode_pcs3_with_ctrl(e["ru"], add_end=True)
        if old_addr in ptr_written:
            target, prev_bs = ptr_written[old_addr]
            assert prev_bs == bs, f"Conflicting translations for shared addr 0x{old_addr:07X}"
            struct.pack_into("<I", rom, ptr_addr, 0x08000000 + target)
            continue
        if len(bs) <= orig_len:
            rom[old_addr:old_addr + len(bs)] = bs
            if len(bs) < orig_len:
                rom[old_addr + len(bs):old_addr + orig_len] = b"\xFF" * (orig_len - len(bs))
            ptr_written[old_addr] = (old_addr, bs)
            inplace_cnt += 1
        else:
            new_addr = alloc_overflow(bs)
            struct.pack_into("<I", rom, ptr_addr, 0x08000000 + new_addr)
            ptr_written[old_addr] = (new_addr, bs)
            repoint_cnt += 1
    print(f"  [PTR-TBL]  {tbl_name:24s}: {len(entries):4d} entries ({inplace_cnt} in-place, {repoint_cnt} repointed)")

HARDCODED_OVERRIDE_ADDRS = {
    0x1281E6B, 0x1281E74, 0x1281E7D, 0x19AA4C8, 0x19AA4D6,
    0x1288F8A, 0x1288F95, 0x1286024, 0x12875C4, 0x12875CA, 0x12875D0,
    0x043DCA0, 0x043DD10,
}

# 12a. Apply all loaded DTE-compressed Russian string shards using TWO-PASS packing:
#      Pass 1: Write every string that fits in-place; collect verified-unreferenced slack gaps
#              freed by DTE compression (leaving >= 1 byte 0xFF terminator safety margin).
#      Pass 2: Deduplicate & pack ALL overflowed strings into trailing overflow_ptr first,
#              then into verified-unreferenced in-place slack gaps!
if LOADED_SHARDS:
    print("\nPatching DTE-compressed translated string shards (2-pass with verified slack pool):")
    # Collect all 4-byte aligned ROM pointer values (0x08xxxxxx..0x09xxxxxx) to guarantee zero interior hits
    import array as _array
    _words = _array.array("I")
    _words.frombytes(ORIG_ROM_COPY[:len(ORIG_ROM_COPY) & ~3])
    _all_ptrs = {w - 0x08000000 for w in _words if 0x08000000 <= w < 0x0A000000}

    slack_blocks = []   # list of [start, end] writable slack ranges (no ROM pointers inside!)
    overflow_queue = [] # list of (_label, _addr, _orig_len, _refs, _comp)
    shard_totals = {}

    for _label, _items in LOADED_SHARDS:
        _ip = 0
        _raw_b = _cmp_b = 0
        for _addr, _orig_len, _refs, _bs in _items:
            if _addr in HARDCODED_OVERRIDE_ADDRS:
                continue
            _comp = compress_pcs3(_bs, dte_table) if dte_table.entries else _bs
            _raw_b += len(_bs)
            _cmp_b += len(_comp)
            if len(_comp) <= _orig_len:
                rom[_addr:_addr + len(_comp)] = _comp
                _rem = _orig_len - len(_comp)
                if _rem > 0:
                    rom[_addr + len(_comp):_addr + _orig_len] = b"\xFF" * _rem
                # Only reclaim slack >= 6 bytes with zero ROM pointers anywhere in [_addr+len(_comp), _addr+_orig_len)
                if _rem >= 6:
                    _s0 = _addr + len(_comp)
                    _s1 = _addr + _orig_len
                    # Also ensure no interior byte hits _all_ptrs (skip first byte after 0xFF just in case)
                    if not any(p in _all_ptrs for p in range(_s0, _s1)):
                        slack_blocks.append([_s0, _s1])
                _ip += 1
            else:
                overflow_queue.append((_label, _addr, _orig_len, _refs, _comp))
        shard_totals[_label] = [_ip, 0, 0, _raw_b, _cmp_b]

    # Sort slack blocks largest-first for tight packing; append verified zero-ref FREE_SPACE_CANDIDATES last
    slack_blocks.sort(key=lambda b: -(b[1] - b[0]))
    for _cand in FREE_SPACE_CANDIDATES:
        slack_blocks.append([int(_cand["start"]), int(_cand["end"])])
    total_slack = sum(b[1] - b[0] for b in slack_blocks)
    print(f"  [SLACK]    Verified {len(slack_blocks):,} unreferenced in-place slack gaps = {total_slack:,} B available")

    def alloc_slack_or_overflow(bs):
        # Pack into verified in-place slack gaps first so trailing 0xFF headroom stays positive!
        for blk in slack_blocks:
            if blk[1] - blk[0] >= len(bs):
                addr = blk[0]
                rom[addr:addr + len(bs)] = bs
                blk[0] += len(bs)
                return addr
        if (overflow_ptr + 3 + len(bs)) <= FREE_END:
            return alloc_overflow(bs)
        return None

    # Sort overflow queue longest-first + deduplicate identical compressed payloads
    overflow_queue.sort(key=lambda item: -len(item[4]))
    comp_dedup = {}
    _dedup_hits = 0
    _slack_used = 0
    _ovf_before = overflow_ptr
    for _label, _addr, _orig_len, _refs, _comp in overflow_queue:
        _old_ptr = struct.pack("<I", 0x08000000 + _addr)
        _valid_refs = [r for r in _refs if ORIG_ROM_COPY[r:r + 4] == _old_ptr]
        if not _valid_refs:
            shard_totals[_label][2] += 1
            continue
        if _comp in comp_dedup:
            _new_addr = comp_dedup[_comp]
            _dedup_hits += 1
        else:
            _before_ovf = overflow_ptr
            _new_addr = alloc_slack_or_overflow(_comp)
            if _new_addr is None:
                shard_totals[_label][2] += 1
                continue
            if overflow_ptr == _before_ovf:
                _slack_used += len(_comp)
            comp_dedup[_comp] = _new_addr
        _new_ptr = struct.pack("<I", 0x08000000 + _new_addr)
        for r in _valid_refs:
            rom[r:r + 4] = _new_ptr
        shard_totals[_label][1] += 1

    _tot_ip = _tot_rp = _tot_sk = _tot_raw = _tot_cmp = 0
    for _label, (_ip, _rp, _sk, _raw_b, _cmp_b) in shard_totals.items():
        _tot_ip += _ip; _tot_rp += _rp; _tot_sk += _sk; _tot_raw += _raw_b; _tot_cmp += _cmp_b
        _pct = (1.0 - _cmp_b / max(1, _raw_b)) * 100.0
        print(f"  [SHARD]    {_label:24s}: {_ip:5d} in-place, {_rp:4d} repointed, {_sk:3d} overflow ({_raw_b:,}->{_cmp_b:,} B, -{_pct:.1f}%)")
    print(f"  [TOTAL]    in-place={_tot_ip}, repointed={_tot_rp} (dedup={_dedup_hits}, slack={_slack_used:,} B, trail={overflow_ptr - _ovf_before:,} B), overflow={_tot_sk}, DTE={_tot_raw:,}->{_tot_cmp:,} B")

patch_str(0x1281E6B, "НОВАЯ ИГРА", "NEW GAME")
patch_str(0x1281E74, "ДАЛЕЕ", "CONTINUE")
patch_str(0x1281E7D, "ОПЦИИ", "OPTION")
patch_str(0x19AA4C8, "ВЫБЕРИ РЕГИОН", "CHOOSE REGION")
end_bar = ORIG_ROM_COPY.find(b"\xFF", 0x19AA4D6) + 1
bar_bs = bytes([0xF8, 0x00]) + enc_bytes("  ВЫБОР   ", False) + bytes([0xF8, 0x01]) + enc_bytes(" НАЗАД", True)
assert len(bar_bs) <= end_bar - 0x19AA4D6
rom[0x19AA4D6:0x19AA4D6+len(bar_bs)] = bar_bs
for j in range(0x19AA4D6+len(bar_bs), end_bar): rom[j] = 0xFF
print(f"  [RAW-INPLACE] REGION CONFIRM/BACK @ 0x19AA4D6 ({len(bar_bs)}/{end_bar-0x19AA4D6} B)")

patch_str(0x1288F8A, "ТВОЁ ИМЯ?", "YOUR NAME?")
patch_str(0x1288F95, "ИМЯ БОКСА?", "BOX NAME?")
# PC Storage default box prefix ("BOX" -> "БОКС") MUST be uncompressed 1-byte PCS3 (copied raw into SaveBlock3!)
patch_str(0x1286024, "БОКС", "PC BOX DEFAULT")
patch_str(0x12875C4, "АБВГ", "UPPER")
patch_str(0x12875CA, "абвг", "lower")
patch_str(0x12875D0, "123+Ё", "OTHERS")

for addr, txt, label in MOM_DIALOGS:
    patch_str(addr, txt, label, use_dte=True)

# 12c. Patch Naming Screen, DexNav, Type Badges, Poké Mart Кошелёк, Summary ribbon & Pokédex UI graphics
gfx_report = patch_ui_graphics(rom, ORIG_ROM_COPY)
ext_gfx_report = patch_extended_ui_graphics(rom, ORIG_ROM_COPY, alloc_overflow)
gfx_report.update(ext_gfx_report)
print("\nPatched UI tile graphics:")
for _gname, (_goff, _glen) in gfx_report.items():
    print(f"  [GFX]      {_gname:24s} @ 0x{_goff:07X} ({_glen} B)")

# 12d. Update GBA ROM header complement checksum @ 0xBD
_chk = (-(sum(rom[0xA0:0xBD]) + 0x19)) & 0xFF
rom[0xBD] = _chk
print(f"  [CHECKSUM] GBA header 0xBD = 0x{_chk:02X}")

# 13. Save ROM & report exact free space usage
with open(OUT_ROM, "wb") as f:
    f.write(rom)

used_total = (free_ptr - 0x1FF5190) + len(hook_bin) + (cur - DATA_BASE) + (overflow_ptr - overflow_start)
total_free = FREE_END - 0x1FF5190
print(f"\nDONE! Saved: {OUT_ROM} ({len(rom):,} bytes)")
print(f"Trailing 0xFF usage: {used_total:,} / {total_free:,} B ({used_total*100.0/total_free:.1f}%) — {FREE_END - overflow_ptr:,} B STILL FREE after overflow pool!")
print(f"  Small strings : {free_ptr - 0x1FF5190:,} B @ 0x1FF5190..0x{free_ptr:07X}")
print(f"  Thumb C hooks : {len(hook_bin):,} B @ 0x{CODE_BASE:07X}..0x{CODE_BASE+len(hook_bin):07X}")
print(f"  1bpp + KB data: {cur - DATA_BASE:,} B @ 0x{DATA_BASE:07X}..0x{cur:07X}")
print(f"  Overflow pool : {overflow_ptr - overflow_start:,} B @ 0x{overflow_start:07X}..0x{overflow_ptr:07X}")
