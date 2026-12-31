#!/usr/bin/env python3
"""Complete ROM Text & Fixed-Table Extractor for Pokémon Quetzal Alpha 9v1.

Reads strictly read-only from the untouched English ROM inside:
  /home/felgyle/Рабочий стол/Quetzal English Alpha 9v1.zip

Extracts:
  - translations/extracted/tables.json:
      Verified fixed-stride & structured name tables:
      gSpeciesNames, gMoveNames, gAbilityNames, gItems (names + desc ptrs),
      gTypeNames, gNatureNames, gRegionMapEntries, gTrainerClassNames, gTrainers.
  - translations/extracted/strings_ui_battle.json
  - translations/extracted/strings_descriptions.json
  - translations/extracted/strings_pokedex.json
  - translations/extracted/strings_scripts_01.json .. strings_scripts_NN.json
  - translations/extracted/manifest.json

Exports `extract_ctrl_sig(raw_bytes: bytes) -> list[tuple]` for build-time validation.
"""
from __future__ import annotations

import bisect
import json
import os
import struct
import sys
import zipfile
from typing import Any

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from tools.dte_codec import FC_ARG_LENGTHS, fc_token_len
from tools.rom_anchors import SECOND_TRAINER_TABLES, TAG_CASE_EXT, TAG_CASE_GEN, TAG_GENDER_MF

ORIG_ZIP = os.path.join(REPO_ROOT, "Quetzal English Alpha 9v1.zip")
OUT_DIR = os.path.join(REPO_ROOT, "translations", "extracted")

# F4_NORM_DLG 256-byte glyph advance width table in Quetzal Alpha 9v1 ROM
F4_WIDTH_TABLE_ADDR = 0x1325BD0

# Verified code/rodata/script ROM regions (excludes graphics/tilemap/audio banks
# so random sprite pixels like 0x08444444 are never misread as pointers or strings).
PTR_SOURCE_RANGES: tuple[tuple[int, int], ...] = (
    (0x0000000, 0x05F0000),  # .text + event scripts + core tables
    (0x1115000, 0x12FD3D0),  # UI, battle, Pokédex, items, region map, descriptions
    (0x1346600, 0x1360000),  # post-font Mystery Gift / system strings
    (0x1970000, 0x19B0000),  # Quetzal custom scripts, DexNav, region select
)

STRING_TARGET_RANGES: tuple[tuple[int, int], ...] = (
    (0x02C0000, 0x05F0000),  # event scripts & core .rodata (excludes .text < 0x2C0000)
    (0x1115000, 0x12FD3D0),  # UI, battle, Pokédex, items, region map, descriptions
    (0x1346600, 0x1360000),  # post-font Mystery Gift / system strings
    (0x1970000, 0x19B0000),  # Quetzal custom additions
)

SCRIPT_SCAN_RANGES: tuple[tuple[int, int], ...] = (
    (0x02C0000, 0x0480000),
    (0x1970000, 0x19B0000),
)

SCRIPTS_SHARD_SIZE = 1600

# Emerald / Quetzal English & European PCS3 byte -> text mapping
PCS3_TO_CHAR: dict[int, str] = {
    0x00: " ",
    0x01: "À", 0x02: "Á", 0x03: "Â", 0x04: "Ç", 0x05: "È", 0x06: "É", 0x07: "Ê",
    0x08: "Ë", 0x09: "Ì", 0x0B: "Î", 0x0C: "Ï", 0x0D: "Ò", 0x0E: "Ó", 0x0F: "Ô",
    0x10: "Œ", 0x11: "Ù", 0x12: "Ú", 0x13: "Û", 0x14: "Ñ", 0x15: "ß", 0x16: "à",
    0x17: "á", 0x19: "ç", 0x1A: "è", 0x1B: "é", 0x1C: "ê", 0x1D: "ë", 0x1E: "ì",
    0x20: "î", 0x21: "ï", 0x22: "ò", 0x23: "ó", 0x24: "ô", 0x25: "œ", 0x26: "ù",
    0x27: "ú", 0x28: "û", 0x29: "ñ", 0x2A: "º", 0x2B: "ª", 0x2C: "ᵉʳ",
    0x2D: "&", 0x2E: "+", 0x34: "Lv", 0x35: "=", 0x36: ";",
    0x50: "▯", 0x51: "¿", 0x52: "¡", 0x53: "PK", 0x54: "MN",
    0x55: "PO", 0x56: "Ké", 0x57: "BL", 0x58: "OC", 0x59: "K", 0x5A: "Í",
    0x5B: "%", 0x5C: "(", 0x5D: ")",
    0x68: "â", 0x6F: "í",
    0x79: "↑", 0x7A: "↓", 0x7B: "←", 0x7C: "→",
    0x84: "ᵉ", 0x85: "<", 0x86: ">",
    0xAB: "!", 0xAC: "?", 0xAD: ".", 0xAE: "-", 0xAF: "・", 0xB0: "…",
    0xB1: "“", 0xB2: "”", 0xB3: "‘", 0xB4: "’", 0xB5: "♂", 0xB6: "♀", 0xB7: "¥",
    0xB8: ",", 0xB9: "×", 0xBA: "/",
    0xEF: "▶", 0xF0: ":",
}
for _i in range(10):
    PCS3_TO_CHAR[0xA1 + _i] = chr(ord("0") + _i)
for _i in range(26):
    PCS3_TO_CHAR[0xBB + _i] = chr(ord("A") + _i)
    PCS3_TO_CHAR[0xD5 + _i] = chr(ord("a") + _i)

# Strict printable English/UI byte set for pointer/script string validation
# (Excludes 0x51 '¿' and 0x52 '¡' which never occur in English strings and cause script/data false positives.)
ENGLISH_PRINTABLE_BYTES: frozenset[int] = frozenset(
    {
        0x00, 0x1B, 0x2A, 0x2D, 0x2E, 0x34, 0x35, 0x36,
        0x50, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59,
        0x5B, 0x5C, 0x5D, 0x79, 0x7A, 0x7B, 0x7C, 0x85, 0x86, 0xEF, 0xF0,
    }
    | set(range(0xA1, 0xEF))
)
DIGIT_BYTES: frozenset[int] = frozenset(range(0xA1, 0xAB))
NON_STANDALONE_PUNCT_BYTES: frozenset[int] = frozenset({0x2D, 0x35, 0x36, 0x5B, 0x5C, 0x5D})
UPPER_BYTES: frozenset[int] = frozenset(range(0xBB, 0xD5))
LOWER_BYTES: frozenset[int] = frozenset(range(0xD5, 0xEF))
ALPHA_BYTES: frozenset[int] = UPPER_BYTES | LOWER_BYTES


