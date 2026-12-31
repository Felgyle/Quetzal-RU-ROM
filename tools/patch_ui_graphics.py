#!/usr/bin/env python3
"""
Patch baked-in 4bpp GBA UI graphics (raw and LZ77 0x10) in Pokémon Quetzal Alpha 9v1 in-place:
- Naming Screen right-side button sprites (0x120CF90 sprite sheet table):
  - tag=0 @ 0x1FE4D24 (40x24, 480 B): "BACK" -> "СТЕР", "B BUTTON" -> "КН. B"
  - tag=1 @ 0x1FE4F04 (40x24, 480 B): "OK" -> "ОК", "START ▶" -> "СТАРТ ▶"
  - tag=2 @ 0x1FE4AA4 (40x32, 640 B): "SELECT ▶" -> "ВЫБОР ▶"
- Naming Screen mode tab sprites (0x120CFB0..0x120CFC0):
  - tag=4 @ 0x1FE50E4 (24x8, 96 B): "UPPER" -> "АБВ"
  - tag=5 @ 0x1FE5184 (24x8, 96 B): "lower" -> "абв"
  - tag=6 @ 0x1FE5224 (24x8, 96 B): "others" -> "СИМ"
- DexNav UI tileset & tilemap (LZ77 0x10, in-place):
  - dexnav_ui_main @ 0x1977F2C (176 tiles, 5632 B decomp):
    WATER->ВОДА, SEARCH->ПОИСК, LAND->СУША, SEARCH LEVEL->УР. ПОИСКА,
    HIDDEN ABILITY->СКР. СПОС., BEACH->БЕРЕГ, HIDDEN->СКРЫТ., ITEMS->ПРЕДМ.
  - dexnav_ui_extra @ 0x1978680 (32x20 tilemap, 1280 B decomp):
    unlinks shared tile 94 at (25, 11) -> unused tile 162 for clean HIDDEN ABILITY editing.
- Starter Select / global 25-badge type icon sheets (LZ77 0x10, in-place, all 4 variant slots):
  - starter_type_badges_0..3 @ 0x1F86330..0x1F884A4 (25 x 32x16 badges, 6400 B decomp):
    localizes all 18 types + ?? MYST (-> ?? ТАЙН.) + Stellar + 5 Contest badges
    while preserving every left icon artwork, rounded border, and per-badge palette.
"""
from __future__ import annotations

from collections import defaultdict
import struct

from tools.rom_anchors import GFX_ANCHORS

NS_BACK_OFF = GFX_ANCHORS["ns_btn_back"]["off"]
NS_BACK_LEN = GFX_ANCHORS["ns_btn_back"]["size"]
NS_OK_OFF = GFX_ANCHORS["ns_btn_ok"]["off"]
NS_OK_LEN = GFX_ANCHORS["ns_btn_ok"]["size"]
NS_SELECT_OFF = GFX_ANCHORS["ns_btn_select"]["off"]
NS_SELECT_LEN = GFX_ANCHORS["ns_btn_select"]["size"]

# Crisp 5-row uppercase Russian/ASCII pixel font for small button labels (y=1..5 inside 7px strip)
FONT_5 = {
    "А": ["010", "101", "111", "101", "101"],
    "Б": ["111", "100", "110", "101", "110"],
    "В": ["110", "101", "110", "101", "110"],
    "Е": ["111", "100", "110", "100", "111"],
    "З": ["110", "001", "010", "001", "110"],
    "К": ["101", "101", "110", "101", "101"],
    "Н": ["101", "101", "111", "101", "101"],
    "О": ["010", "101", "101", "101", "010"],
    "П": ["111", "101", "101", "101", "101"],
    "Р": ["110", "101", "110", "100", "100"],
    "С": ["011", "100", "100", "100", "011"],
    "Т": ["111", "010", "010", "010", "010"],
    "Ы": ["1001", "1001", "1101", "1011", "1101"],
    "B": ["110", "101", "110", "101", "110"],
    "▶": ["100", "110", "111", "110", "100"],
    " ": ["0", "0", "0", "0", "0"],
    ".": ["0", "0", "0", "0", "1"],
}

# Crisp 7-row uppercase Russian pixel font for main yellow button faces ("СТЕР", "ОК")
FONT_7 = {
    "С": ["0111", "1000", "1000", "1000", "1000", "1000", "0111"],
    "Т": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "Е": ["1111", "1000", "1000", "1110", "1000", "1000", "1111"],
    "Р": ["1110", "1001", "1001", "1110", "1000", "1000", "1000"],
    "О": ["0110", "1001", "1001", "1001", "1001", "1001", "0110"],
    "К": ["1001", "1010", "1100", "1100", "1010", "1001", "1001"],
    "Н": ["1001", "1001", "1001", "1111", "1001", "1001", "1001"],
    "А": ["0110", "1001", "1001", "1111", "1001", "1001", "1001"],
    "З": ["1110", "0001", "0001", "0110", "0001", "0001", "1110"],
    "Д": ["00110", "01010", "01010", "01010", "11111", "10001", "00000"],
}

# 7-row 5px crisp uppercase Cyrillic for 24x8 Naming Screen mode tabs ("АБВ", "СИМ")
FONT_7_TAB = {
    "А": [
        "01110",
        "10001",
        "10001",
        "11111",
        "10001",
        "10001",
        "10001",
    ],
    "Б": [
        "11111",
        "10000",
        "10000",
        "11110",
        "10001",
        "10001",
        "11110",
    ],
    "В": [
        "11110",
        "10001",
        "10001",
        "11110",
        "10001",
        "10001",
        "11110",
    ],
    "С": [
        "01110",
        "10001",
        "10000",
        "10000",
        "10000",
        "10001",
        "01110",
    ],
    "И": [
        "10001",
        "10001",
        "10011",
        "10101",
        "11001",
        "10001",
        "10001",
    ],
    "М": [
        "10001",
        "11011",
        "10101",
        "10101",
        "10001",
        "10001",
        "10001",
    ],
}

# 7-row lowercase Cyrillic for 24x8 Naming Screen "lower" tab ("абв")
FONT_7_TAB_LOWER = {
    "а": [
        "00000",
        "00000",
        "01110",
        "00001",
        "01111",
        "10001",
        "01111",
    ],
    "б": [
        "00111",
        "01000",
        "10000",
        "11110",
        "10001",
        "10001",
        "01110",
    ],
    "в": [
        "00000",
        "00000",
        "11110",
        "10001",
        "11110",
        "10001",
        "11110",
    ],
}

# 7-row 4-5px uppercase Cyrillic font matching DexNav section headers and sidebar bars
FONT_7_DEX = {
    "А": ["0110", "1001", "1001", "1111", "1001", "1001", "1001"],
    "Б": ["1111", "1000", "1000", "1110", "1001", "1001", "1110"],
    "В": ["1110", "1001", "1001", "1110", "1001", "1001", "1110"],
    "Г": ["1111", "1000", "1000", "1000", "1000", "1000", "1000"],
    "Д": ["01110", "01010", "01010", "01010", "01010", "11111", "10001"],
    "Е": ["1111", "1000", "1000", "1110", "1000", "1000", "1111"],
    "И": ["1001", "1001", "1011", "1011", "1101", "1101", "1001"],
    "К": ["1001", "1001", "1010", "1100", "1010", "1001", "1001"],
    "М": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "О": ["0110", "1001", "1001", "1001", "1001", "1001", "0110"],
    "П": ["1111", "1001", "1001", "1001", "1001", "1001", "1001"],
    "Р": ["1110", "1001", "1001", "1110", "1000", "1000", "1000"],
    "С": ["0110", "1001", "1000", "1000", "1000", "1001", "0110"],
    "Т": ["111", "010", "010", "010", "010", "010", "010"],
    "У": ["1001", "1001", "1001", "0111", "0001", "1001", "0110"],
    "Ы": ["10001", "10001", "10001", "11101", "10101", "10101", "11101"],
    ".": ["0", "0", "0", "0", "0", "0", "1"],
    " ": ["0", "0", "0", "0", "0", "0", "0"],
}

# 7-row narrow (3-5px) crisp uppercase Cyrillic for 32x16 type badges & narrow DexNav LAND label
FONT_7_NARROW = {
    "А": ["010", "101", "101", "111", "101", "101", "101"],
    "Б": ["111", "100", "100", "110", "101", "101", "110"],
    "В": ["110", "101", "101", "110", "101", "101", "110"],
    "Г": ["111", "100", "100", "100", "100", "100", "100"],
    "Д": ["0110", "0101", "0101", "0101", "0101", "1111", "1001"],
    "Е": ["111", "100", "100", "110", "100", "100", "111"],
    "Ж": ["10101", "10101", "01110", "00100", "01110", "10101", "10101"],
    "З": ["110", "001", "001", "010", "001", "001", "110"],
    "И": ["1001", "1001", "1011", "1011", "1101", "1101", "1001"],
    "Й": ["0110", "0000", "1001", "1011", "1101", "1001", "1001"],
    "К": ["101", "101", "110", "110", "110", "101", "101"],
    "Л": ["011", "011", "101", "101", "101", "101", "101"],
    "М": ["1001", "1111", "1111", "1001", "1001", "1001", "1001"],
    "Н": ["101", "101", "101", "111", "101", "101", "101"],
    "О": ["010", "101", "101", "101", "101", "101", "010"],
    "П": ["111", "101", "101", "101", "101", "101", "101"],
    "Р": ["110", "101", "101", "110", "100", "100", "100"],
    "С": ["011", "100", "100", "100", "100", "100", "011"],
    "Т": ["111", "010", "010", "010", "010", "010", "010"],
    "У": ["101", "101", "101", "011", "001", "001", "110"],
    "Ф": ["00100", "01110", "10101", "10101", "01110", "00100", "00100"],
    "Х": ["101", "101", "101", "010", "101", "101", "101"],
    "Ц": ["1010", "1010", "1010", "1010", "1010", "1111", "0001"],
    "Ш": ["10101", "10101", "10101", "10101", "10101", "10101", "11111"],
    "Щ": ["101010", "101010", "101010", "101010", "101010", "111111", "000001"],
    "Ы": ["1001", "1001", "1001", "1101", "1011", "1011", "1101"],
    "Ь": ["100", "100", "100", "110", "101", "101", "110"],
    "Э": ["110", "001", "001", "011", "001", "001", "110"],
    "Ю": ["10010", "10101", "10101", "11101", "10101", "10101", "10010"],
    "Я": ["011", "101", "101", "011", "101", "101", "101"],
    ".": ["0", "0", "0", "0", "0", "0", "1"],
    " ": ["00", "00", "00", "00", "00", "00", "00"],
}

