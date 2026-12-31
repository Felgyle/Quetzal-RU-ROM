"""Tests for canonical Russian Poképedia glossary, validator, and all 11 ROM tables."""
from __future__ import annotations

import json
import os
import re
import struct
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXTRACTED_TABLES_PATH = os.path.join(REPO_ROOT, "translations", "extracted", "tables.json")
TABLES_RU_PATH = os.path.join(REPO_ROOT, "translations", "tables_ru.json")
GLOSSARY_RU_PATH = os.path.join(REPO_ROOT, "translations", "glossary_ru.json")
BUILT_ROM_PATH = os.path.join(REPO_ROOT, "Pokemon_Quetzal_RU.gba")

FIXED_STRIDE_TABLES = (
    "gSpeciesNames",
    "gMoveNames",
    "gAbilityNames",
    "gItems",
    "gTypeNames",
    "gTrainerClassNames",
    "gTrainers",
)

POINTER_TABLES = (
    "gNatureNames",
    "gRegionMapEntries",
    "gRegionMapEntriesJohto",
    "gRegionMapSpecialAreas",
)

ALL_TABLES = FIXED_STRIDE_TABLES + POINTER_TABLES

# Match any ASCII Latin letter outside {FC:..}/{FD:..}/{F8:..}/{F9:..}/{F7:..} control tokens
_CTRL_TOKEN_RE = re.compile(r"\{(?:FC|FD|F8|F9|F7|RAW):[0-9A-Fa-f:]+\}")
_LATIN_WORD_RE = re.compile(r"[A-Za-z]+")


def _strip_ctrl_and_escapes(text: str) -> str:
    s = _CTRL_TOKEN_RE.sub("", text)
    s = s.replace("\\n", "").replace("\\l", "").replace("\\p", "")
    return s