def load_english_rom(zip_path: str = ORIG_ZIP) -> bytes:
    """Read untouched English Quetzal ROM bytes from zip archive (strictly read-only)."""
    with zipfile.ZipFile(zip_path, "r") as zf:
        gba_names = [n for n in zf.namelist() if n.lower().endswith(".gba")]
        if not gba_names:
            raise FileNotFoundError(f"No .gba file found inside {zip_path}")
        return zf.read(gba_names[0])


def extract_ctrl_sig(raw_bytes: bytes) -> list[tuple[int, ...]]:
    """Extract ordered control-code signature from raw PCS3 bytes (stopping at 0xFF).

    Uses verified `FC_ARG_LENGTHS` from `tools.dte_codec`.
    Skips 2-byte extended glyphs (`0xF5`/`0xF6`) and Russian runtime declension/gender
    inline tags (`0xFC 0x19`, `0xFC 0x1A ...`) so they never break native control-code
    parity checks against untouched English originals.
    """
    sig: list[tuple[int, ...]] = []
    n = len(raw_bytes)
    i = 0
    while i < n:
        b = raw_bytes[i]
        if b == 0xFF:
            break
        if b == 0xFC:
            if i + 1 >= n:
                sig.append((0xFC,))
                break
            sub = raw_bytes[i + 1]
            if sub in (TAG_CASE_GEN[1], TAG_CASE_EXT[1], TAG_GENDER_MF[1]):
                i += fc_token_len(raw_bytes, i)
                continue
            alen = FC_ARG_LENGTHS.get(sub, 0)
            end = min(n, i + 2 + alen)
            sig.append((0xFC, sub, *raw_bytes[i + 2 : end]))
            i = end
            continue
        if b in (0xFD, 0xF8, 0xF9, 0xF7):
            if i + 1 < n:
                sig.append((b, raw_bytes[i + 1]))
                i += 2
            else:
                sig.append((b,))
                i += 1
            continue
        if b in (0xF5, 0xF6):
            # Extended 2-byte glyph (not a control code)
            i += 2
            continue
        i += 1
    return sig


def decode_pcs3(raw_bytes: bytes) -> str:
    """Decode raw PCS3 bytes (up to 0xFF) into readable text with explicit control tokens."""
    out: list[str] = []
    n = len(raw_bytes)
    i = 0
    while i < n:
        b = raw_bytes[i]
        if b == 0xFF:
            break
        if b == 0xFE:
            out.append("\\n")
            i += 1
            continue
        if b == 0xFA:
            out.append("\\l")
            i += 1
            continue
        if b == 0xFB:
            out.append("\\p")
            i += 1
            continue
        if b == 0xFC and i + 1 < n:
            sub = raw_bytes[i + 1]
            alen = FC_ARG_LENGTHS.get(sub, 0)
            args = raw_bytes[i + 2 : min(n, i + 2 + alen)]
            if args:
                out.append(f"{{FC:{sub:02X}:{args.hex().upper()}}}")
            else:
                out.append(f"{{FC:{sub:02X}}}")
            i += 2 + len(args)
            continue
        if b in (0xFD, 0xF8, 0xF9, 0xF7) and i + 1 < n:
            out.append(f"{{{b:02X}:{raw_bytes[i + 1]:02X}}}")
            i += 2
            continue
        ch = PCS3_TO_CHAR.get(b)
        if ch is not None:
            out.append(ch)
        else:
            out.append(f"{{RAW:{b:02X}}}")
        i += 1
    return "".join(out)


def compute_max_line_px(raw_bytes: bytes, width_table: bytes) -> int:
    """Compute max single-line pixel width using ROM's F4 glyph width table (0x1325BD0)."""
    max_px = 0
    cur_px = 0
    n = len(raw_bytes)
    i = 0
    while i < n:
        b = raw_bytes[i]
        if b == 0xFF:
            break
        if b in (0xFE, 0xFA, 0xFB):
            if cur_px > max_px:
                max_px = cur_px
            cur_px = 0
            i += 1
            continue
        if b == 0xFC:
            if i + 1 >= n:
                break
            sub = raw_bytes[i + 1]
            alen = FC_ARG_LENGTHS.get(sub, 0)
            if sub in (0x11, 0x12) and i + 2 < n:
                # CLEAR / SKIP advances x by arg pixels
                cur_px += raw_bytes[i + 2]
            elif sub == 0x13 and i + 2 < n:
                # CLEAR_TO moves cursor to absolute x
                cur_px = max(cur_px, raw_bytes[i + 2])
            i += 2 + alen
            continue
        if b in (0xFD, 0xF7):
            i += 2
            continue
        if b == 0xF8:
            # Keypad button icon (approx 12px)
            cur_px += 12
            i += 2
            continue
        if b == 0xF9:
            # Extra symbol / emoji (approx 8px)
            cur_px += 8
            i += 2
            continue
        w = width_table[b] if b < len(width_table) else 6
        if w == 0:
            w = 6
        cur_px += w
        i += 1
    if cur_px > max_px:
        max_px = cur_px
    return max_px


def compute_budget_px(raw_bytes: bytes, category: str, width_table: bytes) -> int:
    """Compute per-string max_line_px budget from original English width and category floor."""
    orig_px = compute_max_line_px(raw_bytes, width_table)
    if category == "scripts":
        return max(orig_px, 208)
    if category == "pokedex":
        return max(orig_px, 192)
    if category == "descriptions":
        return max(orig_px, 168)
    # ui_battle: multiline battle/system dialogs get 180px floor; short labels get 48px floor
    if any(b in (0xFE, 0xFA, 0xFB) for b in raw_bytes):
        return max(orig_px, 180)
    return max(orig_px, 48)


def _fmt_addr(addr: int) -> str:
    return f"0x{addr:07X}"


def _read_ptr(rom: bytes, off: int) -> int | None:
    val = struct.unpack_from("<I", rom, off)[0]
    if 0x08000000 <= val < 0x08000000 + len(rom):
        return val - 0x08000000
    return None


def _read_pcs3_zterm(rom: bytes, addr: int, max_len: int) -> bytes:
    chunk = rom[addr : addr + max_len]
    if 0xFF not in chunk:
        raise ValueError(f"Missing 0xFF terminator within {max_len} B at {_fmt_addr(addr)}")
    end = chunk.index(0xFF)
    return chunk[: end + 1]