# 7-row Title-Case golden pixel font matching Poké Mart MONEY sprite ("Кошелёк")
FONT_7_MONEY = {
    "К": ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
    "о": ["0000", "0000", "0110", "1001", "1001", "1001", "0110"],
    "ш": ["00000", "00000", "10101", "10101", "10101", "10101", "11111"],
    "е": ["0000", "0000", "0110", "1001", "1111", "1000", "0111"],
    "л": ["0000", "0000", "0111", "0101", "0101", "0101", "1001"],
    "ё": ["1001", "0000", "0110", "1001", "1111", "1000", "0111"],
    "к": ["0000", "0000", "1001", "1010", "1100", "1010", "1001"],
}

# 6-row bold 2px-thick Cyrillic logo font matching Pokédex red header badge ("ПОКЕ / ДЕКС")
FONT_6_LOGO = {
    "П": [
        "11111111",
        "11111111",
        "11000011",
        "11000011",
        "11000011",
        "11000011",
    ],
    "О": [
        "01111110",
        "11111111",
        "11000011",
        "11000011",
        "11111111",
        "01111110",
    ],
    "К": [
        "11000111",
        "11001110",
        "11111100",
        "11111100",
        "11001110",
        "11000111",
    ],
    "Е": [
        "11111111",
        "11111111",
        "11111100",
        "11000000",
        "11111111",
        "11111111",
    ],
    "Д": [
        "001111100",
        "011000110",
        "011000110",
        "011000110",
        "111111111",
        "110000011",
    ],
    "С": [
        "01111110",
        "11111111",
        "11000000",
        "11000000",
        "11111111",
        "01111110",
    ],
}

# 8-row 2px-thick bold Cyrillic matching DexNav green "SEARCH" button -> "ПОИСК"
FONT_8_BOLD = {
    "П": [
        "1111111",
        "1111111",
        "1100011",
        "1100011",
        "1100011",
        "1100011",
        "1100011",
        "1100011",
    ],
    "О": [
        "0111110",
        "1111111",
        "1100011",
        "1100011",
        "1100011",
        "1100011",
        "1111111",
        "0111110",
    ],
    "И": [
        "1100011",
        "1100011",
        "1100111",
        "1101111",
        "1111011",
        "1110011",
        "1100011",
        "1100011",
    ],
    "С": [
        "0111110",
        "1111111",
        "1100000",
        "1100000",
        "1100000",
        "1100000",
        "1111111",
        "0111110",
    ],
    "К": [
        "1100011",
        "1100110",
        "1101100",
        "1111000",
        "1111100",
        "1100110",
        "1100011",
        "1100011",
    ],
}

# Chunky 2px-stroke 8px-tall bold Cyrillic font matching vanilla Pokédex top tabs (INFO/AREA/STATS/EVO/CRY/SIZE).
FONT_8_BOLD_TAB: dict[str, list[str]] = {
    "А": ["011110", "111111", "110011", "110011", "111111", "111111", "110011", "110011"],
    "В": ["111110", "111111", "110011", "111110", "111110", "110011", "111111", "111110"],
    "Е": ["11111", "11111", "11000", "11110", "11110", "11000", "11111", "11111"],
    "З": ["11110", "11111", "00011", "01110", "01110", "00011", "11111", "11110"],
    "И": ["110011", "110111", "110111", "111111", "111111", "111011", "111011", "110011"],
    "К": ["11011", "11011", "11110", "11100", "11100", "11110", "11011", "11011"],
    "М": ["1100011", "1110111", "1111111", "1101011", "1101011", "1100011", "1100011", "1100011"],
    "Н": ["11011", "11011", "11011", "11111", "11111", "11011", "11011", "11011"],
    "О": ["01110", "11111", "11011", "11011", "11011", "11011", "11111", "01110"],
    "Р": ["11110", "11111", "11011", "11111", "11110", "11000", "11000", "11000"],
    "С": ["01110", "11111", "11011", "11000", "11000", "11011", "11111", "01110"],
    "Т": ["111111", "111111", "001100", "001100", "001100", "001100", "001100", "001100"],
    "Ф": ["001100", "011110", "111111", "101101", "101101", "111111", "011110", "001100"],
    "Ы": ["1100011", "1100011", "1100011", "1111011", "1111011", "1101011", "1111011", "1111011"],
    "Э": ["01110", "11111", "11011", "00111", "00111", "11011", "11111", "01110"],
}

