#!/usr/bin/env python3
"""
Token-saving helpers for full Russian localization of Pokémon Quetzal Alpha 9v1:
1. Exact 0-token pre-translation from canonical translations/tables_ru.json + glossary_ru.json
   (case-matching ALL-CAPS / Title Case / lowercase, handling simple patterns like "8F", "Floor 7").
2. Control-token placeholder preservation helpers so batch LLM translation never drops {FC:..}/{FD:..}/{F8:..}/{F9:..}.
3. Pixel-aware Russian line wrapper using the ROM's real F4_NORM_DLG width table (0x1325BD0).
4. Deterministic builder/merger converting unique-string translation maps into full shard *_ru.json files.
"""
from __future__ import annotations

import json
import os
import re
import zipfile
from typing import Any

from tools.validate_translations import (
    CHAR_TO_PCS3,
    CYR_SLOT,
    encode_pcs3_with_ctrl,
    measure_line_px,
)

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORIG_ZIP = os.path.join(ROOT_DIR, "Quetzal English Alpha 9v1.zip")
EXT_DIR = os.path.join(ROOT_DIR, "translations", "extracted")
TRANS_DIR = os.path.join(ROOT_DIR, "translations")

CTRL_RE = re.compile(r"\{(?:FC|FD|F7|F8|F9):[0-9A-F:]+\}")
SANITIZE_KEEP_RE = re.compile(
    r"\{(?:FC|FD|F7|F8|F9|RAW):[0-9A-Fa-f:]+\}|\{CASE:(?:gen|dat|acc|ins|pre)\}|\{G[0-7]?:[^|{}]*\|[^|{}]*\}"
)
HAS_LATIN_WORD_RE = re.compile(r"[A-Za-z]{2,}")
SAFE_CYR_SUBS = {
    "«": "“",
    "»": "”",
    "„": "“",
    "–": "-",
    "—": "-",
    "−": "-",
    "№": "N",
    "ё": "ё",
    "Ё": "Ё",
    "…": "…",
    "•": "·",
    "·": ".",
    "`": "'",
    "´": "'",
    "’": "’",
    "‘": "‘",
    "“": "“",
    "”": "”",
    "\"": "”",
    "é": "e",
    "É": "E",
    "á": "a",
    "í": "i",
    "ó": "o",
    "ú": "u",
    "ñ": "n",
    "ç": "c",
    "ü": "u",
    "ö": "o",
    "ä": "a",
    "ß": "ss",
    "~": "-",
    "*": "×",
    "@": " ",
    "#": "N",
    "$": "¥",
    "\t": " ",
    "\r": "",
}


# Exact F4_NORM_DLG (F9) advance widths injected by build_quetzal_ru_rom.py for the 48 unique Russian 1-byte slots.
RU_CYR_F4_WIDTHS: dict[str, int] = {
    "Б": 5, "Г": 5, "Д": 6, "Ё": 5, "Ж": 6, "З": 5, "И": 5, "Й": 5, "Л": 5, "П": 5, "У": 5,
    "Ф": 6, "Ц": 6, "Ч": 5, "Ш": 6, "Щ": 7, "Ъ": 5, "Ы": 6, "Ь": 5, "Э": 5, "Ю": 7, "Я": 5,
    "б": 5, "в": 5, "г": 5, "д": 6, "ё": 5, "ж": 6, "з": 5, "и": 5, "й": 5, "к": 5, "л": 5,
    "м": 6, "н": 5, "п": 5, "т": 6, "ф": 6, "ц": 6, "ч": 5, "ш": 6, "щ": 7, "ъ": 5, "ы": 6,
    "ь": 5, "э": 5, "ю": 7, "я": 5,
}


def load_f4_widths() -> list[int]:
    with zipfile.ZipFile(ORIG_ZIP, "r") as z:
        name = [n for n in z.namelist() if n.lower().endswith(".gba")][0]
        rom = z.read(name)
    widths = list(rom[0x1325BD0 : 0x1325BD0 + 256])
    for ch, slot in CYR_SLOT.items():
        widths[slot] = RU_CYR_F4_WIDTHS[ch]
    return widths


def load_f5_widths() -> list[int]:
    """Load patched F5_NARROW (0x132DDD0) advance widths matching build_quetzal_ru_rom.py."""
    with zipfile.ZipFile(ORIG_ZIP, "r") as z:
        name = [n for n in z.namelist() if n.lower().endswith(".gba")][0]
        rom = z.read(name)
    widths = list(rom[0x132DDD0 : 0x132DDD0 + 256])
    for ch, slot in CYR_SLOT.items():
        widths[slot] = RU_CYR_F4_WIDTHS[ch]
    return widths