class TestValidatorModule(unittest.TestCase):
    """Unit tests for tools/validate_translations.py."""

    def test_encode_pcs3_1byte_russian_and_rejects_invalid(self) -> None:
        from tools.validate_translations import CHAR_TO_PCS3, encode_pcs3_1byte
        from tools.dte_codec import DTE_1BYTE_CODES, DTE_PREFIXES

        raw = encode_pcs3_1byte("Пикачу", add_end=True)
        self.assertEqual(len(raw), 7)  # 6 chars + 0xFF
        self.assertEqual(raw[-1], 0xFF)

        forbidden = set(DTE_1BYTE_CODES) | set(DTE_PREFIXES) | {0xF5, 0xF6}
        for b in raw[:-1]:
            self.assertNotIn(b, forbidden)

        # Ensure every Cyrillic letter (А-Я, Ё, а-я, ё) is in 1-byte CHAR_TO_PCS3
        for ch in "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдеёжзийклмнопрстуфхцчшщъыьэюя":
            self.assertIn(ch, CHAR_TO_PCS3)

        # 2-byte extended glyphs (e.g. 'ß', '«') must be rejected by 1-byte encoder
        with self.assertRaises(ValueError):
            encode_pcs3_1byte("«Пикачу»")
        with self.assertRaises(ValueError):
            encode_pcs3_1byte("Straße")

    def test_encode_pcs3_with_ctrl_roundtrips_controls(self) -> None:
        from tools.extract_rom_strings import extract_ctrl_sig
        from tools.validate_translations import encode_pcs3_with_ctrl

        raw = encode_pcs3_with_ctrl("{FD:08} БАЗА", add_end=True)
        self.assertEqual(raw[:2], bytes([0xFD, 0x08]))
        self.assertEqual(raw[-1], 0xFF)
        self.assertEqual(extract_ctrl_sig(raw), [(0xFD, 0x08)])

        raw_fc = encode_pcs3_with_ctrl("{FC:01:02}Привет\\nМир{F8:00}", add_end=True)
        self.assertEqual(extract_ctrl_sig(raw_fc), [(0xFC, 0x01, 0x02), (0xF8, 0x00)])
        self.assertIn(0xFE, raw_fc)

    def test_validate_entry_enforces_stride_ctrl_and_width(self) -> None:
        from tools.validate_translations import validate_entry

        # Valid fixed-stride species entry
        orig_sp = {"text": "Pikachu", "raw_hex": "cadddf1bd5d7dce9ff", "ctrl_sig": []}
        self.assertEqual(validate_entry(orig_sp, "Пикачу", max_bytes=13, allow_dte=False), [])

        # Overflowing fixed-stride entry fails
        errs = validate_entry(orig_sp, "Слишкомдлинноеимя", max_bytes=13, allow_dte=False)
        self.assertTrue(any("byte" in e.lower() or "stride" in e.lower() or "limit" in e.lower() for e in errs))

        # Control code mismatch fails
        orig_ctrl = {"text": "{FD:08} HIDEOUT", "raw_hex": "fd0800c2c3bebfc9cfceff", "ctrl_sig": [[0xFD, 0x08]]}
        errs_ctrl = validate_entry(orig_ctrl, "БАЗА", max_bytes=32, allow_dte=False)
        self.assertTrue(any("ctrl" in e.lower() or "control" in e.lower() for e in errs_ctrl))
        self.assertEqual(validate_entry(orig_ctrl, "{FD:08} БАЗА", max_bytes=32, allow_dte=False), [])

        # Pixel width overflow fails when f4_widths + max_line_px are provided
        fake_widths = bytes([6] * 256)
        errs_px = validate_entry(
            orig_sp, "Очень длинная строка", max_bytes=40, allow_dte=False,
            max_line_px=48, f4_widths=fake_widths
        )
        self.assertTrue(any("px" in e.lower() or "width" in e.lower() for e in errs_px))

    def test_case_and_gender_tag_roundtrip_and_dte_atomic(self) -> None:
        from tools.dte_codec import DteTable, compress_pcs3, decompress_pcs3
        from tools.extract_rom_strings import extract_ctrl_sig
        from tools.rom_anchors import TAG_CASE_GEN, TAG_GENDER_MF
        from tools.validate_translations import (
            encode_pcs3_1byte,
            encode_pcs3_with_ctrl,
            measure_line_px,
            validate_entry,
        )

        # 1. Exact wire encoding of {CASE:gen} and {G:male|female} / {G<ctx>:male|female}
        raw_case = encode_pcs3_with_ctrl("У {CASE:gen}{FD:0F} упала защита!", add_end=True)
        tag_gen_bytes = bytes(TAG_CASE_GEN)
        self.assertIn(tag_gen_bytes + bytes([0xFD, 0x0F]), raw_case)

        male_b = encode_pcs3_1byte("использовал", add_end=False)
        female_b = encode_pcs3_1byte("использовала", add_end=False)
        raw_gender = encode_pcs3_with_ctrl("{FD:0F} {G:использовал|использовала} приём!", add_end=True)
        expected_g_tag = bytes([TAG_GENDER_MF[0], TAG_GENDER_MF[1], 0, len(male_b), len(female_b)]) + male_b + female_b
        self.assertIn(expected_g_tag, raw_gender)

        # Explicit ctx=6 and empty male branch ctx=4
        raw_ctx6 = encode_pcs3_with_ctrl("{G6:Вражеский|Вражеская} {FD:0F}", add_end=True)
        m6 = encode_pcs3_1byte("Вражеский", add_end=False)
        f6 = encode_pcs3_1byte("Вражеская", add_end=False)
        self.assertTrue(raw_ctx6.startswith(bytes([TAG_GENDER_MF[0], TAG_GENDER_MF[1], 6, len(m6), len(f6)]) + m6 + f6))

        raw_empty_m = encode_pcs3_with_ctrl("Ты переехал{G4:|а}!", add_end=True)
        f4 = encode_pcs3_1byte("а", add_end=False)
        self.assertIn(bytes([TAG_GENDER_MF[0], TAG_GENDER_MF[1], 4, 0, len(f4)]) + f4, raw_empty_m)

        # 2. DTE atomic non-compressible spans (Review Focus #2):
        # Put substrings of "использовал" and "использовала" right into the DTE dictionary!
        dte_entries = [
            encode_pcs3_1byte("использова", add_end=False),
            encode_pcs3_1byte("приём", add_end=False),
            encode_pcs3_1byte("защита", add_end=False),
        ]
        tbl = DteTable(entries=dte_entries)
        for sample in (raw_case, raw_gender, raw_ctx6, raw_empty_m):
            comp = compress_pcs3(sample, tbl)
            # Tag bytes must survive untouched inside compressed output!
            if sample is raw_case:
                self.assertIn(tag_gen_bytes, comp)
            if sample is raw_gender:
                self.assertIn(expected_g_tag, comp)
            self.assertEqual(decompress_pcs3(comp, tbl), sample)

        # 3. extract_ctrl_sig ignores {CASE:gen} and {G:..} so parity with English orig["ctrl_sig"] passes
        self.assertEqual(extract_ctrl_sig(raw_case), [(0xFD, 0x0F)])
        self.assertEqual(extract_ctrl_sig(raw_gender), [(0xFD, 0x0F)])
        orig_battle = {"text": "{FD:0F} used a move!", "ctrl_sig": [[0xFD, 0x0F]]}
        self.assertEqual(
            validate_entry(orig_battle, "{FD:0F} {G:использовал|использовала} приём!", max_bytes=64, allow_dte=True),
            [],
        )

        # 4. measure_line_px: {CASE:gen} == 0px, {G:m|f} == max(width(m), width(f))
        widths = bytes([6] * 256)
        self.assertEqual(measure_line_px(encode_pcs3_with_ctrl("{CASE:gen}АБ", add_end=True), widths), 12)
        self.assertEqual(measure_line_px(encode_pcs3_with_ctrl("{G:он|она}", add_end=True), widths), 18)
        self.assertEqual(measure_line_px(encode_pcs3_with_ctrl("{G4:переехал|переехала}", add_end=True), widths), 54)

        # 5. Malformed tags (including line breaks inside {G:...|...}) must be rejected
        for bad in (
            "{CASE:voc}",
            "{CASE:}",
            "{CASE:gen:extra}",
            "{G:onlyone}",
            "{G:a|b|c}",
            "{G8:он|она}",
            "{G99:он|она}",
            "{G:unclosed",
            "{CASE:gen",
            "{G:он\nпошёл|она пошла}",
            "{G:он\\nпошёл|она пошла}",
            "{G:он\\lпошёл|она пошла}",
            "{G:он\\pпошёл|она пошла}",
            "{G:он|она\fпошла}",
        ):
            with self.assertRaises(ValueError, msg=f"Expected ValueError for malformed tag {bad!r}"):
                encode_pcs3_with_ctrl(bad, add_end=True)

        # 6. validate_entry(..., allow_dte=False) must not misflag {G4:|а} (flen=1 == 0x01) as a DTE byte
        orig_plain = {"text": "You moved!", "ctrl_sig": []}
        self.assertEqual(
            validate_entry(orig_plain, "Ты переехал{G4:|а}!", max_bytes=32, allow_dte=False),
            [],
        )

        # 7. sanitize_ru_text preserves {CASE:gen} and multi-word {G:...|...}, and wrap_line_px / wrap_ru_text
        #    never split spaces inside {G:...|...} tags!
        from tools.translate_helpers import sanitize_ru_text, wrap_line_px, wrap_ru_text

        multi_tag = "{G:был поражён|была поражена}"
        raw_sentence = f"У {{CASE:gen}}{{FD:0F}} соперник {multi_tag} сильной атакой!"
        self.assertEqual(sanitize_ru_text(raw_sentence), raw_sentence)

        wrapped_line = wrap_line_px(f"Соперник {multi_tag} сильной атакой!", 108, list(widths))
        self.assertIn(multi_tag, wrapped_line)
        for seg in wrapped_line.split("\\n"):
            self.assertLessEqual(
                measure_line_px(encode_pcs3_with_ctrl(seg, add_end=True), widths),
                108,
                f"Wrapped segment exceeded 108px: {seg!r}",
            )

        wrapped_dlg = wrap_ru_text(
            f"Покемон {multi_tag} внезапной атакой противника!",
            108,
            list(widths),
            dialog_paginate=True,
        )
        self.assertIn(multi_tag, wrapped_dlg)
        for seg in re.split(r"\\n|\\l|\\p", wrapped_dlg):
            self.assertLessEqual(
                measure_line_px(encode_pcs3_with_ctrl(seg, add_end=True), widths),
                108,
                f"Wrapped dialog line exceeded 108px: {seg!r}",
            )


