"""Tests verifying imperial-to-metric conversion, stray mid-word space cleanup, and homoglyphs."""

from __future__ import annotations

import json
import os
import re
import unittest

from tools.validate_translations import encode_pcs3_with_ctrl

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PDX_PATH = os.path.join(REPO_ROOT, "translations", "strings_pokedex_ru.json")
UI_PATH = os.path.join(REPO_ROOT, "translations", "strings_ui_battle_ru.json")
SCRIPTS_DIR = os.path.join(REPO_ROOT, "translations")


class TestUnitsAndSpaces(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with open(PDX_PATH, encoding="utf-8") as f:
            cls.pdx = json.load(f)
        cls.pdx_by_addr = {e["addr"]: e for e in cls.pdx}
        with open(UI_PATH, encoding="utf-8") as f:
            cls.ui = json.load(f)
        cls.ui_by_addr = {e["addr"]: e for e in cls.ui}

    def test_no_imperial_units_in_pokedex_entries(self) -> None:
        imp_re = re.compile(
            r"(?:фут(?:а|у|ом|е|ы|ов|ам|ами|ах)?\b|фунт\w*|дюйм\w*|\bярд\w*|"
            r"галлон\w*|фаренгейт\w*|полмили|полдюйма|"
            r"\d[\d.,]*\s*(?:°?\s*F\b|град\w*\s+F\b|миль(?:/ч|\b)|мили\b)|\bза\s+мили\b|\bболее\s+мили\b)",
            re.I,
        )
        hits = []
        for e in self.pdx:
            ru_flat = e["ru"].replace("\\n", " ")
            found = imp_re.findall(ru_flat)
            if found:
                hits.append((e["addr"], found, ru_flat))
        self.assertEqual(hits, [], f"Imperial units remaining in Pokédex ({len(hits)}): {hits[:8]}")

    def test_espurr_and_eevee_specific_fixes(self) -> None:
        espurr = self.pdx_by_addr["0x11AEFCF"]["ru"]
        self.assertIn("100 метров", espurr)
        self.assertNotIn("футов", espurr)
        self.assertIn("защищён", espurr)

        eevee = self.pdx_by_addr["0x119B82D"]["ru"]
        self.assertIn("заставляет", eevee)
        self.assertNotIn("застав ляет", eevee)

    def test_no_broken_midword_spaces_or_wraps_in_pokedex_gen1_gen2_block(self) -> None:
        bad_fragments = [
            "понаблю\\nдать", "клубя щимися", "взры вается", "обработ кой",
            "разру шает", "сто ит", "пище вой", "на столько", "уплета ют",
            "отры ваются", "лиа ны", "одино ку", "пыта йтесь", "обяза тельно",
            "о\\nпасность", "тра\\nдиционной", "ща дит", "сокруши\\nтельный",
            "ручь\\nев", "за\\nщищает", "смы\\nвания", "зажи гает",
            "ре генерировать", "мерца\\nющих", "невиди моe", "ве рят",
            "до бавляет", "предплечьям- косам", "соблазнитель\\nны", "тря\\nсут",
            "соревнует ся", "уда рить", "вол ны", "Поке\\nмон", "помо\\nщью",
            "вы\\nмирания", "застав ляет", "позволя ющие", "спо собностью",
            "энер\\nгию", "мол\\nний", "перегре валось", "ки\\nберпространство",
            "ко\\nпирования", "По\\nкемонов", "окамене\\nлостей", "боль шим",
            "ди\\nнозавров", "выделен\\nной", "ги\\nгантский", "По\\nкемон",
            "элек\\nтричеством", "усили\\nвается", "сбрасы вает", "безопас\\nности",
            "инже\\nнерии", "вра\\nгов", "атмо\\nсферу", "лис\\nтьями",
            "защи\\nты", "не\\nполном",
        ]
        found = []
        for e in self.pdx:
            a = int(e["addr"], 16)
            if not (0x119A900 <= a <= 0x119C650):
                continue
            for frag in bad_fragments:
                if frag in e["ru"]:
                    found.append((e["addr"], frag))
        self.assertEqual(found, [], f"Broken mid-word splits remaining: {found[:10]}")

    def test_no_latin_letters_mixed_in_cyrillic_pokedex_words(self) -> None:
        bad = []
        for e in self.pdx:
            s = re.sub(r"\\[nlp]|\{[^}]*\}", " ", e["ru"])
            for m in re.finditer(r"[а-яёА-ЯЁ]+[A-Za-z]+[а-яёА-ЯЁ]*|[а-яёА-ЯЁ]*[A-Za-z]+[а-яёА-ЯЁ]+", s):
                bad.append((e["addr"], m.group(0)))
        self.assertEqual(bad, [], f"Mixed Latin/Cyrillic homoglyphs in Pokédex: {bad}")

    def test_static_imperial_scripts_and_berry_desc_metric(self) -> None:
        self.assertNotIn("дюйм", self.ui_by_addr["0x1206643"]["ru"].lower())
        self.assertIn("50 см", self.ui_by_addr["0x1206643"]["ru"])
        checks = {
            "strings_scripts_03_ru.json": [("0x036785A", "70 см"), ("0x0367C6B", "70 см")],
            "strings_scripts_04_ru.json": [("0x03887B3", "килограммов")],
            "strings_scripts_05_ru.json": [("0x03C31A0", "сантиметр")],
            "strings_scripts_06_ru.json": [("0x03CBC94", "километры")],
            "strings_scripts_07_ru.json": [("0x03F5E14", "5 метров")],
            "strings_scripts_09_ru.json": [("0x0455BF9", "170 см")],
        }
        for fn, items in checks.items():
            with open(os.path.join(SCRIPTS_DIR, fn), encoding="utf-8") as f:
                mp = {e["addr"]: e["ru"] for e in json.load(f)}
            for addr, want in items:
                self.assertIn(want, mp[addr], f"{fn} @ {addr} missing {want!r}: {mp[addr]!r}")
                encode_pcs3_with_ctrl(mp[addr], add_end=True)


if __name__ == "__main__":
    unittest.main()
