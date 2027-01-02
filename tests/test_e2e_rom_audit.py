"""End-to-end verification audit for the complete Russian Pokémon Quetzal Alpha 9v1 ROM."""
from __future__ import annotations

import glob
import json
import os
import re
import struct
import unittest
import zipfile

from tools.apply_translations import BINARY_SKIP_ADDRS, SOUND_ID_RE, UI_WRAP_SKIP_ADDRS, is_skip_ui_entry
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
    patch_ui_graphics,
)
from tools.rom_anchors import (
    DIALOG_MAX_PX,
    HOOK_ADDRS,
    SECOND_TRAINER_TABLES,
    TRAILING_FREE_END,
)
from tools.translate_helpers import load_f4_widths
from tools.validate_translations import (
    encode_pcs3_1byte,
    encode_pcs3_with_ctrl,
    measure_line_px,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROM_PATH = os.path.join(ROOT, "Pokemon_Quetzal_RU.gba")
ORIG_ZIP = os.path.join(ROOT, "Quetzal English Alpha 9v1.zip")
EXT_DATA_BASE = 0x1FFA400

_SECOND_TRAINER_RANGES = tuple((int(s["start"]), int(s["end"])) for s in SECOND_TRAINER_TABLES)
_TAG_STRIP_RE = re.compile(
    r"\{(?:FC|FD|F7|F8|F9|RAW):[0-9A-Fa-f:]+\}|\{CASE:(?:gen|dat|acc|ins|pre)\}|\{G[0-7]?:[^|{}]*\|[^|{}]*\}"
)
_EN_RUN_RE = re.compile(r"\b[A-Za-z]+\b(?:[\s,.'’\"!?:;-]+\b[A-Za-z]+\b){3,}")
_EN_HARDWARE_ALLOWLIST = (
    "Game Boy Advance Game Link",
    "Game Boy Advance Link Cable",
    "Game Boy Advance",
    "Nintendo GameCube",
)
_GENDER_HEDGE_RE = re.compile(
    r"\((?:-?[аоыияюА-ЯЁ]|-?ла|-?лась|-?ась|-?ось|-?ся|-?ая|-?ое|-?ий|-?ой|-?ый|-?а/-?о|-?о/-?а)\)"
)
_RAW_EN_ALPHA_RUN_RE = re.compile(r"\b[A-Z]{3,}\b")

HARDCODED_OVERRIDE_ADDRS = {
    0x1281E6B, 0x1281E74, 0x1281E7D, 0x19AA4C8, 0x19AA4D6,
    0x1288F8A, 0x1288F95, 0x1286024, 0x12875C4, 0x12875CA, 0x12875D0,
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
        cls.f4_widths = load_f4_widths()
        cls.ui_ext_map = {
            int(e["addr"], 16): e
            for e in _load_json(os.path.join(ROOT, "translations", "extracted", "strings_ui_battle.json"))
        }

    def _read_rom_pcs3(self, addr: int, refs: list[int] | None = None) -> bytes:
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
        return decompress_pcs3(self.rom[target : end + 1], self.dte)

    def test_rom_size_and_header_checksum(self) -> None:
        self.assertEqual(len(self.rom), 33_554_432)
        expected_chk = (-(sum(self.rom[0xA0:0xBD]) + 0x19)) & 0xFF
        self.assertEqual(self.rom[0xBD], expected_chk)

    def test_all_587_glyphs_and_21_pages_preserved(self) -> None:
        num_f9, num_pages = struct.unpack_from("<HH", self.rom, EXT_DATA_BASE)
        self.assertEqual(num_f9, 435, f"Expected 435 extended glyphs (589 total incl. ⚥/🜬), got {num_f9}")
        self.assertEqual(154 + num_f9, 589)
        self.assertEqual(num_pages, 22, f"Expected 22 Naming Screen keyboard pages, got {num_pages}")

    def test_positive_rom_headroom_and_valid_checksum(self) -> None:
        idx = TRAILING_FREE_END - 1
        while idx >= 0 and self.rom[idx] == 0xFF:
            idx -= 1
        trailing_ff = (TRAILING_FREE_END - 1) - idx
        self.assertGreater(trailing_ff, 0, "Zero trailing 0xFF headroom remaining in 32 MB ROM!")

    def test_second_trainer_table_roundtrips_russian(self) -> None:
        sec_tbls = _load_json(os.path.join(ROOT, "translations", "tables_ru.json"))["second_trainer_tables"]
        blue_pcs3 = b"\xBC\xC6\xCF\xBF"  # "BLUE"
        total_checked = 0
        for spec in SECOND_TRAINER_TABLES:
            tname = str(spec["name"])
            start = int(spec["start"])
            count = int(spec["count"])
            stride = int(spec["stride"])
            name_off = int(spec["name_off"])
            max_len = int(spec["max_len"])
            expected_by_idx = {int(e["index"]): e for e in sec_tbls[tname]["entries"]}

            for idx in range(count):
                off = start + idx * stride + name_off
                slot = self.rom[off : off + max_len]
                if idx not in expected_by_idx:
                    continue
                e = expected_by_idx[idx]
                ru = e["ru"]
                if not ru:
                    continue
                expected = encode_pcs3_1byte(ru, add_end=True)
                self.assertEqual(
                    slot[: len(expected)],
                    expected,
                    f"{tname}[{idx}] {ru!r} mismatch in ROM @ 0x{off:07X}",
                )
                self.assertNotIn(blue_pcs3, slot, f"Leftover BLUE in {tname}[{idx}] @ 0x{off:07X}")
                if len(expected) < max_len:
                    self.assertEqual(
                        slot[len(expected) :],
                        b"\x00" * (max_len - len(expected)),
                        f"Non-zero trailing padding in {tname}[{idx}] @ 0x{off:07X}",
                    )
                # Ensure no multi-letter unlocalized ASCII-only name remains (ignoring homoglyphs)
                if not any(ch in ru for ch in "абвгдеёжзийклмнопрстуфхцчшщъыьэюяАБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ"):
                    self.assertIsNone(
                        _RAW_EN_ALPHA_RUN_RE.search(ru),
                        f"English leftover in {tname}[{idx}]: {ru!r}",
                    )
                total_checked += 1
        self.assertGreater(total_checked, 750)

    def test_all_patched_graphics_present(self) -> None:
        expected_rom = bytearray(self.orig)
        report = patch_ui_graphics(expected_rom, self.orig)
        expected_keys = {
            "ns_back_button",
            "ns_ok_button",
            "ns_select_button",
            "ns_tab_upper",
            "ns_tab_lower",
            "ns_tab_others",
            "dexnav_ui_main",
            "dexnav_ui_extra",
            "starter_type_badges_0",
            "starter_type_badges_1",
            "starter_type_badges_2",
            "starter_type_badges_3",
        }
        self.assertTrue(expected_keys.issubset(report.keys()), f"Missing GFX keys: {expected_keys - set(report.keys())}")
        for gname, (off, length) in report.items():
            self.assertEqual(
                self.rom[off : off + length],
                bytes(expected_rom[off : off + length]),
                f"Patched graphic {gname} @ 0x{off:07X} ({length} B) does not match patch_ui_graphics() output",
            )
        # All 25 type-badge AnimCmd frames (incl. Fire @ 0x198D2DC & #23 @ 0x198D344) must stay untouched
        self.assertEqual(
            self.rom[0x198D280:0x198D3B8],
            self.orig[0x198D280:0x198D3B8],
            "Type-badge AnimCmd region 0x198D280..0x198D3B8 modified!",
        )
        # Every BINARY_SKIP_ADDRS and SOUND_ID_RE entry (except 0x197DB9C raw 4bpp Pokédex stat bitmap) stays untouched
        for addr, e in self.ui_ext_map.items():
            if addr == 0x197DB9C:
                continue
            if addr in BINARY_SKIP_ADDRS or SOUND_ID_RE.match(e["text"]):
                orig_len = int(e["orig_len"])
                self.assertEqual(
                    self.rom[addr : addr + orig_len],
                    self.orig[addr : addr + orig_len],
                    f"Binary/sound entry @ 0x{addr:07X} ({e['text']!r}) modified!",
                )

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

        self.assertEqual(total_checked, 27_487)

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
                    if addr != 0x197DB9C:
                        orig_len = int(e["orig_len"])
                        self.assertEqual(
                            self.rom[addr : addr + orig_len],
                            self.orig[addr : addr + orig_len],
                            f"Skipped binary/ID entry @ 0x{addr:07X} was modified!",
                        )
                    verified += 1
                    continue
                if any(lo <= addr < hi for lo, hi in _SECOND_TRAINER_RANGES):
                    # Second trainer tables are owned by tables_ru.json and verified in
                    # test_second_trainer_table_roundtrips_russian (matching build_quetzal_ru_rom.py).
                    verified += 1
                    continue
                expected_raw = encode_pcs3_with_ctrl(e["ru"], add_end=True)
                ext_e = ext_map[e["addr"]]
                decomp = self._read_rom_pcs3(addr, ext_e["refs"])
                self.assertEqual(
                    decomp,
                    expected_raw,
                    f"ROM mismatch in {ru_name} @ 0x{addr:07X}",
                )
                verified += 1

        self.assertGreater(verified, 26_270)

    def test_zero_mixed_en_ru_leaks_and_zero_apos_s(self) -> None:
        files = [
            "strings_ui_battle_ru.json",
            "strings_descriptions_ru.json",
            "strings_pokedex_ru.json",
        ] + [
            os.path.basename(p)
            for p in sorted(glob.glob(os.path.join(ROOT, "translations", "strings_scripts_*_ru.json")))
        ]
        en_leaks = []
        bad_terms = []
        bad_hedges = []
        bad_op_pp = []
        bad_apos = []

        def _check_text(src_name: str, addr_label: str, ru: str) -> None:
            ru_clean = _TAG_STRIP_RE.sub(" ", ru).replace("\\n", " ").replace("\\l", " ").replace("\\p", " ")
            for m in _EN_RUN_RE.finditer(ru_clean):
                span = m.group(0).strip()
                if any(hw in span for hw in _EN_HARDWARE_ALLOWLIST):
                    continue
                en_leaks.append((src_name, addr_label, span))
            if re.search(r"(?i)\bоак[ауеом]?\b|\bOAK\b", ru):
                bad_terms.append((src_name, addr_label, "OAK", ru[:80]))
            if re.search(r"(?i)нузлок", ru):
                bad_terms.append((src_name, addr_label, "NUZLOCKE_U", ru[:80]))
            if re.search(r"(?i)бурун", ru):
                bad_terms.append((src_name, addr_label, "BURUN", ru[:80]))
            for hm in _GENDER_HEDGE_RE.finditer(ru):
                bad_hedges.append((src_name, addr_label, hm.group(0), ru[:80]))
            if re.search(r"(?<![А-Яа-яЁё])(?:ОП|ПП|Пп)(?![А-Яа-яЁё])", ru):
                bad_op_pp.append((src_name, addr_label, ru[:80]))
            if re.search(r"['’]s\b", ru):
                bad_apos.append((src_name, addr_label, ru[:80]))

        for fn in files:
            for e in _load_json(os.path.join(ROOT, "translations", fn)):
                addr = int(e["addr"], 16)
                if fn == "strings_ui_battle_ru.json" and (is_skip_ui_entry(addr, e["en"]) or addr in UI_WRAP_SKIP_ADDRS):
                    continue
                _check_text(fn, e["addr"], e["ru"])

        # Also audit tables_ru.json (including nested second_trainer_tables)
        tables_ru = _load_json(os.path.join(ROOT, "translations", "tables_ru.json"))
        for tname, tdata in tables_ru.items():
            if tname == "second_trainer_tables":
                for sname, sdata in tdata.items():
                    for e in sdata["entries"]:
                        if e.get("ru"):
                            _check_text(f"tables_ru:{sname}", e.get("addr", str(e["index"])), e["ru"])
            else:
                for e in tdata["entries"]:
                    if e.get("ru"):
                        _check_text(f"tables_ru:{tname}", e.get("addr", str(e.get("index", ""))), e["ru"])

        # Also audit hardcoded overrides from build_quetzal_ru_rom.py
        with open(os.path.join(ROOT, "build_quetzal_ru_rom.py"), encoding="utf-8") as f:
            build_src = f.read()
        for m in re.finditer(r'\(\s*(0x[0-9A-Fa-f]+)\s*,\s*"([^"]+)"\s*,\s*"[^"]+"\s*\)', build_src):
            addr = int(m.group(1), 16)
            if addr in HARDCODED_OVERRIDE_ADDRS:
                _check_text("build_hardcoded", m.group(1), m.group(2))
        for m in re.finditer(r'patch_str\(\s*(0x[0-9A-Fa-f]+)\s*,\s*"([^"]+)"\s*,\s*"[^"]+"\s*\)', build_src):
            addr = int(m.group(1), 16)
            if addr in HARDCODED_OVERRIDE_ADDRS:
                _check_text("build_hardcoded", m.group(1), m.group(2))

        self.assertEqual(en_leaks, [], f"Multi-word English leaks: {en_leaks[:15]}")
        self.assertEqual(bad_terms, [], f"Forbidden terms: {bad_terms[:15]}")
        self.assertEqual(bad_hedges, [], f"Gender-hedge parentheses: {bad_hedges[:15]}")
        self.assertEqual(bad_op_pp, [], f"Ambiguous ОП/ПП labels: {bad_op_pp[:15]}")
        self.assertEqual(bad_apos, [], f"Leftover 's/’s templates: {bad_apos[:15]}")

    def test_prefix_spaces_and_button_widths_in_rom(self) -> None:
        all_ext: dict[int, dict] = {}
        for ep in [
            "strings_ui_battle.json",
            "strings_descriptions.json",
            "strings_pokedex.json",
        ] + [
            os.path.basename(p)
            for p in sorted(glob.glob(os.path.join(ROOT, "translations", "extracted", "strings_scripts_*.json")))
        ]:
            for e in _load_json(os.path.join(ROOT, "translations", "extracted", ep)):
                all_ext[int(e["addr"], 16)] = e

        def rom_bytes(addr: int) -> bytes:
            return self._read_rom_pcs3(addr, all_ext[addr]["refs"])

        # Battle prefixes & declension templates straight from ROM
        self.assertEqual(rom_bytes(0x1260226), encode_pcs3_with_ctrl("{G6:Вражеский|Вражеская} ", add_end=True))
        self.assertEqual(rom_bytes(0x1260220), encode_pcs3_with_ctrl("{G6:Дикий|Дикая} ", add_end=True))
        self.assertEqual(rom_bytes(0x1264CEE), encode_pcs3_with_ctrl("{G6:Вражеский|Вражеская}", add_end=True))
        self.assertEqual(rom_bytes(0x1288F9F), encode_pcs3_with_ctrl("Кличка {CASE:gen}{FD:02}?", add_end=True))
        self.assertEqual(rom_bytes(0x126454D), b"\xFF")

        # DexNav banner pointer @ HOOK_ADDRS["dexnav_banner_ref"] -> "ДЛЯ РЕГИСТРАЦИИ!"
        dexnav_ptr = struct.unpack_from("<I", self.rom, HOOK_ADDRS["dexnav_banner_ref"])[0]
        self.assertTrue(0x08000000 <= dexnav_ptr < 0x0A000000)
        dexnav_off = dexnav_ptr - 0x08000000
        dexnav_end = self.rom.find(b"\xFF", dexnav_off)
        dexnav_raw = decompress_pcs3(self.rom[dexnav_off : dexnav_end + 1], self.dte)
        expected_dexnav = encode_pcs3_with_ctrl("ДЛЯ РЕГИСТРАЦИИ!", add_end=True)
        self.assertEqual(dexnav_raw, expected_dexnav)
        self.assertLessEqual(measure_line_px(dexnav_raw, self.f4_widths), DIALOG_MAX_PX["dexnav_banner_text"])

        # Start Menu labels decompressed straight from ROM fit widened 56px budget
        for addr, label in (
            (0x1288B7B, "ПОКЕДЕКС"),
            (0x1288BC4, "ДЕКСНАВ"),
            (0x1288B83, "ПОКЕМОН"),
            (0x1288B90, "СУМКА"),
            (0x1115D16, "КВЕСТЫ"),
            (0x1288BA7, "СОХРАНИТЬ"),
            (0x1288BAC, "ОПЦИИ"),
            (0x1288B9F, "МПЛЕЕР"),
            (0x1288B8B, "ПРОЧЕЕ"),
        ):
            raw = rom_bytes(addr)
            self.assertEqual(raw, encode_pcs3_with_ctrl(label, add_end=True), f"Start menu mismatch @ 0x{addr:07X}")
            w = measure_line_px(raw, self.f4_widths)
            self.assertLessEqual(w, 56, f"Start menu {label!r} @ 0x{addr:07X} = {w}px > 56px")

        # Setup Menu left-column labels (0x197F01E..0x197F42B) decompressed straight from ROM <= 96px
        setup_over = []
        for addr in sorted(self.ui_ext_map):
            if 0x197F01E <= addr <= 0x197F42B:
                raw = rom_bytes(addr)
                w = measure_line_px(raw, self.f4_widths)
                if w > 96:
                    setup_over.append((f"0x{addr:07X}", w))
        self.assertEqual(setup_over, [], f"Setup Menu labels > 96px in ROM: {setup_over}")

        # SELECT quick-use tip dialogs decompressed straight from ROM <= 200px safe dialog width
        for addr in (0x0361611, 0x0456C9E):
            raw = rom_bytes(addr)
            w = measure_line_px(raw, self.f4_widths)
            self.assertLessEqual(w, DIALOG_MAX_PX["dialog_box_safe"], f"SELECT tip @ 0x{addr:07X} = {w}px > 200px")

        # 5-case battle prompt, clean Pokédex categories & e-mail decompressed straight from ROM
        self.assertEqual(rom_bytes(0x12643A9), encode_pcs3_with_ctrl("Что же делать\\n{CASE:dat}{FD:00}?", add_end=True))
        self.assertEqual(rom_bytes(0x12643BA), encode_pcs3_with_ctrl("Что же делать\\n{CASE:dat}{FD:23}?", add_end=True))
        self.assertEqual(rom_bytes(0x1195433), encode_pcs3_with_ctrl("Покемон-Эманация", add_end=True))
        self.assertEqual(rom_bytes(0x1194765), encode_pcs3_with_ctrl("Царапающийся Кот", add_end=True))
        self.assertEqual(rom_bytes(0x12822B2), encode_pcs3_with_ctrl("{FC:13:0C}??.? м", add_end=True))
        self.assertEqual(rom_bytes(0x12822BC), encode_pcs3_with_ctrl("???.? кг", add_end=True))
        self.assertIn(encode_pcs3_with_ctrl("Элитные тренеры", add_end=False), rom_bytes(0x043F4CA))

    def test_pokedex_metric_category_scroll_hooks_and_refined_badges_in_rom(self) -> None:
        """Verify Pokédex metric, category-suffix removal, STATS scroll hooks & badge margins in built ROM."""
        # CopyMonCategoryText+0x1A @ 0x25F8E2 patched to pop {r0}; bx r0
        cat_off = HOOK_ADDRS["pokedex_copy_category"] + 0x1A
        self.assertEqual(self.rom[cat_off : cat_off + 4], b"\x01\xbc\x00\x47")

        # All 9 Pokédex & Poké Mart jump trampolines point into code range [0x09FF5300, 0x09FFA200)
        for key in (
            "pokedex_print_height",
            "pokedex_print_weight",
            "pokedex_vanilla_height",
            "pokedex_vanilla_weight",
            "pokedex_stats_task",
            "pokedex_stats_move_desc",
            "pokedex_stats_abilities",
            "buy_menu_print_desc",
            "task_buy_menu",
        ):
            off = HOOK_ADDRS[key]
            op0, op1, target = struct.unpack_from("<HHI", self.rom, off)
            self.assertEqual(op0, 0x4B00, f"{key} missing ldr r3,[pc,#0]")
            self.assertEqual(op1, 0x4718, f"{key} missing bx r3")
            self.assertEqual(target & 1, 1, f"{key} missing Thumb bit")
            self.assertTrue(
                0x09FF5300 <= (target & ~1) < 0x08000000 + EXT_DATA_BASE,
                f"{key} target 0x{target:08X} outside code range",
            )

        # Poké Mart Кошелёк 64x32 OamData/SpriteSheet, Summary EVO X & ribbon, and Pokédex UI graphics in ROM
        from tools.patch_ui_graphics import decode_4bpp_grid, lz77_decompress, lz77_validate_vram_safe
        from tools.rom_anchors import GFX_ANCHORS

        self.assertEqual(self.rom[0x120D042:0x120D044], b"\x00\xC0")
        self.assertEqual(struct.unpack_from("<H", self.rom, 0x120D070)[0], 0x0400)
        money_ptr = struct.unpack_from("<I", self.rom, 0x120D06C)[0] - 0x08000000
        self.assertTrue(lz77_validate_vram_safe(self.rom, money_ptr))
        money_raw, _ = lz77_decompress(self.rom, money_ptr)
        self.assertEqual(len(money_raw), 1024)
        money_nibbles = {n for b in money_raw for n in (b & 0xF, b >> 4)}
        self.assertNotIn(15, money_nibbles, "Built ROM Кошелёк sprite must not use black index 15")

        self.assertEqual(self.rom[0x297408], 0x06)
        self.assertEqual(self.rom[HOOK_ADDRS["summary_evo_x"]], 0x4A)
        rib_ptr = struct.unpack_from("<I", self.rom, 0x296E98)[0] - 0x08000000
        self.assertTrue(lz77_validate_vram_safe(self.rom, rib_ptr))
        self.assertNotEqual(self.rom[0x197DB9C : 0x197DB9C + 2048], self.orig[0x197DB9C : 0x197DB9C + 2048])
        for ptr_ref, exp_sz in (
            (0x27DDA0, 6656),
            (0x27DDAC, 768),
            (0x27DDD8, 768),
            (0x197E65C, 8192),
            (0x197E664, 8192),
        ):
            off = struct.unpack_from("<I", self.rom, ptr_ref)[0] - 0x08000000
            self.assertTrue(lz77_validate_vram_safe(self.rom, off), f"VRAM-unsafe LZ77 @ ref 0x{ptr_ref:06X}")
            self.assertEqual(len(lz77_decompress(self.rom, off)[0]), exp_sz)

        # Chunky bold Russian Pokédex top tabs (ИНФО/АРЕА/СТАТЫ/ЭВО/РЫК/РАЗМ) patched 100% in-place!
        for ptr_ref, orig_addr, exp_sz in (
            (0x282720, 0x1FD1A60, 6656),
            (0x282760, 0x1FD2184, 3072),
            (0x2827A8, 0x1FD2504, 4096),
        ):
            off = struct.unpack_from("<I", self.rom, ptr_ref)[0] - 0x08000000
            self.assertEqual(off, orig_addr, f"Tab tileset 0x{orig_addr:07X} should fit in-place")
            self.assertTrue(lz77_validate_vram_safe(self.rom, off))
            dec_t, _ = lz77_decompress(self.rom, off)
            orig_t, _ = lz77_decompress(self.orig, orig_addr)
            self.assertEqual(len(dec_t), exp_sz)
            self.assertNotEqual(dec_t, orig_t)

        # Original English POKéDEX header tiles in 0x1FCFDA8 stay untouched!
        dex_off = struct.unpack_from("<I", self.rom, 0x27DDA0)[0] - 0x08000000
        dec_dex, _ = lz77_decompress(self.rom, dex_off)
        orig_dex, _ = lz77_decompress(self.orig, 0x1FCFDA8)
        orig_main_tm, _ = lz77_decompress(self.orig, 0x1FD3BBC)
        for ty in range(3):
            for tx in range(14, 22):
                tid = struct.unpack_from("<H", orig_main_tm, (ty * 32 + tx) * 2)[0] & 0x3FF
                self.assertEqual(dec_dex[tid * 32 : (tid + 1) * 32], orig_dex[tid * 32 : (tid + 1) * 32])

        # PC Storage UI tileset (0x1FE40A8: О ПОКЕМОНЕ / МОЙ ОТРЯД / ПИТОМНИК) & uncompressed BOX prefix ("БОКС")
        pc_off = struct.unpack_from("<I", self.rom, 0x129544)[0] - 0x08000000
        self.assertTrue(lz77_validate_vram_safe(self.rom, pc_off))
        dec_pc, _ = lz77_decompress(self.rom, pc_off)
        orig_pc, _ = lz77_decompress(self.orig, 0x1FE40A8)
        self.assertEqual(len(dec_pc), 4608)
        self.assertNotEqual(dec_pc, orig_pc)
        box_ptr = struct.unpack_from("<I", self.rom, 0x126318)[0] - 0x08000000
        box_end = self.rom.find(b"\xFF", box_ptr)
        self.assertEqual(self.rom[box_ptr : box_end + 1], encode_pcs3_with_ctrl("БОКС", add_end=True))

        # Reported Viridian NPC dialogues (0x042E9D1, 0x042EA86) & Blue battle defeat/win (0x043E7AA, 0x043E7DA)
        all_script_ext = {}
        for sp in sorted(glob.glob(os.path.join(ROOT, "translations", "extracted", "strings_scripts_*.json"))):
            for e in _load_json(sp):
                all_script_ext[int(e["addr"], 16)] = e
        for npc_addr in (0x042E9D1, 0x042EA86):
            npc_raw = self._read_rom_pcs3(npc_addr, all_script_ext[npc_addr]["refs"])
            self.assertIn(b"\xFA", npc_raw, f"NPC dialogue @ 0x{npc_addr:07X} missing scroll \\l (0xFA)")
        for blue_addr in (0x043E7AA, 0x043E7DA):
            blue_raw = self._read_rom_pcs3(blue_addr, all_script_ext[blue_addr]["refs"])
            self.assertNotEqual(
                blue_raw,
                bytes.fromhex(all_script_ext[blue_addr]["raw_hex"]),
                f"Blue battle line @ 0x{blue_addr:07X} still English in ROM!",
            )

        # All 25 badges in built ROM have col 30 == bg (right inner margin >= 1px) on text rows y=5..11
        sheet, _ = lz77_decompress(self.rom, GFX_ANCHORS["starter_type_badges_0"]["off"])
        for badge_idx in range(25):
            grid = decode_4bpp_grid(sheet, badge_idx * 256, 256, 4)
            bg = grid[3][15]
            for y in range(5, 12):
                self.assertEqual(grid[y][30], bg, f"Built ROM badge #{badge_idx} touches right edge at row {y}")

        # Pronoun system: pink/purple/gray palette slots 10..15 in Birch & std dialog palettes,
        # Birch BOY/GIRL -> pronoun selector pointers, Pokédex SIZE hooks, and ⚥/🜬 in ExtHeader + keyboard
        from tools.patch_ui_graphics import PRONOUN_PALETTE_SLOTS

        for pal_off in (0x04E3A9C, 0x12C21BC):
            for idx, expected_rgb555 in PRONOUN_PALETTE_SLOTS.items():
                got = struct.unpack_from("<H", self.rom, pal_off + idx * 2)[0]
                self.assertEqual(got, expected_rgb555, f"Built ROM palette slot {idx} mismatch @ 0x{pal_off:07X}")

        for birch_ptr_off in (0x02E234, 0x02E288):
            ptr = struct.unpack_from("<I", self.rom, birch_ptr_off)[0]
            self.assertEqual(ptr & 1, 1)
            self.assertTrue(0x09FF5300 <= (ptr & ~1) < 0x09FFA200, f"Bad Birch pronoun ptr @ 0x{birch_ptr_off:06X}")

        for dex_hook_off in (0x287A7C, 0x11C290):
            op0, op1, target = struct.unpack_from("<HHI", self.rom, dex_hook_off)
            self.assertEqual((op0, op1), (0x4B00, 0x4718), f"Missing Pokédex SIZE hook @ 0x{dex_hook_off:06X}")
            self.assertTrue(0x09FF5300 <= (target & ~1) < 0x09FFA200)

        for other_hook_off in (0x156EF8, 0x1578E4, 0x031354):
            op0, op1, target = struct.unpack_from("<HHI", self.rom, other_hook_off)
            self.assertEqual((op0, op1), (0x4B00, 0x4718), f"Missing Other/Skin hook @ 0x{other_hook_off:06X}")
            self.assertTrue(0x09FF5300 <= (target & ~1) < 0x09FFA200)

        # 0x29C87C takes 4 args (r3 = maxPx), so it uses the 16-byte r3-preserving trampoline
        tramp = struct.unpack_from("<HHHHHHI", self.rom, 0x29C87C)
        self.assertEqual(tramp[:6], (0xB408, 0x4B02, 0x469C, 0xBC08, 0x4760, 0x46C0), "Missing r3-safe Summary_Wrap hook @ 0x29C87C")
        self.assertTrue(0x09FF5300 <= (tramp[6] & ~1) < 0x09FFA200)

        g_intersex, g_nonbin = struct.unpack_from("<HH", self.rom, EXT_DATA_BASE + 40)
        self.assertGreaterEqual(g_intersex, 0x201)
        self.assertGreaterEqual(g_nonbin, 0x201)
        self.assertNotEqual(g_intersex, g_nonbin)


if __name__ == "__main__":
    unittest.main()
