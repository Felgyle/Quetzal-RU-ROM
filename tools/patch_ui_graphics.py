#!/usr/bin/env python3
"""
Patch uncompressed 4bpp GBA UI graphics in Pokémon Quetzal Alpha 9v1 in-place:
- Naming Screen right-side button sprites (0x120CF90 sprite sheet table):
  - tag=0 @ 0x1FE4D24 (40x24, 480 B): "BACK" -> "СТЕР", "B BUTTON" -> "КНОПКА B"
  - tag=1 @ 0x1FE4F04 (40x24, 480 B): "OK" -> "ОК", "START ▶" -> "СТАРТ ▶"
  - tag=2 @ 0x1FE4AA4 (40x32, 640 B): "SELECT ▶" -> "ВЫБОР ▶"
"""
from __future__ import annotations

import struct

NS_BACK_OFF = 0x1FE4D24
NS_BACK_LEN = 480
NS_OK_OFF = 0x1FE4F04
NS_OK_LEN = 480
NS_SELECT_OFF = 0x1FE4AA4
NS_SELECT_LEN = 640

# Crisp 5-row uppercase Russian/ASCII pixel font for small button labels (y=1..5 inside 7px strip)
FONT_5 = {
    "А": ["010", "101", "111", "101", "101"],
    "Б": ["111", "100", "110", "101", "110"],
    "В": ["110", "101", "110", "101", "110"],
    "Е": ["111", "100", "110", "100", "111"],
    "З": ["110", "001", "010", "001", "110"],
    "К": ["101", "101", "110", "101", "101"],
    "Н": ["101", "101", "111", "101", "101"],
    "О": ["010", "101", "101", "101", "010"],
    "П": ["111", "101", "101", "101", "101"],
    "Р": ["110", "101", "110", "100", "100"],
    "С": ["011", "100", "100", "100", "011"],
    "Т": ["111", "010", "010", "010", "010"],
    "Ы": ["1001", "1001", "1101", "1011", "1101"],
    "B": ["110", "101", "110", "101", "110"],
    "▶": ["100", "110", "111", "110", "100"],
    " ": ["0", "0", "0", "0", "0"],
    ".": ["0", "0", "0", "0", "1"],
}

# Crisp 7-row uppercase Russian pixel font for main yellow button faces ("СТЕР", "ОК")
FONT_7 = {
    "С": ["0111", "1000", "1000", "1000", "1000", "1000", "0111"],
    "Т": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "Е": ["1111", "1000", "1000", "1110", "1000", "1000", "1111"],
    "Р": ["1110", "1001", "1001", "1110", "1000", "1000", "1000"],
    "О": ["0110", "1001", "1001", "1001", "1001", "1001", "0110"],
    "К": ["1001", "1010", "1100", "1100", "1010", "1001", "1001"],
    "Н": ["1001", "1001", "1001", "1111", "1001", "1001", "1001"],
    "А": ["0110", "1001", "1001", "1111", "1001", "1001", "1001"],
    "З": ["1110", "0001", "0001", "0110", "0001", "0001", "1110"],
    "Д": ["00110", "01010", "01010", "01010", "11111", "10001", "00000"],
}