# Crisp 5x9 uppercase Cyrillic font for Pokédex START menu popup (0x1FCFDA8 / 0x1FD3904 / 0x1FD39F8)
# Matches exact 9px cap height (y=3..11) and 1px shadow style of vanilla 'BACK TO LIST'.
FONT_9_MENU: dict[str, list[str]] = {
    " ": ["000"] * 9,
    "А": ["01110", "10001", "10001", "10001", "11111", "10001", "10001", "10001", "10001"],
    "В": ["11110", "10001", "10001", "10001", "11110", "10001", "10001", "10001", "11110"],
    "Д": ["01110", "01010", "01010", "01010", "01010", "01010", "01010", "11111", "10001"],
    "Е": ["11111", "10000", "10000", "10000", "11110", "10000", "10000", "10000", "11111"],
    "З": ["01110", "10001", "00001", "00001", "00110", "00001", "00001", "10001", "01110"],
    "И": ["10001", "10001", "10001", "10011", "10101", "11001", "10001", "10001", "10001"],
    "К": ["10001", "10010", "10100", "11000", "11000", "10100", "10010", "10001", "10001"],
    "Л": ["01111", "01001", "01001", "01001", "01001", "01001", "01001", "01001", "10001"],
    "Н": ["10001", "10001", "10001", "10001", "11111", "10001", "10001", "10001", "10001"],
    "О": ["01110", "10001", "10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    "П": ["11111", "10001", "10001", "10001", "10001", "10001", "10001", "10001", "10001"],
    "Р": ["11110", "10001", "10001", "10001", "11110", "10000", "10000", "10000", "10000"],
    "С": ["01110", "10001", "10000", "10000", "10000", "10000", "10000", "10001", "01110"],
    "Т": ["11111", "00100", "00100", "00100", "00100", "00100", "00100", "00100", "00100"],
    "У": ["10001", "10001", "10001", "10001", "01111", "00001", "00001", "10001", "01110"],
    "Ц": ["10010", "10010", "10010", "10010", "10010", "10010", "10010", "11111", "00001"],
    "Ч": ["10001", "10001", "10001", "10001", "01111", "00001", "00001", "00001", "00001"],
    "Ы": ["10001", "10001", "10001", "10001", "11101", "10011", "10011", "10011", "11101"],
    "Ь": ["10000", "10000", "10000", "10000", "11110", "10001", "10001", "10001", "11110"],
}

# All 25 badges in starter_type_badges_0..3 (0..18 standard types + 9 ???/MYST + 19 Stellar + 20..24 Contest)
# No trailing abbreviation dots; every badge fits with >= 1px icon gap and >= 1px right inner margin.
TYPE_BADGE_LABELS_RU: tuple[str, ...] = (
    "НОРМ",   # 0: NORM
    "БОЕВ",   # 1: FIGHT
    "ПОЛЕТ",  # 2: FLYIN
    "ЯДОВ",   # 3: POISO
    "ЗЕМЛ",   # 4: GROUN
    "КАМН",   # 5: ROCK
    "ЖУК",    # 6: BUG
    "ПРИЗ",   # 7: GHOST
    "СТАЛЬ",  # 8: STEEL
    "ТАЙН",   # 9: ?? MYST (left icon has ??)
    "ОГОНЬ",  # 10: FIRE
    "ВОДА",   # 11: WATER
    "ТРАВА",  # 12: GRAS
    "ЭЛЕКТ",  # 13: ELECT
    "ПСИХ",   # 14: PSYCH
    "ЛЕД",    # 15: ICE
    "ДРАК",   # 16: DRAGO
    "ТЬМА",   # 17: DARK
    "ФЕЯ",    # 18: FAIRY
    "ЗВЕЗ",   # 19: STELL
    "КРУТ",   # 20: COOL
    "КРАС",   # 21: BEAUT
    "МИЛ",    # 22: CUTE
    "УМН",    # 23: SMART
    "СИЛА",   # 24: TOUGH
)


# ---------------------------------------------------------------------------
# GBA BIOS-compatible LZ77 0x10 codec (VRAM-safe: disp >= 2 always enforced)
# ---------------------------------------------------------------------------

def lz77_decompress(buf: bytes | bytearray, off: int = 0) -> tuple[bytes, int]:
    """Decompress GBA LZ77 0x10 stream starting at buf[off]. Returns (data, consumed_len)."""
    if buf[off] != 0x10:
        raise ValueError(f"Expected LZ77 0x10 header at 0x{off:X}, got 0x{buf[off]:02X}")
    decomp_len = struct.unpack_from("<I", buf, off)[0] >> 8
    out = bytearray()
    pos = off + 4
    while len(out) < decomp_len:
        flags = buf[pos]
        pos += 1
        for bit in range(8):
            if len(out) >= decomp_len:
                break
            if flags & (0x80 >> bit):
                b1 = buf[pos]
                b2 = buf[pos + 1]
                pos += 2
                length = (b1 >> 4) + 3
                disp = (((b1 & 0x0F) << 8) | b2) + 1
                if disp > len(out):
                    raise ValueError(f"LZ77 backreference disp={disp} exceeds output len={len(out)}")
                for _ in range(length):
                    out.append(out[-disp])
            else:
                out.append(buf[pos])
                pos += 1
    return bytes(out), pos - off


def lz77_validate_vram_safe(buf: bytes | bytearray, off: int = 0) -> bool:
    """Return True iff buf[off:] is a valid LZ77 0x10 stream with disp >= 2 on every match."""
    if off + 4 > len(buf) or buf[off] != 0x10:
        return False
    decomp_len = struct.unpack_from("<I", buf, off)[0] >> 8
    out_len = 0
    pos = off + 4
    while out_len < decomp_len:
        if pos >= len(buf):
            return False
        flags = buf[pos]
        pos += 1
        for bit in range(8):
            if out_len >= decomp_len:
                break
            if flags & (0x80 >> bit):
                if pos + 2 > len(buf):
                    return False
                b1 = buf[pos]
                b2 = buf[pos + 1]
                pos += 2
                length = (b1 >> 4) + 3
                disp = (((b1 & 0x0F) << 8) | b2) + 1
                if disp < 2 or disp > out_len:
                    return False
                out_len += length
            else:
                if pos >= len(buf):
                    return False
                pos += 1
                out_len += 1
    return out_len == decomp_len


def lz77_compress_vram(data: bytes | bytearray) -> bytes:
    """Optimal-DP GBA BIOS LZ77UnCompVram-safe compressor (min_len=3, max_len=18, 2 <= disp <= 4096)."""
    raw = bytes(data)
    n = len(raw)
    header = struct.pack("<I", 0x10 | (n << 8))
    if n == 0:
        return header

    # Step 1: For each position i, find the longest valid match with 2 <= disp <= 4096 and 3 <= length <= 18
    best_len = [0] * n
    best_disp = [0] * n
    buckets: dict[bytes, list[int]] = defaultdict(list)

    for i in range(n):
        if i + 3 <= n:
            key = raw[i : i + 3]
            cand_list = buckets.get(key)
            if cand_list:
                max_l = min(18, n - i)
                bl = 0
                bd = 0
                # Scan most recent candidates first for speed; keep window <= 4096 and disp >= 2
                for idx in range(len(cand_list) - 1, -1, -1):
                    p = cand_list[idx]
                    disp = i - p
                    if disp > 4096:
                        break
                    if disp < 2:
                        continue
                    l = 3
                    while l < max_l and raw[p + l] == raw[i + l]:
                        l += 1
                    if l > bl:
                        bl = l
                        bd = disp
                        if bl == max_l:
                            break
                best_len[i] = bl
                best_disp[i] = bd
            buckets[key].append(i)

    # Step 2: Exact minimum-bit backward DP (literal = 9 bits, match = 17 bits)
    cost = [0] * (n + 1)
    choice_len = [1] * n
    choice_disp = [0] * n
    for i in range(n - 1, -1, -1):
        best_c = 9 + cost[i + 1]
        best_l = 1
        best_d = 0
        bl = best_len[i]
        if bl >= 3:
            bd = best_disp[i]
            for l in range(3, bl + 1):
                c = 17 + cost[i + l]
                if c < best_c:
                    best_c = c
                    best_l = l
                    best_d = bd
        cost[i] = best_c
        choice_len[i] = best_l
        choice_disp[i] = best_d

    # Step 3: Emit GBA LZ77 0x10 flag-packed bitstream
    out = bytearray(header)
    pos = 0
    while pos < n:
        flag_idx = len(out)
        out.append(0)
        flags = 0
        for bit in range(8):
            if pos >= n:
                break
            l = choice_len[pos]
            if l >= 3:
                disp = choice_disp[pos]
                flags |= 0x80 >> bit
                d_enc = disp - 1
                b1 = ((l - 3) << 4) | ((d_enc >> 8) & 0x0F)
                b2 = d_enc & 0xFF
                out.append(b1)
                out.append(b2)
                pos += l
            else:
                out.append(raw[pos])
                pos += 1
        out[flag_idx] = flags

    return bytes(out)


# ---------------------------------------------------------------------------
# 4bpp tile helpers
# ---------------------------------------------------------------------------

def decode_4bpp_grid(rom: bytes | bytearray, off: int, size_bytes: int, tiles_per_row: int) -> list[list[int]]:
    ntiles = size_bytes // 32
    rows = (ntiles + tiles_per_row - 1) // tiles_per_row
    w, h = tiles_per_row * 8, rows * 8
    grid = [[0] * w for _ in range(h)]
    for t in range(ntiles):
        tx = (t % tiles_per_row) * 8
        ty = (t // tiles_per_row) * 8
        base = off + t * 32
        for py in range(8):
            for px4 in range(4):
                b = rom[base + py * 4 + px4]
                grid[ty + py][tx + px4 * 2] = b & 0xF
                grid[ty + py][tx + px4 * 2 + 1] = (b >> 4) & 0xF
    return grid


def encode_4bpp_grid(grid: list[list[int]], size_bytes: int, tiles_per_row: int) -> bytes:
    ntiles = size_bytes // 32
    out = bytearray(size_bytes)
    for t in range(ntiles):
        tx = (t % tiles_per_row) * 8
        ty = (t // tiles_per_row) * 8
        base = t * 32
        for py in range(8):
            for px4 in range(4):
                lo = grid[ty + py][tx + px4 * 2] & 0xF
                hi = grid[ty + py][tx + px4 * 2 + 1] & 0xF
                out[base + py * 4 + px4] = lo | (hi << 4)
    return bytes(out)


def _decode_single_tile(data: bytes | bytearray, tid: int) -> list[list[int]]:
    base = tid * 32
    g = [[0] * 8 for _ in range(8)]
    for py in range(8):
        for px4 in range(4):
            b = data[base + py * 4 + px4]
            g[py][px4 * 2] = b & 0xF
            g[py][px4 * 2 + 1] = (b >> 4) & 0xF
    return g


def _encode_single_tile(tile: list[list[int]]) -> bytes:
    out = bytearray(32)
    for py in range(8):
        for px4 in range(4):
            lo = tile[py][px4 * 2] & 0xF
            hi = tile[py][px4 * 2 + 1] & 0xF
            out[py * 4 + px4] = lo | (hi << 4)
    return bytes(out)


def _text_width(text: str, font: dict[str, list[str]], gap: int = 1) -> int:
    if not text:
        return 0
    return sum(len(font[ch][0]) for ch in text) + gap * (len(text) - 1)


def _draw_outlined_text(
    grid: list[list[int]],
    text: str,
    font: dict[str, list[str]],
    x_start: int,
    y_start: int,
    fg: int,
    outline: int,
    shadow: int | None = None,
    gap: int = 1,
) -> None:
    x = x_start
    coords: set[tuple[int, int]] = set()
    for ch in text:
        bmp = font[ch]
        w = len(bmp[0])
        for dy, row in enumerate(bmp):
            for dx, bit in enumerate(row):
                if bit == "1":
                    coords.add((x + dx, y_start + dy))
        x += w + gap

    h_lim = len(grid)
    w_lim = len(grid[0])
    for px, py in coords:
        for ox, oy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nx, ny = px + ox, py + oy
            if 0 <= nx < w_lim and 0 <= ny < h_lim and (nx, ny) not in coords:
                grid[ny][nx] = outline
        if shadow is not None:
            nx, ny = px + 1, py + 1
            if 0 <= nx < w_lim and 0 <= ny < h_lim and (nx, ny) not in coords:
                grid[ny][nx] = shadow
    for px, py in coords:
        if 0 <= px < w_lim and 0 <= py < h_lim:
            grid[py][px] = fg


def _draw_shadowed_text(
    grid: list[list[int]],
    text: str,
    font: dict[str, list[str]],
    x_start: int,
    y_start: int,
    fg: int,
    shadow: int | None = None,
    gap: int = 1,
) -> None:
    """Draw crisp pixel text with optional GBA-style bottom-right drop shadow (right, down, down-right)."""
    x = x_start
    coords: set[tuple[int, int]] = set()
    for ch in text:
        bmp = font[ch]
        w = len(bmp[0])
        for dy, row in enumerate(bmp):
            for dx, bit in enumerate(row):
                if bit == "1":
                    coords.add((x + dx, y_start + dy))
        x += w + gap

    h_lim = len(grid)
    w_lim = len(grid[0])
    if shadow is not None:
        for px, py in coords:
            for ox, oy in ((1, 0), (0, 1), (1, 1)):
                nx, ny = px + ox, py + oy
                if 0 <= nx < w_lim and 0 <= ny < h_lim and (nx, ny) not in coords:
                    grid[ny][nx] = shadow
    for px, py in coords:
        if 0 <= px < w_lim and 0 <= py < h_lim:
            grid[py][px] = fg


def _clear_button_face(grid: list[list[int]], x0: int, y0: int, x1: int, y1: int, bg: int) -> None:
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            grid[y][x] = bg


# ---------------------------------------------------------------------------
# 1. Existing Naming Screen right-side buttons (kept byte-identical)
# ---------------------------------------------------------------------------

def build_back_button(rom: bytes | bytearray) -> bytes:
    """Replace 'BACK' / 'B BUTTON' with 'СТЕР' / 'КН. B' preserving exact palette & frame."""
    grid = decode_4bpp_grid(rom, NS_BACK_OFF, NS_BACK_LEN, 5)
    # Exact vanilla indices: 1=white letter, 12=C yellow face, 13=D gold outline/shadow, 15=F dark label strip
    _clear_button_face(grid, 5, 4, 34, 12, 12)
    label_top = "СТЕР"
    tw = _text_width(label_top, FONT_7, gap=1)
    _draw_outlined_text(grid, label_top, FONT_7, (40 - tw) // 2, 5, fg=1, outline=13, shadow=13, gap=1)
    # Keep dark strip bg=15 (F), crisp white letters=1 (.) with slight gap so letters read cleanly
    _clear_button_face(grid, 3, 16, 36, 22, 15)
    label_bot = "КН. B"
    bw = _text_width(label_bot, FONT_5, gap=2)
    _draw_outlined_text(grid, label_bot, FONT_5, (40 - bw) // 2, 17, fg=1, outline=15, gap=2)
    return encode_4bpp_grid(grid, NS_BACK_LEN, 5)


def build_ok_button(rom: bytes | bytearray) -> bytes:
    """Replace 'OK' / 'START ▶' with 'ОК' / 'СТАРТ ▶' preserving exact palette & frame."""
    grid = decode_4bpp_grid(rom, NS_OK_OFF, NS_OK_LEN, 5)
    _clear_button_face(grid, 5, 2, 34, 10, 12)
    label_top = "ОК"
    tw = _text_width(label_top, FONT_7, gap=2)
    _draw_outlined_text(grid, label_top, FONT_7, (40 - tw) // 2, 3, fg=1, outline=13, shadow=13, gap=2)
    _clear_button_face(grid, 3, 14, 36, 20, 15)
    label_bot = "СТАРТ ▶"
    bw = _text_width(label_bot, FONT_5, gap=1)
    _draw_outlined_text(grid, label_bot, FONT_5, (40 - bw) // 2, 15, fg=1, outline=15, gap=1)
    return encode_4bpp_grid(grid, NS_OK_LEN, 5)


def build_select_button(rom: bytes | bytearray) -> bytes:
    """Replace 'SELECT ▶' label strip with 'ВЫБОР ▶' preserving exact palette & frame."""
    grid = decode_4bpp_grid(rom, NS_SELECT_OFF, NS_SELECT_LEN, 5)
    _clear_button_face(grid, 3, 19, 36, 25, 15)
    label_bot = "ВЫБОР ▶"
    bw = _text_width(label_bot, FONT_5, gap=1)
    _draw_outlined_text(grid, label_bot, FONT_5, (40 - bw) // 2, 20, fg=1, outline=15, gap=1)
    return encode_4bpp_grid(grid, NS_SELECT_LEN, 5)


# ---------------------------------------------------------------------------
# 2. Naming Screen mode tab buttons (24x8 raw 4bpp = 96 B each)
# ---------------------------------------------------------------------------

def _build_ns_mode_tab(
    label: str,
    font: dict[str, list[str]],
    bg: int,
    fg: int,
    shadow: int,
    gap: int = 2,
) -> bytes:
    grid = [[bg] * 24 for _ in range(8)]
    tw = _text_width(label, font, gap=gap)
    # Reserve 1px on the right for drop shadow
    x0 = max(0, (24 - (tw + 1)) // 2)
    _draw_shadowed_text(grid, label, font, x0, 0, fg=fg, shadow=shadow, gap=gap)
    return encode_4bpp_grid(grid, 96, 3)


def build_tab_upper(rom: bytes | bytearray) -> bytes:
    """Replace 'UPPER' (24x8, bg=7, fg=1, shadow=6) with 'АБВ'."""
    _ = rom
    return _build_ns_mode_tab("АБВ", FONT_7_TAB, bg=7, fg=1, shadow=6, gap=2)


def build_tab_lower(rom: bytes | bytearray) -> bytes:
    """Replace 'lower' (24x8, bg=9, fg=1, shadow=8) with 'абв'."""
    _ = rom
    return _build_ns_mode_tab("абв", FONT_7_TAB_LOWER, bg=9, fg=1, shadow=8, gap=2)


def build_tab_others(rom: bytes | bytearray) -> bytes:
    """Replace 'others' (24x8, bg=11, fg=1, shadow=10) with 'СИМ'."""
    _ = rom
    return _build_ns_mode_tab("СИМ", FONT_7_TAB, bg=11, fg=1, shadow=10, gap=2)


# ---------------------------------------------------------------------------
# 3. DexNav UI tileset & tilemap (LZ77 0x10)
# ---------------------------------------------------------------------------

def build_dexnav_ui(rom: bytes | bytearray) -> tuple[bytes, bytes]:
    """Localize all 8 DexNav BG text labels in dexnav_ui_main + dexnav_ui_extra.

    Returns (compressed_main, compressed_extra), both VRAM-safe LZ77 0x10 streams.
    """
    main_info = GFX_ANCHORS["dexnav_ui_main"]
    extra_info = GFX_ANCHORS["dexnav_ui_extra"]

    orig_tiles, _ = lz77_decompress(rom, main_info["off"])
    orig_tmap, _ = lz77_decompress(rom, extra_info["off"])

    tiles = bytearray(orig_tiles)
    tmap = bytearray(orig_tmap)

    # Verify tilemap invariant before unlinking shared tile 94 at (tx=25, ty=11) -> unused tile 162
    entry_25_11 = struct.unpack_from("<H", orig_tmap, (11 * 32 + 25) * 2)[0]
    if (entry_25_11 & 0x3FF) != 94:
        raise ValueError(
            f"Expected DexNav tilemap (25, 11) to reference tile 94, got {entry_25_11 & 0x3FF}"
        )
    orig_tmap_tids = {
        struct.unpack_from("<H", orig_tmap, idx * 2)[0] & 0x3FF
        for idx in range(len(orig_tmap) // 2)
    }
    if 162 in orig_tmap_tids:
        raise ValueError("DexNav tile 162 is already referenced in orig_tmap; cannot unlink tile 94 into it")
    # Copy tile 94's original pixels into tile 162 first so surrounding rows stay identical.
    tiles[162 * 32 : 163 * 32] = tiles[94 * 32 : 95 * 32]
    struct.pack_into("<H", tmap, (11 * 32 + 25) * 2, (entry_25_11 & ~0x3FF) | 162)

    # Render full 240x160 screen from tilemap + tileset
    screen = [[0] * 240 for _ in range(160)]
    for ty in range(20):
        for tx in range(30):
            entry = struct.unpack_from("<H", tmap, (ty * 32 + tx) * 2)[0]
            tid = entry & 0x3FF
            hflip = (entry >> 10) & 1
            vflip = (entry >> 11) & 1
            tile_g = _decode_single_tile(tiles, tid)
            for py in range(8):
                sy = 7 - py if vflip else py
                for px in range(8):
                    sx = 7 - px if hflip else px
                    screen[ty * 8 + py][tx * 8 + px] = tile_g[sy][sx]

    # 1. WATER -> ВОДА (tx=1..4, ty=1..2; x=12..36, y=14..21; bg=10/A, wave=7 at y=20..21)
    for y in range(14, 22):
        for x in range(12, 37):
            # Restore clean light blue water bg=10 (preserve wave ripples 7 on y=20..21)
            if y >= 20 and screen[y][x] == 7:
                continue
            screen[y][x] = 10
    _draw_shadowed_text(screen, "ВОДА", FONT_7_DEX, x_start=12, y_start=14, fg=15, shadow=4, gap=1)

    # 2. SEARCH -> ПОИСК (tx=21..27, ty=2..3; x=169..217, y=19..26; bg=9, bold 2px white=15)
    # Note: x=216 (col 0 of tx=27) was the right edge of 'H'; (A) icon starts at x=220 and is untouched!
    _clear_button_face(screen, 169, 19, 217, 26, 9)
    bw = _text_width("ПОИСК", FONT_8_BOLD, gap=2)
    _draw_shadowed_text(
        screen,
        "ПОИСК",
        FONT_8_BOLD,
        x_start=170 + (48 - bw) // 2,
        y_start=19,
        fg=15,
        shadow=None,
        gap=2,
    )

    # 3. LAND -> СУША (tx=0..2, ty=6..7; x=3..23, y=55..62; bg=9, preserve dark grass 6 tufts on y=60..62)
    for y in range(55, 63):
        for x in range(3, 24):
            if y >= 60 and screen[y][x] == 6:
                continue
            screen[y][x] = 9
    _draw_shadowed_text(screen, "СУША", FONT_7_NARROW, x_start=4, y_start=55, fg=15, shadow=4, gap=1)

    # 4. SEARCH LEVEL -> УР. ПОИСКА (tx=20..27, ty=8..9; x=162..223, y=71..77; bg=5, fg=15)
    _clear_button_face(screen, 162, 71, 223, 77, 5)
    _draw_shadowed_text(screen, "УР. ПОИСКА", FONT_7_DEX, x_start=163, y_start=71, fg=15, shadow=None, gap=1)

    # 5. HIDDEN ABILITY -> СКР. СПОС. (tx=20..28, ty=11..12; x=162..231, y=95..101; bg=5, fg=15)
    _clear_button_face(screen, 162, 95, 231, 101, 5)
    _draw_shadowed_text(screen, "СКР. СПОС.", FONT_7_DEX, x_start=163, y_start=95, fg=15, shadow=None, gap=1)

    # 6. BEACH -> БЕРЕГ (tx=1..4, ty=15; x=11..38, y=120..127; bg=12/C for y=120..125, 8 for y=126..127)
    _clear_button_face(screen, 11, 120, 38, 125, 12)
    _clear_button_face(screen, 11, 126, 38, 127, 8)
    _draw_shadowed_text(screen, "БЕРЕГ", FONT_7_DEX, x_start=12, y_start=120, fg=15, shadow=4, gap=1)

    # 7. HIDDEN -> СКРЫТ. (tx=12..16, ty=15; x=99..135, y=120..127; bg=5 for y=120..125, 2 for y=126..127)
    _clear_button_face(screen, 99, 120, 135, 125, 5)
    _clear_button_face(screen, 99, 126, 135, 127, 2)
    _draw_shadowed_text(screen, "СКРЫТ.", FONT_7_DEX, x_start=101, y_start=120, fg=15, shadow=4, gap=1)

    # 8. ITEMS -> ПРЕДМ. (tx=20..23, ty=14..15; x=162..191, y=119..125; bg=5, fg=15)
    _clear_button_face(screen, 162, 119, 191, 125, 5)
    _draw_shadowed_text(screen, "ПРЕДМ.", FONT_7_DEX, x_start=163, y_start=119, fg=15, shadow=None, gap=1)

    # Write back ONLY the modified unshared tile rectangles into `tiles`
    modified_tile_coords: list[tuple[int, int]] = (
        [(tx, ty) for ty in (1, 2) for tx in range(1, 5)]        # WATER
        + [(tx, ty) for ty in (2, 3) for tx in range(21, 28)]    # SEARCH (incl. tx=27 col 0 cleanup)
        + [(tx, ty) for ty in (6, 7) for tx in range(0, 3)]      # LAND
        + [(tx, ty) for ty in (8, 9) for tx in range(20, 28)]    # SEARCH LEVEL
        + [(tx, ty) for ty in (11, 12) for tx in range(20, 29)]  # HIDDEN ABILITY
        + [(tx, 15) for tx in range(1, 5)]                       # BEACH
        + [(tx, 15) for tx in range(12, 17)]                     # HIDDEN
        + [(tx, ty) for ty in (14, 15) for tx in range(20, 24)]  # ITEMS
    )
    modified_coord_set = set(modified_tile_coords)
    outside_tids = {
        struct.unpack_from("<H", tmap, (ty * 32 + tx) * 2)[0] & 0x3FF
        for ty in range(20)
        for tx in range(32)
        if (tx, ty) not in modified_coord_set
    }
    for tx, ty in modified_tile_coords:
        entry = struct.unpack_from("<H", tmap, (ty * 32 + tx) * 2)[0]
        if entry & 0x0C00:
            raise ValueError(f"Unexpected flipped tile in DexNav text region at ({tx}, {ty}): 0x{entry:04X}")
        tid = entry & 0x3FF
        if tid in outside_tids:
            raise ValueError(
                f"DexNav write-back tile {tid} at ({tx}, {ty}) is also referenced outside modified regions"
            )
        tile_g = [[screen[ty * 8 + py][tx * 8 + px] for px in range(8)] for py in range(8)]
        tiles[tid * 32 : (tid + 1) * 32] = _encode_single_tile(tile_g)

    comp_main = lz77_compress_vram(tiles)
    comp_extra = lz77_compress_vram(tmap)

    if len(comp_main) > main_info["size"]:
        raise ValueError(f"dexnav_ui_main compressed {len(comp_main)} B > slot {main_info['size']} B")
    if len(comp_extra) > extra_info["size"]:
        raise ValueError(f"dexnav_ui_extra compressed {len(comp_extra)} B > slot {extra_info['size']} B")

    return comp_main, comp_extra


# ---------------------------------------------------------------------------
# 4. Starter Select / global 25-badge type icon sheets (LZ77 0x10)
# ---------------------------------------------------------------------------

def build_starter_type_badges_sheet(rom: bytes | bytearray) -> bytes:
    """Build localized Russian 25-badge 32x16 type sheet (6400 B decomp) and compress with VRAM-safe LZ77."""
    base_info = GFX_ANCHORS["starter_type_badges_0"]
    orig_sheet, _ = lz77_decompress(rom, base_info["off"])
    out_sheet = bytearray(orig_sheet)

    for badge_idx, label in enumerate(TYPE_BADGE_LABELS_RU):
        base = badge_idx * 256
        grid = decode_4bpp_grid(orig_sheet, base, 256, 4)

        # Read exact per-badge background and foreground palette indices from original badge
        bg = grid[3][15]
        fg_set = {grid[y][x] for y in range(5, 12) for x in range(12, 31) if grid[y][x] != bg}
        if len(fg_set) != 1:
            raise ValueError(f"Badge {badge_idx} ({label}) expected 1 text fg color, got {sorted(fg_set)}")
        fg = next(iter(fg_set))

        # Clear old English text first (x=12..30, y=5..11)
        _clear_button_face(grid, 12, 5, 30, 11, bg)

        # Extract left icon pixels (y=4..12, x=2..11; outer border corners stay untouched)
        icon_pts = [
            (x, y, grid[y][x])
            for y in range(4, 13)
            for x in range(2, 12)
            if grid[y][x] != bg
        ]
        icon_coords = {(x, y) for x, y, _ in icon_pts}
        min_ix = min(x for x, _, _ in icon_pts)
        max_ix = max(x for x, _, _ in icon_pts)

        tw = _text_width(label, FONT_7_NARROW, gap=1)
        # Shift icon 1px left when it has left margin (min_ix >= 3) or text needs the room,
        # provided every shifted pixel lands strictly inside the badge interior.
        can_shift = all(
            (x >= 3 if y in (4, 12) else x >= 2)
            and ((x - 1, y) in icon_coords or grid[y][x - 1] == bg)
            for x, y, _ in icon_pts
        )
        if can_shift and (min_ix >= 3 or max_ix + 2 + tw > 30):
            for x, y, _ in icon_pts:
                grid[y][x] = bg
            for x, y, v in icon_pts:
                grid[y][x - 1] = v
            max_ix -= 1

        # Keep >= 1px pure-bg gap after icon (col max_ix + 1) and >= 1px right inner margin (col 30)
        text_min_x = max_ix + 2
        text_max_x = 29
        avail = text_max_x - text_min_x + 1
        if tw > avail:
            raise ValueError(
                f"Type badge {badge_idx} label {label!r} width {tw}px > available {avail}px "
                f"(x={text_min_x}..{text_max_x})"
            )
        _clear_button_face(grid, max_ix + 1, 5, 30, 11, bg)
        x0 = text_min_x + (avail - tw) // 2
        _draw_shadowed_text(grid, label, FONT_7_NARROW, x_start=x0, y_start=5, fg=fg, shadow=None, gap=1)

        out_sheet[base : base + 256] = encode_4bpp_grid(grid, 256, 4)

    comp = lz77_compress_vram(out_sheet)
    min_slot = min(GFX_ANCHORS[f"starter_type_badges_{i}"]["size"] for i in range(4))
    if len(comp) > min_slot:
        raise ValueError(f"starter_type_badges compressed {len(comp)} B > smallest slot {min_slot} B")
    return comp


# ---------------------------------------------------------------------------
# Main patcher entry point
# ---------------------------------------------------------------------------

def _verify_anchor_pointer(src: bytes | bytearray, name: str) -> None:
    info = GFX_ANCHORS[name]
    tbl_ptr = info.get("tbl_ptr")
    if tbl_ptr is None:
        return
    ptr_val = struct.unpack_from("<I", src, tbl_ptr)[0]
    expected_ptr = 0x08000000 + info["off"]
    if ptr_val != expected_ptr:
        raise ValueError(
            f"Unexpected pointer for {name} at 0x{tbl_ptr:07X}: got 0x{ptr_val:08X}, expected 0x{expected_ptr:08X}"
        )


def _write_lz77_in_place(rom: bytearray, name: str, comp: bytes) -> tuple[int, int]:
    info = GFX_ANCHORS[name]
    off = info["off"]
    slot_size = info["size"]
    if len(comp) > slot_size:
        raise ValueError(f"{name}: compressed {len(comp)} B exceeds slot {slot_size} B")
    if not lz77_validate_vram_safe(comp, 0):
        raise ValueError(f"{name}: LZ77 stream failed VRAM-safety (disp >= 2) check")
    rom[off : off + len(comp)] = comp
    if len(comp) < slot_size:
        rom[off + len(comp) : off + slot_size] = b"\x00" * (slot_size - len(comp))
    return (off, len(comp))


def patch_ui_graphics(rom: bytearray, orig_rom: bytes | bytearray | None = None) -> dict[str, tuple[int, int]]:
    """Patch Naming Screen, DexNav, and Starter Type Badge graphics in-place inside mutable ROM bytearray."""
    src = orig_rom if orig_rom is not None else rom

    # Verify Naming Screen sprite table entries (tags 0, 1, 2, 4, 5, 6)
    expected_ns = [
        (0, "ns_btn_back", 0x120CF90),
        (1, "ns_btn_ok", 0x120CF98),
        (2, "ns_btn_select", 0x120CFA0),
        (4, "ns_tab_upper", 0x120CFB0),
        (5, "ns_tab_lower", 0x120CFB8),
        (6, "ns_tab_others", 0x120CFC0),
    ]
    for exp_tag, anchor_name, entry_off in expected_ns:
        info = GFX_ANCHORS[anchor_name]
        sp, ssz, stag = struct.unpack_from("<IHH", src, entry_off)
        if sp - 0x08000000 != info["off"] or ssz != info["size"] or stag != exp_tag:
            raise ValueError(
                f"Unexpected Naming Screen sprite entry {anchor_name} (tag {exp_tag}): "
                f"ptr=0x{sp:08X} sz={ssz} tag={stag}"
            )

    for anchor_name in (
        "dexnav_ui_main",
        "dexnav_ui_extra",
        "starter_type_badges_0",
        "starter_type_badges_1",
        "starter_type_badges_2",
        "starter_type_badges_3",
    ):
        _verify_anchor_pointer(src, anchor_name)

    report: dict[str, tuple[int, int]] = {}

    # 1. Existing Naming Screen right-side buttons (keep exact keys & byte output)
    raw_patches = {
        "ns_back_button": (NS_BACK_OFF, build_back_button(src)),
        "ns_ok_button": (NS_OK_OFF, build_ok_button(src)),
        "ns_select_button": (NS_SELECT_OFF, build_select_button(src)),
        # 2. Naming Screen mode tab buttons
        "ns_tab_upper": (GFX_ANCHORS["ns_tab_upper"]["off"], build_tab_upper(src)),
        "ns_tab_lower": (GFX_ANCHORS["ns_tab_lower"]["off"], build_tab_lower(src)),
        "ns_tab_others": (GFX_ANCHORS["ns_tab_others"]["off"], build_tab_others(src)),
    }
    for name, (off, data) in raw_patches.items():
        rom[off : off + len(data)] = data
        report[name] = (off, len(data))

    # 3. DexNav UI tileset + tilemap (LZ77 0x10 in-place)
    comp_dex_main, comp_dex_extra = build_dexnav_ui(src)
    report["dexnav_ui_main"] = _write_lz77_in_place(rom, "dexnav_ui_main", comp_dex_main)
    report["dexnav_ui_extra"] = _write_lz77_in_place(rom, "dexnav_ui_extra", comp_dex_extra)

    # 4. Starter Select / global 25-badge type icon sheets (all 4 variant slots in-place)
    comp_badges = build_starter_type_badges_sheet(src)
    for i in range(4):
        key = f"starter_type_badges_{i}"
        report[key] = _write_lz77_in_place(rom, key, comp_badges)

    return report


# ---------------------------------------------------------------------------
# 5. Extended UI graphics: Poké Mart Кошелёк, Summary ribbon & Pokédex UI/tabs
# ---------------------------------------------------------------------------

def build_money_koshelek_sprite(rom: bytes | bytearray) -> bytes:
    """Build 64x32 (1024 B) Title-Case 'Кошелёк' sprite matching MONEY golden-yellow palette.

    Uses exact palette 0x1F8CAD4 golden indices (zero black index 15):
      13 = RGB(200,176,0) darker gold top
      12 = RGB(248,200,0) warm gold mid
      14 = RGB(248,224,0) bright yellow bottom
       6 = RGB(64,56,40)  original MONEY olive-brown outline
       2 = RGB(200,200,200) subtle bottom drop shadow
    """
    _ = rom
    grid = [[0] * 64 for _ in range(32)]
    label = "Кошелёк"
    x = 21
    y0 = 14
    coords: dict[tuple[int, int], int] = {}
    for ch in label:
        bmp = FONT_7_MONEY[ch]
        w = len(bmp[0])
        for dy, row in enumerate(bmp):
            if dy <= 1:
                col = 13
            elif dy <= 4:
                col = 12
            else:
                col = 14
            for dx, bit in enumerate(row):
                if bit == "1":
                    coords[(x + dx, y0 + dy)] = col
        x += w + 1

    # Draw 1px original MONEY outline (6) + subtle drop shadow (2)
    for px, py in coords:
        for ox, oy in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, -1), (-1, 1), (1, 1)):
            nx, ny = px + ox, py + oy
            if 0 <= nx < 64 and 0 <= ny < 32 and (nx, ny) not in coords:
                grid[ny][nx] = 6
    for px, py in coords:
        ny = py + 2
        if 0 <= px < 64 and 0 <= ny < 32 and grid[ny][px] == 0:
            grid[ny][px] = 2
    for (px, py), col in coords.items():
        grid[py][px] = col

    raw = encode_4bpp_grid(grid, 1024, 8)
    return lz77_compress_vram(raw)


def build_summary_ribbon_tilemap(rom: bytes | bytearray) -> bytes:
    """Extend Summary Screen red ДЕКС ribbon 2 tiles right & shift blue ЭВО ribbon 2 tiles right."""
    orig_tm, _ = lz77_decompress(rom, 0x1989028)
    tm = bytearray(orig_tm)
    # Row 0: cols 0..6 red (1), cols 7..8 seam (2,3), cols 9..14 blue (4), col 15 cap (5), cols 16..18 empty (0)
    r0 = [1, 1, 1, 1, 1, 1, 1, 2, 3, 4, 4, 4, 4, 4, 4, 5, 0, 0, 0]
    # Row 1: cols 0..7 red (6), col 8 seam (7), cols 9..14 blue (8), col 15 cap (9), cols 16..18 empty (0)
    r1 = [6, 6, 6, 6, 6, 6, 6, 6, 7, 8, 8, 8, 8, 8, 8, 9, 0, 0, 0]
    for c, v in enumerate(r0):
        struct.pack_into("<H", tm, c * 2, v)
    for c, v in enumerate(r1):
        struct.pack_into("<H", tm, (32 + c) * 2, v)
    return lz77_compress_vram(tm)


def build_pokedex_stat_labels_raw(rom: bytes | bytearray) -> bytes:
    """Redraw Pokédex list stat labels HP/AT/DE/SA/SD/SP -> ОЗ/АТ/ЗЩ/СА/СЗ/СК in 0x197DB9C (2048 B raw 4bpp)."""
    grid = decode_4bpp_grid(rom, 0x197DB9C, 2048, 8)
    # Clear only the left 16px label strip (cols 0..15, y=0..63); leave remaining tiles untouched
    _clear_button_face(grid, 0, 0, 15, 63, 0)
    labels = ("ОЗ", "АТ", "ЗЩ", "СА", "СЗ", "СК")
    ys = (1, 11, 21, 31, 41, 51)
    for lbl, y in zip(labels, ys):
        _draw_shadowed_text(grid, lbl, FONT_7_NARROW, x_start=1, y_start=y, fg=14, shadow=15, gap=1)
    return encode_4bpp_grid(grid, 2048, 8)


def _render_tilemap_to_screen(tiles: bytes | bytearray, tmap: bytes | bytearray, rows: int = 20) -> list[list[int]]:
    screen = [[0] * 240 for _ in range(rows * 8)]
    for ty in range(rows):
        for tx in range(30):
            entry = struct.unpack_from("<H", tmap, (ty * 32 + tx) * 2)[0]
            tid = entry & 0x3FF
            hf = (entry >> 10) & 1
            vf = (entry >> 11) & 1
            tg = _decode_single_tile(tiles, tid)
            for py in range(8):
                sy = 7 - py if vf else py
                for px in range(8):
                    sx = 7 - px if hf else px
                    screen[ty * 8 + py][tx * 8 + px] = tg[sy][sx]
    return screen


def _write_back_tile_rect(
    tiles: bytearray,
    tmap: bytes | bytearray,
    screen: list[list[int]],
    coords: list[tuple[int, int]],
    skip_tids: set[int] | None = None,
) -> None:
    skip = skip_tids or set()
    for tx, ty in coords:
        entry = struct.unpack_from("<H", tmap, (ty * 32 + tx) * 2)[0]
        tid = entry & 0x3FF
        if tid in skip or (entry & 0x0C00):
            continue
        tg = [[screen[ty * 8 + py][tx * 8 + px] for px in range(8)] for py in range(8)]
        tiles[tid * 32 : (tid + 1) * 32] = _encode_single_tile(tg)


def build_pokedex_main_tileset_and_menus(rom: bytes | bytearray) -> tuple[bytes, bytes, bytes]:
    """Localize Pokédex bottom buttons (START МЕНЮ / SELECT ПОИСК) & START popup menus (0x1FD3904 / 0x1FD39F8).

    Preserves the original English 'POKéDEX' red header logo untouched.
    """
    orig_tiles, _ = lz77_decompress(rom, 0x1FCFDA8)
    tmap, _ = lz77_decompress(rom, 0x1FD3BBC)
    orig_m4, _ = lz77_decompress(rom, 0x1FD3904)
    orig_m5, _ = lz77_decompress(rom, 0x1FD39F8)

    tiles = bytearray(orig_tiles)
    m4 = bytearray(orig_m4)
    m5 = bytearray(orig_m5)
    screen = _render_tilemap_to_screen(tiles, tmap, rows=20)

    # 1. Bottom START MENU / SELECT SEARCH labels (y=150..159; preserve right border at x=182..183!)
    for y in range(150, 160):
        for x in range(114, 181):
            screen[y][x] = 4 if y == 152 else 1
    w_menu = _text_width("МЕНЮ", FONT_7_NARROW, gap=1)
    _draw_shadowed_text(screen, "МЕНЮ", FONT_7_NARROW, 116 + (24 - w_menu) // 2, 151, fg=15, shadow=4, gap=1)
    w_srch = _text_width("ПОИСК", FONT_7_NARROW, gap=1)
    _draw_shadowed_text(screen, "ПОИСК", FONT_7_NARROW, 152 + (24 - w_srch) // 2, 151, fg=15, shadow=4, gap=1)
    bot_coords = [(tx, ty) for ty in (18, 19) for tx in range(14, 23)]
    _write_back_tile_rect(tiles, tmap, screen, bot_coords)

    # 2. START menu popup items (tiles 0x7B..0xC3 = 73 exclusive tiles in 0x1FCFDA8, zero overlap with main screen)
    #    Each item occupies 2 rows (16px tall) x up to 11 cols (tx=2..12 = 88px wide), white bg=1, fg=15, shadow=4.
    menu_items = {
        "back_list": "К СПИСКУ",
        "list_top": "В НАЧАЛО",
        "list_bottom": "В КОНЕЦ",
        "back_dex": "В ПОКЕДЕКС",
        "close_dex": "ЗАКРЫТЬ ДЕКС",
    }
    pool = list(range(0x7B, 0xC4))  # 73 tiles (123..195)
    pool_idx = 0
    item_tids: dict[str, tuple[list[int], list[int]]] = {}
    for key, label in menu_items.items():
        tw = _text_width(label, FONT_9_MENU, gap=1) + 1  # +1px right drop shadow
        n_cols = (tw + 7) // 8
        if n_cols > 11:
            raise ValueError(f"Pokédex START menu item {label!r} ({tw}px) exceeds 88px (11 tiles)")
        if pool_idx + n_cols * 2 > len(pool):
            raise ValueError("Out of menu tiles in 0x1FCFDA8 (0x7B..0xC3)")
        grid = [[1] * (n_cols * 8) for _ in range(16)]
        _draw_shadowed_text(grid, label, FONT_9_MENU, x_start=0, y_start=3, fg=15, shadow=4, gap=1)
        top_ids: list[int] = []
        bot_ids: list[int] = []
        for cx in range(n_cols):
            tid_t = pool[pool_idx]
            tid_b = pool[pool_idx + 1]
            pool_idx += 2
            top_ids.append(tid_t)
            bot_ids.append(tid_b)
            t_top = [[grid[py][cx * 8 + px] for px in range(8)] for py in range(8)]
            t_bot = [[grid[8 + py][cx * 8 + px] for px in range(8)] for py in range(8)]
            tiles[tid_t * 32 : (tid_t + 1) * 32] = _encode_single_tile(t_top)
            tiles[tid_b * 32 : (tid_b + 1) * 32] = _encode_single_tile(t_bot)
        item_tids[key] = (top_ids, bot_ids)

    def _fill_menu_rows(tm: bytearray, row_pairs: list[tuple[int, int, str]]) -> None:
        for rt, rb, key in row_pairs:
            top_ids, bot_ids = item_tids[key]
            for i in range(11):
                tx = 2 + i
                t_val = top_ids[i] if i < len(top_ids) else 0x0001
                b_val = bot_ids[i] if i < len(bot_ids) else 0x0001
                struct.pack_into("<H", tm, (rt * 16 + tx) * 2, t_val)
                struct.pack_into("<H", tm, (rb * 16 + tx) * 2, b_val)

    _fill_menu_rows(m4, [(3, 5, "back_list"), (7, 9, "list_top"), (11, 13, "list_bottom"), (15, 17, "close_dex")])
    _fill_menu_rows(
        m5,
        [(3, 5, "back_list"), (7, 9, "list_top"), (11, 13, "list_bottom"), (15, 17, "back_dex"), (19, 21, "close_dex")],
    )
    return lz77_compress_vram(tiles), lz77_compress_vram(m4), lz77_compress_vram(m5)


def _patch_1d_sprite_region(
    sheet: bytearray,
    start_tid: int,
    w_tiles: int,
    h_tiles: int,
    label: str,
    x_start: int,
    y_start: int,
    underline_y: int | None = None,
) -> None:
    w_px = w_tiles * 8
    h_px = h_tiles * 8
    grid = [[0] * w_px for _ in range(h_px)]
    _draw_shadowed_text(grid, label, FONT_7_NARROW, x_start=x_start, y_start=y_start, fg=15, shadow=4, gap=1)
    if underline_y is not None:
        for x in range(w_px):
            grid[underline_y][x] = 15
            if underline_y + 1 < h_px:
                grid[underline_y + 1][x] = 4
    raw = encode_4bpp_grid(grid, w_tiles * h_tiles * 32, w_tiles)
    sheet[start_tid * 32 : (start_tid + w_tiles * h_tiles) * 32] = raw


def build_pokedex_list_sprites(rom: bytes | bytearray) -> tuple[bytes, bytes]:
    """Localize SEEN/OWN/HOENN/NATIONAL in both Pokédex sprite sheets (0x1FD0D48 & 0x1FD13D4)."""
    out: list[bytes] = []
    for addr in (0x1FD0D48, 0x1FD13D4):
        orig_s, _ = lz77_decompress(rom, addr)
        s = bytearray(orig_s)
        # SEEN (64x16 @ tiles 64..79) -> ВИДЕНО, OWN (64x16 @ tiles 96..111) -> ПОЙМАНО
        _patch_1d_sprite_region(s, 64, 8, 2, "ВИДЕНО", x_start=16, y_start=6)
        _patch_1d_sprite_region(s, 96, 8, 2, "ПОЙМАНО", x_start=16, y_start=6)
        # HOENN (32x16 @ tiles 160..167) -> ХОЭНН, NATIONAL (32x16 @ tiles 168..175) -> НАЦИОН.
        _patch_1d_sprite_region(s, 160, 4, 2, "ХОЭНН", x_start=2, y_start=4, underline_y=12)
        _patch_1d_sprite_region(s, 168, 4, 2, "НАЦИОН.", x_start=1, y_start=4, underline_y=12)
        out.append(lz77_compress_vram(s))
    return out[0], out[1]


_POKEDEX_TABS: tuple[tuple[str, int, int], ...] = (
    ("ИНФО", 20, 48),
    ("АРЕА", 55, 84),
    ("СТАТЫ", 91, 128),
    ("ЭВО", 135, 157),
    ("РЫК", 164, 186),
    ("РАЗМ", 193, 221),
)


def _draw_tab_word(grid: list[list[int]], label: str, x0: int, x1: int, y0: int, active: bool) -> None:
    _clear_button_face(grid, x0, max(0, y0 - 1), x1, min(len(grid) - 1, y0 + 9), 7)
    tw = _text_width(label, FONT_8_BOLD_TAB, gap=1)
    avail = x1 - x0 + 1
    sx = x0 + max(1, (avail - tw) // 2)
    fg = 1 if active else 6
    outline = 15 if active else 9
    # Full 8-neighbor bold outline matching vanilla INFO/AREA/STATS/EVO/CRY/SIZE
    x = sx
    coords: set[tuple[int, int]] = set()
    for ch in label:
        bmp = FONT_8_BOLD_TAB[ch]
        w = len(bmp[0])
        for dy, row in enumerate(bmp):
            for dx, bit in enumerate(row):
                if bit == "1":
                    coords.add((x + dx, y0 + dy))
        x += w + 1
    h_lim = len(grid)
    w_lim = len(grid[0])
    for px, py in coords:
        for ox in (-1, 0, 1):
            for oy in (-1, 0, 1):
                if ox == 0 and oy == 0:
                    continue
                nx, ny = px + ox, py + oy
                if 0 <= nx < w_lim and 0 <= ny < h_lim and (nx, ny) not in coords:
                    grid[ny][nx] = outline
    for px, py in coords:
        if 0 <= px < w_lim and 0 <= py < h_lim:
            grid[py][px] = fg


def _patch_tab_bar_in_tileset(tiles: bytearray, tmap: bytes | bytearray) -> None:
    screen = _render_tilemap_to_screen(tiles, tmap, rows=2)
    for label, x0, x1 in _POKEDEX_TABS:
        # Detect active (contains white=1 or black=15) vs inactive (pink=6 / maroon=9)
        sample_cols = {screen[y][x] for y in range(3, 11) for x in range(x0, x1 + 1)}
        active = bool(sample_cols & {1, 15})
        _draw_tab_word(screen, label, x0, x1, y0=3, active=active)
    coords = [(tx, ty) for ty in (0, 1) for tx in range(2, 28)]
    # Never overwrite pure-red separator tile 7 or arrow tiles at cols 0..1 / 28..29
    _write_back_tile_rect(tiles, tmap, screen, coords, skip_tids={7})


def build_pokedex_top_tab_tilesets(rom: bytes | bytearray) -> dict[int, bytes]:
    """Localize top tab bar (ИНФО/АРЕА/СТАТЫ/ЭВО/РЫК/РАЗМ) in chunky bold Cyrillic across all 3 Pokédex subscreen tilesets."""
    specs = [
        (0x1FD1A60, [0x1FD3E08, 0x1FD3FAC]),
        (0x1FD2184, [0x1FD4308]),
        (0x1FD2504, [0x1FD45D4, 0x1FD475C]),
    ]
    result: dict[int, bytes] = {}
    for t_addr, map_addrs in specs:
        orig_t, _ = lz77_decompress(rom, t_addr)
        tiles = bytearray(orig_t)
        for m_addr in map_addrs:
            tmap, _ = lz77_decompress(rom, m_addr)
            _patch_tab_bar_in_tileset(tiles, tmap)
        if t_addr == 0x1FD1A60:
            # Also patch AREA active tab alt tiles (top 117..120, bot 125..128) in 0x1FD1A60
            area_g = [[7] * 32 for _ in range(16)]
            for tx in range(4):
                top_t = _decode_single_tile(tiles, 117 + tx)
                bot_t = _decode_single_tile(tiles, 125 + tx)
                for py in range(8):
                    for px in range(8):
                        area_g[py][tx * 8 + px] = top_t[py][px]
                        area_g[8 + py][tx * 8 + px] = bot_t[py][px]
            _draw_tab_word(area_g, "АРЕА", 0, 31, y0=3, active=True)
            for tx in range(4):
                t_top = [[area_g[py][tx * 8 + px] for px in range(8)] for py in range(8)]
                t_bot = [[area_g[8 + py][tx * 8 + px] for px in range(8)] for py in range(8)]
                tiles[(117 + tx) * 32 : (118 + tx) * 32] = _encode_single_tile(t_top)
                tiles[(125 + tx) * 32 : (126 + tx) * 32] = _encode_single_tile(t_bot)
            # Extend Name/Category white box (tiles 0x4B..0x4E) down by 2 px (y=45->47) so
            # Cyrillic descenders (р, у, ф, д, ц, щ at y=44..45) sit cleanly inside white!
            card_bot_tiles: dict[int, list[list[int]]] = {
                0x4B: (
                    [[1, 1, 1, 1, 1, 1, 15, 1]] * 6
                    + [[1, 1, 1, 1, 1, 1, 5, 15], [1, 1, 1, 1, 1, 1, 1, 5]]
                ),
                0x4C: [[1] * 8] * 7 + [[15] * 8],
                0x4D: [[1] * 8] * 7 + [[15] * 8],
                0x4E: (
                    [[1, 1, 1, 1, 1, 15, 3, 3]] * 6
                    + [[1, 1, 1, 1, 15, 5, 3, 3], [15, 15, 15, 15, 5, 3, 3, 3]]
                ),
            }
            for tid, g_tile in card_bot_tiles.items():
                tiles[tid * 32 : (tid + 1) * 32] = _encode_single_tile(g_tile)
        result[t_addr] = lz77_compress_vram(tiles)
    return result


def build_pc_storage_ui(rom: bytes | bytearray) -> bytes:
    """Localize PC Storage UI tileset 0x1FE40A8 (PKMN DATA -> О ПОКЕМОНЕ, PARTY POKéMON -> МОЙ ОТРЯД, DAYCARE -> ПИТОМНИК)."""
    orig_t, _ = lz77_decompress(rom, 0x1FE40A8)
    tiles = bytearray(orig_t)

    def _unpack_strip(top_ids: list[int], bot_ids: list[int]) -> list[list[int]]:
        w = len(top_ids) * 8
        g = [[0] * w for _ in range(16)]
        for cx, (tt, tb) in enumerate(zip(top_ids, bot_ids)):
            t_g = _decode_single_tile(tiles, tt)
            b_g = _decode_single_tile(tiles, tb)
            for py in range(8):
                for px in range(8):
                    g[py][cx * 8 + px] = t_g[py][px]
                    g[8 + py][cx * 8 + px] = b_g[py][px]
        return g

    def _pack_strip(g: list[list[int]], top_ids: list[int], bot_ids: list[int]) -> None:
        for cx, (tt, tb) in enumerate(zip(top_ids, bot_ids)):
            t_g = [[g[py][cx * 8 + px] for px in range(8)] for py in range(8)]
            b_g = [[g[8 + py][cx * 8 + px] for px in range(8)] for py in range(8)]
            tiles[tt * 32 : (tt + 1) * 32] = _encode_single_tile(t_g)
            tiles[tb * 32 : (tb + 1) * 32] = _encode_single_tile(b_g)

    # 1. PKMN DATA (tids 1..8 / 17..24, 64x16) -> О ПОКЕМОНЕ (gold gradient E/A/5, outline 3, bg 2)
    pk_top, pk_bot = list(range(1, 9)), list(range(17, 25))
    g_pk = _unpack_strip(pk_top, pk_bot)
    _clear_button_face(g_pk, 4, 4, 60, 13, 2)
    label_pk = "О ПОКЕМОНЕ"
    tw_pk = _text_width(label_pk, FONT_7_NARROW, gap=1)
    x_pk = 4 + (57 - tw_pk) // 2
    coords_pk: dict[tuple[int, int], int] = {}
    cx_cur = x_pk
    for ch in label_pk:
        bmp = FONT_7_NARROW[ch]
        w = len(bmp[0])
        for dy, row in enumerate(bmp):
            col = 14 if dy <= 2 else (10 if dy <= 4 else 5)
            for dx, bit in enumerate(row):
                if bit == "1":
                    coords_pk[(cx_cur + dx, 5 + dy)] = col
        cx_cur += w + 1
    for px, py in coords_pk:
        for ox in (-1, 0, 1):
            for oy in (-1, 0, 1):
                if ox == 0 and oy == 0:
                    continue
                nx, ny = px + ox, py + oy
                if 0 <= nx < 64 and 4 <= ny <= 12 and (nx, ny) not in coords_pk:
                    g_pk[ny][nx] = 3
    for (px, py), col in coords_pk.items():
        g_pk[py][px] = col
    _pack_strip(g_pk, pk_top, pk_bot)

    # 2. PARTY POKéMON (tids 40..47, 102 / 56..63, 103, 72x16) -> МОЙ ОТРЯД (fg=8, shadow=7, bg=14/E)
    pt_top = [40, 41, 42, 43, 44, 45, 46, 47, 102]
    pt_bot = [56, 57, 58, 59, 60, 61, 62, 63, 103]
    g_pt = _unpack_strip(pt_top, pt_bot)
    _clear_button_face(g_pt, 5, 4, 66, 11, 14)
    label_pt = "МОЙ ОТРЯД"
    tw_pt = _text_width(label_pt, FONT_7_NARROW, gap=1) + 1
    _draw_shadowed_text(g_pt, label_pt, FONT_7_NARROW, 5 + (62 - tw_pt) // 2, 4, fg=8, shadow=7, gap=1)
    _pack_strip(g_pt, pt_top, pt_bot)

    # 3. DAYCARE active (tids 76..79, 112..116 / 92..95, 128..132, 72x16) -> ПИТОМНИК (fg=14/E, shadow=9, bg=8)
    dc_on_top = [76, 77, 78, 79, 112, 113, 114, 115, 116]
    dc_on_bot = [92, 93, 94, 95, 128, 129, 130, 131, 132]
    g_dc_on = _unpack_strip(dc_on_top, dc_on_bot)
    _clear_button_face(g_dc_on, 5, 5, 66, 12, 8)
    label_dc = "ПИТОМНИК"
    tw_dc = _text_width(label_dc, FONT_7_NARROW, gap=1) + 1
    _draw_shadowed_text(g_dc_on, label_dc, FONT_7_NARROW, 5 + (62 - tw_dc) // 2, 5, fg=14, shadow=9, gap=1)
    _pack_strip(g_dc_on, dc_on_top, dc_on_bot)

    # 4. DAYCARE inactive (tids 117..125 / 133..141, 72x16) -> ПИТОМНИК (fg=9, shadow=None, bg=8)
    dc_off_top = list(range(117, 126))
    dc_off_bot = list(range(133, 142))
    g_dc_off = _unpack_strip(dc_off_top, dc_off_bot)
    _clear_button_face(g_dc_off, 5, 5, 66, 12, 8)
    _draw_shadowed_text(g_dc_off, label_dc, FONT_7_NARROW, 5 + (62 - tw_dc) // 2, 5, fg=9, shadow=None, gap=1)
    _pack_strip(g_dc_off, dc_off_top, dc_off_bot)

    return lz77_compress_vram(tiles)


def _write_or_repoint_lz77(
    rom: bytearray,
    orig_rom: bytes | bytearray,
    orig_off: int,
    comp: bytes,
    ptr_refs: list[int],
    alloc_fn,
) -> tuple[int, int]:
    if not lz77_validate_vram_safe(comp, 0):
        raise ValueError(f"LZ77 @ 0x{orig_off:07X} failed VRAM-safety check")
    _, orig_clen = lz77_decompress(orig_rom, orig_off)
    if len(comp) <= orig_clen:
        rom[orig_off : orig_off + len(comp)] = comp
        if len(comp) < orig_clen:
            rom[orig_off + len(comp) : orig_off + orig_clen] = b"\x00" * (orig_clen - len(comp))
        return (orig_off, len(comp))
    new_off = alloc_fn(comp)
    new_ptr = struct.pack("<I", 0x08000000 + new_off)
    old_ptr = struct.pack("<I", 0x08000000 + orig_off)
    for r in ptr_refs:
        if orig_rom[r : r + 4] != old_ptr:
            raise ValueError(f"Pointer mismatch at 0x{r:06X}: expected 0x{0x08000000 + orig_off:08X}")
        rom[r : r + 4] = new_ptr
    return (new_off, len(comp))


PRONOUN_PALETTE_SLOTS: dict[int, int] = {
    # Slots 8/9 are already native blue (♂); slots 10..15 are pure zero (0x0000) in Birch & std dialog palettes.
    10: 31 | (10 << 5) | (20 << 10),  # Pink fg (♀)
    11: 31 | (22 << 5) | (26 << 10),  # Pink shadow (♀)
    12: 19 | (7 << 5) | (27 << 10),   # Purple fg (⚥)
    13: 26 | (20 << 5) | (30 << 10),  # Purple shadow (⚥)
    14: 15 | (15 << 5) | (16 << 10),  # Gray fg (🜬)
    15: 25 | (25 << 5) | (26 << 10),  # Gray shadow (🜬)
}


def patch_pronoun_text_palettes(
    rom: bytearray,
    orig_rom: bytes | bytearray,
) -> dict[str, tuple[int, int]]:
    """Populate unused slots 10..15 in Birch intro (0x04E3A9C) and standard dialog/menu (0x12C21BC) palettes."""
    report: dict[str, tuple[int, int]] = {}
    for name, off in (("birch_text_pal", 0x04E3A9C), ("std_dialog_pal", 0x12C21BC)):
        # Verify slots 10..15 are untouched 0x0000 in the original ROM before patching
        assert orig_rom[off + 20 : off + 32] == b"\x00" * 12, f"Unexpected non-zero slots 10..15 at 0x{off:07X}"
        for idx, rgb555 in PRONOUN_PALETTE_SLOTS.items():
            struct.pack_into("<H", rom, off + idx * 2, rgb555)
        report[name] = (off, 12)
    return report


def patch_extended_ui_graphics(
    rom: bytearray,
    orig_rom: bytes | bytearray,
    alloc_fn,
) -> dict[str, tuple[int, int]]:
    """Patch Poké Mart Кошелёк, Summary ribbon + EVO X, and Pokédex main UI & top tabs."""
    report: dict[str, tuple[int, int]] = {}

    # 1. Poké Mart MONEY -> Кошелёк (64x32 OamData @ 0x120D040, SpriteSheet @ 0x120D06C)
    comp_money = build_money_koshelek_sprite(orig_rom)
    # Switch OamData attr1 size 2 (32x16 = 0x8000) -> 3 (64x32 = 0xC000) and sheet size 0x100 -> 0x400
    assert orig_rom[0x120D040 : 0x120D044] == b"\x00\x40\x00\x80", "Unexpected MONEY OamData"
    rom[0x120D042 : 0x120D044] = b"\x00\xC0"
    struct.pack_into("<H", rom, 0x120D070, 0x0400)
    report["mart_money_koshelek"] = _write_or_repoint_lz77(
        rom, orig_rom, 0x1F8CC3C, comp_money, [0x120D06C], alloc_fn
    )

    # 2. Summary Screen START ДЕКС / SELECT ЭВО ribbon (0x1989028) + centered X offsets (x=6, x=74)
    comp_rib = build_summary_ribbon_tilemap(orig_rom)
    report["summary_ribbon_map"] = _write_or_repoint_lz77(
        rom, orig_rom, 0x1989028, comp_rib, [0x296E98], alloc_fn
    )
    assert orig_rom[0x297408 : 0x29740A] == b"\x03\x22", "Unexpected Summary DEX X opcode"
    rom[0x297408] = 0x06  # movs r2, #6 (centers "[START] ДЕКС" inside 0..64 red ribbon)
    assert orig_rom[0x29741E : 0x297420] == b"\x36\x22", "Unexpected Summary EVO X opcode"
    rom[0x29741E] = 0x4A  # movs r2, #74 (centers "[SELECT] ЭВО" inside 67..125 blue ribbon)

    # 3. Pokédex HP/AT/DE/SA/SD/SP raw 4bpp labels @ 0x197DB9C
    raw_stats = build_pokedex_stat_labels_raw(orig_rom)
    rom[0x197DB9C : 0x197DB9C + len(raw_stats)] = raw_stats
    report["pokedex_stat_labels"] = (0x197DB9C, len(raw_stats))

    # 4. Pokédex main list tileset (0x1FCFDA8, keeps English POKéDEX logo, localizes MENU/SEARCH + START popups),
    #    START popup tilemaps (0x1FD3904 / 0x1FD39F8) & sprite sheets (0x1FD0D48 / 0x1FD13D4).
    #    Original English subscreen top tabs (INFO/AREA/STATS/EVO/CRY/SIZE) are intentionally preserved untouched.
    comp_dex, comp_m4, comp_m5 = build_pokedex_main_tileset_and_menus(orig_rom)
    report["pokedex_main_tiles"] = _write_or_repoint_lz77(
        rom, orig_rom, 0x1FCFDA8, comp_dex, [0x27DDA0], alloc_fn
    )
    report["pokedex_start_menu4"] = _write_or_repoint_lz77(
        rom, orig_rom, 0x1FD3904, comp_m4, [0x27DDAC], alloc_fn
    )
    report["pokedex_start_menu5"] = _write_or_repoint_lz77(
        rom, orig_rom, 0x1FD39F8, comp_m5, [0x27DDD8], alloc_fn
    )
    spr0, spr1 = build_pokedex_list_sprites(orig_rom)
    report["pokedex_list_spr0"] = _write_or_repoint_lz77(
        rom, orig_rom, 0x1FD0D48, spr0, [0x197E65C], alloc_fn
    )
    report["pokedex_list_spr1"] = _write_or_repoint_lz77(
        rom, orig_rom, 0x1FD13D4, spr1, [0x197E664], alloc_fn
    )

    # 5. Pokédex 3 subscreen top-tab tilesets in chunky bold Russian font (ИНФО/АРЕА/СТАТЫ/ЭВО/РЫК/РАЗМ)
    tab_refs = {
        0x1FD1A60: [0x282720, 0x282740],
        0x1FD2184: [0x282760, 0x282780],
        0x1FD2504: [0x2827A8, 0x2827D4],
    }
    for t_addr, comp_t in build_pokedex_top_tab_tilesets(orig_rom).items():
        report[f"pokedex_tabs_{t_addr:07X}"] = _write_or_repoint_lz77(
            rom, orig_rom, t_addr, comp_t, tab_refs[t_addr], alloc_fn
        )

    # 6. PC Storage System UI tileset (0x1FE40A8: PKMN DATA -> О ПОКЕМОНЕ, PARTY POKéMON -> МОЙ ОТРЯД, DAYCARE -> ПИТОМНИК)
    comp_pc = build_pc_storage_ui(orig_rom)
    report["pc_storage_ui"] = _write_or_repoint_lz77(
        rom, orig_rom, 0x1FE40A8, comp_pc, [0x129544], alloc_fn
    )

    # 7. Pronoun text palette colors (pink ♀, purple ⚥, gray 🜬 in unused slots 10..15 of Birch & std dialog palettes)
    report.update(patch_pronoun_text_palettes(rom, orig_rom))

    return report


def _preview_ascii(data: bytes, tpr: int) -> str:
    grid = decode_4bpp_grid(data, 0, len(data), tpr)
    chars = " .:-=+*#%@ABCDEF"
    return "\n".join("".join(chars[v] for v in row) for row in grid)


if __name__ == "__main__":
    import os
    import zipfile

    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ORIG_ZIP = os.path.join(repo_root, "Quetzal English Alpha 9v1.zip")
    with zipfile.ZipFile(ORIG_ZIP, "r") as z:
        orig = z.read([n for n in z.namelist() if n.lower().endswith(".gba")][0])
    for title, data, tpr in [
        ("BACK -> СТЕР / КН. B", build_back_button(orig), 5),
        ("OK -> ОК / СТАРТ▶", build_ok_button(orig), 5),
        ("SELECT -> ВЫБОР▶", build_select_button(orig), 5),
        ("UPPER -> АБВ", build_tab_upper(orig), 3),
        ("lower -> абв", build_tab_lower(orig), 3),
        ("others -> СИМ", build_tab_others(orig), 3),
    ]:
        print(f"=== {title} ===")
        print(_preview_ascii(data, tpr))
