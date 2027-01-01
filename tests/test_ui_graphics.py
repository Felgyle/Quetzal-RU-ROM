"""Unit and ROM-level regression tests for tools/patch_ui_graphics.py (Task 5)."""
from __future__ import annotations

import os
import struct
import unittest
import zipfile

from tools.rom_anchors import GFX_ANCHORS

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORIG_ZIP = os.path.join(REPO_ROOT, "Quetzal English Alpha 9v1.zip")

_ORIG_ROM_CACHE: bytes | None = None

# Anchors that are pure non-text icons and must remain untouched.
NON_TEXT_GFX_ANCHORS = {
    "dexnav_radar_icon",
    "dexnav_circle_icon",
    "dexnav_x_icon",
}

# All anchors expected to be patched in-place by patch_ui_graphics().
PATCHED_GFX_ANCHORS = [k for k in GFX_ANCHORS if k not in NON_TEXT_GFX_ANCHORS]


def load_orig_rom() -> bytes:
    global _ORIG_ROM_CACHE
    if _ORIG_ROM_CACHE is None:
        with zipfile.ZipFile(ORIG_ZIP, "r") as z:
            name = [n for n in z.namelist() if n.lower().endswith(".gba")][0]
            _ORIG_ROM_CACHE = z.read(name)
    return _ORIG_ROM_CACHE


