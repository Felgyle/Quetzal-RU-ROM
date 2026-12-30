"""Shared Russian PCS3 encoder, pixel-width measurer, and translation validator.

Used across Tasks 5–8 and build_quetzal_ru_rom.py to guarantee:
  - 100% consistent 1-byte Russian PCS3 encoding (zero DTE/extended-glyph leaks in fixed tables)
  - Exact control-code signature preservation ({FC:..}, {FD:..}, {F8:..}, {F9:..}, {F7:..})
  - Strict stride / byte-budget enforcement
  - Exact F4/F1 line pixel-width validation
"""
from __future__ import annotations

import re
from typing import Any, Sequence

from tools.dte_codec import (
    DTE_1BYTE_CODES,
    DTE_PREFIXES,
    FC_ARG_LENGTHS,
    DteTable,
    compress_pcs3,
    fc_token_len,
)
from tools.extract_rom_strings import extract_ctrl_sig
from tools.rom_anchors import TAG_CASE_EXT, TAG_CASE_GEN, TAG_GENDER_MF

# Exact 48 free 1-byte slots matching build_quetzal_ru_rom.py
SLOTS: list[int] = (
    list(range(0x5E, 0x68))   # 10 slots
    + list(range(0x69, 0x6F)) # 6 slots
    + list(range(0x70, 0x77)) # 7 slots
    + [0x78]                  # 1 slot
    + list(range(0x88, 0xA0)) # 24 slots
)
UNIQUE_UP: list[str] = list("БГДЁЖЗИЙЛПУФЦЧШЩЪЫЬЭЮЯ")
UNIQUE_LO: list[str] = [ch for ch in "абвгдеёжзийклмнопрстуфхцчшщъыьэюя" if ch not in "аеорсух"]
UNIQUE_CYR: list[str] = UNIQUE_UP + UNIQUE_LO
assert len(SLOTS) == 48 and len(UNIQUE_CYR) == 48

CHAR_TO_PCS3: dict[str, int] = {
    " ": 0x00, "!": 0xAB, "?": 0xAC, ".": 0xAD, "-": 0xAE, "…": 0xB0,
    "“": 0xB1, "”": 0xB2, "‘": 0xB3, "'": 0xB4, "’": 0xB4,
    "♂": 0xB5, "♀": 0xB6, "¥": 0xB7, ",": 0xB8, "×": 0xB9, "/": 0xBA,
    "+": 0x2E, "=": 0x35, ";": 0x36, ":": 0xF0, "(": 0x5C, ")": 0x5D,
    "%": 0x5B, "&": 0x2D,
}
for _i in range(10):
    CHAR_TO_PCS3[chr(ord("0") + _i)] = 0xA1 + _i
for _i in range(26):
    CHAR_TO_PCS3[chr(ord("A") + _i)] = 0xBB + _i
    CHAR_TO_PCS3[chr(ord("a") + _i)] = 0xD5 + _i

HOMO: dict[str, str] = {
    "А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H", "О": "O", "Р": "P", "С": "C", "Т": "T", "Х": "X",
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x",
}
for _cyr, _lat in HOMO.items():
    CHAR_TO_PCS3[_cyr] = CHAR_TO_PCS3[_lat]

CYR_SLOT: dict[str, int] = {}
for _ch, _code in zip(UNIQUE_CYR, SLOTS):
    CHAR_TO_PCS3[_ch] = _code
    CYR_SLOT[_ch] = _code

_FORBIDDEN_PLAIN_BYTES: frozenset[int] = frozenset(DTE_1BYTE_CODES) | frozenset(DTE_PREFIXES) | frozenset({0xF5, 0xF6})

_CTRL_RE = re.compile(r"\{(FC|FD|F8|F9|F7|RAW):([0-9A-Fa-f]+)(?::([0-9A-Fa-f]+))?\}")
_CASE_TAG_RE = re.compile(r"\{CASE:(gen|dat|acc|ins|pre)\}")
_CASE_NAME_TO_ID: dict[str, int] = {"gen": 0, "dat": 1, "acc": 2, "ins": 3, "pre": 4}
_GENDER_TAG_RE = re.compile(r"\{G([0-7]?):([^|{}]*)\|([^|{}]*)\}")


