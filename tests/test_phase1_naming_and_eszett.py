"""Phase 1 tests: Naming Screen input positioning, white bg, color, 2-byte caret alignment & Eszett glyphs."""
import ctypes
import os
import re
import struct
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

EXT_C_PATH = os.path.join(REPO_ROOT, "quetzal_ext.c")
BUILD_PY_PATH = os.path.join(REPO_ROOT, "build_quetzal_ru_rom.py")
ROM_PATH = os.path.join(REPO_ROOT, "Pokemon_Quetzal_RU.gba")
LUA_F9_PATH = os.path.join(REPO_ROOT, "Quetzal-RU-Overlay", "fonts_quetzal_extended.lua")

CODE_BASE = 0x09FF5300
CODE_END = 0x09FFA400
DATA_BASE = 0x01FFA400
GBA_ROM_BASE = 0x08000000

ESZETT_LO = 0x00DF  # ß
ESZETT_UP = 0x1E9E  # ẞ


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


def _compute_ext_cps_and_gids(extra_f9_cps):
    """Compute sorted extended codepoints and their (ext_idx, u16_gid) matching build_quetzal_ru_rom.py."""
    lua_code = f'local f = dofile("{LUA_F9_PATH}"); for cp in pairs(f.glyphs) do print(cp) end'
    out = subprocess.check_output(["lua", "-e", lua_code], text=True)
    all_cps = {int(line) for line in out.splitlines() if line.strip()}
    all_cps.update(extra_f9_cps)

    # Exact 1-byte CHAR_TO_PCS3 character set from build_quetzal_ru_rom.py
    pcs3_chars = set(
        " !?.-…“”‘’'♂♀¥,×/+=;:()%&"
        + "0123456789"
        + "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        + "abcdefghijklmnopqrstuvwxyz"
        + "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ"
        + "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"
    )
    ext_cps = sorted(cp for cp in all_cps if chr(cp) not in pcs3_chars)
    cp_to_idx_gid = {}
    for idx, cp in enumerate(ext_cps):
        gid = (0x200 | (idx + 1)) if idx < 254 else (0x300 | (idx - 254 + 1))
        cp_to_idx_gid[cp] = (idx, gid)
    return ext_cps, cp_to_idx_gid


def _decode_1bpp_rec(blob: bytes, off: int):
    adv = blob[off]
    y0 = blob[off + 1] >> 4
    h = blob[off + 1] & 0x0F
    wide = blob[off + 2]
    rows = []
    pos = off + 3
    for _ in range(h):
        if wide:
            (mask,) = struct.unpack_from("<H", blob, pos)
            pos += 2
        else:
            mask = blob[pos]
            pos += 1
        rows.append(mask)
    return adv, y0, h, wide, rows