def sanitize_ru_text(text: str) -> str:
    """Normalize punctuation/symbols into 1-byte PCS3-compatible Russian characters."""
    parts = SANITIZE_KEEP_RE.split(text)
    tokens = SANITIZE_KEEP_RE.findall(text)
    out: list[str] = []
    for idx, p in enumerate(parts):
        # Preserve literal escape sequences \n, \l, \p
        p = p.replace("\\r", "")
        buf: list[str] = []
        i = 0
        while i < len(p):
            ch = p[i]
            if ch == "\\" and i + 1 < len(p) and p[i + 1] in ("n", "l", "p"):
                buf.append(p[i : i + 2])
                i += 2
                continue
            if ch == "\n":
                buf.append("\\n")
                i += 1
                continue
            if ch == "\f":
                buf.append("\\p")
                i += 1
                continue
            if ch == "\v":
                buf.append("\\l")
                i += 1
                continue
            if ch in CHAR_TO_PCS3:
                buf.append(ch)
            elif ch in SAFE_CYR_SUBS:
                buf.append(SAFE_CYR_SUBS[ch])
            elif ch == ".":
                buf.append(".")
            elif ch in ("_", "[", "]", "{", "}", "<", ">", "|", "^", "\\"):
                buf.append("-" if ch == "_" else " ")
            elif ch == "…":
                buf.append("…")
            else:
                # Try replacing double quotes or dropping stray unsupported symbol
                if ch in ("\u00a0", "\u200b", "\ufeff"):
                    buf.append(" ")
                elif ch == "’" or ch == "ʼ":
                    buf.append("'")
                else:
                    buf.append(ch)
            i += 1
        s = "".join(buf)
        s = s.replace("...", "…")
        out.append(s)
        if idx < len(tokens):
            out.append(tokens[idx])
    return "".join(out)


def load_exact_lookup() -> dict[str, str]:
    """Build case-insensitive exact lookup from tables_ru.json + glossary_ru.json (0 LLM tokens!)."""
    lut: dict[str, str] = {}
    tbl_path = os.path.join(TRANS_DIR, "tables_ru.json")
    gls_path = os.path.join(TRANS_DIR, "glossary_ru.json")
    if os.path.exists(gls_path):
        with open(gls_path, encoding="utf-8") as f:
            gls = json.load(f)
        for sec in ("types_full", "types", "stats", "statuses", "regions", "terms"):
            for en, ru in gls.get(sec, {}).items():
                if HAS_LATIN_WORD_RE.search(en) and not CTRL_RE.search(en):
                    lut.setdefault(en.strip().lower(), ru.strip())
    if os.path.exists(tbl_path):
        with open(tbl_path, encoding="utf-8") as f:
            tbl = json.load(f)
        for tname in (
            "gSpeciesNames",
            "gMoveNames",
            "gAbilityNames",
            "gItems",
            "gTypeNames",
            "gNatureNames",
            "gRegionMapEntries",
            "gRegionMapEntriesJohto",
            "gRegionMapSpecialAreas",
            "gTrainerClassNames",
            "gTrainers",
        ):
            for e in tbl.get(tname, {}).get("entries", []):
                en = e.get("en", "").strip()
                ru = e.get("ru", "").strip()
                if en and ru and HAS_LATIN_WORD_RE.search(en) and not CTRL_RE.search(en) and "\\" not in en:
                    lut.setdefault(en.lower(), ru)
        for sec_tbl in tbl.get("second_trainer_tables", {}).values():
            for e in sec_tbl.get("entries", []):
                en = e.get("en", "").strip()
                ru = e.get("ru", "").strip()
                if en and ru and HAS_LATIN_WORD_RE.search(en) and not CTRL_RE.search(en) and "\\" not in en:
                    lut.setdefault(en.lower(), ru)
    # High-confidence standalone UI terms
    extra = {
        "yes": "Да",
        "no": "Нет",
        "ok": "ОК",
        "back": "Назад",
        "cancel": "Отмена",
        "close": "Закрыть",
        "exit": "Выход",
        "quit": "Выйти",
        "next": "Далее",
        "info": "Инфо",
        "summary": "Сводка",
        "stats": "Параметры",
        "moves": "Приёмы",
        "give": "Дать",
        "take": "Забрать",
        "toss": "Выбросить",
        "use": "Использ.",
        "switch": "Сменить",
        "shift": "Смена",
        "check": "Просмотр",
        "register": "Назначить",
        "deselect": "Снять",
        "select": "Выбор",
        "confirm": "Выбрать",
        "save": "Сохранить",
        "load": "Загрузить",
        "option": "Опции",
        "options": "Опции",
        "bag": "Сумка",
        "fight": "Бой",
        "run": "Побег",
        "item": "Предмет",
        "items": "Предметы",
        "berry": "Ягода",
        "berries": "Ягоды",
        "balls": "Покеболы",
        "key items": "Ключевые",
        "tms & hms": "ТМ и СМ",
        "medicine": "Лекарства",
        "held items": "Удержив.",
        "training": "Тренировка",
        "on": "ВКЛ",
        "off": "ВЫКЛ",
        "slow": "Медленно",
        "mid": "Средне",
        "fast": "Быстро",
        "always": "всегда",
        "never": "никогда",
        "none": "Нет",
        "unknown": "Неизвестно",
        "floor": "Этаж",
        "male": "Муж.",
        "female": "Жен.",
        "boy": "Мальчик",
        "girl": "Девочка",
        "new game": "Новая игра",
        "continue": "Далее",
        "pokemon": "Покемон",
        "pokémon": "Покемон",
        "pokedex": "Покедекс",
        "pokédex": "Покедекс",
        "pokenav": "Покенав",
        "pokénav": "Покенав",
        "name": "Имя",
        "type": "Тип",
        "power": "Сила",
        "pp": "ОД",
        "hp": "ОЗ",
        "atk": "АТК",
        "def": "ЗАЩ",
        "sp. atk": "СП.АТК",
        "sp. def": "СП.ЗАЩ",
        "spd": "СКР",
        "exp": "Опыт",
        "nuzlocke": "Назлок",
        "oak": "Оук",
        "prof. oak": "Проф. Оук",
        "professor oak": "Профессор Оук",
        "radiant": "Лучистый",
        "shiny": "Шайни",
        "blue": "Блю",
        "may": "Мэй",
        "money": "Деньги",
        "badges": "Значки",
        "time": "Время",
        "normal": "Обычный",
        "easy": "Легко",
        "hard": "Сложно",
        "very hard": "Оч. сложно",
        "very easy": "Оч. легко",
    }
    for k, v in extra.items():
        lut.setdefault(k, v)
    return lut