def encode_pcs3_1byte(text: str, add_end: bool = True) -> bytes:
    """Encode plain text into strictly 1-byte uncompressed PCS3 (no DTE, no 0xF5/0xF6).

    Supports both literal newline/page chars ('\\n', '\\v', '\\f') and two-char
    escape sequences ('\\\\n', '\\\\l', '\\\\p'). Raises ValueError on any control token
    or character outside CHAR_TO_PCS3.
    """
    out = bytearray()
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n and text[i + 1] in ("n", "l", "p"):
            esc = text[i + 1]
            out.append(0xFE if esc == "n" else (0xFA if esc == "l" else 0xFB))
            i += 2
            continue
        if ch == "\n":
            out.append(0xFE)
            i += 1
            continue
        if ch == "\v":
            out.append(0xFA)
            i += 1
            continue
        if ch == "\f":
            out.append(0xFB)
            i += 1
            continue
        code = CHAR_TO_PCS3.get(ch)
        if code is None:
            raise ValueError(f"Character {ch!r} (U+{ord(ch):04X}) is not in 1-byte CHAR_TO_PCS3")
        if code in _FORBIDDEN_PLAIN_BYTES:
            raise ValueError(f"Encoded byte 0x{code:02X} for {ch!r} collides with DTE/ext range")
        out.append(code)
        i += 1
    if add_end:
        out.append(0xFF)
    return bytes(out)


