"""Tests for Task 4: Complete ROM Text & Fixed-Table Extractor."""
import json
import os
import struct
import sys
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from tools.dte_codec import FC_ARG_LENGTHS
from tools.extract_rom_strings import (
    ORIG_ZIP,
    OUT_DIR,
    extract_all,
    extract_ctrl_sig,
    load_english_rom,
)


class TestExtractCtrlSig(unittest.TestCase):
    """Unit tests for extract_ctrl_sig() control-code signature extraction."""

    def test_plain_text_has_empty_signature(self) -> None:
        # "Hello" + 0xFF
        raw = bytes([0xC2, 0xD9, 0xE0, 0xE0, 0xE3, 0xFF])
        self.assertEqual(extract_ctrl_sig(raw), [])

    def test_fc_subcommands_exact_arg_counts(self) -> None:
        # COLOR(0x01, 1 arg) + COLOR_HIGHLIGHT_SHADOW(0x04, 3 args) +
        # PAUSE_UNTIL_PRESS(0x09, 0 args) + PLAY_BGM(0x0B, 2 args) + PLAY_SE(0x10, 2 args)
        raw = bytes([
            0xFC, 0x01, 0x02,
            0xBB, 0xBC,
            0xFC, 0x04, 0x01, 0x02, 0x03,
            0xFC, 0x09,
            0xFC, 0x0B, 0x55, 0x01,
            0xFC, 0x10, 0x15, 0x00,
            0xFF,
        ])
        sig = extract_ctrl_sig(raw)
        self.assertEqual(
            sig,
            [
                (0xFC, 0x01, 0x02),
                (0xFC, 0x04, 0x01, 0x02, 0x03),
                (0xFC, 0x09),
                (0xFC, 0x0B, 0x55, 0x01),
                (0xFC, 0x10, 0x15, 0x00),
            ],
        )

    def test_all_24_fc_subcommands_match_dte_codec_lengths(self) -> None:
        buf = bytearray()
        expected = []
        for sub, alen in sorted(FC_ARG_LENGTHS.items()):
            args = tuple(range(1, alen + 1))
            buf.extend([0xFC, sub, *args])
            expected.append((0xFC, sub, *args))
        buf.append(0xFF)
        self.assertEqual(extract_ctrl_sig(bytes(buf)), expected)

    def test_fd_f8_f9_f7_ordered_sequence_and_eos_stop(self) -> None:
        # Mix FD, F8, F9, F7, line breaks (FE/FA/FB), and trailing bytes after FF
        raw = bytes([
            0xFD, 0x01,
            0xFE,
            0xF8, 0x00,
            0xFA,
            0xF9, 0x04,
            0xFB,
            0xF7, 0x02,
            0xFD, 0x02,
            0xFF,
            0xFD, 0x09,  # after EOS — must be ignored!
            0xFC, 0x01, 0x05,
        ])
        self.assertEqual(
            extract_ctrl_sig(raw),
            [
                (0xFD, 0x01),
                (0xF8, 0x00),
                (0xF9, 0x04),
                (0xF7, 0x02),
                (0xFD, 0x02),
            ],
        )

    def test_extended_2byte_glyphs_f5_f6_not_misparsed_as_controls(self) -> None:
        # Extended glyphs 0xF5 0xFC and 0xF6 0xFD must NOT be misinterpreted as FC/FD controls
        raw = bytes([
            0xF5, 0xFC,
            0xF6, 0xFD,
            0xFD, 0x01,
            0xF5, 0xF8,
            0xF6, 0xF9,
            0xFC, 0x01, 0x04,
            0xFF,
        ])
        self.assertEqual(
            extract_ctrl_sig(raw),
            [
                (0xFD, 0x01),
                (0xFC, 0x01, 0x04),
            ],
        )