def _verify_fixed_entry(rom: bytes, addr: int, max_len: int, allow_controls: bool = False) -> bytes:
    raw = _read_pcs3_zterm(rom, addr, max_len)
    i = 0
    end = len(raw) - 1
    while i < end:
        b = raw[i]
        if allow_controls:
            if b == 0xFC and i + 1 < end and raw[i + 1] in FC_ARG_LENGTHS:
                i += 2 + FC_ARG_LENGTHS[raw[i + 1]]
                continue
            if b in (0xFD, 0xF8, 0xF9, 0xF7) and i + 1 < end:
                i += 2
                continue
            if b in (0xFA, 0xFB, 0xFE):
                i += 1
                continue
        if b not in PCS3_TO_CHAR:
            raise ValueError(f"Invalid PCS3 byte 0x{b:02X} in fixed entry at {_fmt_addr(addr)}")
        i += 1
    return raw


def extract_second_trainer_tables(rom: bytes) -> dict[str, Any]:
    """Extract Quetzal's additional fixed-stride trainer tables (Johto + Kanto).

    Uses verified bounds from `tools.rom_anchors.SECOND_TRAINER_TABLES`.
    Skips all-zero unused slots, matching `gMoveNames` and `gItems`.
    """
    result: dict[str, Any] = {}
    for spec in SECOND_TRAINER_TABLES:
        name = str(spec["name"])
        start = int(spec["start"])
        stride = int(spec["stride"])
        name_off = int(spec["name_off"])
        count = int(spec["count"])
        max_len = int(spec["max_len"])
        entries: list[dict[str, Any]] = []
        for idx in range(count):
            sa = start + idx * stride
            na = sa + name_off
            chunk = rom[na : na + max_len]
            if all(b == 0x00 for b in chunk):
                continue
            raw = _verify_fixed_entry(rom, na, max_len)
            entries.append({
                "index": idx,
                "struct_addr": _fmt_addr(sa),
                "addr": _fmt_addr(na),
                "orig_len": len(raw),
                "max_len": max_len,
                "raw_hex": raw.hex(),
                "text": decode_pcs3(raw),
            })
        result[name] = {
            "addr": _fmt_addr(start),
            "struct_stride": stride,
            "name_offset": name_off,
            "max_len": max_len,
            "count": count,
            "populated_count": len(entries),
            "entries": entries,
        }
    return result