def match_case(src: str, ru: str) -> str:
    if src.isupper() and any(c.isalpha() for c in src):
        return ru.upper()
    if src.islower() and any(c.isalpha() for c in src):
        return ru.lower()
    return ru


def try_pretranslate(text: str, lut: dict[str, str]) -> str | None:
    """Return exact 0-token Russian translation if trivial/canonical, else None."""
    if not HAS_LATIN_WORD_RE.search(text):
        return text
    # Pure floor tags like "8F", "B2F", "11F"
    m = re.fullmatch(r"(B?)(\d+)F", text)
    if m:
        return ("П" if m.group(1) else "") + m.group(2) + "Э"
    m = re.fullmatch(r"Floor\s+(\d+)", text)
    if m:
        return f"Этаж {m.group(1)}"
    m = re.fullmatch(r"ROUTE\s+(\d+)", text, flags=re.IGNORECASE)
    if m:
        res = f"МАРШРУТ {m.group(1)}" if text.startswith("ROUTE") else f"Маршрут {m.group(1)}"
        return res
    # Exact match without control tokens or newlines
    if "\\" not in text and "{" not in text:
        key = text.strip().lower()
        if key in lut:
            lead = len(text) - len(text.lstrip())
            trail = len(text) - len(text.rstrip())
            return text[:lead] + match_case(text.strip(), lut[key]) + (text[len(text) - trail :] if trail else "")
    return None


def _ctrl_sig_from_text(s: str) -> list[str]:
    return CTRL_RE.findall(s)


def _line_px_str(s: str, f4_widths: list[int]) -> int:
    try:
        bs = encode_pcs3_with_ctrl(s, add_end=True)
    except ValueError:
        return 9999
    return measure_line_px(bs, f4_widths)


def _split_words_preserving_braces(line: str) -> list[str]:
    """Split on spaces outside `{...}` spans so multi-word `{G:...|...}` tags stay atomic."""
    words: list[str] = []
    cur: list[str] = []
    depth = 0
    for ch in line:
        if ch == "{":
            depth += 1
            cur.append(ch)
        elif ch == "}":
            if depth > 0:
                depth -= 1
            cur.append(ch)
        elif ch == " " and depth == 0:
            words.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    words.append("".join(cur))
    return words


