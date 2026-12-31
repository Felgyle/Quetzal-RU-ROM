"""Audit tests for Poképedia-aligned move names (gMoveNames) and move descriptions."""

from __future__ import annotations

import json
import os
import re
import struct
import unittest
import zipfile

from tools.validate_translations import encode_pcs3_1byte, encode_pcs3_with_ctrl

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABLES_PATH = os.path.join(REPO_ROOT, "translations", "tables_ru.json")
DESC_PATH = os.path.join(REPO_ROOT, "translations", "strings_descriptions_ru.json")
ORIG_ZIP = os.path.join(REPO_ROOT, "Quetzal English Alpha 9v1.zip")


class TestMovesPokepedia(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with open(TABLES_PATH, encoding="utf-8") as f:
            cls.tables = json.load(f)
        cls.moves = cls.tables["gMoveNames"]["entries"]
        with open(DESC_PATH, encoding="utf-8") as f:
            cls.descs = json.load(f)
        cls.move_descs = [
            e for e in cls.descs if 0x12CF020 <= int(e["addr"], 16) <= 0x12EBFFF
        ]
        cls.by_addr = {int(e["addr"], 16): e for e in cls.descs}
        with zipfile.ZipFile(ORIG_ZIP) as z:
            gba = [n for n in z.namelist() if n.lower().endswith(".gba")][0]
            orig = z.read(gba)
        cls.long_desc_addrs = sorted(
            {
                struct.unpack_from("<I", orig, 0x12ECCD8 + i * 4)[0] - 0x08000000
                for i in range(900)
            }
            & set(cls.by_addr)
        )

    def test_no_abbreviated_dots_and_unique_move_names(self) -> None:
        seen: dict[str, str] = {}
        dotted: list[tuple[int, str, str]] = []
        for m in self.moves[1:]:
            ru = m["ru"]
            en = m["en"]
            bs = encode_pcs3_1byte(ru, add_end=True)
            self.assertLessEqual(len(bs), int(m["max_len"]), f"Move {en} -> {ru!r} overflows max_len")
            if "." in ru:
                dotted.append((m["index"], en, ru))
            low = ru.lower()
            self.assertNotIn(
                low, seen, f"Duplicate move translation {ru!r} for {en!r} and {seen.get(low)!r}"
            )
            seen[low] = en
        self.assertEqual(dotted, [], f"Abbreviated move names remain: {dotted[:10]}")

    def test_canonical_pokepedia_move_names(self) -> None:
        by_en = {m["en"]: m["ru"] for m in self.moves}
        expected = {
            "Leer": "Злобный взгляд",
            "Scary Face": "Страшная гримаса",
            "Splash": "Всплеск",
            "Struggle": "Борьба",
            "Giga Drain": "Гига-дренаж",
            "Future Sight": "Предвидение",
            "Extreme Speed": "Сверхскорость",
            "Sheer Cold": "Абсолютный ноль",
            "Metal Claw": "Стальной коготь",
            "Mirror Coat": "Зеркальный щит",
            "Rock Tomb": "Каменная могила",
            "Will-o-Wisp": "Блуждающий огонь",
            "Power Gem": "Самоцвет силы",
            "Drain Punch": "Дренажный удар",
            "Razor Wind": "Бритвенный ветер",
            "Silver Wind": "Серебряный ветер",
            "Mach Punch": "Мах-удар",
            "Heal Bell": "Целебный звон",
            "Substitute": "Подмена",
            "Torment": "Мучение",
            "Taunt": "Насмешка",
            "Memento": "Мементо",
            "Facade": "Фасад",
            "Leech Life": "Пиявка жизни",
            "Take Down": "Снос",
            "Assurance": "Заверение",
            "Blast Burn": "Взрывной ожог",
            "V-create": "В-Создание",
            "Blazing Torque": "Огненный вираж",
            "Wicked Torque": "Тёмный вираж",
            "Noxious Torque": "Ядовитый вираж",
            "Combat Torque": "Боевой вираж",
            "Supercell Slam": "Грозовой обвал",
            "Behemoth Blade": "Клинок чудища",
            "Behemoth Bash": "Таран чудища",
            "Shell Side Arm": "Панцирь-пушка",
            "Grassy Glide": "Травяной рывок",
            "Sizzly Slide": "Жаркий слайд",
        }
        for en, want in expected.items():
            self.assertEqual(by_en.get(en), want, f"Move {en!r} expected {want!r}, got {by_en.get(en)!r}")

    def test_torment_long_description_grammar_and_wrapping(self) -> None:
        e = self.by_addr[0x12DEF3E]
        self.assertEqual(
            e["ru"],
            "Мучает цель, запрещая применять один и тот же приём дважды подряд, пока она остаётся в бою.",
        )

    def test_long_move_descriptions_have_no_hard_newlines_when_en_unwrapped(self) -> None:
        bad = [
            (hex(a), self.by_addr[a]["ru"])
            for a in self.long_desc_addrs
            if "\\n" not in self.by_addr[a]["en"] and "\\n" in self.by_addr[a]["ru"]
        ]
        self.assertEqual(bad, [], f"Long move descriptions with hard \\\\n (breaks Summary wrap): {len(bad)} e.g. {bad[:3]}")

    def test_move_descriptions_clean_terminology_and_yo(self) -> None:
        en_leaks = []
        polz = []
        flinch_bad = []
        sub_mismatch = []
        stat_ang = []
        yo_bad = []
        yo_re = re.compile(
            r"\b(?:[Бб]ьет|[Оо]стается|[Дд]ает|[Тт]рясет|[Сс]оздает|[Нн]есет|[Ии]дет|"
            r"[Рр]евет|[Бб]ерет|[Пп]люет|[Жж]дет|[Вв]стает|[Рр]вет|[Лл]ьет|[Пп]оет|"
            r"[Кк]люет|[Жж]ивет|[Зз]овет|[Пп]рием(?:а|у|ом|е|ы|ов|ам)?|[Ее]ще|"
            r"[Тт]яжел\w*|[Чч]ерн(?!ил)\w*|[Жж]елт\w*|[Тт]емн\w*|[Мм]ертв\w*|[Лл]егк\w*|"
            r"[Тт]верд\w*|[Пп]олет\w*|[Вв]злет\w*)\b"
        )
        for e in self.move_descs:
            ru = e["ru"]
            ru_sp = ru.replace("\\n", " ")
            # Must remain valid PCS3
            encode_pcs3_with_ctrl(ru, add_end=True)
            if re.search(r"\b(?!(?:HP|PP|KO|Z|X|Y|OHKO|SP)\b)[A-Za-z]{2,}\b", ru_sp):
                en_leaks.append((e["addr"], ru))
            if re.search(r"\b[Пп]ользовател\w*\b", ru_sp):
                polz.append(e["addr"])
            if re.search(r"вздрагив\w*|и страх цели|вызвать страх", ru_sp, re.I):
                flinch_bad.append(e["addr"])
            if "substitute" in e["en"].lower() and re.search(r"Заменител\w*|\bЗамен[ауыеой]\b|\(Substitute\)", ru_sp):
                sub_mismatch.append(e["addr"])
            if re.search(r"\bстат(?:ы|ов|ам|ами|ах)?\b", ru_sp, re.I):
                stat_ang.append(e["addr"])
            if yo_re.search(ru_sp):
                yo_bad.append((e["addr"], yo_re.search(ru_sp).group(0)))

        self.assertEqual(en_leaks, [], f"English words in move descs: {en_leaks[:5]}")
        self.assertEqual(polz, [], f"Robotic 'Пользователь' in move descs: {len(polz)}")
        self.assertEqual(flinch_bad, [], f"Non-canonical flinch terms: {len(flinch_bad)}")
        self.assertEqual(sub_mismatch, [], f"Substitute terminology mismatch (use Подмена): {len(sub_mismatch)}")
        self.assertEqual(stat_ang, [], f"Anglicism 'статы' in move descs: {len(stat_ang)}")
        self.assertEqual(yo_bad, [], f"Missing ё in move descs: {len(yo_bad)} e.g. {yo_bad[:5]}")


if __name__ == "__main__":
    unittest.main()
