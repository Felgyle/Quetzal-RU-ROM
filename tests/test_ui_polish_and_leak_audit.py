import json
import os
import unittest

from tools.validate_translations import encode_pcs3_with_ctrl

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROM_PATH = os.path.join(ROOT, "Pokemon_Quetzal_RU.gba")
EXT_C_PATH = os.path.join(ROOT, "quetzal_ext.c")


class TestUiPolishAndLeakAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with open(ROM_PATH, "rb") as f:
            cls.rom = f.read()
        with open(os.path.join(ROOT, "translations", "strings_ui_battle_ru.json"), encoding="utf-8") as f:
            cls.ui = json.load(f)
        cls.ui_by_addr = {e["addr"]: e for e in cls.ui}
        with open(os.path.join(ROOT, "translations", "strings_scripts_01_ru.json"), encoding="utf-8") as f:
            cls.s1_by_addr = {e["addr"]: e for e in json.load(f)}

    def _measure_f4(self, s: str) -> int:
        bs = encode_pcs3_with_ctrl(s, add_end=False)
        w = 0
        i = 0
        while i < len(bs):
            b = bs[i]
            if b in (0xF5, 0xF6):
                w += 6
                i += 2
            elif b in (0xFC, 0xFD, 0xF8):
                i += 2
            else:
                w += self.rom[0x1325BD0 + b]
                i += 1
        return w

    def test_summary_dex_and_evo_centered_with_button_spacing(self) -> None:
        self.assertEqual(self.ui_by_addr["0x198D824"]["ru"], "{F8:04} ДЕКС")
        self.assertEqual(self.ui_by_addr["0x198D82A"]["ru"], "{F8:05} ЭВО")
        self.assertEqual(self.rom[0x297408:0x29740A], b"\x06\x22", "Summary START ДЕКС X should be centered at x=6")
        self.assertEqual(self.rom[0x29741E:0x297420], b"\x4A\x22", "Summary SELECT ЭВО X should be centered at x=74")

    def test_party_menu_prompts_fit_window_widths_with_full_pokemon_word(self) -> None:
        do_what = self.ui_by_addr["0x1283CCB"]["ru"]
        self.assertIn("покемоном", do_what.lower(), "Party menu prompt must keep full word 'покемоном'")
        # Short 16-tile (128px) bottom-left prompt windows (when right-side action/move menu is open)
        for addr in (
            "0x1283C68",
            "0x1283C7A",
            "0x1283C89",
            "0x1283C9E",
            "0x1283CB4",
            "0x1283CCB",
            "0x1283D3B",
            "0x1283D4F",
            "0x1283D67",
            "0x1283E1E",
        ):
            ru = self.ui_by_addr[addr]["ru"]
            px = self._measure_f4(ru)
            self.assertLessEqual(px, 128, f"Party menu short prompt {addr} ({ru!r}) = {px}px > 128px")

        # Full-width 21-tile (168px) bottom prompt windows
        for addr in (
            "0x1283CE1",
            "0x1283CF9",
            "0x1283D0E",
            "0x1283D26",
            "0x1283D7D",
            "0x1283DA6",
            "0x1283DCC",
            "0x1283DE7",
            "0x1283E00",
            "0x1283E35",
            "0x1283E4F",
            "0x1283E6B",
            "0x1283E80",
        ):
            ru = self.ui_by_addr[addr]["ru"]
            px = self._measure_f4(ru)
            self.assertLessEqual(px, 168, f"Party menu wide prompt {addr} ({ru!r}) = {px}px > 168px")

    def test_no_birch_skin_picker_heap_leak_in_quetzal_ext(self) -> None:
        with open(EXT_C_PATH, encoding="utf-8") as f:
            src = f.read()
        self.assertIn("0x080036C5u", src, "FreeAllWindowBuffers must be called around Birch skin picker")
        self.assertIn("0x0820C6ADu", src, "Birch_ResetPicSprites must be called when exiting Birch skin picker")
        self.assertIn("0x080FAEBDu", src, "DestroyTask must be called when exiting Birch skin picker")

        start_fn = src.split("ext_skin_picker_start(void)")[1].split("void ext_birch_after_skins")[0]
        self.assertIn("FreeAllWindowBuffers()", start_fn, "Free overworld windows before Birch_SetupScreen()")

        after_fn = src.split("void ext_birch_after_skins")[1].split("static void push_other_item")[0]
        self.assertIn("FreeAllWindowBuffers()", after_fn, "Free Birch windows before returning to field")
        self.assertIn("Birch_ResetPicSprites()", after_fn, "Reset Birch pic sprites on exit")
        self.assertIn("DestroyTask(taskId)", after_fn, "Destroy Birch task on exit")

    def test_no_wrong_person_pronouns_or_bad_dative_prepositions(self) -> None:
        # Union Room NPC quotes must not apply player pronoun {G4:...}
        self.assertNotIn("{G4:", self.ui_by_addr["0x04D2268"]["ru"])
        self.assertNotIn("{G4:", self.ui_by_addr["0x04D26A8"]["ru"])
        # Player-directed Hoenn scripts must use explicit {G4:...} instead of {G6:...}
        self.assertIn("{G4:бросил|бросила}", self.s1_by_addr["0x02CFDBD"]["ru"])
        self.assertIn("{G4:видел|видела}", self.s1_by_addr["0x02D034B"]["ru"])
        # Natural Russian dative without stray "к"
        for addr in ("0x1288E0E", "0x12898BC", "0x12898DC"):
            self.assertNotIn("отправлен к {CASE:dat}", self.ui_by_addr[addr]["ru"])
        # Move relearner prompt uses accusative declension on Pokémon name
        for addr in ("0x1289D8E", "0x1289DA6", "0x1289DC6"):
            self.assertIn("Чему обучить {CASE:acc}{FD:02}?", self.ui_by_addr[addr]["ru"])


if __name__ == "__main__":
    unittest.main()
