"""Extra pixel-art glyphs merged into Quetzal's F9 (9px) and F1 (7px) font tables.

Currently defines German Eszett:
  - U+00DF 'ß' (LATIN SMALL LETTER SHARP S)
  - U+1E9E 'ẞ' (LATIN CAPITAL LETTER SHARP S)

Metrics match Quetzal's native fonts:
  - F9 (9px): cap height y=3..11, baseline y=11, descender y=12, 1px stroke weight.
  - F1 (7px): cap height y=4..10, baseline y=10, descender y=11, 1px stroke weight.
  - Shadow rule: exact 3-direction shadow {(x+1,y), (x,y+1), (x+1,y+1)} - fg.
"""


def _build_glyph(rows: list[str], y0: int, adv: int) -> dict:
    """Convert ASCII bitmap rows ('#' = fg) into Quetzal glyph dict."""
    fg_width = max(len(r) for r in rows)
    w = fg_width + 1  # +1px for right shadow column, matching LUA_F9/LUA_F1
    fg_rows = []
    fg = set()
    for dy, row in enumerate(rows):
        mask = 0
        for x, ch in enumerate(row):
            if ch == "#":
                mask |= 1 << x
                fg.add((x, y0 + dy))
        fg_rows.append(mask)
    sh = {
        pt
        for (x, y) in fg
        for pt in ((x + 1, y), (x, y + 1), (x + 1, y + 1))
    } - fg
    return {
        "adv": adv,
        "y0": y0,
        "w": w,
        "fg_rows": fg_rows,
        "fg": fg,
        "sh": sh,
    }


EXTRA_F9_GLYPHS = {
    # U+00DF 'ß': arched top, vertical stem with 1px descender at y=12, open lower-left
    0x00DF: _build_glyph(
        [
            ".###.",  # y=3
            "#...#",  # y=4
            "#...#",  # y=5
            "#..#.",  # y=6
            "#.##.",  # y=7
            "#...#",  # y=8
            "#...#",  # y=9
            "#...#",  # y=10
            "#.##.",  # y=11 (baseline)
            "#....",  # y=12 (descender)
        ],
        y0=3,
        adv=6,
    ),
    # U+1E9E 'ẞ': sharp capital top, angled shoulder & waist, sits on cap baseline y=3..11
    0x1E9E: _build_glyph(
        [
            "####.",  # y=3
            "#...#",  # y=4
            "#...#",  # y=5
            "#..#.",  # y=6
            "#.#..",  # y=7
            "#..#.",  # y=8
            "#...#",  # y=9
            "#...#",  # y=10
            "#.##.",  # y=11 (baseline)
        ],
        y0=3,
        adv=6,
    ),
    # U+26A5 '⚥' (MALE AND FEMALE SIGN): circle + top-right arrow + bottom cross
    0x26A5: _build_glyph(
        [
            "....###",  # y=2
            ".....##",  # y=3
            ".####..",  # y=4
            "#...#..",  # y=5
            "#...#..",  # y=6
            ".###...",  # y=7
            "..#....",  # y=8
            ".###...",  # y=9
            "..#....",  # y=10
        ],
        y0=2,
        adv=8,
    ),
    # U+1F72C '🜬' (NON-BINARY SYMBOL): 6-ray asterisk + stem + circle below
    0x1F72C: _build_glyph(
        [
            "#.#.#",  # y=2
            ".###.",  # y=3
            "#.#.#",  # y=4
            "..#..",  # y=5
            ".###.",  # y=6
            "#...#",  # y=7
            "#...#",  # y=8
            ".###.",  # y=9
        ],
        y0=2,
        adv=7,
    ),
}

EXTRA_F1_GLYPHS = {
    # U+00DF 'ß' in 7px F1 metrics (y=4..10 + 1px descender at y=11)
    0x00DF: _build_glyph(
        [
            ".###.",  # y=4
            "#...#",  # y=5
            "#.##.",  # y=6
            "#...#",  # y=7
            "#...#",  # y=8
            "#...#",  # y=9
            "#.##.",  # y=10 (baseline)
            "#....",  # y=11 (descender)
        ],
        y0=4,
        adv=6,
    ),
    # U+1E9E 'ẞ' in 7px F1 metrics (cap height y=4..10)
    0x1E9E: _build_glyph(
        [
            "####.",  # y=4
            "#...#",  # y=5
            "#.#..",  # y=6
            "#..#.",  # y=7
            "#...#",  # y=8
            "#...#",  # y=9
            "#.##.",  # y=10 (baseline)
        ],
        y0=4,
        adv=6,
    ),
    # U+26A5 '⚥' in compact F1 metrics (y=3..10)
    0x26A5: _build_glyph(
        [
            "...###",  # y=3
            "....##",  # y=4
            ".###..",  # y=5
            "#..#..",  # y=6
            ".###..",  # y=7
            ".#....",  # y=8
            "###...",  # y=9
            ".#....",  # y=10
        ],
        y0=3,
        adv=7,
    ),
    # U+1F72C '🜬' in compact F1 metrics (y=3..9)
    0x1F72C: _build_glyph(
        [
            "#.#.#",  # y=3
            ".###.",  # y=4
            "#.#.#",  # y=5
            "..#..",  # y=6
            ".###.",  # y=7
            "#...#",  # y=8
            ".###.",  # y=9
        ],
        y0=3,
        adv=6,
    ),
}