def _extract_tables(rom: bytes) -> tuple[dict[str, Any], list[tuple[int, int]], dict[str, dict[int, set[int]]]]:
    """Locate, verify, and extract all fixed-stride & structured tables from English ROM.

    Returns:
      - tables_dict: JSON-serializable catalog for tables.json
      - excluded_spans: list of [lo, hi) ROM byte spans owned by tables (and non-English copies)
      - cat_seed_refs: dict mapping category ('pokedex' / 'descriptions') -> {str_addr: set(ref_offs)}
    """
    tables: dict[str, Any] = {}
    excluded: list[tuple[int, int]] = []
    cat_seed_refs: dict[str, dict[int, set[int]]] = {
        "pokedex": {},
        "descriptions": {},
    }

    # 1. gSpeciesNames (GF ROM header @ 0x144 -> 0x05181BC, stride 13, 2 language copies)
    sp_base = _read_ptr(rom, 0x144)
    assert sp_base == 0x05181BC, f"Unexpected gSpeciesNames base: {sp_base}"
    sp_stride = 13
    bulbasaur_slot = rom[sp_base + sp_stride : sp_base + 2 * sp_stride]
    sp_copy2_bulba = rom.find(bulbasaur_slot, sp_base + 2 * sp_stride, sp_base + 4000 * sp_stride)
    assert sp_copy2_bulba != -1, "Could not locate end of English gSpeciesNames"
    sp_count = (sp_copy2_bulba - (sp_base + sp_stride)) // sp_stride
    assert (sp_copy2_bulba - (sp_base + sp_stride)) % sp_stride == 0
    sp_entries = []
    for idx in range(sp_count):
        a = sp_base + idx * sp_stride
        raw = _verify_fixed_entry(rom, a, sp_stride)
        sp_entries.append({
            "index": idx,
            "addr": _fmt_addr(a),
            "orig_len": len(raw),
            "max_len": sp_stride,
            "raw_hex": raw.hex(),
            "text": decode_pcs3(raw),
        })
    tables["gSpeciesNames"] = {
        "addr": _fmt_addr(sp_base),
        "stride": sp_stride,
        "max_len": sp_stride,
        "count": sp_count,
        "entries": sp_entries,
    }
    # Exclude English + 2nd language block (ends right at gMoveNames 0x0521D06)
    excluded.append((sp_base, sp_base + 2 * sp_count * sp_stride))

    # 2. gMoveNames (GF ROM header @ 0x148 -> 0x0521D06, stride 17, 4 language copies)
    mv_base = _read_ptr(rom, 0x148)
    assert mv_base == 0x0521D06, f"Unexpected gMoveNames base: {mv_base}"
    mv_stride = 17
    dash_slot = rom[mv_base : mv_base + mv_stride]
    mv_copy2 = rom.find(dash_slot, mv_base + mv_stride, mv_base + 2000 * mv_stride)
    assert mv_copy2 != -1 and (mv_copy2 - mv_base) % mv_stride == 0
    mv_count = (mv_copy2 - mv_base) // mv_stride
    mv_entries = []
    for idx in range(mv_count):
        a = mv_base + idx * mv_stride
        chunk = rom[a : a + mv_stride]
        if all(b == 0x00 for b in chunk):
            # Unused reserved slot between regular moves and Max Moves (849..883)
            continue
        raw = _verify_fixed_entry(rom, a, mv_stride)
        mv_entries.append({
            "index": idx,
            "addr": _fmt_addr(a),
            "orig_len": len(raw),
            "max_len": mv_stride,
            "raw_hex": raw.hex(),
            "text": decode_pcs3(raw),
        })
    tables["gMoveNames"] = {
        "addr": _fmt_addr(mv_base),
        "stride": mv_stride,
        "max_len": mv_stride,
        "count": mv_count,
        "populated_count": len(mv_entries),
        "entries": mv_entries,
    }
    # Exclude all 4 language copies of gMoveNames
    excluded.append((mv_base, mv_base + 4 * mv_count * mv_stride))

    # 3. gAbilityNames (GF ROM header @ 0x1C0 -> 0x053B1B6, stride 17, 4 language copies)
    ab_base = _read_ptr(rom, 0x1C0)
    assert ab_base == 0x053B1B6, f"Unexpected gAbilityNames base: {ab_base}"
    ab_stride = 17
    ab0_slot = rom[ab_base : ab_base + ab_stride]
    ab_copy2 = rom.find(ab0_slot, ab_base + ab_stride, ab_base + 1000 * ab_stride)
    assert ab_copy2 != -1 and (ab_copy2 - ab_base) % ab_stride == 0
    ab_count = (ab_copy2 - ab_base) // ab_stride
    ab_entries = []
    for idx in range(ab_count):
        a = ab_base + idx * ab_stride
        raw = _verify_fixed_entry(rom, a, ab_stride)
        ab_entries.append({
            "index": idx,
            "addr": _fmt_addr(a),
            "orig_len": len(raw),
            "max_len": ab_stride,
            "raw_hex": raw.hex(),
            "text": decode_pcs3(raw),
        })
    tables["gAbilityNames"] = {
        "addr": _fmt_addr(ab_base),
        "stride": ab_stride,
        "max_len": ab_stride,
        "count": ab_count,
        "entries": ab_entries,
    }
    excluded.append((ab_base, ab_base + 4 * ab_count * ab_stride))

    # 4. gItems (GF ROM header @ 0x1C8 -> 0x11E9C6C, struct stride 28, desc_ptr @ +12)
    #    + gItemNames (@ 0x11EFDC4, name stride 20, 4 language copies)
    it_struct_base = _read_ptr(rom, 0x1C8)
    assert it_struct_base == 0x11E9C6C, f"Unexpected gItems base: {it_struct_base}"
    it_struct_stride = 28
    it_desc_off = 12
    it_name_base = 0x11EFDC4
    it_name_stride = 20
    it0_slot = rom[it_name_base : it_name_base + it_name_stride]
    it_copy2 = rom.find(it0_slot, it_name_base + it_name_stride, it_name_base + 2000 * it_name_stride)
    assert it_copy2 != -1 and (it_copy2 - it_name_base) % it_name_stride == 0
    it_count = (it_copy2 - it_name_base) // it_name_stride
    assert it_struct_base + it_count * it_struct_stride == it_name_base
    it_entries = []
    for idx in range(it_count):
        sa = it_struct_base + idx * it_struct_stride
        na = it_name_base + idx * it_name_stride
        chunk = rom[na : na + it_name_stride]
        if all(b == 0x00 for b in chunk):
            # Unused reserved item slots (e.g. slots 632..681 between TM50 and HM01)
            continue
        raw = _verify_fixed_entry(rom, na, it_name_stride)
        desc_ptr_addr = sa + it_desc_off
        desc_addr = _read_ptr(rom, desc_ptr_addr)
        if desc_addr is not None:
            cat_seed_refs["descriptions"].setdefault(desc_addr, set()).add(desc_ptr_addr)
        it_entries.append({
            "index": idx,
            "struct_addr": _fmt_addr(sa),
            "addr": _fmt_addr(na),
            "orig_len": len(raw),
            "max_len": it_name_stride,
            "raw_hex": raw.hex(),
            "text": decode_pcs3(raw),
            "desc_ptr_addr": _fmt_addr(desc_ptr_addr),
            "desc_addr": _fmt_addr(desc_addr) if desc_addr is not None else None,
        })
    tables["gItems"] = {
        "struct_addr": _fmt_addr(it_struct_base),
        "struct_stride": it_struct_stride,
        "desc_ptr_offset": it_desc_off,
        "name_addr": _fmt_addr(it_name_base),
        "name_stride": it_name_stride,
        "max_len": it_name_stride,
        "count": it_count,
        "populated_count": len(it_entries),
        "entries": it_entries,
    }
    excluded.append((it_struct_base, it_name_base))
    excluded.append((it_name_base, it_name_base + 4 * it_count * it_name_stride))

    # 5. gTypeNames (@ 0x0532D40, stride 10, 4 language copies)
    tp_base = 0x0532D40
    tp_stride = 10
    tp0_slot = rom[tp_base : tp_base + tp_stride]
    tp_copy2 = rom.find(tp0_slot, tp_base + tp_stride, tp_base + 100 * tp_stride)
    assert tp_copy2 != -1 and (tp_copy2 - tp_base) % tp_stride == 0
    tp_count = (tp_copy2 - tp_base) // tp_stride
    tp_entries = []
    for idx in range(tp_count):
        a = tp_base + idx * tp_stride
        raw = _verify_fixed_entry(rom, a, tp_stride)
        tp_entries.append({
            "index": idx,
            "addr": _fmt_addr(a),
            "orig_len": len(raw),
            "max_len": tp_stride,
            "raw_hex": raw.hex(),
            "text": decode_pcs3(raw),
        })
    tables["gTypeNames"] = {
        "addr": _fmt_addr(tp_base),
        "stride": tp_stride,
        "max_len": tp_stride,
        "count": tp_count,
        "entries": tp_entries,
    }
    excluded.append((tp_base, tp_base + 4 * tp_count * tp_stride))

    # 6. gNatureNames (pointer table @ 0x12EDABC -> 25 packed strings at 0x12EDA18..0x12EDABA)
    nt_ptr_base = 0x12EDABC
    nt_entries = []
    for idx in range(25):
        pa = nt_ptr_base + idx * 4
        target = _read_ptr(rom, pa)
        assert target is not None, f"Invalid nature pointer at idx {idx}"
        raw = _verify_fixed_entry(rom, target, 16)
        excluded.append((target, target + len(raw)))
        nt_entries.append({
            "index": idx,
            "ptr_addr": _fmt_addr(pa),
            "addr": _fmt_addr(target),
            "orig_len": len(raw),
            "max_len": len(raw),
            "raw_hex": raw.hex(),
            "text": decode_pcs3(raw),
        })
    tables["gNatureNames"] = {
        "ptr_table_addr": _fmt_addr(nt_ptr_base),
        "is_pointer_table": True,
        "count": len(nt_entries),
        "entries": nt_entries,
    }

    # 7. gRegionMapEntries (@ 0x1233ADC, stride 8; +4 points to 4-lang const u8* array)
    rm_base = 0x1233ADC
    rm_stride = 8
    rm_entries = []
    idx = 0
    while idx < 300:
        ea = rm_base + idx * rm_stride
        name_tbl = _read_ptr(rom, ea + 4)
        if name_tbl is None:
            break
        eng_ptr_addr = name_tbl
        eng_addr = _read_ptr(rom, eng_ptr_addr)
        if eng_addr is None:
            break
        raw = _verify_fixed_entry(rom, eng_addr, 40, allow_controls=True)
        # Exclude all 4 language name strings from generic pointer scan
        for lang_slot in range(4):
            la = _read_ptr(rom, name_tbl + lang_slot * 4)
            if la is not None:
                ff = rom.find(b"\xff", la, la + 64)
                if ff != -1:
                    excluded.append((la, ff + 1))
        rm_entries.append({
            "index": idx,
            "entry_addr": _fmt_addr(ea),
            "name_table_addr": _fmt_addr(name_tbl),
            "ptr_addr": _fmt_addr(eng_ptr_addr),
            "addr": _fmt_addr(eng_addr),
            "orig_len": len(raw),
            "max_len": len(raw),
            "raw_hex": raw.hex(),
            "text": decode_pcs3(raw),
            "ctrl_sig": [list(t) for t in extract_ctrl_sig(raw)],
        })
        idx += 1
    tables["gRegionMapEntries"] = {
        "addr": _fmt_addr(rm_base),
        "stride": rm_stride,
        "count": len(rm_entries),
        "entries": rm_entries,
    }

    # 7b. gRegionMapEntriesJohto (@ 0x1234D70, stride 8, 213 slots, 58 populated entries)
    rm_j_base = 0x1234D70
    rm_j_entries = []
    for idx in range(len(rm_entries)):
        ea = rm_j_base + idx * rm_stride
        name_tbl = _read_ptr(rom, ea + 4)
        if name_tbl is None:
            continue
        eng_ptr_addr = name_tbl
        eng_addr = _read_ptr(rom, eng_ptr_addr)
        if eng_addr is None:
            continue
        raw = _verify_fixed_entry(rom, eng_addr, 40, allow_controls=True)
        for lang_slot in range(4):
            la = _read_ptr(rom, name_tbl + lang_slot * 4)
            if la is not None:
                ff = rom.find(b"\xff", la, la + 64)
                if ff != -1:
                    excluded.append((la, ff + 1))
        rm_j_entries.append({
            "index": idx,
            "entry_addr": _fmt_addr(ea),
            "name_table_addr": _fmt_addr(name_tbl),
            "ptr_addr": _fmt_addr(eng_ptr_addr),
            "addr": _fmt_addr(eng_addr),
            "orig_len": len(raw),
            "max_len": len(raw),
            "raw_hex": raw.hex(),
            "text": decode_pcs3(raw),
            "ctrl_sig": [list(t) for t in extract_ctrl_sig(raw)],
        })
    tables["gRegionMapEntriesJohto"] = {
        "addr": _fmt_addr(rm_j_base),
        "stride": rm_stride,
        "slot_count": len(rm_entries),
        "count": len(rm_j_entries),
        "entries": rm_j_entries,
    }

    # 7c. gRegionMapSpecialAreas (5 four-language pointer arrays in 0x12358F8..0x12359C8)
    special_area_tables = (0x1235934, 0x1235944, 0x1235960, 0x123598C, 0x12359B8)
    rm_sp_entries = []
    for idx, name_tbl in enumerate(special_area_tables):
        eng_ptr_addr = name_tbl
        eng_addr = _read_ptr(rom, eng_ptr_addr)
        assert eng_addr is not None, f"Invalid special area ptr at {_fmt_addr(name_tbl)}"
        raw = _verify_fixed_entry(rom, eng_addr, 40, allow_controls=True)
        for lang_slot in range(4):
            la = _read_ptr(rom, name_tbl + lang_slot * 4)
            if la is not None:
                ff = rom.find(b"\xff", la, la + 64)
                if ff != -1:
                    excluded.append((la, ff + 1))
        rm_sp_entries.append({
            "index": idx,
            "name_table_addr": _fmt_addr(name_tbl),
            "ptr_addr": _fmt_addr(eng_ptr_addr),
            "addr": _fmt_addr(eng_addr),
            "orig_len": len(raw),
            "max_len": len(raw),
            "raw_hex": raw.hex(),
            "text": decode_pcs3(raw),
            "ctrl_sig": [list(t) for t in extract_ctrl_sig(raw)],
        })
    tables["gRegionMapSpecialAreas"] = {
        "is_pointer_table": True,
        "count": len(rm_sp_entries),
        "entries": rm_sp_entries,
    }

    # 8. gTrainerClassNames (@ 0x0510404, stride 13, count 78)
    tc_base = 0x0510404
    tc_stride = 13
    tc_entries = []
    idx = 0
    while True:
        a = tc_base + idx * tc_stride
        if a + tc_stride > 0x05107FC:
            break
        chunk = rom[a : a + tc_stride]
        if 0xFF not in chunk:
            break
        raw = _verify_fixed_entry(rom, a, tc_stride)
        tc_entries.append({
            "index": idx,
            "addr": _fmt_addr(a),
            "orig_len": len(raw),
            "max_len": tc_stride,
            "raw_hex": raw.hex(),
            "text": decode_pcs3(raw),
        })
        idx += 1
    tables["gTrainerClassNames"] = {
        "addr": _fmt_addr(tc_base),
        "stride": tc_stride,
        "max_len": tc_stride,
        "count": len(tc_entries),
        "entries": tc_entries,
    }
    excluded.append((tc_base, tc_base + len(tc_entries) * tc_stride))

    # 9. gTrainers (@ 0x05107FC, struct stride 32, trainerName at +19, max_len 11)
    tr_base = 0x05107FC
    tr_stride = 32
    tr_name_off = 19
    tr_max_len = 11
    assert (sp_base - tr_base) % tr_stride == 0
    tr_count = (sp_base - tr_base) // tr_stride
    tr_entries = []
    for idx in range(tr_count):
        sa = tr_base + idx * tr_stride
        na = sa + tr_name_off
        raw = _verify_fixed_entry(rom, na, tr_max_len)
        tr_entries.append({
            "index": idx,
            "struct_addr": _fmt_addr(sa),
            "addr": _fmt_addr(na),
            "orig_len": len(raw),
            "max_len": tr_max_len,
            "raw_hex": raw.hex(),
            "text": decode_pcs3(raw),
        })
    tables["gTrainers"] = {
        "addr": _fmt_addr(tr_base),
        "struct_stride": tr_stride,
        "name_offset": tr_name_off,
        "max_len": tr_max_len,
        "count": tr_count,
        "entries": tr_entries,
    }
    excluded.append((tr_base, tr_base + tr_count * tr_stride))

    # 9b. Additional Quetzal trainer tables (Johto + Kanto, from SECOND_TRAINER_TABLES)
    tables["second_trainer_tables"] = extract_second_trainer_tables(rom)
    for spec in SECOND_TRAINER_TABLES:
        excluded.append((int(spec["start"]), int(spec["end"])))

    # Seed categorization tables (not in tables.json, owned by strings_pokedex / strings_descriptions):
    # A. gPokedexEntries (@ 0x11C5BA8, stride 12: +0 categoryName ptr, +8 description ptr)
    dex_base = 0x11C5BA8
    dex_idx = 0
    while dex_idx < 2500:
        ea = dex_base + dex_idx * 12
        p_cat = _read_ptr(rom, ea)
        p_desc = _read_ptr(rom, ea + 8)
        if p_cat is None or p_desc is None:
            break
        cat_seed_refs["pokedex"].setdefault(p_cat, set()).add(ea)
        cat_seed_refs["pokedex"].setdefault(p_desc, set()).add(ea + 8)
        dex_idx += 1

    # B. gMoveDescriptionPointers (@ 0x12EBF98, 2 * 848 = 1696 short+long move descriptions)
    md_base = 0x12EBF98
    md_idx = 0
    while md_idx < 2500:
        pa = md_base + md_idx * 4
        target = _read_ptr(rom, pa)
        if target is None:
            break
        cat_seed_refs["descriptions"].setdefault(target, set()).add(pa)
        md_idx += 1

    # C. gAbilityDescriptionPointers (GF ROM header @ 0x1C4 -> 0x0540674, 2 * ab_count = 638)
    ad_base = _read_ptr(rom, 0x1C4)
    assert ad_base == 0x0540674, f"Unexpected gAbilityDescriptionPointers base: {ad_base}"
    for ad_idx in range(ab_count * 2):
        pa = ad_base + ad_idx * 4
        target = _read_ptr(rom, pa)
        assert target is not None, f"Bad ability description ptr at idx {ad_idx}"
        cat_seed_refs["descriptions"].setdefault(target, set()).add(pa)

    return tables, excluded, cat_seed_refs


