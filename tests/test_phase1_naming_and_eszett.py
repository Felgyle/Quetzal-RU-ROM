"""Phase 1 tests: Naming Screen input positioning, white bg, color & 2-byte caret alignment."""
import ctypes
import os
import re
import struct
import subprocess
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXT_C_PATH = os.path.join(REPO_ROOT, "quetzal_ext.c")
BUILD_PY_PATH = os.path.join(REPO_ROOT, "build_quetzal_ru_rom.py")
ROM_PATH = os.path.join(REPO_ROOT, "Pokemon_Quetzal_RU.gba")

CODE_BASE = 0x09FF5300
CODE_END = 0x09FF6000


def _read_text(path: str) -> str:
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _extract_c_function(src: str, signature_prefix: str) -> str:
    m = re.search(re.escape(signature_prefix) + r"\s*\{", src)
    assert m is not None, f"Function definition `{signature_prefix}` not found in quetzal_ext.c"
    idx = m.start()
    brace_start = m.end() - 1
    depth = 0
    for pos in range(brace_start, len(src)):
        ch = src[pos]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return src[idx : pos + 1]
    raise AssertionError(f"Unclosed braces for `{signature_prefix}`")


def _assert_thumb_trampoline(rom: bytes, offset: int, total_bytes: int, label: str) -> int:
    assert offset % 4 == 0, f"{label} offset 0x{offset:X} is not 4-byte aligned"
    op0, op1, target = struct.unpack_from("<HHI", rom, offset)
    assert op0 == 0x4B00, f"{label} @ 0x{offset:X}: expected ldr r3,[pc,#0] (0x4B00), got 0x{op0:04X}"
    assert op1 == 0x4718, f"{label} @ 0x{offset:X}: expected bx r3 (0x4718), got 0x{op1:04X}"
    assert (target & 1) == 1, f"{label} @ 0x{offset:X}: target 0x{target:08X} missing Thumb bit"
    assert CODE_BASE <= (target & ~1) < CODE_END, (
        f"{label} @ 0x{offset:X}: target 0x{target:08X} outside hook code region"
    )
    for pad_off in range(offset + 8, offset + total_bytes, 2):
        (nop,) = struct.unpack_from("<H", rom, pad_off)
        assert nop == 0x46C0, f"{label} @ 0x{pad_off:X}: expected NOP 0x46C0, got 0x{nop:04X}"
    return target