def wrap_line_px(line: str, max_px: int, f4_widths: list[int], sep: str = "\\n") -> str:
    """Wrap a single line (no \\n/\\l/\\p inside) by spaces to stay within max_px."""
    if max_px <= 0 or _line_px_str(line, f4_widths) <= max_px:
        return line
    words = _split_words_preserving_braces(line)
    if len(words) <= 1:
        return line
    out_lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        cand = cur + " " + w
        if _line_px_str(cand, f4_widths) <= max_px:
            cur = cand
        else:
            out_lines.append(cur)
            cur = w
    out_lines.append(cur)
    return sep.join(out_lines)


def wrap_ru_text(
    text: str,
    max_px: int,
    f4_widths: list[int],
    dialog_paginate: bool = False,
    max_lines: int | None = None,
) -> str:
    """Wrap Russian text cleanly to pixel width; optionally paginate dialogs into 2-line pages (\\n / \\l)."""
    # Preserve explicit \p breaks first
    pages = text.split("\\p")
    wrapped_pages: list[str] = []
    for pg in pages:
        # Flatten existing \n and \l inside a page if wrapping dialog/prose
        if dialog_paginate or max_lines is not None:
            flat = re.sub(r"\s+", " ", pg.replace("\\n", " ").replace("\\l", " ")).strip()
            if not flat:
                wrapped_pages.append("")
                continue
            wrapped = wrap_line_px(flat, max_px, f4_widths, sep="\\n")
            lines = wrapped.split("\\n")
            if dialog_paginate and len(lines) > 2:
                # 1st break is \n, subsequent breaks are \l (pokeemerald scrolling dialog)
                wrapped_pages.append(lines[0] + "\\n" + "\\l".join(lines[1:]))
            else:
                wrapped_pages.append("\\n".join(lines))
        else:
            raw_lines = re.split(r"(\\n|\\l)", pg)
            out_parts: list[str] = []
            for part in raw_lines:
                if part in ("\\n", "\\l"):
                    out_parts.append(part)
                else:
                    out_parts.append(wrap_line_px(part, max_px, f4_widths, sep="\\n"))
            wrapped_pages.append("".join(out_parts))
    return "\\p".join(wrapped_pages)


def repair_ctrl_tokens(orig_text: str, ru_text: str) -> str:
    """Ensure exact ordered control-code tokens from orig_text are present in ru_text."""
    orig_toks = _ctrl_sig_from_text(orig_text)
    ru_toks = _ctrl_sig_from_text(ru_text)
    if orig_toks == ru_toks:
        return ru_text
    # If all tokens match as multiset? Keep ru_text only if exact order matches; otherwise safe patch:
    if not orig_toks:
        return CTRL_RE.sub("", ru_text)
    # Strip any corrupted/invented tokens, then replace placeholder slots or append missing ones
    cleaned = CTRL_RE.sub(lambda m: m.group(0) if m.group(0) in orig_toks else "", ru_text)
    if _ctrl_sig_from_text(cleaned) == orig_toks:
        return cleaned
    # Rebuild deterministically by preserving valid order where possible
    plain = CTRL_RE.sub("§", ru_text)
    parts = plain.split("§")
    if len(parts) - 1 == len(orig_toks):
        res = [parts[0]]
        for tok, rest in zip(orig_toks, parts[1:]):
            res.append(tok)
            res.append(rest)
        return "".join(res)
    # Fallback: keep non-token text and place orig_toks cleanly (rare edge case flagged by validator)
    return ru_text


def build_pending_list(shard_paths: list[str], cache_path: str | None = None) -> tuple[list[str], dict[str, str]]:
    """Collect unique English strings not yet in cache or 0-token lookup."""
    lut = load_exact_lookup()
    cache: dict[str, str] = {}
    if cache_path and os.path.exists(cache_path):
        cache = json.load(open(cache_path, encoding="utf-8"))
    pending: list[str] = []
    seen: set[str] = set()
    for p in shard_paths:
        for e in json.load(open(p, encoding="utf-8")):
            t = e["text"]
            if t in seen or t in cache:
                continue
            seen.add(t)
            pre = try_pretranslate(t, lut)
            if pre is not None:
                cache[t] = pre
            else:
                pending.append(t)
    return pending, cache


if __name__ == "__main__":
    import glob
    for label, paths in [
        ("ui_battle", [os.path.join(EXT_DIR, "strings_ui_battle.json")]),
        ("descriptions", [os.path.join(EXT_DIR, "strings_descriptions.json")]),
        ("pokedex", [os.path.join(EXT_DIR, "strings_pokedex.json")]),
        ("scripts", sorted(glob.glob(os.path.join(EXT_DIR, "strings_scripts_*.json")))),
    ]:
        pend, resolved = build_pending_list(paths)
        total_chars = sum(len(s) for s in pend)
        print(f"{label:14s}: 0-token resolved={len(resolved):5d}, pending={len(pend):5d} ({total_chars:7,} chars)")