def _merge_intervals(intervals: list[tuple[int, int]]) -> tuple[list[tuple[int, int]], list[int]]:
    if not intervals:
        return [], []
    sorted_iv = sorted(intervals)
    merged: list[tuple[int, int]] = [sorted_iv[0]]
    for lo, hi in sorted_iv[1:]:
        if lo <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))
    return merged, [iv[0] for iv in merged]


def _in_intervals(addr: int, merged: list[tuple[int, int]], starts: list[int]) -> bool:
    idx = bisect.bisect_right(starts, addr) - 1
    return idx >= 0 and addr < merged[idx][1]


def _in_ranges(addr: int, ranges: tuple[tuple[int, int], ...]) -> bool:
    return any(lo <= addr < hi for lo, hi in ranges)


def _validate_pcs3_string(
    rom: bytes,
    addr: int,
    ex_merged: list[tuple[int, int]],
    ex_starts: list[int],
    max_len: int = 2048,
) -> int | None:
    """Strictly validate that `rom[addr:]` is a real 0xFF-terminated PCS3 text string.

    Returns exact byte length (including trailing 0xFF), or None if invalid.
    """
    n = len(rom)
    if not _in_ranges(addr, STRING_TARGET_RANGES):
        return None
    if _in_intervals(addr, ex_merged, ex_starts):
        return None

    i = addr
    lim = min(n, addr + max_len)

    # Reject entries inside an unterminated sequential u16 symbol table
    # (e.g. 0x1238238..0x123826B: A1 00 A2 00 ... BA 00 immediately before 0x123826C),
    # while preserving real ellipsis dialogs like '… … … … … …' (B0 00 B0 00 ...).
    if addr + 2 <= lim and rom[addr] != 0x00 and rom[addr] not in ALPHA_BYTES and rom[addr + 1] == 0x00:
        cur_b = rom[addr]
        # Walk backwards across sequential (c-1, 0x00) pairs
        back = 0
        p = addr - 2
        while p >= 0 and rom[p + 1] == 0x00 and rom[p] == cur_b - back - 1 and rom[p] not in ALPHA_BYTES:
            back += 1
            p -= 2
        # Walk forwards across sequential (c+1, 0x00) pairs
        fwd = 0
        p = addr + 2
        while p + 2 <= lim and rom[p + 1] == 0x00 and rom[p] == cur_b + fwd + 1 and rom[p] not in ALPHA_BYTES:
            fwd += 1
            p += 2
        if back + 1 + fwd >= 5:
            return None

    n_alpha = 0
    distinct_alpha: set[int] = set()
    n_digit = 0
    n_nonspace = 0
    n_standalone_punct = 0
    n_space = 0
    n_placeholder = 0
    word_low2up = 0
    max_word_low2up = 0
    prev_lower = False
    run_ch = -1
    run_len = 0
    max_alpha_run = 0
    space_run = 0
    max_space_run = 0

    while i < lim:
        b = rom[i]
        if b == 0xFF:
            length = i - addr + 1
            if length <= 1:
                return None
            if n_nonspace == 0 and n_placeholder == 0:
                return None
            # Reject stray script-bytecode punctuation-only runs like 5B FF ('%') or 5C 00 FF ('( ')
            if n_alpha == 0 and n_digit == 0 and n_placeholder == 0 and n_standalone_punct == 0:
                return None
            # Reject blank-tile/sprite space floods while allowing aligned notices (e.g. 0x030AB26)
            if max_space_run >= 64 and n_space > n_nonspace * 2:
                return None
            if length >= 12 and n_space > n_nonspace * 3 and (n_alpha < 3 or length >= 100):
                return None
            # Reject graphics tile floods (e.g. 0x1190EEC, 0x1127A0A, 0x198C8FC) without rejecting speech exclamations
            if max_alpha_run >= 24:
                return None
            if max_alpha_run >= 6 and (len(distinct_alpha) <= 3 or n_space > n_nonspace):
                return None
            if max_word_low2up >= 4:
                return None
            if _in_intervals(i, ex_merged, ex_starts):
                return None
            return length

        if b == 0xFC:
            if i + 1 >= lim:
                return None
            sub = rom[i + 1]
            if sub not in FC_ARG_LENGTHS:
                return None
            alen = FC_ARG_LENGTHS[sub]
            if i + 2 + alen >= lim:
                return None
            # Palette / font sanity checks reject binary instructions/data
            if sub in (0x01, 0x02, 0x03, 0x05) and rom[i + 2] > 0x0F:
                return None
            if sub == 0x04 and any(rom[i + 2 + k] > 0x0F for k in range(3)):
                return None
            if sub == 0x06 and rom[i + 2] > 0x09:
                return None
            i += 2 + alen
            prev_lower = False
            run_ch = -1
            space_run = 0
            continue

        if b == 0xFD:
            if i + 1 >= lim or rom[i + 1] > 0x45:
                return None
            i += 2
            n_placeholder += 1
            prev_lower = False
            run_ch = -1
            space_run = 0
            continue

        if b == 0xF7:
            if i + 1 >= lim or rom[i + 1] > 0x07:
                return None
            i += 2
            n_placeholder += 1
            prev_lower = False
            run_ch = -1
            space_run = 0
            continue

        if b == 0xF8:
            if i + 1 >= lim or rom[i + 1] > 0x0C:
                return None
            i += 2
            n_nonspace += 1
            n_standalone_punct += 1
            prev_lower = False
            run_ch = -1
            space_run = 0
            continue

        if b == 0xF9:
            if i + 1 >= lim:
                return None
            arg = rom[i + 1]
            if not (arg <= 0x16 or 0xD0 <= arg <= 0xFE):
                return None
            i += 2
            n_nonspace += 1
            n_standalone_punct += 1
            prev_lower = False
            run_ch = -1
            space_run = 0
            continue

        if b in (0xFA, 0xFB, 0xFE):
            i += 1
            prev_lower = False
            word_low2up = 0
            run_ch = -1
            space_run = 0
            continue

        if b in ENGLISH_PRINTABLE_BYTES:
            # Validate Emerald multi-glyph ligatures (PKMN / PKRS / POKéBLOCK)
            if b == 0x53:
                if not (
                    (i + 1 < lim and rom[i + 1] == 0x54)
                    or (i + 2 < lim and rom[i + 1] == 0xCC and rom[i + 2] == 0xCD)
                ):
                    return None
            elif b == 0x54:
                if i == addr or rom[i - 1] != 0x53:
                    return None
            elif b in (0x55, 0x56, 0x57, 0x58, 0x59):
                # PO/Ké/BL/OC/K only valid inside contiguous 55 56 57 58 59 (POKéBLOCK)
                off_in_lig = b - 0x55
                lig_start = i - off_in_lig
                if lig_start < addr or lig_start + 5 > lim or rom[lig_start : lig_start + 5] != b"\x55\x56\x57\x58\x59":
                    return None

            if b == 0x00:
                n_space += 1
                space_run += 1
                if space_run > max_space_run:
                    max_space_run = space_run
                prev_lower = False
                word_low2up = 0
                run_ch = -1
            else:
                space_run = 0
                n_nonspace += 1
                if b in ALPHA_BYTES:
                    n_alpha += 1
                    distinct_alpha.add(b)
                    if b in UPPER_BYTES and prev_lower:
                        word_low2up += 1
                        if word_low2up > max_word_low2up:
                            max_word_low2up = word_low2up
                    prev_lower = b in LOWER_BYTES
                    if b == run_ch:
                        run_len += 1
                        if run_len > max_alpha_run:
                            max_alpha_run = run_len
                    else:
                        run_ch = b
                        run_len = 1
                else:
                    if b in DIGIT_BYTES:
                        n_digit += 1
                    elif b not in NON_STANDALONE_PUNCT_BYTES:
                        n_standalone_punct += 1
                    prev_lower = False
                    word_low2up = 0
                    run_ch = -1
            i += 1
            continue

        return None

    return None