class TestEszettGlyphs(unittest.TestCase):
    def test_eszett_extra_glyphs_definitions(self):
        import extra_glyphs

        for table_name, table in (
            ("EXTRA_F9_GLYPHS", extra_glyphs.EXTRA_F9_GLYPHS),
            ("EXTRA_F1_GLYPHS", extra_glyphs.EXTRA_F1_GLYPHS),
        ):
            for cp in (ESZETT_LO, ESZETT_UP):
                self.assertIn(cp, table, f"{table_name} missing U+{cp:04X}")
                g = table[cp]
                self.assertIn(g["adv"], range(4, 9), f"{table_name}[U+{cp:04X}] invalid adv={g['adv']}")
                self.assertIn(g["y0"], range(0, 16), f"{table_name}[U+{cp:04X}] invalid y0={g['y0']}")
                self.assertIn(g["w"], range(1, 17), f"{table_name}[U+{cp:04X}] invalid w={g['w']}")
                fg_rows = g["fg_rows"]
                self.assertIsInstance(fg_rows, list)
                self.assertGreater(len(fg_rows), 0)
                self.assertTrue(any(r != 0 for r in fg_rows), f"{table_name}[U+{cp:04X}] fg_rows all zero")

                # Recompute fg from fg_rows and verify exact match
                expected_fg = set()
                for dy, mask in enumerate(fg_rows):
                    for x in range(16):
                        if mask & (1 << x):
                            self.assertLess(x, g["w"], f"{table_name}[U+{cp:04X}] fg x={x} >= w={g['w']}")
                            expected_fg.add((x, g["y0"] + dy))
                self.assertEqual(g["fg"], expected_fg, f"{table_name}[U+{cp:04X}] fg mismatch")

                # Verify exact 3-direction shadow rule: {(x+1,y), (x,y+1), (x+1,y+1)} - fg
                expected_sh = {
                    pt
                    for (x, y) in expected_fg
                    for pt in ((x + 1, y), (x, y + 1), (x + 1, y + 1))
                } - expected_fg
                self.assertEqual(g["sh"], expected_sh, f"{table_name}[U+{cp:04X}] 3-dir shadow mismatch")

    def test_eszett_rom_header_and_keyboard_placement(self):
        import extra_glyphs

        self.assertTrue(os.path.exists(ROM_PATH), f"Built ROM not found at {ROM_PATH}")
        with open(ROM_PATH, "rb") as f:
            rom = f.read()

        num_f9, num_pages, f9_off_a, f9_blob_a, f1_map_a, f1_blob_a, kb_pages_a, kb_names_a = (
            struct.unpack_from("<HHIIIIII", rom, DATA_BASE)
        )
        self.assertEqual(num_f9, 435, f"Expected ExtHeader.num_f9 == 435, got {num_f9}")
        self.assertEqual(num_pages, 22, f"Expected ExtHeader.num_pages == 22, got {num_pages}")

        # Dynamically discover LAT2, LAT3, and СИМ page indices from kb_names
        kb_names_off = kb_names_a - GBA_ROM_BASE
        lat2_sig = b"\xC6\xBB\xCE\xA3"  # PCS3 "LAT2"
        lat3_sig = b"\xC6\xBB\xCE\xA4"  # PCS3 "LAT3"
        sym_sig = b"\xBD\x64\xC7"       # PCS3 "СИМ"
        lat2_page = None
        lat3_page = None
        sym_page = None
        for p in range(num_pages):
            entry = rom[kb_names_off + p * 28 : kb_names_off + (p + 1) * 28]
            end = entry.find(0xFF)
            badge = entry[:end] if end != -1 else entry
            if lat2_sig in badge:
                lat2_page = p
            if lat3_sig in badge:
                lat3_page = p
            if sym_sig in badge:
                sym_page = p

        self.assertIsNotNone(lat2_page, "Keyboard page labeled LAT2 not found in kb_names")
        self.assertIsNotNone(lat3_page, "Keyboard page labeled LAT3 not found in kb_names")
        self.assertIsNotNone(sym_page, "Keyboard page labeled СИМ not found in kb_names")

        ext_cps, cp_to_idx_gid = _compute_ext_cps_and_gids(extra_glyphs.EXTRA_F9_GLYPHS.keys())
        self.assertEqual(len(ext_cps), 435)
        _, gid_lo = cp_to_idx_gid[ESZETT_LO]
        _, gid_up = cp_to_idx_gid[ESZETT_UP]

        kb_pages_off = kb_pages_a - GBA_ROM_BASE
        lat2_gids = struct.unpack_from("<32H", rom, kb_pages_off + lat2_page * 64)
        lat3_gids = struct.unpack_from("<32H", rom, kb_pages_off + lat3_page * 64)
        sym_gids = struct.unpack_from("<32H", rom, kb_pages_off + sym_page * 64)

        self.assertIn(gid_lo, lat2_gids, f"ß (gid 0x{gid_lo:04X}) missing from LAT2 (page {lat2_page})")
        self.assertIn(gid_up, lat3_gids, f"ẞ (gid 0x{gid_up:04X}) missing from LAT3 (page {lat3_page})")
        self.assertNotIn(gid_lo, sym_gids, f"ß (gid 0x{gid_lo:04X}) must NOT appear on СИМ (page {sym_page})")
        self.assertNotIn(gid_up, sym_gids, f"ẞ (gid 0x{gid_up:04X}) must NOT appear on СИМ (page {sym_page})")

    def test_eszett_rom_1bpp_glyph_records(self):
        import extra_glyphs

        with open(ROM_PATH, "rb") as f:
            rom = f.read()

        num_f9, _, f9_off_a, f9_blob_a, f1_map_a, f1_blob_a, _, _ = (
            struct.unpack_from("<HHIIIIII", rom, DATA_BASE)
        )
        self.assertEqual(num_f9, 435)

        _, cp_to_idx_gid = _compute_ext_cps_and_gids(extra_glyphs.EXTRA_F9_GLYPHS.keys())
        f9_offsets_off = f9_off_a - GBA_ROM_BASE
        f9_blob_off = f9_blob_a - GBA_ROM_BASE
        f1_map_off = f1_map_a - GBA_ROM_BASE
        f1_blob_off = f1_blob_a - GBA_ROM_BASE

        # Parse F1 map (terminated by idx == 0xFFFF)
        f1_index_to_off = {}
        pos = f1_map_off
        while True:
            idx, off = struct.unpack_from("<HH", rom, pos)
            if idx == 0xFFFF:
                break
            f1_index_to_off[idx] = off
            pos += 4

        for cp in (ESZETT_LO, ESZETT_UP):
            ext_idx, _ = cp_to_idx_gid[cp]

            # Verify F9 1bpp record
            (rec_off,) = struct.unpack_from("<H", rom, f9_offsets_off + ext_idx * 2)
            adv, y0, h, wide, rows = _decode_1bpp_rec(rom, f9_blob_off + rec_off)
            self.assertIn(adv, range(4, 9))
            self.assertGreater(h, 0)
            self.assertIn(wide, (0, 1))
            self.assertTrue(any(r != 0 for r in rows), f"F9 1bpp record for U+{cp:04X} is empty")
            self.assertEqual(adv, extra_glyphs.EXTRA_F9_GLYPHS[cp]["adv"])
            self.assertEqual(y0, extra_glyphs.EXTRA_F9_GLYPHS[cp]["y0"])
            self.assertEqual(rows, extra_glyphs.EXTRA_F9_GLYPHS[cp]["fg_rows"])

            # Verify F1 1bpp record
            self.assertIn(ext_idx, f1_index_to_off, f"F1 override missing for U+{cp:04X} (idx={ext_idx})")
            adv1, y01, h1, wide1, rows1 = _decode_1bpp_rec(rom, f1_blob_off + f1_index_to_off[ext_idx])
            self.assertIn(adv1, range(4, 9))
            self.assertGreater(h1, 0)
            self.assertIn(wide1, (0, 1))
            self.assertTrue(any(r != 0 for r in rows1), f"F1 1bpp record for U+{cp:04X} is empty")
            self.assertEqual(adv1, extra_glyphs.EXTRA_F1_GLYPHS[cp]["adv"])
            self.assertEqual(y01, extra_glyphs.EXTRA_F1_GLYPHS[cp]["y0"])
            self.assertEqual(rows1, extra_glyphs.EXTRA_F1_GLYPHS[cp]["fg_rows"])

    def test_naming_screen_defaults_to_uppercase_russian_page_0_everywhere(self) -> None:
        """All Naming Screen templates and InitDisplay must start on Page 0 (АБВ uppercase), not Page 1 (абв)."""
        self.assertTrue(os.path.exists(ROM_PATH), f"Built ROM not found at {ROM_PATH}")
        with open(ROM_PATH, "rb") as f:
            rom = f.read()

        # Verify Page 0 in ExtHeader kb_pages is Russian UPPERCASE ("АБВ") and Page 1 is lowercase ("абв")
        from tools.validate_translations import CHAR_TO_PCS3

        _, num_pages, _, _, _, _, kb_pages_a, _ = struct.unpack_from("<HHIIIIII", rom, DATA_BASE)
        self.assertGreaterEqual(num_pages, 2)
        kb_off = kb_pages_a - GBA_ROM_BASE
        p0_first3 = struct.unpack_from("<3H", rom, kb_off)
        p1_first3 = struct.unpack_from("<3H", rom, kb_off + 32 * 2)
        self.assertEqual(p0_first3, tuple(CHAR_TO_PCS3[c] for c in "АБВ"), f"Page 0 must be АБВ, got {p0_first3}")
        self.assertEqual(p1_first3, tuple(CHAR_TO_PCS3[c] for c in "абв"), f"Page 1 must be абв, got {p1_first3}")

        # Verify NamingScreen_InitDisplay @ 0x1588EA sets currentPage = 0 (movs r1, #0 = 0x2100)
        # and @ 0x158914 draws Page 0 onto the visible front keyboard window NS_BG1_WIN (movs r1, #0 = 0x2100)
        self.assertEqual(
            struct.unpack_from("<H", rom, 0x1588EA)[0],
            0x2100,
            "0x1588EA must initialize sNamingScreen->currentPage = 0 (АБВ uppercase)",
        )
        self.assertEqual(
            struct.unpack_from("<H", rom, 0x158914)[0],
            0x2100,
            "0x158914 must draw Page 0 (АБВ uppercase) on visible front keyboard layer",
        )

        # Verify ALL NamingScreenTemplate structs (Player, Box, Caught/Nickname, Walda) have initialPage == 0
        for label, off in [
            ("player", 0x120CD74),
            ("box", 0x120CD80),
            ("pokemon", 0x120CD8C),
            ("walda", 0x120CD98),
        ]:
            self.assertEqual(
                rom[off],
                0,
                f"NamingScreenTemplate[{label}].initialPage @ 0x{off:X} must be 0 (АБВ), got {rom[off]}",
            )


if __name__ == "__main__":
    unittest.main()
