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
                rom[addr : addr + len(expected)], expected,
                f"ROM mismatch for {tbl_name} {check_en!r} -> {ru['ru']!r} @ 0x{addr:07X}"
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