def _resolve_overlaps(
    rom: bytes,
    candidates: dict[int, tuple[int, set[int]]],
    script_targets: set[int],
    seeded_targets: set[int],
) -> dict[int, tuple[int, set[int]]]:
    """Resolve overlapping `[addr, addr + orig_len)` spans cleanly.

    Because every PCS3 string ends at its first 0xFF byte, any two overlapping
    strings share the exact same terminating 0xFF (`end_addr = addr + orig_len`).
    For each group sharing `end_addr`, select the single true outer string.
    """
    by_end: dict[int, list[int]] = {}
    for addr, (ln, _) in candidates.items():
        by_end.setdefault(addr + ln, []).append(addr)

    resolved: dict[int, tuple[int, set[int]]] = {}
    for end_addr, group in by_end.items():
        if len(group) == 1:
            a = group[0]
            resolved[a] = candidates[a]
            continue

        group.sort()

        def _score(a: int) -> tuple[int, int, int, int]:
            _, refs = candidates[a]
            has_strong_ref = int(
                a in seeded_targets
                or a in script_targets
                or any(r < 0x02C0000 for r in refs)
            )
            clean_boundary = int(a > 0 and rom[a - 1] in (0xFF, 0x02, 0x00))
            no_leading_pad = int(rom[a] != 0x00)
            # Prefer strong ref, then clean boundary without leading pad, then outermost (smallest a)
            return (has_strong_ref, no_leading_pad, clean_boundary, -a)

        winner = max(group, key=_score)
        resolved[winner] = candidates[winner]

    return resolved