def encode_pcs3_with_ctrl(
    text: str,
    add_end: bool = True,
    char_to_u16: dict[str, int] | None = None,
) -> bytes:
    """Encode text containing PCS3 control tokens ({FC:..}, {FD:..}, {F8:..}, {F9:..}, {F7:..}, {RAW:..}).

    Uses strictly 1-byte CHAR_TO_PCS3 by default. If `char_to_u16` is provided,
    extended 2-byte glyphs (0xF5/0xF6) are also permitted.
    """
    out = bytearray()
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if ch == "{":
            m_case = _CASE_TAG_RE.match(text, i)
            if m_case:
                cname = m_case.group(1)
                if cname == "gen":
                    out.extend(TAG_CASE_GEN)
                else:
                    out.extend(TAG_CASE_EXT)
                    out.append(_CASE_NAME_TO_ID[cname])
                i = m_case.end()
                continue
            m_gender = _GENDER_TAG_RE.match(text, i)
            if m_gender:
                ctx_str, male_txt, female_txt = m_gender.group(1), m_gender.group(2), m_gender.group(3)
                for branch in (male_txt, female_txt):
                    if any(brk in branch for brk in ("\n", "\v", "\f", "\\n", "\\l", "\\p")):
                        raise ValueError(f"Line break not allowed inside gender tag at pos {i} in {text!r}")
                ctx = int(ctx_str) if ctx_str else 0
                male_bytes = encode_pcs3_1byte(male_txt, add_end=False)
                female_bytes = encode_pcs3_1byte(female_txt, add_end=False)
                if len(male_bytes) > 255 or len(female_bytes) > 255:
                    raise ValueError(f"Gender tag branch exceeds 255 bytes at pos {i} in {text!r}")
                out.extend(TAG_GENDER_MF)
                out.append(ctx)
                out.append(len(male_bytes))
                out.append(len(female_bytes))
                out.extend(male_bytes)
                out.extend(female_bytes)
                i = m_gender.end()
                continue
            m = _CTRL_RE.match(text, i)
            if not m:
                raise ValueError(f"Malformed control token at pos {i} in {text!r}")
            kind, arg1_hex, arg2_hex = m.group(1), m.group(2), m.group(3)
            if kind == "FC":
                if len(arg1_hex) != 2:
                    raise ValueError(f"Invalid FC subcommand {arg1_hex!r}")
                sub = int(arg1_hex, 16)
                expected_len = FC_ARG_LENGTHS.get(sub)
                if expected_len is None:
                    raise ValueError(f"Unknown FC subcommand 0x{sub:02X}")
                arg_bytes = bytes.fromhex(arg2_hex) if arg2_hex else b""
                if len(arg_bytes) != expected_len:
                    raise ValueError(
                        f"FC subcommand 0x{sub:02X} expects {expected_len} arg bytes, got {len(arg_bytes)}"
                    )
                out.append(0xFC)
                out.append(sub)
                out.extend(arg_bytes)
            elif kind in ("FD", "F8", "F9", "F7"):
                if arg2_hex is not None or len(arg1_hex) != 2:
                    raise ValueError(f"Invalid {kind} token in {text!r}")
                out.append(int(kind, 16))
                out.append(int(arg1_hex, 16))
            elif kind == "RAW":
                if arg2_hex is not None or len(arg1_hex) != 2:
                    raise ValueError(f"Invalid RAW token in {text!r}")
                out.append(int(arg1_hex, 16))
            i = m.end()
            continue

        if ch == "\\" and i + 1 < n and text[i + 1] in ("n", "l", "p"):
            esc = text[i + 1]
            out.append(0xFE if esc == "n" else (0xFA if esc == "l" else 0xFB))
            i += 2
            continue
        if ch == "\n":
            out.append(0xFE)
            i += 1
            continue
        if ch == "\v":
            out.append(0xFA)
            i += 1
            continue
        if ch == "\f":
            out.append(0xFB)
            i += 1
            continue

        code = CHAR_TO_PCS3.get(ch)
        if code is not None:
            if code in _FORBIDDEN_PLAIN_BYTES:
                raise ValueError(f"Byte 0x{code:02X} for {ch!r} collides with DTE/ext range")
            out.append(code)
            i += 1
            continue

        if char_to_u16 is not None and ch in char_to_u16:
            gid = char_to_u16[ch]
            if gid >= 0x300:
                out.extend((0xF6, gid & 0xFF))
            elif gid >= 0x200:
                out.extend((0xF5, gid & 0xFF))
            else:
                out.append(gid)
            i += 1
            continue

        raise ValueError(f"Character {ch!r} (U+{ord(ch):04X}) cannot be encoded in PCS3")

    if add_end:
        out.append(0xFF)
    return bytes(out)


def measure_line_px(raw_bytes: bytes, f4_widths: Sequence[int]) -> int:
    """Measure maximum single-line pixel width of uncompressed PCS3 bytes."""
    max_px = 0
    cur_px = 0
    n = len(raw_bytes)
    i = 0
    while i < n:
        b = raw_bytes[i]
        if b == 0xFF:
            break
        if b in (0xFE, 0xFA, 0xFB):
            if cur_px > max_px:
                max_px = cur_px
            cur_px = 0
            i += 1
            continue
        if b == 0xFC:
            if i + 1 >= n:
                break
            sub = raw_bytes[i + 1]
            if sub == TAG_CASE_GEN[1]:
                i += 2
                continue
            if sub == TAG_CASE_EXT[1]:
                i += 3
                continue
            if sub == TAG_GENDER_MF[1]:
                if i + 5 <= n:
                    mlen = raw_bytes[i + 3]
                    flen = raw_bytes[i + 4]
                    m_slice = raw_bytes[i + 5 : min(n, i + 5 + mlen)]
                    f_slice = raw_bytes[i + 5 + mlen : min(n, i + 5 + mlen + flen)]
                    m_px = sum(
                        (f4_widths[c] if c < len(f4_widths) and f4_widths[c] != 0 else 6)
                        for c in m_slice
                    )
                    f_px = sum(
                        (f4_widths[c] if c < len(f4_widths) and f4_widths[c] != 0 else 6)
                        for c in f_slice
                    )
                    cur_px += max(m_px, f_px)
                i += fc_token_len(raw_bytes, i)
                continue
            alen = FC_ARG_LENGTHS.get(sub, 0)
            if sub == 0x11 and i + 2 < n:
                cur_px += raw_bytes[i + 2]
            elif sub in (0x12, 0x13) and i + 2 < n:
                cur_px = max(cur_px, raw_bytes[i + 2])
            i += 2 + alen
            continue
        if b in (0xFD, 0xF7):
            i += 2
            continue
        if b == 0xF8:
            cur_px += 12
            i += 2
            continue
        if b == 0xF9:
            cur_px += 8
            i += 2
            continue
        if b in (0xF5, 0xF6):
            cur_px += 6
            i += 2
            continue
        w = f4_widths[b] if b < len(f4_widths) else 6
        if w == 0:
            w = 6
        cur_px += w
        i += 1
    if cur_px > max_px:
        max_px = cur_px
    return max_px