def _decode_badge_grid(sheet: bytes, badge_idx: int) -> list[list[int]]:
    base = badge_idx * 256
    grid = [[0] * 32 for _ in range(16)]
    for t in range(8):
        tx = (t % 4) * 8
        ty = (t // 4) * 8
        tb = base + t * 32
        for py in range(8):
            for px4 in range(4):
                b = sheet[tb + py * 4 + px4]
                grid[ty + py][tx + px4 * 2] = b & 0xF
                grid[ty + py][tx + px4 * 2 + 1] = (b >> 4) & 0xF
    return grid


def _nibble_set(data: bytes) -> set[int]:
    out: set[int] = set()
    for b in data:
        out.add(b & 0xF)
        out.add((b >> 4) & 0xF)
    return out


class TestLz77Codec(unittest.TestCase):
    def test_lz77_roundtrip_and_vram_safe_disp_ge_2(self) -> None:
        from tools.patch_ui_graphics import (
            lz77_compress_vram,
            lz77_decompress,
            lz77_validate_vram_safe,
        )

        samples = [
            b"\x00" * 64,
            b"\xAA" * 128,  # Single-byte run must NEVER emit disp == 1
            bytes(range(256)) * 2,
            b"\x11\x22" * 50 + b"\x33\x44\x55" * 40 + b"\xFF" * 33,
            b"ABCD",
        ]
        for sample in samples:
            comp = lz77_compress_vram(sample)
            self.assertEqual(comp[0], 0x10)
            self.assertTrue(
                lz77_validate_vram_safe(comp, 0),
                "LZ77 stream emitted VRAM-unsafe disp == 1 match",
            )
            decomp, consumed = lz77_decompress(comp, 0)
            self.assertEqual(decomp, sample)
            self.assertEqual(consumed, len(comp))

    def test_lz77_validate_rejects_disp_1_truncated_and_overshoot(self) -> None:
        from tools.patch_ui_graphics import lz77_decompress, lz77_validate_vram_safe

        # Valid LZ77 0x10 stream with disp == 1 backreference (1 literal 0xAA + len=4, disp=1 -> 5 bytes)
        disp1_stream = b"\x10\x05\x00\x00\x40\xAA\x10\x00"
        decomp, consumed = lz77_decompress(disp1_stream, 0)
        self.assertEqual(decomp, b"\xAA" * 5)
        self.assertEqual(consumed, len(disp1_stream))
        self.assertFalse(lz77_validate_vram_safe(disp1_stream, 0))

        # Truncated streams (missing flag byte, missing literal bytes, missing match second byte)
        for bad in (
            b"\x10\x04\x00\x00",
            b"\x10\x04\x00\x00\x00\x11\x22",
            b"\x10\x05\x00\x00\x20\xAA\xBB\x00",
        ):
            self.assertFalse(lz77_validate_vram_safe(bad, 0), f"Accepted truncated stream {bad.hex()}")

        # Length overshoot: header expects 4 bytes, 2 literals + (len=3, disp=2) yields 5 bytes
        overshoot_stream = b"\x10\x04\x00\x00\x20\xAA\xBB\x00\x01"
        self.assertFalse(lz77_validate_vram_safe(overshoot_stream, 0))

    def test_lz77_boundary_lengths_and_4096_window(self) -> None:
        from tools.patch_ui_graphics import (
            lz77_compress_vram,
            lz77_decompress,
            lz77_validate_vram_safe,
        )

        # Tiny boundary lengths: 0, 1, 2, 3 bytes
        for sample in (b"", b"\x42", b"\x42\x42", b"\x42\x42\x42"):
            comp = lz77_compress_vram(sample)
            self.assertEqual(comp[0], 0x10)
            self.assertTrue(lz77_validate_vram_safe(comp, 0), f"VRAM-unsafe for len={len(sample)}")
            decomp, consumed = lz77_decompress(comp, 0)
            self.assertEqual(decomp, sample)
            self.assertEqual(consumed, len(comp))

        # > 4096-byte buffers with repeating 16-byte patterns spaced 4095, 4096, and 4097 bytes apart
        pat = bytes(range(0xA0, 0xB0))
        # Build non-repeating filler using deterministic LCG bytes disjoint from pat's 3-byte prefix
        filler = bytes(((i * 73 + 19) & 0x7F) for i in range(4200))
        for spacing in (4095, 4096, 4097):
            buf = pat + filler[: spacing - len(pat)] + pat
            self.assertEqual(len(buf), spacing + len(pat))
            comp = lz77_compress_vram(buf)
            self.assertEqual(comp[0], 0x10)
            self.assertTrue(lz77_validate_vram_safe(comp, 0), f"VRAM-unsafe at spacing={spacing}")
            decomp, consumed = lz77_decompress(comp, 0)
            self.assertEqual(decomp, buf, f"Roundtrip mismatch at spacing={spacing}")
            self.assertEqual(consumed, len(comp))


class TestUiGraphicsPatching(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from tools.patch_ui_graphics import patch_ui_graphics

        cls.orig = load_orig_rom()
        cls.patched = bytearray(cls.orig)
        cls.report = patch_ui_graphics(cls.patched, cls.orig)

    def test_rom_size_unchanged_and_no_out_of_slot_writes(self) -> None:
        self.assertEqual(len(self.patched), len(self.orig))
        allowed_ranges = [
            (GFX_ANCHORS[name]["off"], GFX_ANCHORS[name]["off"] + GFX_ANCHORS[name]["size"])
            for name in PATCHED_GFX_ANCHORS
        ]
        # Verify every modified byte lies inside one of the patched GFX_ANCHORS slots
        mask = bytearray(len(self.orig))
        for start, end in allowed_ranges:
            mask[start:end] = b"\x01" * (end - start)
        for i in range(len(self.orig)):
            if self.patched[i] != self.orig[i]:
                self.assertEqual(
                    mask[i],
                    1,
                    f"Unexpected byte modification outside GFX_ANCHORS slots at 0x{i:07X}",
                )

    def test_existing_naming_screen_buttons_unchanged_and_clean(self) -> None:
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
        )

        self.assertIn("ns_back_button", self.report)
        self.assertIn("ns_ok_button", self.report)
        self.assertIn("ns_select_button", self.report)

        for off, length, builder in (
            (NS_BACK_OFF, NS_BACK_LEN, build_back_button),
            (NS_OK_OFF, NS_OK_LEN, build_ok_button),
            (NS_SELECT_OFF, NS_SELECT_LEN, build_select_button),
        ):
            expected = builder(self.orig)
            self.assertEqual(len(expected), length)
            self.assertEqual(bytes(self.patched[off : off + length]), expected)
            self.assertNotEqual(expected, self.orig[off : off + length])
            self.assertTrue(_nibble_set(expected).issubset(_nibble_set(self.orig[off : off + length])))

    def test_all_gfx_anchors_valid_and_within_budget(self) -> None:
        from tools.patch_ui_graphics import lz77_decompress, lz77_validate_vram_safe

        for name, info in GFX_ANCHORS.items():
            off = info["off"]
            slot_size = info["size"]
            orig_slice = self.orig[off : off + slot_size]
            new_slice = bytes(self.patched[off : off + slot_size])

            if name in NON_TEXT_GFX_ANCHORS:
                self.assertEqual(new_slice, orig_slice, f"Non-text icon {name} should not be modified")
                continue

            self.assertNotEqual(new_slice, orig_slice, f"{name} was not modified from untouched English ROM")

            if info["compressed"]:
                self.assertEqual(new_slice[0], 0x10, f"{name} missing LZ77 0x10 header")
                decomp_hdr = struct.unpack_from("<I", new_slice, 0)[0] >> 8
                self.assertEqual(decomp_hdr, info["decomp_size"], f"{name} header decomp size mismatch")
                self.assertTrue(
                    lz77_validate_vram_safe(new_slice, 0),
                    f"{name} contains VRAM-unsafe disp == 1 LZ77 match",
                )
                orig_dec, _ = lz77_decompress(orig_slice, 0)
                new_dec, comp_len = lz77_decompress(new_slice, 0)
                self.assertEqual(len(new_dec), info["decomp_size"], f"{name} decomp length mismatch")
                self.assertLessEqual(
                    comp_len,
                    slot_size,
                    f"{name} compressed size {comp_len} exceeds original slot {slot_size}",
                )
                self.assertNotEqual(new_dec, orig_dec, f"{name} decompressed data unchanged")
                # Trailing slack inside original slot must be cleanly zero-padded
                self.assertEqual(
                    new_slice[comp_len:],
                    b"\x00" * (slot_size - comp_len),
                    f"{name} trailing slot slack not zero-padded",
                )
                if name == "dexnav_ui_extra":
                    # Verify every tilemap u16 entry references a valid tile (< 176) and palette 0
                    for idx in range(0, len(new_dec), 2):
                        entry = struct.unpack_from("<H", new_dec, idx)[0]
                        self.assertLess(entry & 0x3FF, 176, f"dexnav_ui_extra invalid tile id at {idx}")
                        self.assertEqual((entry >> 12) & 0xF, 0, f"dexnav_ui_extra unexpected palette at {idx}")
                else:
                    self.assertTrue(
                        _nibble_set(new_dec).issubset(_nibble_set(orig_dec)),
                        f"{name} introduced palette indices outside original set: "
                        f"{_nibble_set(new_dec) - _nibble_set(orig_dec)}",
                    )
            else:
                self.assertEqual(len(new_slice), slot_size, name)
                self.assertTrue(
                    _nibble_set(new_slice).issubset(_nibble_set(orig_slice)),
                    f"{name} introduced palette indices outside original set: "
                    f"{_nibble_set(new_slice) - _nibble_set(orig_slice)}",
                )

    def test_naming_screen_mode_tabs_localized(self) -> None:
        for name in ("ns_tab_upper", "ns_tab_lower", "ns_tab_others"):
            self.assertIn(name, self.report)
            info = GFX_ANCHORS[name]
            off, sz = self.report[name]
            self.assertEqual(off, info["off"])
            self.assertEqual(sz, info["size"])

    def test_dexnav_preserves_a_button_icon_and_updates_all_labels(self) -> None:
        from tools.patch_ui_graphics import lz77_decompress

        info_main = GFX_ANCHORS["dexnav_ui_main"]
        orig_tiles, _ = lz77_decompress(self.orig, info_main["off"])
        new_tiles, _ = lz77_decompress(self.patched, info_main["off"])

        # (A) button icon lives at screen x=220..227, y=19..26 (tiles 28/40 right half + tiles 29/41).
        # Note: x=216 (col 0 of tiles 28/40) is the right edge of English 'H' in 'SEARCH' and must be cleared to bg 9.
        for tid in (29, 41):
            self.assertEqual(
                new_tiles[tid * 32 : (tid + 1) * 32],
                orig_tiles[tid * 32 : (tid + 1) * 32],
                f"DexNav (A) button icon tile {tid} was unexpectedly altered",
            )
        # Right half (px 4..7 = bytes 2..3 per row) of tiles 28 and 40 must remain identical
        for tid in (28, 40):
            for py in range(8):
                off_row = tid * 32 + py * 4
                self.assertEqual(
                    new_tiles[off_row + 2 : off_row + 4],
                    orig_tiles[off_row + 2 : off_row + 4],
                    f"DexNav (A) button icon left half in tile {tid} row {py} was altered",
                )

        # Each of the 8 DexNav English text regions must have modified pixels:
        # WATER (5..8,15..18), SEARCH (22..27,34..39), LAND (48..50,55..57),
        # SEARCH LEVEL (70..77,82..89), HIDDEN ABILITY (92..99,100..108,162),
        # BEACH (120..123), HIDDEN (130..134), ITEMS (116..119,137..140)
        label_tile_groups = {
            "WATER": [5, 6, 7, 8, 15, 16, 17, 18],
            "SEARCH": [22, 23, 24, 25, 26, 27, 34, 35, 36, 37, 38, 39],
            "LAND": [48, 49, 50, 55, 56, 57],
            "SEARCH_LEVEL": list(range(70, 78)) + list(range(82, 90)),
            "HIDDEN_ABILITY": list(range(92, 100)) + list(range(100, 109)) + [162],
            "BEACH": [120, 121, 122, 123],
            "HIDDEN": [130, 131, 132, 133, 134],
            "ITEMS": [116, 117, 118, 119, 137, 138, 139, 140],
        }
        for label, tids in label_tile_groups.items():
            changed = any(
                new_tiles[t * 32 : (t + 1) * 32] != orig_tiles[t * 32 : (t + 1) * 32]
                for t in tids
            )
            self.assertTrue(changed, f"DexNav label region {label} was not updated")

    def test_all_four_starter_type_badge_sheets_preserve_icons_and_palettes(self) -> None:
        from tools.patch_ui_graphics import TYPE_BADGE_LABELS_RU, lz77_decompress

        # Zero trailing abbreviation dots on any of the 25 type badges
        for idx, lbl in enumerate(TYPE_BADGE_LABELS_RU):
            self.assertFalse(lbl.endswith("."), f"Badge #{idx} ({lbl!r}) must not have a trailing dot")

        orig_sheet0, _ = lz77_decompress(self.orig, GFX_ANCHORS["starter_type_badges_0"]["off"])

        for sheet_idx in range(4):
            key = f"starter_type_badges_{sheet_idx}"
            self.assertIn(key, self.report)
            new_sheet, _ = lz77_decompress(self.patched, GFX_ANCHORS[key]["off"])
            self.assertEqual(len(new_sheet), 6400)

            for badge_idx in range(25):
                orig_g = _decode_badge_grid(orig_sheet0, badge_idx)
                new_g = _decode_badge_grid(new_sheet, badge_idx)
                bg = orig_g[3][15]

                # Per-badge palette preservation
                orig_pal = {v for row in orig_g for v in row}
                new_pal = {v for row in new_g for v in row}
                self.assertTrue(
                    new_pal.issubset(orig_pal),
                    f"{key} badge {badge_idx} used illegal palette indices {new_pal - orig_pal}",
                )

                # Outer rounded border frame MUST be identical (top/bottom rows 0..3 & 13..15, cols 0 & 31)
                for y in range(16):
                    self.assertEqual(new_g[y][0], orig_g[y][0], f"{key} badge {badge_idx} left border row {y}")
                    self.assertEqual(new_g[y][31], orig_g[y][31], f"{key} badge {badge_idx} right border row {y}")
                for y in (0, 1, 2, 3, 13, 14, 15):
                    self.assertEqual(new_g[y], orig_g[y], f"{key} badge {badge_idx} outer frame row {y}")
                # Corners at y=4 and y=12 (cols 0..1 and 30..31) untouched
                for y in (4, 12):
                    self.assertEqual(new_g[y][:2], orig_g[y][:2], f"{key} badge {badge_idx} corner left row {y}")
                    self.assertEqual(new_g[y][30:], orig_g[y][30:], f"{key} badge {badge_idx} corner right row {y}")

                # Right inner padding: col 30 MUST stay pure background on all text rows (y=5..11)
                for y in range(5, 12):
                    self.assertEqual(
                        new_g[y][30],
                        bg,
                        f"{key} badge {badge_idx} ({TYPE_BADGE_LABELS_RU[badge_idx]}) text touches right edge at row {y}",
                    )

                # Left icon artwork preserved (either in-place or cleanly shifted 1px left)
                orig_icon = {(x, y, orig_g[y][x]) for y in range(4, 13) for x in range(2, 12) if orig_g[y][x] != bg}
                exact_match = all(new_g[y][x] == v for x, y, v in orig_icon)
                shift1_match = all(x >= 2 and new_g[y][x - 1] == v for x, y, v in orig_icon)
                self.assertTrue(
                    exact_match or shift1_match,
                    f"{key} badge {badge_idx} left icon pixels neither preserved nor cleanly shifted 1px left",
                )

                # At least 1px pure-bg vertical separator column between shifted icon and text on y=5..11
                icon_max_x = max(x for x, _, _ in orig_icon) - (1 if (shift1_match and not exact_match) else 0)
                gap_x = icon_max_x + 1
                for y in range(5, 12):
                    self.assertEqual(
                        new_g[y][gap_x],
                        bg,
                        f"{key} badge {badge_idx} ({TYPE_BADGE_LABELS_RU[badge_idx]}) missing 1px gap at x={gap_x}, y={y}",
                    )

                # Right text area MUST be updated from English sheet 0
                orig_txt = [orig_g[y][10:31] for y in range(5, 12)]
                new_txt = [new_g[y][10:31] for y in range(5, 12)]
                self.assertNotEqual(
                    new_txt,
                    orig_txt,
                    f"{key} badge {badge_idx} text area unchanged from English",
                )

    def test_money_koshelek_summary_ribbon_and_pokedex_ui_graphics(self) -> None:
        from tools.patch_ui_graphics import (
            build_money_koshelek_sprite,
            build_pc_storage_ui,
            build_pokedex_list_sprites,
            build_pokedex_main_tileset_and_menus,
            build_pokedex_stat_labels_raw,
            build_pokedex_top_tab_tilesets,
            build_summary_ribbon_tilemap,
            lz77_decompress,
            lz77_validate_vram_safe,
        )

        # 1. Poké Mart Кошелёк 64x32 golden pixel sprite (NO pure-black index 15; authentic gold 13/12/14 + outline 6)
        comp_money = build_money_koshelek_sprite(self.orig)
        self.assertTrue(lz77_validate_vram_safe(comp_money, 0))
        dec_money, _ = lz77_decompress(comp_money, 0)
        self.assertEqual(len(dec_money), 1024)
        money_nibbles = _nibble_set(dec_money)
        self.assertNotIn(15, money_nibbles, "Кошелёк must not use black palette index 15")
        self.assertTrue(money_nibbles.issubset({0, 2, 6, 12, 13, 14}), f"Unexpected indices: {money_nibbles}")
        self.assertTrue({6, 12, 13, 14}.issubset(money_nibbles))
        # Verify clean clearance from 9-digit max money ₽999999999 (screen x=44 -> sprite x=57):
        # sprite_x = screen_x + 13, sprite_y = screen_y + 5 -> keep non-zero pixels in x=[19..55] (screen 6..42) and y=[11..20] (screen 6..15)
        from tools.patch_ui_graphics import decode_4bpp_grid
        grid_money = decode_4bpp_grid(dec_money, 0, len(dec_money), 8)
        m_pts = [(x, y) for y in range(32) for x in range(64) if grid_money[y][x] != 0]
        mx0, mx1 = min(x for x, _ in m_pts), max(x for x, _ in m_pts)
        my0, my1 = min(y for _, y in m_pts), max(y for _, y in m_pts)
        self.assertGreaterEqual(mx0, 19, f"Кошелёк left edge {mx0} overlaps left box border (<19)")
        self.assertLessEqual(mx1, 55, f"Кошелёк right edge {mx1} collides with ₽999999999 at sprite x=57 (need <=55)")
        self.assertGreaterEqual(my0, 11, f"Кошелёк top edge {my0} overlaps top box border (<11)")
        self.assertLessEqual(my1, 20, f"Кошелёк bottom edge {my1} sits too low (need <=20)")

        # 2. Summary Screen START ДЕКС / SELECT ЭВО ribbon tilemap (0x1989028)
        comp_rib = build_summary_ribbon_tilemap(self.orig)
        self.assertTrue(lz77_validate_vram_safe(comp_rib, 0))
        self.assertLessEqual(len(comp_rib), 310)
        dec_rib, _ = lz77_decompress(comp_rib, 0)
        self.assertEqual(len(dec_rib), 1280)
        r0 = [struct.unpack_from("<H", dec_rib, c * 2)[0] for c in range(18)]
        self.assertEqual(r0[:7], [1] * 7)
        self.assertEqual(r0[7:9], [2, 3])
        self.assertEqual(r0[9:15], [4] * 6)
        self.assertEqual(r0[15], 5)

        # 3. Pokédex HP..SP raw 4bpp stat labels (0x197DB9C)
        raw_stats = build_pokedex_stat_labels_raw(self.orig)
        self.assertEqual(len(raw_stats), 2048)
        self.assertNotEqual(raw_stats, self.orig[0x197DB9C : 0x197DB9C + 2048])
        self.assertTrue(_nibble_set(raw_stats).issubset({0, 14, 15}))

        # 4. Pokédex main tileset (0x1FCFDA8) preserves original English POKéDEX logo,
        #    localizes START МЕНЮ / SELECT ПОИСК and both START menu popups (0x1FD3904 / 0x1FD39F8)
        comp_dex, comp_m4, comp_m5 = build_pokedex_main_tileset_and_menus(self.orig)
        for blob in (comp_dex, comp_m4, comp_m5):
            self.assertTrue(lz77_validate_vram_safe(blob, 0))
        dec_dex, _ = lz77_decompress(comp_dex, 0)
        orig_dex, _ = lz77_decompress(self.orig, 0x1FCFDA8)
        self.assertEqual(len(dec_dex), 6656)
        # Original English POKéDEX header tiles (referenced by main tilemap cols 14..21, rows 0..2) stay untouched!
        orig_main_tm, _ = lz77_decompress(self.orig, 0x1FD3BBC)
        for ty in range(3):
            for tx in range(14, 22):
                tid = struct.unpack_from("<H", orig_main_tm, (ty * 32 + tx) * 2)[0] & 0x3FF
                self.assertEqual(
                    dec_dex[tid * 32 : (tid + 1) * 32],
                    orig_dex[tid * 32 : (tid + 1) * 32],
                    f"POKéDEX logo tile {tid} was modified!",
                )
        # Menu tilemaps 0x1FD3904 and 0x1FD39F8 keep 768 B size and change from English
        for addr, comp_m in ((0x1FD3904, comp_m4), (0x1FD39F8, comp_m5)):
            dm, _ = lz77_decompress(comp_m, 0)
            om, _ = lz77_decompress(self.orig, addr)
            self.assertEqual(len(dm), 768)
            self.assertNotEqual(dm, om)

        spr0, spr1 = build_pokedex_list_sprites(self.orig)
        for comp_s in (spr0, spr1):
            self.assertTrue(lz77_validate_vram_safe(comp_s, 0))
            ds, _ = lz77_decompress(comp_s, 0)
            self.assertEqual(len(ds), 8192)

        # 5. Chunky bold Russian Pokédex top tabs (ИНФО/АРЕА/СТАТЫ/ЭВО/РЫК/РАЗМ) fit 100% in-place
        tab_blobs = build_pokedex_top_tab_tilesets(self.orig)
        self.assertEqual(set(tab_blobs.keys()), {0x1FD1A60, 0x1FD2184, 0x1FD2504})
        for addr, comp_t in tab_blobs.items():
            self.assertTrue(lz77_validate_vram_safe(comp_t, 0))
            orig_t, orig_cl = lz77_decompress(self.orig, addr)
            self.assertLessEqual(len(comp_t), orig_cl, f"Tab tileset 0x{addr:07X} exceeded in-place slot")
            new_t, _ = lz77_decompress(comp_t, 0)
            self.assertEqual(len(new_t), len(orig_t))
            self.assertNotEqual(new_t, orig_t)
            self.assertTrue(_nibble_set(new_t).issubset(_nibble_set(orig_t)))

        # 6. PC Storage System UI tileset (0x1FE40A8)
        comp_pc = build_pc_storage_ui(self.orig)
        self.assertTrue(lz77_validate_vram_safe(comp_pc, 0))
        dec_pc, _ = lz77_decompress(comp_pc, 0)
        orig_pc, _ = lz77_decompress(self.orig, 0x1FE40A8)
        self.assertEqual(len(dec_pc), 4608)
        self.assertNotEqual(dec_pc, orig_pc)
        self.assertTrue(_nibble_set(dec_pc).issubset(_nibble_set(orig_pc)))

    def test_pronoun_glyphs_and_text_palettes(self) -> None:
        from extra_glyphs import EXTRA_F1_GLYPHS, EXTRA_F9_GLYPHS
        from tools.patch_ui_graphics import PRONOUN_PALETTE_SLOTS, patch_pronoun_text_palettes

        for cp, label in ((0x26A5, "⚥"), (0x1F72C, "🜬")):
            for tbl_name, tbl in (("F9", EXTRA_F9_GLYPHS), ("F1", EXTRA_F1_GLYPHS)):
                self.assertIn(cp, tbl, f"Missing {label} (U+{cp:04X}) in {tbl_name}")
                g = tbl[cp]
                self.assertTrue(2 <= g["adv"] <= 9, f"Bad advance for {label} in {tbl_name}: {g['adv']}")
                self.assertGreater(len(g["fg"]), 8, f"Too few fg pixels for {label} in {tbl_name}")
                expected_sh = {
                    pt
                    for (x, y) in g["fg"]
                    for pt in ((x + 1, y), (x, y + 1), (x + 1, y + 1))
                } - g["fg"]
                self.assertEqual(g["sh"], expected_sh, f"Shadow mismatch for {label} in {tbl_name}")

        patched = bytearray(self.orig)
        report = patch_pronoun_text_palettes(patched, self.orig)
        self.assertEqual(set(report.keys()), {"birch_text_pal", "std_dialog_pal"})
        for pal_off in (0x04E3A9C, 0x12C21BC):
            # Slots 0..9 untouched
            self.assertEqual(patched[pal_off : pal_off + 20], self.orig[pal_off : pal_off + 20])
            # Slots 10..15 populated with pink, purple, gray + shadows
            for idx, expected_rgb555 in PRONOUN_PALETTE_SLOTS.items():
                got = struct.unpack_from("<H", patched, pal_off + idx * 2)[0]
                self.assertEqual(got, expected_rgb555, f"Slot {idx} mismatch at 0x{pal_off:07X}")


if __name__ == "__main__":
    unittest.main()