def _extract_pointer_strings(
    rom: bytes,
    excluded: list[tuple[int, int]],
    cat_seed_refs: dict[str, dict[int, set[int]]],
) -> dict[str, list[dict[str, Any]]]:
    """Scan aligned pointers & unaligned event-script opcodes, validate, deduplicate, categorize."""
    ex_merged, ex_starts = _merge_intervals(excluded)
    width_table = rom[F4_WIDTH_TABLE_ADDR : F4_WIDTH_TABLE_ADDR + 256]

    candidates: dict[int, tuple[int, set[int]]] = {}
    script_targets: set[int] = set()
    seeded_targets: set[int] = set()

    def _add_candidate(target: int, ref_off: int, is_script: bool = False, is_seeded: bool = False) -> None:
        if target in candidates:
            candidates[target][1].add(ref_off)
            if is_script:
                script_targets.add(target)
            if is_seeded:
                seeded_targets.add(target)
            return
        ln = _validate_pcs3_string(rom, target, ex_merged, ex_starts)
        if ln is not None:
            candidates[target] = (ln, {ref_off})
            if is_script:
                script_targets.add(target)
            if is_seeded:
                seeded_targets.add(target)

    # 1. Seed verified Pokédex & Description pointer tables first
    pokedex_addrs: set[int] = set()
    desc_addrs: set[int] = set()
    for target, refs in cat_seed_refs["pokedex"].items():
        pokedex_addrs.add(target)
        for r in refs:
            _add_candidate(target, r, is_seeded=True)
    for target, refs in cat_seed_refs["descriptions"].items():
        desc_addrs.add(target)
        for r in refs:
            _add_candidate(target, r, is_seeded=True)

    # 2. Scan all 4-byte-aligned ROM pointers in code / rodata / script regions
    rom_end_ptr = 0x08000000 + len(rom)
    for lo, hi in PTR_SOURCE_RANGES:
        for off in range(lo, hi, 4):
            val = struct.unpack_from("<I", rom, off)[0]
            if 0x082C0000 <= val < rom_end_ptr:
                _add_candidate(val - 0x08000000, off)

    # 3. Scan unaligned & aligned GBA event script opcodes
    opcode_specs = (
        (b"\x0f\x00", 2),  # loadpointer 0, <ptr> (msgbox)
        (b"\x0f\x01", 2),  # loadpointer 1, <ptr>
        (b"\x67", 1),      # message <ptr>
        (b"\x78", 1),      # braillemessage <ptr>
        (b"\x85\x00", 2),  # bufferstring 0, <ptr>
        (b"\x85\x01", 2),  # bufferstring 1, <ptr>
        (b"\x85\x02", 2),  # bufferstring 2, <ptr>
        (b"\x9b", 1),      # messageautoscroll <ptr>
        (b"\xd4", 1),      # pokenavcall <ptr>
    )
    for lo, hi in SCRIPT_SCAN_RANGES:
        for op_bytes, ptr_off in opcode_specs:
            pos = lo
            while True:
                idx = rom.find(op_bytes, pos, hi)
                if idx == -1 or idx + ptr_off + 4 > hi:
                    break
                p_off = idx + ptr_off
                val = struct.unpack_from("<I", rom, p_off)[0]
                if 0x082C0000 <= val < rom_end_ptr:
                    _add_candidate(val - 0x08000000, p_off, is_script=True)
                pos = idx + 1

        # trainerbattle (0x5C <type:u8> <trainer_id:u16> <flags:u16> <ptr1> [ptr2] [ptr3])
        pos = lo
        while True:
            idx = rom.find(b"\x5c", pos, hi)
            if idx == -1 or idx + 18 > hi:
                break
            tb_type = rom[idx + 1]
            if tb_type <= 15:
                tid = struct.unpack_from("<H", rom, idx + 2)[0]
                if tid < 1200 or 0x1000 <= tid < 0x1500 or 0x2000 <= tid < 0x2500:
                    if tb_type in (3, 9):
                        ptr_offs = (6,)
                    elif tb_type in (4, 6, 7, 8, 12, 14):
                        ptr_offs = (6, 10, 14)
                    else:
                        ptr_offs = (6, 10)
                    for po in ptr_offs:
                        p_off = idx + po
                        val = struct.unpack_from("<I", rom, p_off)[0]
                        if 0x082C0000 <= val < rom_end_ptr:
                            _add_candidate(val - 0x08000000, p_off, is_script=True)
            pos = idx + 1

    # 4. Resolve overlaps (guaranteed zero overlapping [addr, addr + orig_len) spans)
    resolved = _resolve_overlaps(rom, candidates, script_targets, seeded_targets)

    # 5. Build categorized output lists
    categorized: dict[str, list[dict[str, Any]]] = {
        "ui_battle": [],
        "descriptions": [],
        "pokedex": [],
        "scripts": [],
    }

    prev_end = -1
    for addr in sorted(resolved):
        ln, refs = resolved[addr]
        assert addr >= prev_end, f"Unresolved overlap at {_fmt_addr(addr)} < {_fmt_addr(prev_end)}"
        prev_end = addr + ln

        raw = rom[addr : addr + ln]
        if addr in pokedex_addrs:
            cat = "pokedex"
        elif addr in desc_addrs:
            cat = "descriptions"
        elif addr in script_targets or (0x02C0000 <= addr < 0x0480000):
            cat = "scripts"
        else:
            cat = "ui_battle"

        record = {
            "addr": _fmt_addr(addr),
            "orig_len": ln,
            "refs": sorted(refs),
            "raw_hex": raw.hex(),
            "text": decode_pcs3(raw),
            "ctrl_sig": [list(t) for t in extract_ctrl_sig(raw)],
            "category": cat,
            "max_line_px": compute_budget_px(raw, cat, width_table),
        }
        categorized[cat].append(record)

    return categorized