def validate_entry(
    orig: dict[str, Any],
    ru_text: str,
    max_bytes: int | None,
    allow_dte: bool,
    max_line_px: int | None = None,
    *,
    dte_table: DteTable | None = None,
    f4_widths: Sequence[int] | None = None,
    allow_repoint: bool = False,
    char_to_u16: dict[str, int] | None = None,
) -> list[str]:
    """Validate a translated entry against encoding, control-code, byte, and pixel budgets.

    Returns a list of human-readable error strings (empty list == valid).
    """
    errors: list[str] = []

    orig_text = orig.get("text", "")
    if orig_text != "" and ru_text.strip() == "":
        errors.append("Empty translation for non-empty original text")
        return errors

    try:
        raw = encode_pcs3_with_ctrl(ru_text, add_end=True, char_to_u16=char_to_u16)
    except ValueError as exc:
        errors.append(f"Encoding error: {exc}")
        return errors

    # Verify control-code signature matches original
    expected_sig: list[tuple[int, ...]] | None = None
    if "ctrl_sig" in orig:
        expected_sig = [tuple(x) for x in orig["ctrl_sig"]]
    elif "raw_hex" in orig:
        expected_sig = extract_ctrl_sig(bytes.fromhex(orig["raw_hex"]))

    if expected_sig is not None:
        actual_sig = extract_ctrl_sig(raw)
        if actual_sig != expected_sig:
            errors.append(f"Control-code signature mismatch: expected {expected_sig}, got {actual_sig}")

    # Verify no forbidden DTE or 2-byte ext bytes when allow_dte is False
    if not allow_dte:
        i = 0
        end = len(raw) - 1
        while i < end:
            b = raw[i]
            if b == 0xFC and i + 1 < end:
                i += fc_token_len(raw, i)
                continue
            if b in (0xFD, 0xF8, 0xF9, 0xF7):
                i += 2
                continue
            if b in (0xF5, 0xF6) and char_to_u16 is not None:
                i += 2
                continue
            if b in _FORBIDDEN_PLAIN_BYTES:
                errors.append(f"Disallowed DTE/extended byte 0x{b:02X} in uncompressed entry")
                break
            i += 1

    # Byte-length validation (with optional DTE compression)
    encoded = raw
    if allow_dte and dte_table is not None and dte_table.entries:
        encoded = compress_pcs3(raw, dte_table)

    if max_bytes is not None and len(encoded) > max_bytes:
        if not allow_repoint:
            errors.append(f"Byte stride/limit exceeded: {len(encoded)} > {max_bytes} bytes")
        else:
            errors.append(f"Repointed entry exceeds hard byte cap: {len(encoded)} > {max_bytes} bytes")

    # Pixel-width validation
    if max_line_px is not None and f4_widths is not None:
        px = measure_line_px(raw, f4_widths)
        if px > max_line_px:
            errors.append(f"Line pixel width exceeded: {px}px > {max_line_px}px")

    return errors