class TestGlossaryRu(unittest.TestCase):
    """Tests for canonical Russian Poképedia glossary."""

    def test_glossary_structure_and_canonical_terms(self) -> None:
        self.assertTrue(os.path.exists(GLOSSARY_RU_PATH), f"Missing {GLOSSARY_RU_PATH}")
        with open(GLOSSARY_RU_PATH, encoding="utf-8") as f:
            g = json.load(f)

        for section in ("types", "stats", "statuses", "regions", "terms"):
            self.assertIn(section, g, f"Missing glossary section: {section}")
            self.assertGreater(len(g[section]), 0)

        self.assertEqual(g["terms"]["Poké Ball"], "Покебол")
        self.assertEqual(g["terms"]["Pikachu"], "Пикачу")
        self.assertEqual(g["terms"]["Meowth"], "Мяут")
        self.assertEqual(g["terms"]["Gengar"], "Генгар")
        self.assertEqual(g["terms"]["Evolution Stone"], "Камень эволюции")

    def test_canonical_glossary_terms(self) -> None:
        from tools.translate_helpers import load_exact_lookup

        with open(GLOSSARY_RU_PATH, encoding="utf-8") as f:
            g = json.load(f)
        with open(TABLES_RU_PATH, encoding="utf-8") as f:
            t = json.load(f)

        # Canonical glossary terms
        self.assertEqual(g["stats"]["PP"], "ОД")
        self.assertEqual(g["stats"]["Exp."], "Опыт")
        self.assertNotEqual(g["stats"]["PP"], g["stats"]["Exp."])
        self.assertEqual(g["terms"]["Oak"], "Оук")
        self.assertEqual(g["terms"]["Nuzlocke"], "Назлок")
        self.assertEqual(g["terms"]["Blue"], "Блю")
        self.assertEqual(g["terms"]["May"], "Мэй")
        self.assertEqual(g["terms"]["Fight"], "Бой")
        self.assertEqual(g["terms"]["Radiant"], "Лучистый")

        # Forbidden legacy typos absent from glossary
        glossary_blob = json.dumps(g, ensure_ascii=False)
        for bad in ("ОАК", "Оака", "ОАКА", "Нузлок", "НУЗЛОК", "БУРУН"):
            self.assertNotIn(bad, glossary_blob)

        # translate_helpers exact lookup matches canonical terms
        lut = load_exact_lookup()
        self.assertEqual(lut["pp"], "ОД")
        self.assertEqual(lut["exp"], "Опыт")
        self.assertEqual(lut["nuzlocke"], "Назлок")
        self.assertEqual(lut["oak"], "Оук")
        self.assertEqual(lut["radiant"], "Лучистый")
        self.assertEqual(lut["fight"], "Бой")
        self.assertEqual(lut["blue"], "Блю")
        self.assertEqual(lut["may"], "Мэй")

        # Normalized natural casing on trainer/species/item/move tables (zero random GBA ALL-CAPS)
        for tbl_name in ("gTrainers", "gTrainerClassNames", "gSpeciesNames", "gMoveNames", "gAbilityNames"):
            all_caps = [
                e["ru"]
                for e in t[tbl_name]["entries"]
                if len(e["ru"]) >= 2 and e["ru"].isupper() and any(c.isalpha() for c in e["ru"])
            ]
            self.assertEqual(
                all_caps,
                [],
                f"{tbl_name} still has ALL-CAPS entries: {all_caps[:15]}",
            )

        # gItems preserves only short abbreviations (ТМ/СМ) in ALL-CAPS
        bad_item_caps = [
            e["ru"]
            for e in t["gItems"]["entries"]
            if e["ru"].isupper()
            and any(c.isalpha() for c in e["ru"])
            and not e["ru"].startswith(("ТМ", "СМ"))
        ]
        self.assertEqual(bad_item_caps, [], f"gItems has unexpected ALL-CAPS entries: {bad_item_caps[:15]}")

        # Key trainer names in gTrainers use canonical Title Case
        by_en = {e["en"]: e["ru"] for e in t["gTrainers"]["entries"] if e["en"]}
        self.assertEqual(by_en["OAK"], "Оук")
        self.assertEqual(by_en["BLUE"], "Блю")
        self.assertEqual(by_en["MAY"], "Мэй")
        self.assertEqual(by_en["RED"], "Рэд")
        self.assertEqual(by_en["GREEN"], "Грин")
        self.assertEqual(by_en["BROCK"], "Брок")
        self.assertEqual(by_en["MISTY"], "Мисти")


