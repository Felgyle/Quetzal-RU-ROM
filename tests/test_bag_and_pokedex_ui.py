import json
import os
import re
import struct
import unittest
import zipfile

from tools.patch_ui_graphics import decode_4bpp_grid, lz77_decompress, lz77_validate_vram_safe
from tools.validate_translations import encode_pcs3_with_ctrl

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORIG_ZIP = os.path.join(ROOT, "Quetzal English Alpha 9v1.zip")
BUILT_ROM = os.path.join(ROOT, "Pokemon_Quetzal_RU.gba")

TRUE_NEUTER_POKEDEX_ADDRS = {
    "0x11B3329",  # Одно из опасных Ультрачудовищ, оно...
    "0x11B34B7",  # Это Ультрачудовище... оно...
    "0x11B35E5",  # это живое существо... оно...
    "0x11B5F56",  # Его тело... оно одновременно лёгкое и прочное
    "0x11B6B01",  # умывает лицо, чтобы оно не пересыхало
    "0x11B9E22",  # Об этом существе... Оно напоминает...
    "0x11B9E8D",  # Это свирепое существо... Оно названо...
    "0x11BA3CA",  # этого существа... оно бушует...
}


class TestBagAndPokedexUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with zipfile.ZipFile(ORIG_ZIP) as z:
            name = [n for n in z.namelist() if n.lower().endswith(".gba")][0]
            cls.orig = z.read(name)
        with open(BUILT_ROM, "rb") as f:
            cls.rom = f.read()
        with open(os.path.join(ROOT, "translations", "strings_ui_battle_ru.json"), encoding="utf-8") as f:
            cls.ui = json.load(f)
        cls.ui_by_addr = {int(e["addr"], 16): e for e in cls.ui}
        with open(os.path.join(ROOT, "translations", "strings_pokedex_ru.json"), encoding="utf-8") as f:
            cls.dex = json.load(f)
        with open(os.path.join(ROOT, "translations", "tables_ru.json"), encoding="utf-8") as f:
            cls.tables = json.load(f)

    def _measure_f4(self, s: str) -> int:
        bs = encode_pcs3_with_ctrl(s, add_end=False)
        w = 0
        i = 0
        while i < len(bs):
            b = bs[i]
            if b in (0xF5, 0xF6):
                w += 6
                i += 2
            else:
                w += self.rom[0x1325BD0 + b]
                i += 1
        return w

    def test_all_11_bag_pocket_names_fit_64px_and_have_no_typos(self) -> None:
        for i in range(11):
            base_off = struct.unpack_from("<I", self.orig, 0x1282E80 + i * 4)[0] - 0x08000000
            entry = self.ui_by_addr[base_off]
            ru = entry["ru"]
            px = self._measure_f4(ru)
            self.assertLessEqual(
                px,
                64,
                f"Bag pocket #{i} ({entry['en']!r} -> {ru!r}) is {px}px > 64px sprite slot width (bleeds into next pocket!)",
            )
            self.assertNotIn("ОСКЛОК", ru.upper())

        for battle_addr in (0x1282E4F, 0x128537F):
            self.assertEqual(self.ui_by_addr[battle_addr]["ru"], "ПРЕДМЕТ БОЯ")
        for tera_addr in (0x1282E72, 0x12853A2):
            self.assertNotIn("ОСКЛОК", self.ui_by_addr[tera_addr]["ru"].upper())
            self.assertLessEqual(self._measure_f4(self.ui_by_addr[tera_addr]["ru"]), 64)
        self.assertEqual(self.ui_by_addr[0x1282DF8]["ru"], "Вернуться\\n{FD:02}.")
        self.assertEqual(self.ui_by_addr[0x1282D8A]["ru"], "в бой")

    def test_pokedex_name_card_white_area_extended_for_descenders(self) -> None:
        off = struct.unpack_from("<I", self.rom, 0x282720)[0] - 0x08000000
        self.assertEqual(off, 0x1FD1A60, "0x1FD1A60 should remain packed in-place")
        self.assertTrue(lz77_validate_vram_safe(self.rom, off))
        tiles, _ = lz77_decompress(self.rom, off)
        for tid in (0x4C, 0x4D):
            g = decode_4bpp_grid(tiles, tid * 32, 32, 1)
            # Rows 0..6 (y=40..46) must be pure white (1) so р/у/ф descenders (y=44..45) never touch border!
            for py in range(7):
                self.assertEqual(g[py], [1] * 8, f"Tile 0x{tid:02X} row {py} not pure white")
            self.assertEqual(g[7], [15] * 8, f"Tile 0x{tid:02X} row 7 should be black border (15)")

    def test_pokedex_info_and_firstcap_hooks_installed(self) -> None:
        for hook_off in (0x281EB2, 0x11CCE2, 0x280F84, 0x281754, 0x11B7E0, 0x11C9B8):
            if (hook_off & 3) == 2:
                nop, op0, op1, target = struct.unpack_from("<HHHI", self.rom, hook_off)
                self.assertEqual(nop, 0x46C0, f"Expected alignment NOP @ 0x{hook_off:06X}")
            else:
                op0, op1, target = struct.unpack_from("<HHI", self.rom, hook_off)
            self.assertEqual((op0, op1), (0x4B00, 0x4718), f"Missing Pokédex INFO/FirstCap hook @ 0x{hook_off:06X}")
            self.assertTrue(0x09FF5300 <= (target & ~1) < 0x09FF9E00)

    def test_pokedex_and_ability_translation_cleanups(self) -> None:
        descs = [e for e in self.dex if int(e["addr"], 16) >= 0x1196600]
        bad_prefixes = [e["addr"] for e in descs if re.search(r"^Покемон-[А-ЯЁ]", e["ru"])]
        self.assertEqual(bad_prefixes, [], f"Spurious 'Покемон-XXX.' prefixes in descriptions: {bad_prefixes[:5]}")

        bad_ono = [
            (e["addr"], e["ru"][:80])
            for e in descs
            if e["addr"] not in TRUE_NEUTER_POKEDEX_ADDRS and re.search(r"\b[Оо]но\b", e["ru"].replace("\\n", " "))
        ]
        self.assertEqual(bad_ono, [], f"Pokémon-referring neuter 'оно' left in Pokédex: {len(bad_ono)} e.g. {bad_ono[:5]}")

        all_ru = "\n".join(e["ru"] for e in descs)
        for bad in ("туды", "Трусь носом", "Циклайр", "Теракрион", "Этот Ультрачудовище", "При зле"):
            self.assertNotIn(bad, all_ru, f"Unclean Pokédex phrase still present: {bad!r}")

        ab_by_en = {e["en"]: e["ru"] for e in self.tables["gAbilityNames"]["entries"]}
        self.assertEqual(ab_by_en["Poison Touch"], "Яд. касание")


if __name__ == "__main__":
    unittest.main()