class TestNamingScreenFix(unittest.TestCase):
    def test_naming_screen_c_source_fixes(self):
        src = _read_text(EXT_C_PATH)

        # nameLeftOffset macro at sNamingScreen + 0x1E16u (u16)
        assert re.search(
            r"#define\s+NS_NAME_LEFT_OFF\s*\(\s*ns\s*\)\s*\(\*\(const u16 \*\)\(\(ns\)\s*\+\s*0x1E16u\)\)",
            src,
        ), "NS_NAME_LEFT_OFF(ns) macro for *(const u16 *)(ns + 0x1E16u) is missing"

        print_buf = _extract_c_function(src, "void ext_ns_print_buf(void)")

        # Must NOT hardcode int x = 0;
        assert "int x = 0;" not in print_buf, "ext_ns_print_buf still hardcodes `int x = 0;`"
        assert "NS_NAME_LEFT_OFF(ns) - 64u" in print_buf, (
            "ext_ns_print_buf must initialize x from NS_NAME_LEFT_OFF(ns) - 64u"
        )

        # White background fill 0x11u (not transparent 0x00u)
        assert "FillWindowPixelBuffer(win, 0x11u);" in print_buf, (
            "ext_ns_print_buf must fill NS_INPUT_WIN with 0x11u (white)"
        )
        assert "FillWindowPixelBuffer(win, 0x00u);" not in print_buf

        # Dark-on-white text color { 1u, 2u, 3u }
        assert re.search(r"dark_col\s*\[\s*3\s*\]\s*=\s*\{\s*1u\s*,\s*2u\s*,\s*3u\s*\}", print_buf), (
            "ext_ns_print_buf must use dark_col[3] = { 1u, 2u, 3u }"
        )

        # Narrow glyph centering and VRAM/tilemap updates
        assert "pad" in print_buf and "(u8)(x + pad)" in print_buf, (
            "ext_ns_print_buf must center narrow glyphs with (u8)(x + pad)"
        )
        assert "NS_PrintUnderscores();" in print_buf
        assert "CopyWindowToVram(win, 2u);" in print_buf
        assert "PutWindowTilemap(win);" in print_buf
        assert "ScheduleBgCopyTilemapToVram(3u);" in print_buf

        # Caret helper must exist
        caret_fn = _extract_c_function(src, "u8 ext_ns_get_caret_pos(void)")
        assert "0xF5u" in caret_fn and "0xF6u" in caret_fn

    def test_naming_screen_caret_pos_behavior(self):
        """Compile the real ext_ns_get_caret_pos from quetzal_ext.c for host and test edge cases."""
        src = _read_text(EXT_C_PATH)
        caret_fn = _extract_c_function(src, "u8 ext_ns_get_caret_pos(void)")

        harness = f"""
#include <stdint.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;

static u8 g_ns_buf[0x2000];
static u8 g_template[8];
static u8 *sNamingScreen = g_ns_buf;

#define NS_MAX_CHARS(ns) (g_template[1])
#define NS_TEXT_BUF(ns)  ((u8 *)((ns) + 0x1800u))

{caret_fn}

u8 test_caret(const u8 *data, int len, u8 max_chars) {{
    memset(g_ns_buf + 0x1800u, 0xFF, 32);
    if (len > 0) memcpy(g_ns_buf + 0x1800u, data, (size_t)len);
    g_template[1] = max_chars;
    return ext_ns_get_caret_pos();
}}
"""
        with tempfile.TemporaryDirectory() as tmpdir:
            c_path = os.path.join(tmpdir, "caret_test.c")
            so_path = os.path.join(tmpdir, "caret_test.so")
            with open(c_path, "w", encoding="utf-8") as f:
                f.write(harness)
            subprocess.check_call(["clang", "-shared", "-fPIC", "-O2", c_path, "-o", so_path])

            lib = ctypes.CDLL(so_path)
            lib.test_caret.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_uint8]
            lib.test_caret.restype = ctypes.c_uint8

            def run(buf_bytes: bytes, max_chars: int) -> int:
                return int(lib.test_caret(buf_bytes, len(buf_bytes), max_chars))

            # Empty buffer -> 0
            assert run(b"", 7) == 0
            assert run(b"\xFF\xFF", 7) == 0

            # Pure 1-byte characters (Latin/Russian)
            assert run(b"\xBB\xBC\xBD", 7) == 3

            # 2-byte glyph (0xF5 / 0xF6) at position 0 -> 1 visual glyph
            assert run(b"\xF5\x10", 7) == 1
            assert run(b"\xF6\x22", 7) == 1

            # Mixed 1-byte + 2-byte glyphs: 6 bytes, 4 visual glyphs -> 4
            assert run(b"\xBB\xF5\x10\xBC\xF6\x22", 7) == 4

            # Full 7-byte trainer name of 1-byte chars -> clamped to maxChars - 1 = 6
            assert run(b"\xBB\xBC\xBD\xBE\xBF\xC0\xC1", 7) == 6

            # Full 7-byte trainer name of 2-byte + 1-byte (3x2B + 1B = 7B, 4 glyphs)
            res_full_mixed = run(b"\xF5\x01\xF5\x02\xF5\x03\xBB", 7)
            assert res_full_mixed in (4, 6) and res_full_mixed <= 6

            # Full 10-byte Pokemon nickname -> clamped to 9
            assert run(bytes([0xBB] * 10), 10) == 9

            # Trailing lone 0xF5 at last slot does not overflow maxChars
            assert run(b"\xBB\xBC\xBD\xBE\xBF\xC0\xF5", 7) == 6

    def test_naming_screen_rom_trampoline_hooks(self):
        build_src = _read_text(BUILD_PY_PATH)
        assert '"ext_ns_get_caret_pos"' in build_src, (
            "build_quetzal_ru_rom.py must require symbol ext_ns_get_caret_pos"
        )
        assert "0x15A0B0" in build_src, (
            "build_quetzal_ru_rom.py must hook GetTextCaretPosition at 0x15A0B0"
        )

        assert os.path.exists(ROM_PATH), f"Built ROM not found at {ROM_PATH}"
        with open(ROM_PATH, "rb") as f:
            rom = f.read()

        assert len(rom) == 33_554_432, f"ROM size must be strictly 32 MB, got {len(rom)}"

        t_print = _assert_thumb_trampoline(rom, 0x15A374, 12, "NS_PrintBuf")
        t_caret = _assert_thumb_trampoline(rom, 0x15A0B0, 12, "NS_GetCaretPos")
        assert t_print != t_caret, "NS_PrintBuf and NS_GetCaretPos must target distinct functions"


if __name__ == "__main__":
    unittest.main()
