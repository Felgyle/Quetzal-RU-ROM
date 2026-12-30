"""End-to-end verification audit for the complete Russian Pokémon Quetzal Alpha 9v1 ROM."""
from __future__ import annotations

import glob
import json
import os
import re
import struct
import unittest
import zipfile

from tools.apply_translations import is_skip_ui_entry
from tools.dte_codec import DteTable, decompress_pcs3
from tools.extract_rom_strings import extract_ctrl_sig
from tools.patch_ui_graphics import (
    NS_BACK_LEN,
    NS_BACK_OFF,
    NS_OK_LEN,
    NS_OK_OFF,
    NS_SELECT_LEN,
    NS_SELECT_OFF,
    build_back_button,
    build_ok_button,
    build_select_button,
)
from tools.validate_translations import encode_pcs3_with_ctrl

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROM_PATH = os.path.join(ROOT, "Pokemon_Quetzal_RU.gba")
ORIG_ZIP = "/home/felgyle/Рабочий стол/Quetzal English Alpha 9v1.zip"
EXT_DATA_BASE = 0x1FF7A00

HARDCODED_OVERRIDE_ADDRS = {
    0x1281E6B, 0x1281E74, 0x1281E7D, 0x19AA4C8, 0x19AA4D6,
    0x1288F8A, 0x1288F95, 0x12875C4, 0x12875CA, 0x12875D0,
    0x043DCA0, 0x043DD10,
}


def _load_json(path: str):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _load_rom_dte_table(rom: bytes) -> DteTable:
    (
        _num_f9,
        _num_pages,
        _f9_offs,
        _f9_blob,
        _f1_map,
        _f1_blob,
        _kb_pages,
        _kb_names,
        dte_offs_addr,
        dte_blob_addr,
        dte_num,
        _reserved,
    ) = struct.unpack_from("<HHIIIIIIIIHH", rom, EXT_DATA_BASE)
    offs_base = dte_offs_addr - 0x08000000
    blob_base = dte_blob_addr - 0x08000000
    entries: list[bytes] = []
    for i in range(dte_num):
        rel = struct.unpack_from("<H", rom, offs_base + i * 2)[0]
        end = rom.find(b"\xFF", blob_base + rel)
        entries.append(rom[blob_base + rel : end])
    return DteTable(entries=tuple(entries))