def extract_all(zip_path: str = ORIG_ZIP, out_dir: str = OUT_DIR) -> dict[str, Any]:
    """Run full ROM extraction and write deterministic JSON catalogs under `out_dir`."""
    rom = load_english_rom(zip_path)
    os.makedirs(out_dir, exist_ok=True)

    # Remove stale script shards if re-running extraction
    for fname in os.listdir(out_dir):
        if fname.startswith("strings_scripts_") and fname.endswith(".json"):
            os.remove(os.path.join(out_dir, fname))

    tables, excluded, cat_seed_refs = _extract_tables(rom)
    categorized = _extract_pointer_strings(rom, excluded, cat_seed_refs)

    # Write tables.json
    with open(os.path.join(out_dir, "tables.json"), "w", encoding="utf-8") as f:
        json.dump(tables, f, ensure_ascii=False, indent=2)

    # Write single-file categories
    for cat in ("ui_battle", "descriptions", "pokedex"):
        with open(os.path.join(out_dir, f"strings_{cat}.json"), "w", encoding="utf-8") as f:
            json.dump(categorized[cat], f, ensure_ascii=False, indent=2)

    # Write sharded scripts
    scripts = categorized["scripts"]
    script_shards: list[dict[str, Any]] = []
    for shard_idx, start in enumerate(range(0, len(scripts), SCRIPTS_SHARD_SIZE), start=1):
        chunk = scripts[start : start + SCRIPTS_SHARD_SIZE]
        shard_name = f"strings_scripts_{shard_idx:02d}.json"
        with open(os.path.join(out_dir, shard_name), "w", encoding="utf-8") as f:
            json.dump(chunk, f, ensure_ascii=False, indent=2)
        script_shards.append({"file": shard_name, "count": len(chunk)})

    summary = {
        "tables": {
            k: (
                len(v["entries"])
                if "entries" in v
                else sum(len(sv["entries"]) for sv in v.values())
            )
            for k, v in tables.items()
        },
        "strings": {k: len(v) for k, v in categorized.items()},
        "total_strings": sum(len(v) for v in categorized.values()),
        "script_shards": script_shards,
    }
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    return summary


def main() -> None:
    summary = extract_all(ORIG_ZIP, OUT_DIR)
    print("=== Pokémon Quetzal Alpha 9v1 Extraction Complete ===")
    print("Fixed / Structured Tables:")
    for tname, cnt in summary["tables"].items():
        print(f"  {tname:20s}: {cnt:5d} entries")
    print("Pointer & Script Strings:")
    for cat, cnt in summary["strings"].items():
        print(f"  {cat:20s}: {cnt:5d} strings")
    print(f"  {'TOTAL':20s}: {summary['total_strings']:5d} strings")
    print(f"Script shards ({len(summary['script_shards'])} files):")
    for sh in summary["script_shards"]:
        print(f"  {sh['file']:26s}: {sh['count']:5d} strings")


if __name__ == "__main__":
    main()