def decode_4bpp_grid(rom: bytes | bytearray, off: int, size_bytes: int, tiles_per_row: int) -> list[list[int]]:
    ntiles = size_bytes // 32
    rows = (ntiles + tiles_per_row - 1) // tiles_per_row
    w, h = tiles_per_row * 8, rows * 8
    grid = [[0] * w for _ in range(h)]
    for t in range(ntiles):
        tx = (t % tiles_per_row) * 8
        ty = (t // tiles_per_row) * 8
        base = off + t * 32
        for py in range(8):
            for px4 in range(4):
                b = rom[base + py * 4 + px4]
                grid[ty + py][tx + px4 * 2] = b & 0xF
                grid[ty + py][tx + px4 * 2 + 1] = (b >> 4) & 0xF
    return grid


def encode_4bpp_grid(grid: list[list[int]], size_bytes: int, tiles_per_row: int) -> bytes:
    ntiles = size_bytes // 32
    out = bytearray(size_bytes)
    for t in range(ntiles):
        tx = (t % tiles_per_row) * 8
        ty = (t // tiles_per_row) * 8
        base = t * 32
        for py in range(8):
            for px4 in range(4):
                lo = grid[ty + py][tx + px4 * 2] & 0xF
                hi = grid[ty + py][tx + px4 * 2 + 1] & 0xF
                out[base + py * 4 + px4] = lo | (hi << 4)
    return bytes(out)


def _text_width(text: str, font: dict[str, list[str]], gap: int = 1) -> int:
    if not text:
        return 0
    return sum(len(font[ch][0]) for ch in text) + gap * (len(text) - 1)


def _draw_outlined_text(
    grid: list[list[int]],
    text: str,
    font: dict[str, list[str]],
    x_start: int,
    y_start: int,
    fg: int,
    outline: int,
    shadow: int | None = None,
    gap: int = 1,
) -> None:
    x = x_start
    coords: set[tuple[int, int]] = set()
    for ch in text:
        bmp = font[ch]
        w = len(bmp[0])
        for dy, row in enumerate(bmp):
            for dx, bit in enumerate(row):
                if bit == "1":
                    coords.add((x + dx, y_start + dy))
        x += w + gap

    h_lim = len(grid)
    w_lim = len(grid[0])
    # Draw 1px outline (4-neighborhood) then optional right-shadow, then fg
    for px, py in coords:
        for ox, oy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nx, ny = px + ox, py + oy
            if 0 <= nx < w_lim and 0 <= ny < h_lim and (nx, ny) not in coords:
                grid[ny][nx] = outline
        if shadow is not None:
            nx, ny = px + 1, py + 1
            if 0 <= nx < w_lim and 0 <= ny < h_lim and (nx, ny) not in coords:
                grid[ny][nx] = shadow
    for px, py in coords:
        if 0 <= px < w_lim and 0 <= py < h_lim:
            grid[py][px] = fg


def _clear_button_face(grid: list[list[int]], x0: int, y0: int, x1: int, y1: int, bg: int) -> None:
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            grid[y][x] = bg


def build_back_button(rom: bytes | bytearray) -> bytes:
    """Replace 'BACK' / 'B BUTTON' with 'СТЕР' / 'КН. B' preserving exact palette & frame."""
    grid = decode_4bpp_grid(rom, NS_BACK_OFF, NS_BACK_LEN, 5)
    # Exact vanilla indices: 1=white letter, 12=C yellow face, 13=D gold outline/shadow, 15=F dark label strip
    _clear_button_face(grid, 5, 4, 34, 12, 12)
    label_top = "СТЕР"
    tw = _text_width(label_top, FONT_7, gap=1)
    _draw_outlined_text(grid, label_top, FONT_7, (40 - tw) // 2, 5, fg=1, outline=13, shadow=13, gap=1)
    # Keep dark strip bg=15 (F), crisp white letters=1 (.) with slight gap so letters read cleanly
    _clear_button_face(grid, 3, 16, 36, 22, 15)
    label_bot = "КН. B"
    bw = _text_width(label_bot, FONT_5, gap=2)
    _draw_outlined_text(grid, label_bot, FONT_5, (40 - bw) // 2, 17, fg=1, outline=15, gap=2)
    return encode_4bpp_grid(grid, NS_BACK_LEN, 5)


def build_ok_button(rom: bytes | bytearray) -> bytes:
    """Replace 'OK' / 'START ▶' with 'ОК' / 'СТАРТ ▶' preserving exact palette & frame."""
    grid = decode_4bpp_grid(rom, NS_OK_OFF, NS_OK_LEN, 5)
    _clear_button_face(grid, 5, 2, 34, 10, 12)
    label_top = "ОК"
    tw = _text_width(label_top, FONT_7, gap=2)
    _draw_outlined_text(grid, label_top, FONT_7, (40 - tw) // 2, 3, fg=1, outline=13, shadow=13, gap=2)
    _clear_button_face(grid, 3, 14, 36, 20, 15)
    label_bot = "СТАРТ ▶"
    bw = _text_width(label_bot, FONT_5, gap=1)
    _draw_outlined_text(grid, label_bot, FONT_5, (40 - bw) // 2, 15, fg=1, outline=15, gap=1)
    return encode_4bpp_grid(grid, NS_OK_LEN, 5)


def build_select_button(rom: bytes | bytearray) -> bytes:
    """Replace 'SELECT ▶' label strip with 'ВЫБОР ▶' preserving exact palette & frame."""
    grid = decode_4bpp_grid(rom, NS_SELECT_OFF, NS_SELECT_LEN, 5)
    _clear_button_face(grid, 3, 19, 36, 25, 15)
    label_bot = "ВЫБОР ▶"
    bw = _text_width(label_bot, FONT_5, gap=1)
    _draw_outlined_text(grid, label_bot, FONT_5, (40 - bw) // 2, 20, fg=1, outline=15, gap=1)
    return encode_4bpp_grid(grid, NS_SELECT_LEN, 5)


def patch_ui_graphics(rom: bytearray, orig_rom: bytes | bytearray | None = None) -> dict[str, tuple[int, int]]:
    """Patch Naming Screen button graphics in-place inside mutable ROM bytearray."""
    src = orig_rom if orig_rom is not None else rom
    # Verify sprite table pointers at 0x120CF90 still point to expected offsets
    expected = [(0, NS_BACK_OFF, NS_BACK_LEN), (1, NS_OK_OFF, NS_OK_LEN), (2, NS_SELECT_OFF, NS_SELECT_LEN)]
    for idx, exp_off, exp_len in expected:
        sp, ssz, stag = struct.unpack_from("<IHH", src, 0x120CF90 + idx * 8)
        if sp - 0x08000000 != exp_off or ssz != exp_len or stag != idx:
            raise ValueError(f"Unexpected Naming Screen sprite entry {idx}: ptr=0x{sp:08X} sz={ssz} tag={stag}")

    patches = {
        "ns_back_button": (NS_BACK_OFF, build_back_button(src)),
        "ns_ok_button": (NS_OK_OFF, build_ok_button(src)),
        "ns_select_button": (NS_SELECT_OFF, build_select_button(src)),
    }
    report: dict[str, tuple[int, int]] = {}
    for name, (off, data) in patches.items():
        rom[off : off + len(data)] = data
        report[name] = (off, len(data))
    return report


def _preview_ascii(data: bytes, tpr: int) -> str:
    grid = decode_4bpp_grid(data, 0, len(data), tpr)
    chars = " .:-=+*#%@ABCDEF"
    return "\n".join("".join(chars[v] for v in row) for row in grid)


if __name__ == "__main__":
    import zipfile
    ORIG_ZIP = "/home/felgyle/Рабочий стол/Quetzal English Alpha 9v1.zip"
    with zipfile.ZipFile(ORIG_ZIP, "r") as z:
        orig = z.read([n for n in z.namelist() if n.lower().endswith(".gba")][0])
    for title, data in [
        ("BACK -> СТЕР / КН. B", build_back_button(orig)),
        ("OK -> ОК / СТАРТ▶", build_ok_button(orig)),
        ("SELECT -> ВЫБОР▶", build_select_button(orig)),
    ]:
        print(f"=== {title} ===")
        print(_preview_ascii(data, 5))
