#!/usr/bin/env python3
"""
Convert raw unique-string translation caches (`translations/cache/*_map.json`)
into final validated shard JSON files (`translations/strings_*_ru.json`), applying:
1. Common Russian typo/terminology normalization (Poképedia consistency).
2. Safe 1-byte Russian PCS3 character normalization (`sanitize_ru_text`).
3. Control-code signature verification (`extract_ctrl_sig` parity).
4. Pixel-aware Russian line wrapping (`F4_NORM_DLG` width table, 2-line dialog pagination for scripts).
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from tools.extract_rom_strings import extract_ctrl_sig
from tools.translate_helpers import (
    CTRL_RE,
    EXT_DIR,
    TRANS_DIR,
    load_f4_widths,
    repair_ctrl_tokens,
    sanitize_ru_text,
    wrap_ru_text,
)
from tools.validate_translations import encode_pcs3_with_ctrl, measure_line_px

TYPO_FIXES = [
    (r"\bИЗЧЕЗНУТЬ\b", "ИСЧЕЗНУТЬ"),
    (r"\bизчезнуть\b", "исчезнуть"),
    (r"\bВОЗЖИВЛЕНИЕ\b", "ОЖИВЛЕНИЕ"),
    (r"\bвозживление\b", "оживление"),
    (r"\bКислотный на вкус\b", "Кислый на вкус"),
    (r"\bкислотный на вкус\b", "кислый на вкус"),
    (r"\bПОКЭМОН", "ПОКЕМОН"),
    (r"\bПокэмон", "Покемон"),
    (r"\bпокэмон", "покемон"),
    (r"ПОКéМОН", "ПОКЕМОН"),
    (r"Покéмон", "Покемон"),
    (r"покéмон", "покемон"),
    (r"ПОКEМОН", "ПОКЕМОН"),
    (r"\bПОКЭБОЛ", "ПОКЕБОЛ"),
    (r"\bПокэбол", "Покебол"),
    (r"\bпокэбол", "покебол"),
    (r"\bПОКЭДЕКС", "ПОКЕДЕКС"),
    (r"\bПокэдекс", "Покедекс"),
    (r"\bпокэдекс", "покедекс"),
    (r"\bСЭЙВ\b", "СОХР."),
    (r"\bэволюционный камень\b", "камень эволюции"),
    (r"\bЭволюционный камень\b", "Камень эволюции"),
    (r"\bЭВОЛЮЦИОННЫЙ КАМЕНЬ\b", "КАМЕНЬ ЭВОЛЮЦИИ"),
]

# Extra safe substitutions for rare Latin/Unicode characters flash_lite occasionally emits
EXTRA_CHAR_SUBS = {
    "а́": "а", "е́": "е", "и́": "и", "о́": "о", "у́": "у", "ы́": "ы", "э́": "э", "ю́": "ю", "я́": "я",
    "і": "и", "І": "И", "ї": "и", "Ї": "И", "є": "е", "Є": "Е", "ґ": "г", "Ґ": "Г",
    "ў": "у", "Ў": "У", "ё": "ё", "Ё": "Ё",
    "ß": "ss", "ẞ": "SS",
    "「": "“", "」": "”", "『": "“", "』": "”",
    "、": ",", "。": ".", "！": "!", "？": "?", "：": ":", "；": ";",
    "（": "(", "）": ")", "～": "-", "〜": "-", "　": " ",
    "★": "×", "☆": "×", "♪": " ", "♫": " ", "♥": " ", "♡": " ", "♦": " ", "♣": " ", "♠": " ",
    "→": "-", "←": "-", "↑": "^", "↓": " ", "▶": "-", "▸": "-",
    "℃": " C", "°": " ", "′": "'", "″": "”", "½": "1/2", "¼": "1/4", "×": "×", "÷": "/",
    "€": "¥", "£": "¥", "¢": " ",
    "\u0301": "", "\u0300": "", "\u0308": "", "\u0302": "",
}


def normalize_ru(text: str) -> str:
    # Fix rare Cyrillic escape typos emitted by LLM (e.g. \п -> \p, \н -> \n, \л -> \l, \np -> \p)
    text = (
        text.replace("\\п", "\\p")
        .replace("\\н", "\\n")
        .replace("\\л", "\\l")
        .replace("\\np", "\\p")
        .replace("\\nl", "\\l")
    )
    # Fix rare dropped backslash before Cyrillic п/н between punctuation and uppercase letter (e.g. "?!нНу", "!пБрось")
    text = re.sub(r"([.!?…])н([А-ЯЁ])", r"\1\\n\2", text)
    text = re.sub(r"([.!?…])п([А-ЯЁ])", r"\1\\p\2", text)
    s = sanitize_ru_text(text)
    for k, v in EXTRA_CHAR_SUBS.items():
        if k in s:
            s = s.replace(k, v)
    # Fix rare unescaped quotes/brackets left outside control tokens
    parts = CTRL_RE.split(s)
    toks = CTRL_RE.findall(s)
    out = []
    for idx, p in enumerate(parts):
        for pat, rep in TYPO_FIXES:
            p = re.sub(pat, rep, p)
        # Drop any remaining unsupported non-PCS3 symbol safely
        buf = []
        i = 0
        while i < len(p):
            ch = p[i]
            if ch == "\\" and i + 1 < len(p) and p[i + 1] in ("n", "l", "p"):
                buf.append(p[i : i + 2])
                i += 2
                continue
            try:
                encode_pcs3_with_ctrl(ch, add_end=False)
                buf.append(ch)
            except ValueError:
                buf.append(" ")
            i += 1
        s_clean = "".join(buf)
        s_clean = re.sub(r" {2,}", " ", s_clean) if "   " not in text else s_clean
        out.append(s_clean)
        if idx < len(toks):
            out.append(toks[idx])
    return "".join(out)


def finalize_group(
    group_name: str,
    extracted_paths: list[str],
    cache_path: str,
    out_paths: list[str],
    f4_widths: list[int],
    dialog_paginate: bool = False,
    wrap_lines: bool = True,
    max_lines: int | None = None,
) -> dict[str, int]:
    cache = json.load(open(cache_path, encoding="utf-8"))
    missing = 0
    ctrl_fixed = 0
    ctrl_mismatch = 0
    wrapped_cnt = 0
    total = 0

    for ep, op in zip(extracted_paths, out_paths):
        entries = json.load(open(ep, encoding="utf-8"))
        out_entries = []
        for e in entries:
            total += 1
            orig_text = e["text"]
            ru_raw = cache.get(orig_text)
            if ru_raw is None:
                missing += 1
                continue
            ru = normalize_ru(ru_raw)
            # Check/repair control tokens
            orig_sig = [tuple(x) for x in e["ctrl_sig"]]
            orig_raw = bytes.fromhex(e["raw_hex"])
            ru_toks_before = CTRL_RE.findall(ru)
            ru_repaired = repair_ctrl_tokens(orig_text, ru)
            if ru_repaired != ru:
                ctrl_fixed += 1
                ru = ru_repaired

            # Wrap only if no inline positioning FC:11/12/13 codes inside
            has_pos_ctrl = "{FC:11" in orig_text or "{FC:12" in orig_text or "{FC:13" in orig_text
            if wrap_lines and not has_pos_ctrl and int(e["max_line_px"]) >= 64:
                bs_before = encode_pcs3_with_ctrl(ru, add_end=True)
                if measure_line_px(bs_before, f4_widths) > int(e["max_line_px"]):
                    ru_w = wrap_ru_text(
                        ru,
                        int(e["max_line_px"]),
                        f4_widths,
                        dialog_paginate=dialog_paginate,
                        max_lines=max_lines,
                    )
                    if ru_w != ru:
                        ru = ru_w
                        wrapped_cnt += 1

            # Validate final ctrl_sig
            ru_bytes = encode_pcs3_with_ctrl(ru, add_end=True)
            ru_sig = extract_ctrl_sig(ru_bytes)
            if ru_sig != orig_sig:
                # Try restoring exact tokens from orig_raw as last resort
                ctrl_mismatch += 1
                if not ru_sig and orig_sig:
                    ru = ru + "".join(CTRL_RE.findall(orig_text))
                    ru_bytes = encode_pcs3_with_ctrl(ru, add_end=True)
                    ru_sig = extract_ctrl_sig(ru_bytes)

            out_entries.append({
                "addr": e["addr"],
                "orig_len": e["orig_len"],
                "max_line_px": e["max_line_px"],
                "ctrl_sig": e["ctrl_sig"],
                "en": orig_text,
                "ru": ru,
            })

        with open(op, "w", encoding="utf-8") as f:
            json.dump(out_entries, f, ensure_ascii=False, indent=1)

    return {
        "group": group_name,
        "total": total,
        "missing": missing,
        "ctrl_fixed": ctrl_fixed,
        "ctrl_mismatch": ctrl_mismatch,
        "wrapped": wrapped_cnt,
    }


def main() -> None:
    f4 = load_f4_widths()
    targets = sys.argv[1:] if len(sys.argv) > 1 else ["ui_battle", "descriptions", "pokedex", "scripts"]
    if "ui_battle" in targets:
        r = finalize_group(
            "ui_battle",
            [os.path.join(EXT_DIR, "strings_ui_battle.json")],
            os.path.join(TRANS_DIR, "cache/ui_battle_map.json"),
            [os.path.join(TRANS_DIR, "strings_ui_battle_ru.json")],
            f4,
            dialog_paginate=False,
            wrap_lines=False,
        )
        print(json.dumps(r, ensure_ascii=False))
    if "descriptions" in targets:
        r = finalize_group(
            "descriptions",
            [os.path.join(EXT_DIR, "strings_descriptions.json")],
            os.path.join(TRANS_DIR, "cache/descriptions_map.json"),
            [os.path.join(TRANS_DIR, "strings_descriptions_ru.json")],
            f4,
            dialog_paginate=False,
            wrap_lines=True,
            max_lines=3,
        )
        print(json.dumps(r, ensure_ascii=False))
    if "pokedex" in targets:
        r = finalize_group(
            "pokedex",
            [os.path.join(EXT_DIR, "strings_pokedex.json")],
            os.path.join(TRANS_DIR, "cache/pokedex_map.json"),
            [os.path.join(TRANS_DIR, "strings_pokedex_ru.json")],
            f4,
            dialog_paginate=False,
            wrap_lines=True,
            max_lines=4,
        )
        print(json.dumps(r, ensure_ascii=False))
    if "scripts" in targets:
        eps = sorted(glob.glob(os.path.join(EXT_DIR, "strings_scripts_*.json")))
        ops = [os.path.join(TRANS_DIR, os.path.basename(p).replace(".json", "_ru.json")) for p in eps]
        r = finalize_group(
            "scripts",
            eps,
            os.path.join(TRANS_DIR, "cache/scripts_map.json"),
            ops,
            f4,
            dialog_paginate=True,
            wrap_lines=True,
        )
        print(json.dumps(r, ensure_ascii=False))


if __name__ == "__main__":
    main()
