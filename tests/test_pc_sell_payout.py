"""TDD tests for PC Storage SELL / SELL ALL dynamic payout display (500₽ PC / 5000₽ Egg Box)."""
from __future__ import annotations

import ctypes
import os
import shutil
import struct
import unittest

from tests.test_phase2_hooks import (
    ROM_PATH,
    _compile_host_harness,
    _decode_pcs3_plain,
    _parse_data_base,
)
from tools.rom_anchors import HOOK_ADDRS
from tools.validate_translations import encode_pcs3_with_ctrl

GBA_ROM_BASE = 0x08000000
CODE_BASE = 0x1FF5300
PC_WIN1_MAX_PX = 144  # winId=1 template @ 0x11CFB60: w=18 tiles (144px), h=2 tiles (1 line)


class TestPcSellPayout(unittest.TestCase):
    lib: ctypes.CDLL
    tmpdir: str
    rom: bytes
    f4_widths: bytes

    @classmethod
    def setUpClass(cls) -> None:
        with open(ROM_PATH, "rb") as f:
            cls.rom = f.read()
        cls.f4_widths = cls.rom[0x1325BD0 : 0x1325BD0 + 256]
        cls.lib, cls.tmpdir = _compile_host_harness()
        # Copy real F4 width table into host_f4_widths so pixel-budget fallback tests exact ROM metrics
        f4_arr = (ctypes.c_uint8 * 256).in_dll(cls.lib, "host_f4_widths")
        for i, w in enumerate(cls.f4_widths):
            f4_arr[i] = w

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmpdir, ignore_errors=True)

    def _call_fmt(self, text_id: int, is_egg: int, name: str | None, earned: int, cap: int = 93) -> tuple[int, str, bytes]:
        fn = self.lib.ext_format_pc_sell_msg
        fn.argtypes = [
            ctypes.c_uint8,
            ctypes.c_uint8,
            ctypes.c_char_p,
            ctypes.c_uint32,
            ctypes.c_char_p,
            ctypes.c_uint32,
        ]
        fn.restype = ctypes.c_uint32
        name_bs = encode_pcs3_with_ctrl(name, add_end=True) if name is not None else None
        out = ctypes.create_string_buffer(cap)
        n = fn(text_id, is_egg, name_bs, earned, out, cap)
        raw = out.raw[:n]
        return n, _decode_pcs3_plain(raw + b"\xff"), raw

    def _measure_f4_raw(self, raw: bytes) -> int:
        px = 0
        i = 0
        while i < len(raw) and raw[i] != 0xFF:
            if raw[i] in (0xF5, 0xF6):
                px += 6
                i += 2
            else:
                w = self.f4_widths[raw[i]]
                px += w if w else 5
                i += 1
        return px

    def test_sell_confirmation_prompts_show_exact_unit_price(self) -> None:
        for text_id, is_egg, expected in [
            (9, 0, "Продать за ¥500?"),
            (9, 1, "Продать яйцо за ¥5000?"),
            (10, 0, "Продать всех по ¥500?"),
            (10, 1, "Продать все по ¥5000?"),
        ]:
            n, txt, raw = self._call_fmt(text_id, is_egg, None, 0)
            self.assertGreater(n, 0)
            self.assertEqual(txt, expected)
            self.assertLessEqual(self._measure_f4_raw(raw), PC_WIN1_MAX_PX, f"{txt!r} exceeds 144px")

    def test_single_sell_shows_actual_earned_for_pc_and_egg_box(self) -> None:
        # Normal PC mon (+500)
        n, txt, raw = self._call_fmt(11, 0, "Пупс", 500)
        self.assertEqual(txt, "Пупс продан (+¥500)")
        self.assertLessEqual(self._measure_f4_raw(raw), PC_WIN1_MAX_PX)

        # Max-length normal 10-char nickname (+500)
        n, txt, raw = self._call_fmt(11, 0, "Невдупленш", 500)
        self.assertEqual(txt, "Невдупленш продан (+¥500)")
        self.assertLessEqual(self._measure_f4_raw(raw), PC_WIN1_MAX_PX)

        # Egg Box single egg (+5000)
        n, txt, raw = self._call_fmt(11, 1, "ЯЙЦО", 5000)
        self.assertEqual(txt, "Яйцо продано (+¥5000)")
        self.assertLessEqual(self._measure_f4_raw(raw), PC_WIN1_MAX_PX)

        # Partial wallet cap (e.g. wallet was 199 below 999,999,999)
        n, txt, raw = self._call_fmt(11, 0, "Риолу", 199)
        self.assertEqual(txt, "Риолу продан (+¥199)")
        self.assertLessEqual(self._measure_f4_raw(raw), PC_WIN1_MAX_PX)

    def test_single_sell_wide_nickname_compacts_without_overflow(self) -> None:
        # 12 wide chars would overflow 144px with " продан (+¥500)" -> must compact to "<name>: +¥500"
        n, txt, raw = self._call_fmt(11, 0, "ШЩЖМФЮШЩЖМФЮ", 500)
        self.assertEqual(txt, "ШЩЖМФЮШЩЖМФЮ: +¥500")
        self.assertLessEqual(self._measure_f4_raw(raw), PC_WIN1_MAX_PX)

    def test_sell_all_shows_total_sum_for_pc_and_egg_box(self) -> None:
        # 30 Pokémon in PC = 15,000
        n, txt, raw = self._call_fmt(12, 0, None, 15000)
        self.assertEqual(txt, "Все проданы (+¥15000)")
        self.assertLessEqual(self._measure_f4_raw(raw), PC_WIN1_MAX_PX)

        # 30 Eggs in Egg Box = 150,000
        n, txt, raw = self._call_fmt(12, 1, None, 150000)
        self.assertEqual(txt, "Яйца проданы (+¥150000)")
        self.assertLessEqual(self._measure_f4_raw(raw), PC_WIN1_MAX_PX)

    def test_wallet_full_earned_zero_and_defensive_edges(self) -> None:
        # Wallet already at 999,999,999 (earned == 0) -> no misleading "+¥0"
        _, txt, raw = self._call_fmt(11, 0, "Пупс", 0)
        self.assertEqual(txt, "Пупс продан.")
        self.assertLessEqual(self._measure_f4_raw(raw), PC_WIN1_MAX_PX)

        _, txt, raw = self._call_fmt(11, 1, "ЯЙЦО", 0)
        self.assertEqual(txt, "Яйцо продано.")
        self.assertLessEqual(self._measure_f4_raw(raw), PC_WIN1_MAX_PX)

        _, txt, raw = self._call_fmt(12, 0, None, 0)
        self.assertEqual(txt, "Все покемоны проданы.")
        self.assertLessEqual(self._measure_f4_raw(raw), PC_WIN1_MAX_PX)

        _, txt, raw = self._call_fmt(12, 1, None, 0)
        self.assertEqual(txt, "Все яйца проданы.")
        self.assertLessEqual(self._measure_f4_raw(raw), PC_WIN1_MAX_PX)

        # NULL or empty mon_name falls back cleanly to "Покемон"
        _, txt, _ = self._call_fmt(11, 0, None, 500)
        self.assertEqual(txt, "Покемон продан (+¥500)")

        # Non-sell messages (e.g. deposit msg=7, withdraw, etc.) return 0 (untouched)
        n, _, _ = self._call_fmt(7, 0, "Пупс", 500)
        self.assertEqual(n, 0)

    def test_rom_hooks_print_storage_action_text(self) -> None:
        self.assertIn("pc_storage_action_text", HOOK_ADDRS)
        off = HOOK_ADDRS["pc_storage_action_text"]
        self.assertEqual(off, 0x12A3A0)
        op0, op1, target = struct.unpack_from("<HHI", self.rom, off)
        self.assertEqual((op0, op1), (0x4B00, 0x4718), "0x12A3A0 must jump to ext_storage_action_text")
        data_base = _parse_data_base()
        self.assertTrue(
            GBA_ROM_BASE + CODE_BASE <= (target & ~1) < GBA_ROM_BASE + data_base,
            f"Target 0x{target:08X} outside Thumb hook range",
        )
        # Verify fmt=4 releaseMonName offset in ROM @ 0x12A428 matches sStorage + 0x21E8u in quetzal_ext.c
        self.assertEqual(struct.unpack_from("<I", self.rom, 0x12A428)[0], 0x21E8)
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "quetzal_ext.c"), encoding="utf-8") as f:
            c_src = f.read()
        self.assertIn("storage + 0x21E8u", c_src)
        self.assertIn("action_text, 80u", c_src)


if __name__ == "__main__":
    unittest.main()
