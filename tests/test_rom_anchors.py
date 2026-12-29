"""Regression checks pinning verified Quetzal Alpha 9v1 ROM/RAM anchors against the untouched base ROM."""
from __future__ import annotations

import array
import bisect
import glob
import json
import struct
import unittest
import zipfile

from tools.dte_codec import DTE_1BYTE_CODES, DTE_PREFIXES

ORIG_ZIP = "/home/felgyle/Рабочий стол/Quetzal English Alpha 9v1.zip"

_ROM_CACHE: bytes | None = None
_PTR_CACHE: list[int] | None = None


def load_orig_rom() -> bytes:
    global _ROM_CACHE
    if _ROM_CACHE is None:
        with zipfile.ZipFile(ORIG_ZIP, "r") as z:
            name = [n for n in z.namelist() if n.lower().endswith(".gba")][0]
            _ROM_CACHE = z.read(name)
    return _ROM_CACHE


def load_rom_ptrs() -> list[int]:
    global _PTR_CACHE
    if _PTR_CACHE is None:
        rom = load_orig_rom()
        words = array.array("I")
        words.frombytes(rom[: len(rom) & ~3])
        _PTR_CACHE = sorted({w - 0x08000000 for w in words if 0x08000000 <= w < 0x0A000000})
    return _PTR_CACHE


def _is_valid_pcs3_name(seg: bytes, allow_empty: bool = False) -> bool:
    if seg == b"\x00" * len(seg):
        return allow_empty
    if 0xFF not in seg:
        return False
    end = seg.index(0xFF)
    if end == 0:
        return allow_empty and all(b == 0x00 for b in seg[1:])
    if not all(b == 0x00 for b in seg[end + 1 :]):
        return False
    for b in seg[:end]:
        if not (
            (0xBB <= b <= 0xEE)
            or (0xA1 <= b <= 0xAA)
            or b in (
                0x00, 0x1B, 0x2D, 0x2E, 0x2F, 0x53, 0x54,
                0x5B, 0x5C, 0x5D, 0xAB, 0xAC, 0xAD, 0xAE,
                0xB1, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6, 0xB8,
                0xBA, 0xF0,
            )
        ):
            return False
    return True