class TestRomExtraction(unittest.TestCase):
    """Integration tests verifying full extraction against untouched Quetzal Alpha 9v1 ROM."""

    rom: bytes
    tables: dict
    all_strings: list[dict]
    by_addr: dict[int, dict]
    shards: dict[str, list[dict]]

    @classmethod
    def setUpClass(cls) -> None:
        cls.rom = load_english_rom(ORIG_ZIP)
        tables_path = os.path.join(OUT_DIR, "tables.json")
        if not os.path.exists(tables_path):
            extract_all(ORIG_ZIP, OUT_DIR)

        with open(tables_path, "r", encoding="utf-8") as f:
            cls.tables = json.load(f)

        cls.shards = {}
        cls.all_strings = []
        cls.by_addr = {}
        for fname in sorted(os.listdir(OUT_DIR)):
            if fname.startswith("strings_") and fname.endswith(".json"):
                with open(os.path.join(OUT_DIR, fname), "r", encoding="utf-8") as f:
                    items = json.load(f)
                cls.shards[fname] = items
                cls.all_strings.extend(items)
                for item in items:
                    addr_int = int(item["addr"], 16)
                    cls.by_addr[addr_int] = item

    def test_required_output_shards_exist(self) -> None:
        self.assertIn("strings_ui_battle.json", self.shards)
        self.assertIn("strings_descriptions.json", self.shards)
        self.assertIn("strings_pokedex.json", self.shards)
        script_shards = [k for k in self.shards if k.startswith("strings_scripts_")]
        self.assertGreaterEqual(len(script_shards), 5)
        for sk in script_shards:
            self.assertLessEqual(len(self.shards[sk]), 2200, f"Shard {sk} too large")

    def test_core_fixed_tables_present_and_verified(self) -> None:
        required_tables = [
            "gSpeciesNames",
            "gMoveNames",
            "gAbilityNames",
            "gItems",
            "gTypeNames",
            "gNatureNames",
            "gRegionMapEntries",
            "gTrainerClassNames",
            "gTrainers",
        ]
        for tname in required_tables:
            self.assertIn(tname, self.tables, f"Missing table {tname}")

        # gSpeciesNames: Bulbasaur @ 0x05181C9 (idx 1), Pikachu @ 0x0518301 (idx 25), stride 13
        sp = self.tables["gSpeciesNames"]
        self.assertEqual(sp["stride"], 13)
        self.assertEqual(sp["max_len"], 13)
        sp_by_idx = {e["index"]: e for e in sp["entries"]}
        self.assertEqual(sp_by_idx[1]["text"], "Bulbasaur")
        self.assertEqual(int(sp_by_idx[1]["addr"], 16), 0x05181C9)
        self.assertEqual(sp_by_idx[25]["text"], "Pikachu")
        self.assertEqual(int(sp_by_idx[25]["addr"], 16), 0x0518301)

        # gMoveNames: Pound @ 0x0521D17, Flamethrower @ 0x052208B, stride 17
        mv = self.tables["gMoveNames"]
        self.assertEqual(mv["stride"], 17)
        self.assertEqual(mv["max_len"], 17)
        mv_by_text = {e["text"]: e for e in mv["entries"]}
        self.assertIn("Pound", mv_by_text)
        self.assertEqual(int(mv_by_text["Pound"]["addr"], 16), 0x0521D17)
        self.assertIn("Flamethrower", mv_by_text)
        self.assertEqual(int(mv_by_text["Flamethrower"]["addr"], 16), 0x052208B)
        self.assertIn("Max Guard", mv_by_text)

        # gAbilityNames: Stench @ 0x053B1C7, Overgrow @ 0x053B607, stride 17
        ab = self.tables["gAbilityNames"]
        self.assertEqual(ab["stride"], 17)
        self.assertEqual(ab["max_len"], 17)
        ab_by_text = {e["text"]: e for e in ab["entries"]}
        self.assertIn("Stench", ab_by_text)
        self.assertEqual(int(ab_by_text["Stench"]["addr"], 16), 0x053B1C7)
        self.assertIn("Overgrow", ab_by_text)
        self.assertEqual(int(ab_by_text["Overgrow"]["addr"], 16), 0x053B607)

        # gItems: Master Ball @ 0x11EFE14, stride 20 for names, 28 for struct
        it = self.tables["gItems"]
        self.assertEqual(it["name_stride"], 20)
        self.assertEqual(it["struct_stride"], 28)
        self.assertEqual(it["desc_ptr_offset"], 12)
        it_by_text = {e["text"]: e for e in it["entries"]}
        self.assertIn("Master Ball", it_by_text)
        mb = it_by_text["Master Ball"]
        self.assertEqual(int(mb["addr"], 16), 0x11EFE14)
        self.assertIsNotNone(mb["desc_addr"])
        mb_desc_int = int(mb["desc_addr"], 16)
        self.assertIn(mb_desc_int, self.by_addr)
        self.assertEqual(self.by_addr[mb_desc_int]["category"], "descriptions")

        # gNatureNames: Hardy @ 0x12EDA18, 25 entries
        nt = self.tables["gNatureNames"]
        self.assertEqual(len(nt["entries"]), 25)
        nt_by_text = {e["text"]: e for e in nt["entries"]}
        self.assertIn("Hardy", nt_by_text)
        self.assertEqual(int(nt_by_text["Hardy"]["addr"], 16), 0x12EDA18)

        # gTypeNames: Normal & Fire (NORMAL/FIRE case-insensitive), stride 10
        tp = self.tables["gTypeNames"]
        self.assertEqual(tp["stride"], 10)
        tp_upper = {e["text"].upper() for e in tp["entries"]}
        self.assertIn("NORMAL", tp_upper)
        self.assertIn("FIRE", tp_upper)

        # gRegionMapEntries: LITTLEROOT TOWN
        rm = self.tables["gRegionMapEntries"]
        self.assertGreaterEqual(len(rm["entries"]), 200)
        self.assertTrue(any("LITTLEROOT" in e["text"].upper() for e in rm["entries"]))

        # gTrainerClassNames & gTrainers
        tc = self.tables["gTrainerClassNames"]
        self.assertEqual(tc["stride"], 13)
        self.assertTrue(any(e["text"] == "YOUNGSTER" for e in tc["entries"]))

        tr = self.tables["gTrainers"]
        self.assertEqual(tr["struct_stride"], 32)
        self.assertEqual(tr["name_offset"], 19)
        self.assertEqual(tr["max_len"], 11)
        self.assertTrue(any(e["text"] == "ROXANNE" for e in tr["entries"]))
        self.assertTrue(any(e["text"] == "WALLACE" for e in tr["entries"]))

    def test_fixed_table_entries_match_rom_and_uniform_strides(self) -> None:
        # Verify fixed-stride tables have exact stride spacing and valid 0xFF-terminated ROM bytes
        for tname in ("gSpeciesNames", "gMoveNames", "gAbilityNames", "gTypeNames", "gTrainerClassNames"):
            tbl = self.tables[tname]
            base = int(tbl["addr"], 16)
            stride = tbl["stride"]
            for entry in tbl["entries"]:
                addr = int(entry["addr"], 16)
                self.assertEqual(addr, base + entry["index"] * stride)
                raw = bytes.fromhex(entry["raw_hex"])
                self.assertLessEqual(len(raw), stride)
                self.assertEqual(raw[-1], 0xFF)
                self.assertEqual(self.rom[addr : addr + len(raw)], raw)

        # Verify gTrainers name field fits within 11 bytes and matches ROM
        tr = self.tables["gTrainers"]
        tr_base = int(tr["addr"], 16)
        for entry in tr["entries"]:
            addr = int(entry["addr"], 16)
            self.assertEqual(addr, tr_base + entry["index"] * 32 + 19)
            raw = bytes.fromhex(entry["raw_hex"])
            self.assertLessEqual(len(raw), 11)
            self.assertEqual(raw[-1], 0xFF)
            self.assertEqual(self.rom[addr : addr + len(raw)], raw)

    def test_key_pointer_and_script_strings_extracted(self) -> None:
        self.assertGreater(len(self.all_strings), 20000)

        # Mom's dialog @ 0x043DCA0 with script ref 0x04190E0
        self.assertIn(0x043DCA0, self.by_addr)
        mom = self.by_addr[0x043DCA0]
        self.assertEqual(mom["category"], "scripts")
        self.assertIn(0x04190E0, mom["refs"])
        self.assertIn("MOM", mom["text"])

        texts = {s["text"] for s in self.all_strings}
        for expected in ("NEW GAME", "CONTINUE", "OPTION", "FIGHT", "BAG", "RUN", "CHOOSE REGION"):
            self.assertIn(expected, texts, f"Missing key UI/menu string: {expected!r}")

        # Regression: blank tile graphic 0x1212307 and broken ligatures must NOT be extracted
        self.assertNotIn(0x1212307, self.by_addr)
        self.assertNotIn(0x1115840, self.by_addr)
        self.assertNotIn(0x0542F98, self.by_addr)
        for s in self.all_strings:
            self.assertNotIn(" " * 40, s["text"], f"Blank-tile false positive at {s['addr']}")

        # Every non-null gItems description pointer must appear in descriptions category
        for item in self.tables["gItems"]["entries"]:
            if item["desc_addr"] is not None:
                da = int(item["desc_addr"], 16)
                self.assertIn(da, self.by_addr, f"Missing item desc {item['desc_addr']} for {item['text']}")
                self.assertEqual(self.by_addr[da]["category"], "descriptions")

    def test_string_schema_rom_integrity_and_refs(self) -> None:
        required_keys = {"addr", "orig_len", "refs", "raw_hex", "text", "ctrl_sig", "category", "max_line_px"}
        valid_categories = {"ui_battle", "descriptions", "pokedex", "scripts"}

        for s in self.all_strings:
            self.assertEqual(set(s.keys()), required_keys)
            self.assertIn(s["category"], valid_categories)
            addr = int(s["addr"], 16)
            raw = bytes.fromhex(s["raw_hex"])
            self.assertEqual(len(raw), s["orig_len"])
            self.assertEqual(raw[-1], 0xFF)
            self.assertEqual(self.rom[addr : addr + len(raw)], raw)
            self.assertGreater(len(s["refs"]), 0)
            expected_ptr = 0x08000000 + addr
            for ref in s["refs"]:
                actual_ptr = struct.unpack_from("<I", self.rom, ref)[0]
                self.assertEqual(
                    actual_ptr,
                    expected_ptr,
                    f"Bad ref 0x{ref:07X} for string 0x{addr:07X}: got 0x{actual_ptr:08X}",
                )
            self.assertEqual(
                [tuple(x) for x in s["ctrl_sig"]],
                extract_ctrl_sig(raw),
            )
            self.assertIsInstance(s["max_line_px"], int)
            self.assertGreater(s["max_line_px"], 0)
            if s["category"] == "scripts":
                self.assertGreaterEqual(s["max_line_px"], 208)
            elif s["category"] == "pokedex":
                self.assertGreaterEqual(s["max_line_px"], 192)

    def test_zero_duplicate_or_overlapping_byte_ranges(self) -> None:
        # Collect ALL extracted string spans + ALL fixed-table spans
        spans: list[tuple[int, int, str]] = []

        # Pointer/script strings: check zero duplicates too
        seen_addrs = set()
        for s in self.all_strings:
            addr = int(s["addr"], 16)
            self.assertNotIn(addr, seen_addrs, f"Duplicate string addr 0x{addr:07X}")
            seen_addrs.add(addr)
            spans.append((addr, addr + s["orig_len"], f"str:0x{addr:07X}"))

        # Fixed-table spans (exact ROM regions reserved for tables)
        for tname in ("gSpeciesNames", "gMoveNames", "gAbilityNames", "gTypeNames", "gTrainerClassNames"):
            tbl = self.tables[tname]
            lo = int(tbl["addr"], 16)
            hi = lo + tbl["count"] * tbl["stride"]
            spans.append((lo, hi, f"table:{tname}"))

        # gTrainers whole struct region
        tr = self.tables["gTrainers"]
        tr_lo = int(tr["addr"], 16)
        spans.append((tr_lo, tr_lo + tr["count"] * tr["struct_stride"], "table:gTrainers"))

        # gItems struct + name table regions
        it = self.tables["gItems"]
        it_s_lo = int(it["struct_addr"], 16)
        spans.append((it_s_lo, it_s_lo + it["count"] * it["struct_stride"], "table:gItems_structs"))
        it_n_lo = int(it["name_addr"], 16)
        spans.append((it_n_lo, it_n_lo + it["count"] * it["name_stride"], "table:gItemNames"))

        # gNatureNames unique string spans
        seen_nt = set()
        for e in self.tables["gNatureNames"]["entries"]:
            a = int(e["addr"], 16)
            if a not in seen_nt:
                seen_nt.add(a)
                spans.append((a, a + e["orig_len"], f"table:gNatureNames:0x{a:07X}"))

        # gRegionMapEntries unique string spans
        seen_rm = set()
        for e in self.tables["gRegionMapEntries"]["entries"]:
            a = int(e["addr"], 16)
            if a not in seen_rm:
                seen_rm.add(a)
                spans.append((a, a + e["orig_len"], f"table:gRegionMapEntries:0x{a:07X}"))

        spans.sort(key=lambda x: (x[0], x[1]))
        for idx in range(len(spans) - 1):
            lo1, hi1, lbl1 = spans[idx]
            lo2, hi2, lbl2 = spans[idx + 1]
            self.assertLessEqual(
                hi1,
                lo2,
                f"Overlap detected: {lbl1} [0x{lo1:07X}, 0x{hi1:07X}) overlaps {lbl2} [0x{lo2:07X}, 0x{hi2:07X})",
            )


if __name__ == "__main__":
    unittest.main()
