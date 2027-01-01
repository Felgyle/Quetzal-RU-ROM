import json
import os
import re
import struct
import unittest

from tools.validate_translations import encode_pcs3_with_ctrl

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROM_PATH = os.path.join(ROOT, "Pokemon_Quetzal_RU.gba")
BUILD_PY = os.path.join(ROOT, "build_quetzal_ru_rom.py")
EXT_C = os.path.join(ROOT, "quetzal_ext.c")


class TestSummaryMoveWrapTrampoline(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with open(ROM_PATH, "rb") as f:
            cls.rom = f.read()
        with open(BUILD_PY, encoding="utf-8") as f:
            cls.build_src = f.read()
        with open(EXT_C, encoding="utf-8") as f:
            cls.ext_src = f.read()
        with open(os.path.join(ROOT, "translations", "strings_ui_battle_ru.json"), encoding="utf-8") as f:
            cls.ui_by_addr = {e["addr"]: e for e in json.load(f)}

    def test_summary_wrap_trampoline_preserves_r3_arg(self) -> None:
        # 0x29C87C is called with 4 args: (dst=r0, src=r1, fontId=r2, maxPx=r3=192).
        # A naive `ldr r3, [pc, #0]; bx r3` clobbers r3 with the target ROM address,
        # disabling wrapping and overflowing u8 currentX so lines overprint at y=0.
        expected_tramp = struct.pack("<HHHHHH", 0xB408, 0x4B02, 0x469C, 0xBC08, 0x4760, 0x46C0)
        actual = self.rom[0x29C87C:0x29C888]
        self.assertEqual(
            actual,
            expected_tramp,
            f"0x29C87C trampoline must preserve r3 via ip (got {actual.hex()})",
        )
        target = struct.unpack_from("<I", self.rom, 0x29C888)[0]
        self.assertEqual(target & 1, 1, "Target address must have Thumb bit set")
        self.assertTrue(0x09FF5401 <= target < 0x09FF9E00, f"Unexpected target 0x{target:08X}")

    def test_all_four_arg_c_hooks_enable_preserve_r3(self) -> None:
        # Parse all ext_* C definitions and count parameters
        param_counts: dict[str, int] = {}
        for m in re.finditer(r"^(?:u8|u16|u32|int|void|const\s+u8\s*\*)\s+(ext_[a-zA-Z0-9_]+)\s*\(([^)]*)\)\s*\{", self.ext_src, re.M):
            name, params = m.group(1), m.group(2).strip()
            if not params or params == "void":
                param_counts[name] = 0
            else:
                param_counts[name] = len([p for p in params.split(",") if p.strip()])

        for m in re.finditer(r'write_jump_hook\(([^)]+)\)', self.build_src):
            args_str = m.group(1)
            sym_m = re.search(r'syms\["(ext_[a-zA-Z0-9_]+)"\]', args_str)
            if not sym_m:
                continue
            fn = sym_m.group(1)
            n_params = param_counts.get(fn, 0)
            if n_params >= 4:
                self.assertIn(
                    "preserve_r3=True",
                    args_str,
                    f"4-arg hooked function {fn} ({n_params} params) MUST pass preserve_r3=True!",
                )

    def test_summary_wrap_avoids_large_stack_buffer(self) -> None:
        fn_body = self.ext_src.split("u8 ext_summary_wrap(")[1].split("\n}")[0]
        self.assertNotIn("u8 plain[", fn_body, "ext_summary_wrap must not put 384B buffer on stack inside 536B caller frame")
        self.assertIn("BATTLE_RAW_TMP", fn_body, "ext_summary_wrap should expand DTE into EWRAM scratch")

    def test_moves_top_bar_middle_button_fits_before_cancel(self) -> None:
        # Moves top bar prints Replace @ x=2, Move (0x198DA0C) @ x=60, Cancel @ x=100 (40px slot).
        # {F8:0A} icon is ~10px wide, so text must fit <= 26px in F0 (4px clean margin before [B]).
        ru = self.ui_by_addr["0x198DA0C"]["ru"]
        self.assertTrue(ru.startswith("{F8:0A}"), f"0x198DA0C must keep D-pad icon {{F8:0A}}: {ru!r}")
        bs = encode_pcs3_with_ctrl(ru, add_end=False)
        text_px = 0
        i = 0
        while i < len(bs):
            if bs[i] == 0xF8:
                i += 2
            elif bs[i] in (0xF5, 0xF6):
                text_px += 6
                i += 2
            else:
                text_px += self.rom[0x130D5D0 + bs[i]]
                i += 1
        self.assertLessEqual(text_px, 26, f"0x198DA0C ({ru!r}) text width {text_px}px > 26px (overlaps [B]Отмена)")


if __name__ == "__main__":
    unittest.main()