class TestRomAnchors(unittest.TestCase):
    def test_tags_do_not_collide_with_native_codes(self) -> None:
        from tools.rom_anchors import TAG_CASE_GEN, TAG_GENDER_MF

        self.assertEqual(len(TAG_CASE_GEN), 2)
        self.assertEqual(len(TAG_GENDER_MF), 2)
        self.assertNotEqual(TAG_CASE_GEN, TAG_GENDER_MF)

        forbidden_lead = set(DTE_1BYTE_CODES) | set(DTE_PREFIXES) | {0xF5, 0xF6, 0xFF}
        for tag in (TAG_CASE_GEN, TAG_GENDER_MF):
            lead, sub = tag
            self.assertNotIn(lead, forbidden_lead)
            if lead == 0xFC:
                # Native RenderText handles 0x01..0x18; GetStringWidth handles 0x01..0x16.
                self.assertGreater(sub, 0x18)
            elif lead == 0xF7:
                self.assertGreater(sub, 0x07)

        targets = [list(TAG_CASE_GEN), list(TAG_GENDER_MF)]
        shard_paths = sorted(glob.glob("translations/extracted/strings_*.json"))
        self.assertGreater(len(shard_paths), 0)
        for p in shard_paths:
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
            for entry in data:
                sig = entry.get("ctrl_sig", [])
                for tok in sig:
                    self.assertNotIn(tok, targets, f"Tag collision in {p} @ {entry.get('addr')}: {tok}")

    def test_trainer_table_bounds_valid(self) -> None:
        from tools.rom_anchors import SECOND_TRAINER_TABLES

        rom = load_orig_rom()
        self.assertGreaterEqual(len(SECOND_TRAINER_TABLES), 2)
        blue_pcs3 = bytes([0xBC, 0xC6, 0xCF, 0xBF, 0xFF, 0x00])
        saw_blue = False

        for tbl in SECOND_TRAINER_TABLES:
            start = tbl["start"]
            end = tbl["end"]
            stride = tbl["stride"]
            name_off = tbl["name_off"]
            count = tbl["count"]
            self.assertEqual(start + count * stride, end)
            self.assertGreater(count, 100)
            self.assertGreaterEqual(start, 0)
            self.assertLessEqual(end, len(rom))
            # Verify table base pointer is actually referenced in ROM code
            base_ptr = struct.pack("<I", 0x08000000 + start)
            self.assertIn(base_ptr, rom[:0x350000], f"No code pointer for trainer table @ 0x{start:07X}")

            nonempty = 0
            for idx in range(count):
                name_a = start + idx * stride + name_off
                seg = rom[name_a : name_a + 11]
                self.assertTrue(
                    _is_valid_pcs3_name(seg, allow_empty=True),
                    f"Invalid trainer name @ table 0x{start:07X}[{idx}] (0x{name_a:07X}): {seg.hex()}",
                )
                if seg.startswith(blue_pcs3):
                    saw_blue = True
                if seg != b"\x00" * 11 and not seg.startswith(b"\xFF"):
                    nonempty += 1
            self.assertGreater(nonempty, 100)

        self.assertTrue(saw_blue, "Expected BLUE entry in SECOND_TRAINER_TABLES")

    def test_gfx_anchors_match_sprite_or_lz77_headers(self) -> None:
        from tools.rom_anchors import GFX_ANCHORS

        rom = load_orig_rom()
        for name, info in GFX_ANCHORS.items():
            off = info["off"]
            size = info["size"]
            compressed = info["compressed"]
            tbl_ptr = info.get("tbl_ptr")

            self.assertGreaterEqual(off, 0, name)
            self.assertLessEqual(off + size, len(rom), name)
            self.assertGreater(info["width"], 0, name)
            self.assertGreater(info["height"], 0, name)

            if compressed:
                self.assertEqual(rom[off], 0x10, f"{name} missing LZ77 0x10 header @ 0x{off:07X}")
                decomp_sz = struct.unpack_from("<I", rom, off)[0] >> 8
                self.assertGreater(decomp_sz, 0, name)
                self.assertEqual(decomp_sz % 32, 0, f"{name} decomp size {decomp_sz} not tile-aligned")
                self.assertEqual(decomp_sz, info["decomp_size"], name)
            else:
                self.assertEqual(size % 32, 0, f"{name} raw 4bpp size {size} not tile-aligned")

            if tbl_ptr is not None:
                ptr_val = struct.unpack_from("<I", rom, tbl_ptr)[0]
                self.assertEqual(
                    ptr_val,
                    0x08000000 + off,
                    f"{name} tbl_ptr 0x{tbl_ptr:07X} -> 0x{ptr_val:08X} != 0x{0x08000000 + off:08X}",
                )

    def test_free_space_candidates_zero_refs(self) -> None:
        from tools.rom_anchors import FREE_SPACE_CANDIDATES

        rom = load_orig_rom()
        ptrs = load_rom_ptrs()
        for cand in FREE_SPACE_CANDIDATES:
            start = cand["start"]
            end = cand["end"]
            fill = cand["fill"]
            self.assertEqual(cand["size"], end - start)
            self.assertGreater(end, start)
            self.assertEqual(rom[start:end], bytes([fill]) * (end - start))
            # Zero aligned 32-bit ROM pointers into [start, end)
            idx = bisect.bisect_left(ptrs, start)
            self.assertFalse(
                idx < len(ptrs) and ptrs[idx] < end,
                f"Aligned ROM ref found inside 0x{start:07X}..0x{end:07X}",
            )
            # Zero aligned & unaligned 32-bit little-endian ROM pointers into [start, end)
            lo = 0x08000000 + start
            hi = 0x08000000 + end
            for upper16 in range(lo >> 16, ((hi - 1) >> 16) + 1):
                needle = struct.pack("<H", upper16)
                pos = 2
                while True:
                    hit = rom.find(needle, pos)
                    if hit == -1:
                        break
                    w = struct.unpack_from("<I", rom, hit - 2)[0]
                    self.assertFalse(
                        lo <= w < hi,
                        f"ROM ref 0x{w:08X} @ 0x{hit - 2:07X} points into 0x{start:07X}..0x{end:07X}",
                    )
                    pos = hit + 1

    def test_hook_addrs_match_expected_opcodes(self) -> None:
        from tools.rom_anchors import BATTLE_RAM, DIALOG_MAX_PX, HOOK_ADDRS, HOOK_OPCODES

        rom = load_orig_rom()
        required_hooks = {
            "str_expand",
            "battle_str_expand",
            "legacy_apos_fn",
            "legacy_apos_str",
            "ns_title_fn",
            "ns_page_swap",
            "start_menu_win_tmpl",
            "setup_menu_cols",
        }
        self.assertTrue(required_hooks.issubset(HOOK_ADDRS.keys()))
        for key, addr in HOOK_ADDRS.items():
            self.assertIn(key, HOOK_OPCODES, f"Missing opcode fingerprint for {key}")
            expected = HOOK_OPCODES[key]
            actual = rom[addr : addr + len(expected)]
            self.assertEqual(
                actual,
                expected,
                f"Opcode drift at {key} @ 0x{addr:07X}: got {actual.hex()}, expected {expected.hex()}",
            )

        required_ram = {
            "gBattleMons",
            "gBattlerAttacker",
            "gBattlerTarget",
            "gBattleScripting",
            "gPlayerParty",
            "gEnemyParty",
            "gSaveBlock2Ptr",
            "gSpeciesInfo_genderRatio",
        }
        self.assertTrue(required_ram.issubset(BATTLE_RAM.keys()))
        self.assertGreater(len(DIALOG_MAX_PX), 0)
        for k, v in DIALOG_MAX_PX.items():
            self.assertGreater(v, 0, k)


if __name__ == "__main__":
    unittest.main()