class TestTablesRuCoverageAndEncoding(unittest.TestCase):
    """Full coverage, Poképedia spot checks, PCS3 1-byte & stride tests for tables_ru.json."""

    @classmethod
    def setUpClass(cls) -> None:
        with open(EXTRACTED_TABLES_PATH, encoding="utf-8") as f:
            cls.extracted = json.load(f)
        with open(TABLES_RU_PATH, encoding="utf-8") as f:
            cls.tables_ru = json.load(f)

    def test_all_11_tables_present_and_complete_coverage(self) -> None:
        for tbl_name in ALL_TABLES:
            self.assertIn(tbl_name, self.tables_ru, f"Missing table {tbl_name} in tables_ru.json")
            orig_entries = self.extracted[tbl_name]["entries"]
            ru_entries = self.tables_ru[tbl_name]["entries"]
            self.assertEqual(
                len(ru_entries), len(orig_entries),
                f"{tbl_name}: count mismatch ({len(ru_entries)} vs {len(orig_entries)})"
            )
            for orig, ru in zip(orig_entries, ru_entries):
                self.assertEqual(ru["index"], orig["index"], f"{tbl_name} index mismatch")
                self.assertEqual(ru["addr"], orig["addr"], f"{tbl_name}[{orig['index']}] addr mismatch")
                self.assertIn("ru", ru, f"{tbl_name}[{orig['index']}] missing 'ru'")
                if orig["text"] != "":
                    self.assertNotEqual(ru["ru"].strip(), "", f"{tbl_name}[{orig['index']}] empty translation for {orig['text']!r}")

    def test_canonical_pokepedia_spot_checks(self) -> None:
        def by_en(tbl_name: str) -> dict[str, str]:
            out = {}
            for orig, ru in zip(self.extracted[tbl_name]["entries"], self.tables_ru[tbl_name]["entries"]):
                out.setdefault(orig["text"], ru["ru"])
            return out

        species = by_en("gSpeciesNames")
        self.assertEqual(species["Pikachu"], "Пикачу")
        self.assertEqual(species["Meowth"], "Мяут")
        self.assertEqual(species["Gengar"], "Генгар")
        self.assertEqual(species["Bulbasaur"], "Бульбазавр")
        self.assertEqual(species["Charizard"], "Чаризард")
        self.assertEqual(species["Eevee"], "Иви")
        self.assertEqual(species["Mewtwo"], "Мьюту")
        self.assertEqual(species["Rayquaza"], "Рэйкваза")

        items = by_en("gItems")
        self.assertEqual(items["Poké Ball"], "Покебол")
        self.assertEqual(items["Great Ball"], "Грейтбол")
        self.assertEqual(items["Ultra Ball"], "Ультрабол")
        self.assertEqual(items["Master Ball"], "Мастербол")
        self.assertEqual(items["Fire Stone"], "Камень огня")
        self.assertEqual(items["Water Stone"], "Камень воды")
        self.assertEqual(items["Thunder Stone"], "Камень грома")
        self.assertEqual(items["Leaf Stone"], "Камень листа")
        self.assertEqual(items["Moon Stone"], "Лунный камень")
        self.assertEqual(items["Sun Stone"], "Солнечный камень")

    def test_all_fixed_stride_entries_1byte_pcs3_and_fit_stride(self) -> None:
        from tools.dte_codec import DTE_1BYTE_CODES, DTE_PREFIXES
        from tools.validate_translations import validate_entry, encode_pcs3_1byte

        forbidden = set(DTE_1BYTE_CODES) | set(DTE_PREFIXES) | {0xF5, 0xF6}
        failures: list[str] = []

        for tbl_name in FIXED_STRIDE_TABLES:
            orig_entries = self.extracted[tbl_name]["entries"]
            ru_entries = self.tables_ru[tbl_name]["entries"]
            for orig, ru in zip(orig_entries, ru_entries):
                max_len = orig["max_len"]
                errs = validate_entry(orig, ru["ru"], max_bytes=max_len, allow_dte=False)
                if errs:
                    failures.append(f"{tbl_name}[{orig['index']}] {orig['text']!r} -> {ru['ru']!r}: {errs}")
                    continue
                raw = encode_pcs3_1byte(ru["ru"], add_end=True)
                if len(raw) > max_len:
                    failures.append(f"{tbl_name}[{orig['index']}] len {len(raw)} > {max_len}")
                if any(b in forbidden for b in raw[:-1]):
                    failures.append(f"{tbl_name}[{orig['index']}] contains forbidden DTE/ext byte")

        self.assertEqual(failures, [], f"{len(failures)} fixed-stride failures:\n" + "\n".join(failures[:25]))

    def test_all_pointer_table_entries_1byte_pcs3_and_ctrl_sig(self) -> None:
        from tools.dte_codec import DTE_1BYTE_CODES, DTE_PREFIXES
        from tools.validate_translations import validate_entry, encode_pcs3_with_ctrl

        forbidden = set(DTE_1BYTE_CODES) | set(DTE_PREFIXES) | {0xF5, 0xF6}
        failures: list[str] = []

        for tbl_name in POINTER_TABLES:
            orig_entries = self.extracted[tbl_name]["entries"]
            ru_entries = self.tables_ru[tbl_name]["entries"]
            for orig, ru in zip(orig_entries, ru_entries):
                # Pointer tables can be repointed when longer than orig_len, capped at 28 bytes for UI safety
                errs = validate_entry(
                    orig, ru["ru"], max_bytes=28, allow_dte=False, allow_repoint=True
                )
                if errs:
                    failures.append(f"{tbl_name}[{orig['index']}] {orig['text']!r} -> {ru['ru']!r}: {errs}")
                    continue
                raw = encode_pcs3_with_ctrl(ru["ru"], add_end=True)
                if len(raw) > 28:
                    failures.append(f"{tbl_name}[{orig['index']}] too long ({len(raw)} B > 28 B): {ru['ru']!r}")
                # Check non-control bytes have no DTE or 0xF5/0xF6
                i = 0
                while i < len(raw) - 1:
                    b = raw[i]
                    if b in (0xFD, 0xF8, 0xF9, 0xF7):
                        i += 2
                        continue
                    if b == 0xFC:
                        from tools.dte_codec import FC_ARG_LENGTHS
                        i += 2 + FC_ARG_LENGTHS.get(raw[i + 1], 0)
                        continue
                    if b in forbidden:
                        failures.append(f"{tbl_name}[{orig['index']}] forbidden byte 0x{b:02X}")
                        break
                    i += 1

        self.assertEqual(failures, [], f"{len(failures)} pointer-table failures:\n" + "\n".join(failures[:25]))

    def test_zero_untranslated_latin_words(self) -> None:
        leftovers: list[str] = []
        for tbl_name in ALL_TABLES:
            orig_entries = self.extracted[tbl_name]["entries"]
            ru_entries = self.tables_ru[tbl_name]["entries"]
            for orig, ru in zip(orig_entries, ru_entries):
                cleaned = _strip_ctrl_and_escapes(ru["ru"])
                m = _LATIN_WORD_RE.search(cleaned)
                if m:
                    leftovers.append(f"{tbl_name}[{orig['index']}] {orig['text']!r} -> {ru['ru']!r} (latin={m.group(0)!r})")
        self.assertEqual(leftovers, [], f"{len(leftovers)} entries still have Latin letters:\n" + "\n".join(leftovers[:30]))

    def test_second_trainer_table_present_and_translated(self) -> None:
        from tools.dte_codec import DTE_1BYTE_CODES, DTE_PREFIXES
        from tools.extract_rom_strings import extract_second_trainer_tables, load_english_rom
        from tools.rom_anchors import SECOND_TRAINER_TABLES
        from tools.validate_translations import encode_pcs3_1byte

        self.assertIn("second_trainer_tables", self.tables_ru, "Missing second_trainer_tables in tables_ru.json")
        sec = self.tables_ru["second_trainer_tables"]

        rom = load_english_rom()
        extracted_sec = extract_second_trainer_tables(rom)

        forbidden = set(DTE_1BYTE_CODES) | set(DTE_PREFIXES) | {0xF5, 0xF6}
        must_translate = {"BLUE", "RED", "GREEN", "OAK", "MAY", "BRENDAN", "BROCK", "MISTY"}
        seen_names: dict[str, str] = {}
        failures: list[str] = []

        for spec in SECOND_TRAINER_TABLES:
            tname = str(spec["name"])
            max_len = int(spec["max_len"])
            self.assertIn(tname, sec, f"Missing {tname} in tables_ru.json['second_trainer_tables']")
            orig_entries = extracted_sec[tname]["entries"]
            ru_entries = sec[tname]["entries"]
            self.assertEqual(
                len(ru_entries),
                len(orig_entries),
                f"{tname}: count mismatch ({len(ru_entries)} vs {len(orig_entries)})",
            )
            for orig, ru in zip(orig_entries, ru_entries):
                self.assertEqual(ru["index"], orig["index"], f"{tname} index mismatch")
                self.assertEqual(ru["addr"], orig["addr"], f"{tname}[{orig['index']}] addr mismatch")
                ru_txt = ru["ru"]
                if orig["text"] != "":
                    if not ru_txt.strip():
                        failures.append(f"{tname}[{orig['index']}] empty translation for {orig['text']!r}")
                        continue
                    if _LATIN_WORD_RE.search(ru_txt):
                        failures.append(f"{tname}[{orig['index']}] untranslated Latin in {orig['text']!r} -> {ru_txt!r}")
                        continue
                    if len(ru_txt) >= 2 and ru_txt.isupper() and any(c.isalpha() for c in ru_txt):
                        failures.append(f"{tname}[{orig['index']}] ALL-CAPS not normalized: {ru_txt!r}")
                    seen_names.setdefault(orig["text"].upper(), ru_txt)
                try:
                    raw = encode_pcs3_1byte(ru_txt, add_end=True)
                except ValueError as exc:
                    failures.append(f"{tname}[{orig['index']}] encode error for {ru_txt!r}: {exc}")
                    continue
                if len(raw) > max_len:
                    failures.append(f"{tname}[{orig['index']}] {ru_txt!r} exceeds stride ({len(raw)} > {max_len})")
                if any(b in forbidden for b in raw[:-1]):
                    failures.append(f"{tname}[{orig['index']}] forbidden DTE/ext byte in {ru_txt!r}")

        self.assertEqual(failures, [], f"{len(failures)} second_trainer_tables failures:\n" + "\n".join(failures[:25]))

        # Key canonical trainers present in Kanto/Johto tables must be translated in Title Case
        self.assertEqual(seen_names.get("BLUE"), "Блю")
        self.assertEqual(seen_names.get("BROCK"), "Брок")
        self.assertEqual(seen_names.get("MISTY"), "Мисти")
        for key in must_translate:
            if key in seen_names:
                self.assertFalse(_LATIN_WORD_RE.search(seen_names[key]), f"{key} left untranslated")

    def test_built_rom_contains_patched_tables_and_exact_size(self) -> None:
        from tools.validate_translations import encode_pcs3_1byte, encode_pcs3_with_ctrl

        self.assertTrue(os.path.exists(BUILT_ROM_PATH), f"Missing {BUILT_ROM_PATH}")
        with open(BUILT_ROM_PATH, "rb") as f:
            rom = f.read()
        self.assertEqual(len(rom), 33_554_432)

        # Verify spot entries in fixed-stride tables directly in ROM
        for tbl_name, check_en in [
            ("gSpeciesNames", "Pikachu"),
            ("gSpeciesNames", "Gengar"),
            ("gMoveNames", "Thunderbolt"),
            ("gAbilityNames", "Levitate"),
            ("gItems", "Poké Ball"),
            ("gTypeNames", "Fire"),
            ("gTrainerClassNames", "LEADER"),
            ("gTrainers", "SAWYER"),
        ]:
            orig_list = self.extracted[tbl_name]["entries"]
            ru_list = self.tables_ru[tbl_name]["entries"]
            match = next((o, r) for o, r in zip(orig_list, ru_list) if o["text"] == check_en)
            orig, ru = match
            addr = int(orig["addr"], 16)
            expected = encode_pcs3_1byte(ru["ru"], add_end=True)
            self.assertEqual(
                rom[addr : addr + len(expected)],
                expected,
                f"ROM mismatch for {tbl_name} {check_en!r} -> {ru['ru']!r} @ 0x{addr:07X}",
            )

        # Verify second_trainer_tables (gTrainers_Johto & gTrainers_Kanto) entries directly in built ROM
        sec = self.tables_ru["second_trainer_tables"]
        for tname in ("gTrainers_Johto", "gTrainers_Kanto"):
            for e in sec[tname]["entries"]:
                if not e["ru"]:
                    continue
                addr = int(e["addr"], 16)
                expected = encode_pcs3_1byte(e["ru"], add_end=True)
                self.assertEqual(
                    rom[addr : addr + len(expected)],
                    expected,
                    f"ROM mismatch for {tname}[{e['index']}] {e['ru']!r} @ 0x{addr:07X}",
                )

        # Verify pointer tables resolve to exact Russian strings in ROM
        for tbl_name in POINTER_TABLES:
            orig_list = self.extracted[tbl_name]["entries"]
            ru_list = self.tables_ru[tbl_name]["entries"]
            for orig, ru in zip(orig_list, ru_list):
                ptr_addr = int(orig["ptr_addr"], 16)
                ptr_val = struct.unpack_from("<I", rom, ptr_addr)[0]
                self.assertTrue(0x08000000 <= ptr_val < 0x0A000000, f"Bad ptr 0x{ptr_val:08X} in {tbl_name}")
                target = ptr_val - 0x08000000
                expected = encode_pcs3_with_ctrl(ru["ru"], add_end=True)
                self.assertEqual(
                    rom[target : target + len(expected)], expected,
                    f"ROM ptr mismatch for {tbl_name}[{orig['index']}] {orig['text']!r} -> {ru['ru']!r}"
                )


if __name__ == "__main__":
    unittest.main()