class TestE2ERomAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with open(ROM_PATH, "rb") as f:
            cls.rom = f.read()
        with zipfile.ZipFile(ORIG_ZIP, "r") as z:
            name = [n for n in z.namelist() if n.lower().endswith(".gba")][0]
            cls.orig = z.read(name)
        cls.dte = _load_rom_dte_table(cls.rom)

    def test_rom_size_and_header_checksum(self) -> None:
        self.assertEqual(len(self.rom), 33_554_432)
        expected_chk = (-(sum(self.rom[0xA0:0xBD]) + 0x19)) & 0xFF
        self.assertEqual(self.rom[0xBD], expected_chk)

    def test_naming_screen_button_graphics_patched_in_place(self) -> None:
        for off, length, builder in (
            (NS_BACK_OFF, NS_BACK_LEN, build_back_button),
            (NS_OK_OFF, NS_OK_LEN, build_ok_button),
            (NS_SELECT_OFF, NS_SELECT_LEN, build_select_button),
        ):
            expected = builder(self.orig)
            actual = self.rom[off : off + length]
            self.assertEqual(actual, expected)
            self.assertNotEqual(actual, self.orig[off : off + length])

    def test_all_translated_shards_full_coverage_and_ctrl_sig(self) -> None:
        pairs = [
            ("strings_ui_battle.json", "strings_ui_battle_ru.json"),
            ("strings_descriptions.json", "strings_descriptions_ru.json"),
            ("strings_pokedex.json", "strings_pokedex_ru.json"),
        ]
        for ep in sorted(glob.glob(os.path.join(ROOT, "translations", "extracted", "strings_scripts_*.json"))):
            bn = os.path.basename(ep)
            pairs.append((bn, bn.replace(".json", "_ru.json")))

        total_checked = 0
        for ext_name, ru_name in pairs:
            ext_list = _load_json(os.path.join(ROOT, "translations", "extracted", ext_name))
            ru_list = _load_json(os.path.join(ROOT, "translations", ru_name))
            self.assertEqual(len(ru_list), len(ext_list), f"Count mismatch in {ru_name}")
            ext_map = {e["addr"]: e for e in ext_list}

            for e in ru_list:
                addr_hex = e["addr"]
                ext_e = ext_map[addr_hex]
                expected_sig = [tuple(x) for x in ext_e["ctrl_sig"]]
                raw_ru = encode_pcs3_with_ctrl(e["ru"], add_end=True)
                self.assertEqual(
                    extract_ctrl_sig(raw_ru),
                    expected_sig,
                    f"ctrl_sig mismatch in {ru_name} @ {addr_hex}: {e['ru']!r}",
                )
                total_checked += 1

        self.assertEqual(total_checked, 26_300)

    def test_all_26300_strings_roundtrip_straight_from_rom(self) -> None:
        """Follow actual ROM pointers (or in-place addr) and decompress straight from Pokemon_Quetzal_RU.gba."""
        pairs = [
            ("strings_ui_battle.json", "strings_ui_battle_ru.json"),
            ("strings_descriptions.json", "strings_descriptions_ru.json"),
            ("strings_pokedex.json", "strings_pokedex_ru.json"),
        ]
        for ep in sorted(glob.glob(os.path.join(ROOT, "translations", "extracted", "strings_scripts_*.json"))):
            bn = os.path.basename(ep)
            pairs.append((bn, bn.replace(".json", "_ru.json")))

        verified = 0
        for ext_name, ru_name in pairs:
            ext_list = _load_json(os.path.join(ROOT, "translations", "extracted", ext_name))
            ru_list = _load_json(os.path.join(ROOT, "translations", ru_name))
            ext_map = {e["addr"]: e for e in ext_list}

            for e in ru_list:
                addr = int(e["addr"], 16)
                if addr in HARDCODED_OVERRIDE_ADDRS:
                    continue
                if ru_name == "strings_ui_battle_ru.json" and is_skip_ui_entry(addr, e["en"]):
                    orig_len = int(e["orig_len"])
                    self.assertEqual(
                        self.rom[addr : addr + orig_len],
                        self.orig[addr : addr + orig_len],
                        f"Skipped binary/ID entry @ 0x{addr:07X} was modified!",
                    )
                    verified += 1
                    continue
                expected_raw = encode_pcs3_with_ctrl(e["ru"], add_end=True)
                ext_e = ext_map[e["addr"]]
                refs = ext_e["refs"]
                # Read actual pointer target if repointed, else read in-place
                target = addr
                if refs:
                    old_ptr = struct.pack("<I", 0x08000000 + addr)
                    for r in refs:
                        if self.orig[r : r + 4] == old_ptr:
                            cur_ptr = struct.unpack_from("<I", self.rom, r)[0]
                            self.assertTrue(0x08000000 <= cur_ptr < 0x0A000000, f"Bad ptr @ 0x{r:X}: 0x{cur_ptr:08X}")
                            target = cur_ptr - 0x08000000
                            break

                end = self.rom.find(b"\xFF", target)
                self.assertNotEqual(end, -1, f"Missing 0xFF terminator @ 0x{target:07X}")
                comp = self.rom[target : end + 1]
                decomp = decompress_pcs3(comp, self.dte)
                self.assertEqual(
                    decomp,
                    expected_raw,
                    f"ROM mismatch in {ru_name} @ 0x{addr:07X} (target=0x{target:07X})",
                )
                verified += 1

        self.assertGreater(verified, 26_270)

    def test_zero_large_untranslated_english_sentences_in_scripts_dex_desc(self) -> None:
        ctrl_re = re.compile(r"\{(?:FC|FD|F7|F8|F9):[0-9A-F:]+\}")
        files = ["strings_descriptions_ru.json", "strings_pokedex_ru.json"] + [
            os.path.basename(p) for p in sorted(glob.glob(os.path.join(ROOT, "translations", "strings_scripts_*_ru.json")))
        ]
        for fn in files:
            for e in _load_json(os.path.join(ROOT, "translations", fn)):
                en_clean = ctrl_re.sub(" ", e["en"])
                ru_clean = ctrl_re.sub(" ", e["ru"])
                if re.search(r"[A-Za-z]{4,}", en_clean):
                    self.assertTrue(
                        re.search(r"[А-Яа-яЁё]", ru_clean),
                        f"Untranslated English leftover in {fn} @ {e['addr']}: {e['ru']!r}",
                    )


if __name__ == "__main__":
    unittest.main()
