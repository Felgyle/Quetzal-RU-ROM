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
from tools.rom_anchors import DIALOG_MAX_PX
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

# Verified non-text binary / AnimCmd / OAM / tilemap false positives extracted into strings_ui_battle.json.
# Shared single source of truth imported by build_quetzal_ru_rom.py, test_translation_cleanup.py, and test_e2e_rom_audit.py.
BINARY_SKIP_ADDRS: frozenset[int] = frozenset({
    0x04D4298,
    0x04E2934,
    0x0579F88,
    0x05C7198,
    0x05CDFC0,
    0x05DC17C,
    0x05DC1DC,
    0x05DD1B0,
    0x05DD1B8,
    0x1127A32,
    0x112AC9C,
    0x1183044,
    0x11830C4,
    0x1183144,
    0x1190917,
    0x1190937,
    0x11CEB4C,
    0x11D4B68,
    0x1213F10,
    0x1214010,
    0x1218808,
    0x1218818,
    0x121889C,
    0x1218DEC,
    0x1219F80,
    0x123B152,
    0x12663B8,
    0x127E77C,
    0x127EEC4,
    0x12F7058,
    0x197DB9C,
    0x198D2DC,
    0x198D334,
    0x198D33C,
    0x198D344,
    0x198D34C,
    0x19A3858,
})

SOUND_ID_RE = re.compile(
    r"^(?:MUS|SE|PH|DP|HG|PL|BW|RG|B2W2|XY|ORAS|SM|USUM|SWSH|BDSP|LA|SV|FRLG|EM|RS|GS|C|RBY)[-_][A-Z0-9_-]+$"
)


def is_skip_ui_entry(addr: int, en_text: str) -> bool:
    """Return True if an extracted ui_battle entry is binary/AnimCmd data or an internal sound/music ID."""
    return (addr in BINARY_SKIP_ADDRS) or bool(SOUND_ID_RE.match(en_text))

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
    "→": "{RAW:7C}", "←": "{RAW:7B}", "↑": "{RAW:79}", "↓": "{RAW:7A}", "▶": "{RAW:EF}", "▸": "{RAW:EF}",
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
            target_px = min(int(e["max_line_px"]), DIALOG_MAX_PX["dialog_box_safe"])
            if wrap_lines and not has_pos_ctrl and target_px >= 64:
                bs_before = encode_pcs3_with_ctrl(ru, add_end=True)
                if measure_line_px(bs_before, f4_widths) > target_px:
                    ru_w = wrap_ru_text(
                        ru,
                        target_px,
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


# ==============================================================================
# Task 6: Deterministic Full Translation Cleanup Pipeline (26,300 shard strings)
# ==============================================================================

MANUAL_ADDR_OVERRIDES: dict[str, str] = {
    # --- 7 LLM commentary leaks ---
    "0x03104E4": "Мэй: Ох…\\p… … … … … … … …\\n… … … … … … … …\\pДа я просто шучу!\\nВсё в порядке!\\pТаковы правила!\\n{FD:01}{FD:05}!\\pЧестно говоря, поздравляю!",
    "0x031CB7F": "Эй! Я помню твоё лицо!\\pЕсли ты здесь, значит, ты снова хочешь нам помешать!\\pНеужели ты и вправду думаешь, что сможешь одолеть команду Аква?\\pТы опоздал примерно на триллион лет!\\pТебе в самый раз к таким, как команда Магма!\\pКстати о команде Магма, я слышал, их видели возле Моссдипа.\\pЭта шайка громил точно не смотрится у моря!",
    "0x031DD6D": "Макси: {FD:01}, давай же, тебе тоже нужно убираться отсюда!",
    "0x034D811": "Вы выбрали куклу Мяута.\\nЭто верно?",
    "0x03CE088": "Лидера зала Морти сейчас нет на месте.\\nВы найдёте его в Сгоревшей башне.",
    "0x03E91A2": "Добро пожаловать в Лигу покемонов, {FD:01}.\\pПозволь представиться. Я Уилл.\\pЯ тренировался по всему миру, благодаря чему мои психические покемоны стали очень сильны.\\pИ вот наконец меня приняли в Элитную четвёрку.\\pЯ могу становиться только лучше! Проигрыш недопустим!",
    "0x03FD4A4": "Вы выбрали куклу Мяута.\\nЭто верно?",

    # --- Known typos ---
    "0x0307402": "Бряк!\\pВыпала банка {FD:02}.",
    "0x0307423": "Бряк!\\pУдача! Выпала ещё одна банка {FD:02}!",
    "0x0310251": "Проф. Бирч: Видишь? Что я тебе говорил, {FD:06}?\\pРазве я не говорил, что не стоит беспокоиться о {FD:01}{FD:05}?\\p… … … … … … … …\\n{FD:01}{FD:05}, ты наконец сделал это.\\pКогда я услышал, что ты одолел собственного отца в зале Петалбурга, я подумал, что у тебя, пожалуй, есть шанс…\\pНо подумать только, что ты и вправду стал Чемпионом!\\pАх да!\\pЧто стало с твоим Покедексом? Ну-ка, дай взглянуть.",
    "0x035F460": "Ой, привет! Это…\\nЭто же осколок! Я как раз их ищу!\\pЭй, дружище, обменяй его со мной! Я дам тебе кое-что хорошее!",
    "0x035F5DF": "{FC:13:0A}Нужный предмет{FC:13:7C}На обмен\\n{FC:13:0F}Красный осколок{FC:13:59}{RAW:7B}{RAW:7C}{FC:13:7B}Огненный камень{FC:13:C8}\\p{FC:13:0A}Нужный предмет{FC:13:7C}На обмен\\n{FC:13:06}Жёлтый осколок{FC:13:59}{RAW:7B}{RAW:7C}{FC:13:73}Громовой камень{FC:13:C8}\\p{FC:13:0A}Нужный предмет{FC:13:7C}На обмен\\n{FC:13:0C}Синий осколок{FC:13:59}{RAW:7B}{RAW:7C}{FC:13:79}Водный камень{FC:13:C8}\\p{FC:13:0A}Нужный предмет{FC:13:7C}На обмен\\n{FC:13:08}Зелёный осколок{FC:13:59}{RAW:7B}{RAW:7C}{FC:13:7B}Лиственный камень",
    "0x03985C5": "Ой, ура!\\nОн безумно рад!\\pДумаю, у {CASE:gen}{FD:02} заметно\\nулучшилось качество {FD:03}!\\pОгромное спасибо!",
    "0x125F0E4": "У {CASE:gen}{FD:0F} ({FD:00}) закончились\\nвсе ОД из-за Обиды!",
    "0x197FBDF": "Одна поимка на маршрут! Потерявших\\nсознание покемонов нельзя использовать.",

    # --- Battle prefixes, legacy 's, Naming Screen, stat possessive templates ---
    "0x1260220": "{G6:Дикий|Дикая} ",
    "0x1260226": "{G6:Вражеский|Вражеская} ",
    "0x1264CEE": "{G6:Вражеский|Вражеская}",
    "0x126454D": "",
    "0x1288F9F": "Кличка {CASE:gen}{FD:02}?",
    "0x125F7BB": "У {CASE:gen}{FD:0F} {FD:00}\\n{FD:01}",
    "0x125F7C6": "У {CASE:gen}{FD:10} {FD:00}\\n{FD:01}",
    "0x125F7D1": "С помощью {FD:16} {FD:00}\\n{CASE:gen}{FD:13} {FD:01}",
    "0x125F7EB": "У {CASE:gen}{FD:0F} {FD:00}\\n{FD:01}",
    "0x125F7F6": "У {CASE:gen}{FD:10} {FD:00}\\n{FD:01}",

    # --- Battle Menu, DexNav Banner, EXP vs PP (Опыт/ОПЫТ vs ОД) ---
    "0x12643F0": "БОЙ{FC:13:38}СУМКА\\nПОКЕМОН{FC:13:38}ПОБЕГ",
    "0x1978B74": "ДЛЯ РЕГИСТРАЦИИ!",
    "0x054340B": "ОД",
    "0x05438F5": "Восстановить ОД",
    "0x125FDA9": "У этого приёма\\nне осталось ОД!\\p",
    "0x125FDCC": "Но у приёма не осталось\\nникаких ОД!",
    "0x12607C4": "У {CASE:gen}{FD:13} {FD:16}\\nвосполняет ОД {CASE:gen}{FD:00}!",
    "0x1262EE0": "У {FD:00}\\nвосстановлены ОД!",
    "0x1263073": "Остальная команда получила опыт\\nблагодаря {FD:16}!\\p",
    "0x1264425": "ОД ",
    "0x1283A17": "ОД восстановлены.{FC:09}",
    "0x1283D4F": "Увеличить ОД какого приёма?",
    "0x12859B1": "ПЛЮС ОД{FC:13:63}{FC:06:00}3 000",
    "0x1289F58": "ОД/",
    "0x128A3FC": "ОПЫТ ЗА ПОБЕДУ: ",
    "0x198DA4F": "ОД",
    "0x19A39A8": "ПЛЮС ОД     3000",

    # --- Start Menu & UI Menu ALL-CAPS consistency ---
    "0x1288B7B": "ПОКЕДЕКС",
    "0x1288B83": "ПОКЕМОН",
    "0x1288B8B": "ПРОЧЕЕ",
    "0x1288B90": "СУМКА",
    "0x1288B94": "ПОКЕНАВ",
    "0x1288B9F": "МПЛЕЕР",
    "0x1288BA7": "СОХРАНИТЬ",
    "0x1288BAC": "ОПЦИИ",
    "0x1288BB3": "ВЫХОД",
    "0x1288BB8": "ОТСТУПИТЬ",
    "0x1288BBF": "ОТДЫХ",
    "0x1288BC4": "ДЕКСНАВ",
    "0x1115D16": "КВЕСТЫ",
    "0x12854A1": "ПОКЕДЕКС",
    "0x12854A9": "ПОКЕМОН",
    "0x12854B5": "ПОКЕНАВ",
    "0x121F6FE": "ПОКЕНАВ",
    "0x121F706": "ПОКЕМОН",
    "0x121F712": "ПОКЕДЕКС",
    "0x1281E54": "ПОКЕМОН",
    "0x1287310": "ПОКЕДЕКС",
    "0x1288187": "ПОКЕДЕКС",
    "0x1288E59": "ПОКЕМОН",
    "0x1289200": "ПОКЕДЕКС",
    "0x1981CD7": "ПОКЕМОН",
    "0x1981CC3": "НАЗЛОК",
    "0x19ACC84": "НАЗЛОК",
    "0x197F01E": "РАНДОМИЗАТОР",

    # --- Setup Menu left-column labels (<= 96px so zero collision with x=104 values) ---
    "0x197F029": "СТАРТЕРЫ",
    "0x197F039": "ЧИСЛО СТАРТ.",
    "0x197F04B": "ДИКИЕ ПОКЕМОНЫ",
    "0x197F060": "СТАТИЧНЫЕ",
    "0x197F12C": "НАЗЛОК",
    "0x197F13B": "ДУБЛИКАТЫ",
    "0x197F148": "ПРАВИЛО ШАЙНИ",
    "0x197F155": "ПРАВ. СИЯЮЩИХ",
    "0x197F164": "НА КАРТЕ",
    "0x197F179": "КЛИЧКИ",
    "0x197F20E": "ТОЛЬКО СИЯЮЩ.",
    "0x197F2C6": "ДВОЙНЫЕ ДИКИЕ",
    "0x197F2D7": "ШАНС ШАЙНИ",
    "0x197F2E2": "ШАНС СИЯЮЩИХ",
    "0x197F33E": "БЕСПЛ. СВОДКА",
    "0x197F34B": "БЕСПЛ. ТЬЮТОРЫ",
    "0x197F357": "ДОП. МАГАЗИН",
    "0x197F393": "ОБЩИЙ ОПЫТ",
    "0x197F39D": "МНОЖ. ОПЫТА",
    "0x197F3B5": "ВОЗВР. ПРЕДМ.",
    "0x197F407": "МЕГА",
    "0x197F415": "ДИНАМАКС",

    # --- Setup Menu option choices (2-choice sum <= 90px, 3-choice sum <= 86px inside x=104..198) ---
    "0x198232F": "СЛУЧ.",
    "0x198233C": "НОРМ",
    "0x1982343": "СЛОЖН",
    "0x1982352": "БОКС",
    "0x1982356": "ОТПУСК",
    "0x198236D": "НОРМ",
    "0x1982374": "СЛОЖН",
    "0x1982383": "ДАРОМ",
    "0x1982388": "АВТО",
    "0x198238D": "БАЗА",
    "0x19823AC": "НОРМ",
    "0x19823B3": "СЛОЖН",
    "0x19823C2": "НОРМ",
    "0x19823EC": "ОРИГ.",
    "0x19823F5": "ПЕРМА",
    "0x19823FB": "ВЫКЛ",
    "0x1982408": "СТАНД.",
    "0x1982411": "СЛУЧ.",
    "0x1982418": "ФИКС",
    "0x198241C": "РАЗН.",
    "0x1982421": "ОЧ. НИЗК.",
    "0x198242A": "НИЗК.",
    "0x198242E": "НОРМ",
    "0x1982435": "ВЫС.",
    "0x198243A": "ОЧ. ВЫС.",
    "0x198244B": "СКРЫТ.",
    "0x1982452": "ВИДНО",

    # --- Special non-verb gender hedges ---
    "0x04CDC70": "Другие тренеры ещё не\\nготовы.\\p",
    "0x1260D95": "{FD:0F} {G0:стал проворным|стала проворной}!",
    "0x1262687": "Первобытная реверсия {CASE:gen}{FD:0F}!\\n{G0:Он вернулся|Она вернулась} в первобытную форму!",
    "0x12829C2": "{FD:02}:\\nвыбрано.",
    "0x1285833": " раз",
    "0x1287CBC": " раз",
    "0x128833C": " раз",
    "0x037DA8C": "Что такое?! Ты… Ты…\\p{FD:03}\\n{FD:02} раз?!\\pЭто поистине грандиозно!\\nРождается новая легенда!",

    # --- 23 subject-start possessive battle templates (natural Russian + exact ctrl_sig) ---
    "0x125E0D6": "У {CASE:gen}{FD:13} {FD:1A}\\nусыпляет {FD:11}!",
    "0x125E255": "У {CASE:gen}{FD:13} {FD:1A}\\nзамораживает {FD:11}!",
    "0x125E2F3": "У {CASE:gen}{FD:0F} {FD:14}\\nисцеляет обморожение!",
    "0x125EBA8": "У {CASE:gen}{FD:0F} закончился\\nЭнкор!",
    "0x125F378": "У {CASE:gen}{FD:13} {FD:1A}\\nвызывает дождь!",
    "0x125F38E": "У {CASE:gen}{FD:13} {FD:1A}\\nповышает Скорость!",
    "0x125F4F8": "У {CASE:gen}{FD:13} {FD:1A}\\nзащищает от снижения статов!",
    "0x125F59F": "У {CASE:gen}{FD:13} {FD:1A}\\nподнимает песчаную бурю!",
    "0x125F5BF": "У {CASE:gen}{FD:13} {FD:1A}\\nусиливает лучи солнца!",
    "0x125F6DB": "У {CASE:gen}{FD:13} {FD:1A}\\nсводит атаку на нет!",
    "0x12606AD": "У {CASE:gen}{FD:13} {FD:16}\\nисцеляет паралич!",
    "0x12606C6": "У {CASE:gen}{FD:13} {FD:16}\\nисцеляет отравление!",
    "0x12606DC": "У {CASE:gen}{FD:13} {FD:16}\\nисцеляет ожог!",
    "0x12606F5": "У {CASE:gen}{FD:13} {FD:16}\\nисцеляет обморожение!",
    "0x1260713": "У {CASE:gen}{FD:13} {FD:16}\\nснимает заморозку!",
    "0x1260729": "У {CASE:gen}{FD:13} {FD:16}\\nпробуждает ото сна!",
    "0x1260749": "У {CASE:gen}{FD:13} {FD:16}\\nснимает замешательство!",
    "0x126078C": "У {CASE:gen}{FD:13} {FD:16}\\nснимает проблемы статуса!",
    "0x12607AB": "У {CASE:gen}{FD:13} {FD:16}\\nвосстанавливает здоровье!",
    "0x12607DE": "У {CASE:gen}{FD:13} {FD:16}\\nвосстанавливает статус!",
    "0x12607FB": "У {CASE:gen}{FD:13} {FD:16}\\nнемного восполняет ОЗ!",
    "0x1261E80": "У {CASE:gen}{FD:13} перехвачена\\nспособность {FD:1A}!",

    # --- Second trainer table overlaps (must match tables_ru.json Title Case, 1-byte PCS3) ---
    "0x1997043": "Билл",
    "0x1997843": "Кэлвин",

    # --- Native PCS3 arrow glyphs preserved via {RAW:XX} ---
    "0x1282726": "{RAW:EF}",
    "0x1282964": "{RAW:EF}",
    "0x1288950": "{RAW:EF}",
    "0x12BFD2B": "{RAW:79}",
    "0x12BFD2D": "{RAW:7A}",
    "0x12C0FF0": "{RAW:EF}",
    "0x128B24D": "{FC:01:06}{FC:03:07}{RAW:85}1%",
    "0x1978BE6": "{RAW:7B}",
    "0x1978BE8": "{RAW:7C}",
    "0x1978BEA": "{RAW:79}",
    "0x1978BEC": "{RAW:7A}",
    "0x19AACE6": "{RAW:7B}",
    "0x19AACE8": "{RAW:7C}",
    "0x197985A": "{RAW:7B}+1{RAW:7C}        ",
    "0x1979867": "{RAW:7B}+10{RAW:7C}       ",
    "0x1979874": "{RAW:7B}+100{RAW:7C}      ",
    "0x1979881": "{RAW:7B}+1000{RAW:7C}     ",
    "0x197988E": "{RAW:7B}+10000{RAW:7C}    ",
    "0x197989B": "{RAW:7B}+100000{RAW:7C}   ",
    "0x19798A8": "{RAW:7B}+1000000{RAW:7C}  ",
    "0x19798B5": "{RAW:7B}+10000000{RAW:7C} ",
    "0x03FC99E": "{RAW:79} Вход на Холм тренеров\\p“Покорите вершины, горячие тренеры!”\\p{RAW:7C} Боевые шатры.",
    "0x033FD90": "Выход на этом этаже\\nв направлении {RAW:7A}.",
    "0x033FDBE": "Выход находится\\nв сторону {RAW:79}.",
    "0x033FDDB": "Выход находится\\nв сторону {RAW:7B}.",
    "0x033FDF8": "Выход находится\\nв сторону {RAW:7C}.",
    "0x033FE15": "Выход находится\\nв сторону {RAW:7A}.",
    "0x033FE32": "На этом этаже выход где-то\\nв направлении {RAW:79}.",
    "0x033FE6B": "На этом этаже выход где-то\\nв направлении {RAW:7B}.",
    "0x033FEA4": "На этом этаже выход где-то\\nв направлении {RAW:7C}.",
    "0x033FEDD": "На этом этаже выход где-то\\nв направлении {RAW:7A}.",
    "0x033FF16": "Выход?\\nОн в сторону {RAW:79}.",
    "0x033FF31": "Выход?\\nОн в сторону {RAW:7B}.",
    "0x033FF4C": "Выход?\\nОн в сторону {RAW:7C}.",
    "0x033FF67": "Выход?\\nОн в сторону {RAW:7A}.",
    "0x033FF82": "Выход оказался\\nв направлении {RAW:79}.",
    "0x033FFAD": "Выход оказался\\nв направлении {RAW:7B}.",
    "0x033FFD8": "Выход оказался\\nв направлении {RAW:7C}.",
    "0x0340003": "Выход оказался\\nв направлении {RAW:7A}.",
}

# Exact feminine forms for irregular / vowel-drop gender-hedge words
_GENDER_IRREG: dict[str, tuple[str, str]] = {
    "нашёл(ла)": ("нашёл", "нашла"),
    "нашёл(-ла)": ("нашёл", "нашла"),
    "нашел(ла)": ("нашёл", "нашла"),
    "нашел(-ла)": ("нашёл", "нашла"),
    "нашел(-а)": ("нашёл", "нашла"),
    "нашёл(а)": ("нашёл", "нашла"),
    "смог(ла)": ("смог", "смогла"),
    "смог(-ла)": ("смог", "смогла"),
    "унес(ла)": ("унёс", "унесла"),
    "унес(-ла)": ("унёс", "унесла"),
    "перенёс(-ла)": ("перенёс", "перенесла"),
    "исчез(-ла)": ("исчез", "исчезла"),
    "подвергся(ась)": ("подвергся", "подверглась"),
    "обрёл(а)": ("обрёл", "обрела"),
    "приобрел(-а)": ("приобрёл", "приобрела"),
    "заточён(а)": ("заточён", "заточена"),
    "защищён(а)": ("защищён", "защищена"),
    "защищен(а)": ("защищён", "защищена"),
    "он(а)": ("он", "она"),
    "Он(а)": ("Он", "Она"),
    "Рад(-а)": ("Рад", "Рада"),
    "рад(а)": ("рад", "рада"),
    "рад(-а)": ("рад", "рада"),
    "теристаллизировался(-ась)": ("терасталлизировался", "терасталлизировалась"),
}

_GH_TOKEN_RE = re.compile(
    r"([А-Яа-яЁё-]+)\((?:-?(а|о|ы|и|я|ю|ла|лась|ась|ось|ся|ая|ое|ий|ой|ый))\)"
)

_FD_TO_GENDER_CTX: dict[str, int] = {
    "0E": 0, "0F": 0, "18": 0,
    "10": 1, "19": 1,
    "11": 2, "1B": 2,
    "13": 3, "16": 3, "1A": 3, "22": 3, "26": 3,
    "01": 4, "23": 4,
    "06": 5,
}


def _infer_gender_ctx(ru: str, match_start: int, shard_name: str) -> int:
    prefix = ru[:match_start]
    fds = re.findall(r"\{FD:([0-9A-F]{2})\}", prefix)
    for pid in reversed(fds):
        if pid in _FD_TO_GENDER_CTX:
            return _FD_TO_GENDER_CTX[pid]
    if shard_name != "ui_battle" or re.search(r"\b(?:Я|я|Рад|рад)\b", prefix) or prefix.strip() == "":
        if re.search(r"\bЯ\b|\bя\b", ru[: match_start + 10]) or re.match(r"^\s*Рад", ru):
            return 4
    return 6


def _expand_gender_hedges(ru: str, shard_name: str) -> str:
    def repl(m: re.Match[str]) -> str:
        full = m.group(0)
        stem, suf = m.group(1), m.group(2)
        ctx = _infer_gender_ctx(ru, m.start(), shard_name)
        if full in _GENDER_IRREG:
            male, fem = _GENDER_IRREG[full]
        elif suf in ("ась", "лась"):
            if stem.endswith("лся"):
                male, fem = stem, stem[:-2] + "ась"
            elif stem.endswith("ся"):
                male, fem = stem, stem[:-2] + "лась"
            else:
                male, fem = stem, stem + suf
        elif suf == "ла":
            if stem.endswith("л"):
                male, fem = stem, stem + "а"
            else:
                male, fem = stem, stem + "ла"
        elif suf == "а":
            male, fem = stem, stem + "а"
        elif suf == "ой":
            male = stem
            fem = (stem[:-2] + "ой") if stem.endswith(("ым", "им")) else (stem + "ой")
        else:
            male, fem = stem, stem + suf
        return f"{{G{ctx}:{male}|{fem}}}"

    return _GH_TOKEN_RE.sub(repl, ru)


_RADIANT_ENDINGS: dict[str, str] = {
    "ый": "ий", "ая": "ая", "ое": "ее", "ые": "ие",
    "ого": "его", "ой": "ей", "ому": "ему", "ым": "им",
    "ых": "их", "ыми": "ими", "ом": "ем", "ую": "ую",
    "ен": "щ", "на": "ща", "но": "ще", "ны": "щи",
}


def _sub_radiant(m: re.Match[str]) -> str:
    word = m.group(0)
    end_lo = m.group(1).lower()
    new_end = _RADIANT_ENDINGS.get(end_lo, end_lo)
    if word.isupper():
        return "СИЯЮЩ" + new_end.upper()
    if word[0].isupper():
        return "Сияющ" + new_end
    return "сияющ" + new_end


def _apply_canonical_terms(ru: str) -> str:
    # Split on escape/control tokens so \nОАК or \pНУЗЛОК boundaries are never masked by 'n'/'l'/'p'
    tok_re = re.compile(
        r"(\{(?:FC|FD|F7|F8|F9|RAW):[0-9A-Fa-f:]+\}|\{CASE:gen\}|\{G[0-6]?:[^|{}]*\|[^|{}]*\}|\\[nlp])"
    )
    parts = tok_re.split(ru)
    out: list[str] = []
    for p in parts:
        if not p or tok_re.fullmatch(p):
            out.append(p)
            continue
        # Oak: ОАК/ОАКА/OAK -> Оук/Оука
        p = re.sub(r"(?<![А-Яа-яЁё])ОАК([АУЕ]?)(?![А-Яа-яЁё])", lambda m: "Оук" + m.group(1).lower(), p)
        p = re.sub(r"(?<![А-Яа-яЁё])ОАКОМ(?![А-Яа-яЁё])", "Оуком", p)
        p = re.sub(r"(?<![А-Яа-яЁё])Оак([ауе]?|ом)(?![А-Яа-яЁё])", r"Оук\1", p)
        p = re.sub(r"(?<![А-Яа-яЁё])оак([ауе]?|ом)(?![А-Яа-яЁё])", r"Оук\1", p)
        p = re.sub(r"(?<![A-Za-z])(?:OAK|Oak)(?![A-Za-z])", "Оук", p)
        # Nuzlocke: Нузлок/НУЗЛОК -> Назлок/НАЗЛОК
        p = re.sub(
            r"(?<![А-Яа-яЁё])(НУЗЛОК|Нузлок|нузлок)([А-Яа-яЁё]*)",
            lambda m: (
                ("НАЗЛОК" + m.group(2).upper()) if m.group(1).isupper()
                else ("Назлок" + m.group(2).lower()) if m.group(1)[0].isupper()
                else ("назлок" + m.group(2).lower())
            ),
            p,
        )
        # May: БУРУН -> Мэй
        p = re.sub(r"(?<![А-Яа-яЁё])(?:БУРУН|Бурун|бурун)(?![А-Яа-яЁё])", "Мэй", p)
        # Radiant: ЛУЧЕЗАРН* -> СИЯЮЩ* / Сияющ* / сияющ*
        p = re.sub(r"(?i)(?<![А-Яа-яЁё])лучезарн([а-яё]+)", _sub_radiant, p)
        # Double-Л Poké Ball typo: ПОКЕБОЛЛ* -> покебол*
        p = re.sub(r"(?<![А-Яа-яЁё])ПОКЕБОЛЛ([А-ЯЁ]*)", lambda m: "ПОКЕБОЛ" + m.group(1), p)
        p = re.sub(r"(?<![А-Яа-яЁё])Покеболл([а-яё]*)", r"Покебол\1", p)
        p = re.sub(r"(?<![А-Яа-яЁё])покеболл([а-яё]*)", r"покебол\1", p)
        # Straggler "BLUE" & English laughs in dialogue
        p = re.sub(r"(?<![A-Za-z])BLUE(?![A-Za-z])", "Блю", p)
        p = re.sub(r"(?<![A-Za-z])Hahaha(?![A-Za-z])", "Ха-ха-ха", p)
        p = re.sub(r"(?<![A-Za-z])Haha(?![A-Za-z])", "Ха-ха", p)
        p = re.sub(r"(?<![A-Za-z])Hehe(?![A-Za-z])", "Хе-хе", p)
        p = re.sub(r"(?<![A-Za-z])Hoho(?![A-Za-z])", "Хо-хо", p)
        out.append(p)
    return "".join(out)


def _apply_possessive_case_gen(en: str, ru: str) -> str:
    """Attach {CASE:gen} strictly to the exact possessive {FD:xx} occurrence(s) matching en."""
    if "{CASE:gen}" in ru:
        return ru
    # Find each {FD:XX} in en and record which occurrences (0-based per pid) are followed by 's / ’s
    fd_all = list(re.finditer(r"\{FD:([0-9A-F]{2})\}", en))
    occ_counts: dict[str, int] = {}
    poss_targets: set[tuple[str, int]] = set()
    for m in fd_all:
        pid = m.group(1)
        idx = occ_counts.get(pid, 0)
        occ_counts[pid] = idx + 1
        after = en[m.end() : m.end() + 3]
        if re.match(r"['’]s\b", after):
            poss_targets.add((pid, idx))

    if not poss_targets:
        return ru

    ru_occ: dict[str, int] = {}
    out: list[str] = []
    pos = 0
    for m in re.finditer(r"\{FD:([0-9A-F]{2})\}", ru):
        pid = m.group(1)
        idx = ru_occ.get(pid, 0)
        ru_occ[pid] = idx + 1
        out.append(ru[pos : m.start()])
        if (pid, idx) in poss_targets:
            # Handle clunky "{FD:XX}: " colon pattern -> "У {CASE:gen}{FD:XX} "
            if ru[m.end() : m.end() + 2] == ": ":
                # Check if at sentence/string start -> "У ", else "у "
                prev_text = "".join(out)
                at_start = (prev_text.strip() == "") or bool(re.search(r"(?:[.!?…]|\\[nlp])\s*$", prev_text))
                out.append(("У " if at_start else "у ") + "{CASE:gen}" + m.group(0) + " ")
                pos = m.end() + 2
                continue
            out.append("{CASE:gen}" + m.group(0))
        else:
            out.append(m.group(0))
        pos = m.end()
    out.append(ru[pos:])
    return "".join(out)


# Acronyms preserved in ALL-CAPS inside Russian prose
_KEEP_UPPER_PROSE: frozenset[str] = frozenset({
    "ТМ", "СМ", "ОЗ", "ОД", "ПК", "ТВ", "ИВ", "ЕВ", "БП", "ДНК", "НЛО", "ОПЫТ", "ЗС",
    "АТК", "ЗАЩ", "СКР", "ОК", "ЛВ", "УР", "КГ", "М", "С", "Ю", "З", "В", "НО",
    "SELECT", "START", "RKS", "DNA", "HP", "TM", "HM", "PC", "TV", "VS", "OK", "ID", "IQ", "BP",
})

# Proper nouns capitalized when downcasing ALL-CAPS prose words
_PROPER_NOUN_STEMS: tuple[str, ...] = (
    "ОУК", "БЛЮ", "МЭЙ", "БИЛЛ", "БРЕНДАН", "УОЛЛИ", "ДЖОВАННИ", "СТИВЕН", "СКОТТ", "ДЭЙЗ",
    "БИРЧ", "БРИНИ", "СТЕРН", "КЛОД", "МАКСИ", "АРЧИ", "МОРТИ", "УИЛЛ", "НОРМАН",
    "РОКСАН", "БРОЛИ", "УОТТСОН", "ФЛАННЕР", "ВИНОН", "ТЕЙТ", "ЛИЗ", "ХУАН", "УОЛЛЕС",
    "ЛАНС", "БРУНО", "КАРЕН", "КОГ", "АГАТ", "ЛОРЕЛЕ", "БРОК", "МИСТИ", "СЕРЖ",
    "ЭРИК", "САБРИН", "БЛЕЙН", "ФОЛКНЕР", "БАГСИ", "УИТНИ", "ЧАК", "ЖАСМИН", "ПРАЙС",
    "КЛЭР", "ДЖОТО", "КАНТО", "ХОЭНН", "СИННО", "ЮНОВ", "КАЛОС", "АЛОЛ", "ГАЛАР",
    "ПАЛДЕ", "АКВ", "МАГМ", "РАКЕТ", "ПОКЕДЕКС", "ПОКЕНАВ", "ДЕКСНАВ", "НАЗЛОК",
    "ГРОУДОН", "КИОГР", "РАЙКВАЗ", "ПИКАЧУ", "МЯУТ", "ЭЛМ", "РОУЭН", "МАМ", "ПАП",
    "ПЕТАЛБУРГ", "РАСТБОРО", "ДЬЮФОРД", "СЛЕЙТПОРТ", "МОВИЛ", "ВЕРДАНТУРФ",
    "ФАЛЛАРБОР", "ЛАВАРИДЖ", "ФОРТРИ", "ЛИЛИКОВ", "МОССДИП", "СОУТОПОЛИС",
    "ПАСИФИДЛОГ", "ЭВЕРГРАНД", "ЛИТТЛРУТ", "ОЛДЕЙЛ", "ПАЛЛЕТ", "ВИРИДИАН",
    "ПЬЮТЕР", "ЦЕРУЛИАН", "ВЕРМИЛИОН", "ЛАВЕНДЕР", "ЦЕЛАДОН", "ФУКСИЯ", "САФФРОН",
    "СИННАБАР", "ИНДИГО", "НЬЮБАРК", "ЧЕРРИГРОУВ", "ВАЙОЛЕТ", "АЗАЛЕЯ", "ГОЛДЕНРОД",
    "ЭКРУТИК", "ОЛИВИН", "СИАНВУД", "МАХОГАНИ", "БЛЭКТОРН",
)


def _normalize_prose_caps(ru: str) -> str:
    """Convert jarring ALL-CAPS Cyrillic words in NPC dialogue/Pokédex/descriptions to natural Russian casing."""
    # Split preserving tags & escape sequences
    token_re = re.compile(
        r"(\{(?:FC|FD|F7|F8|F9|RAW):[0-9A-Fa-f:]+\}|\{CASE:gen\}|\{G[0-6]?:[^|{}]*\|[^|{}]*\}|\\[nlp])"
    )
    parts = token_re.split(ru)
    out: list[str] = []
    at_sent_start = True
    for part in parts:
        if not part:
            continue
        if token_re.fullmatch(part):
            out.append(part)
            if part == "\\p":
                at_sent_start = True
            continue
        # Process word-by-word preserving exact punctuation/whitespace
        sub_out: list[str] = []
        pos = 0
        for m in re.finditer(r"[А-ЯЁ]{3,}", part):
            before = part[pos : m.start()]
            if before:
                sub_out.append(before)
                if re.search(r"[.!?…]\s*$", before) or re.search(r"[“‘]\s*$", before):
                    at_sent_start = True
                elif re.search(r"[А-Яа-яЁё0-9,;:]\s*$", before):
                    at_sent_start = False
            w = m.group(0)
            after_char = part[m.end() : m.end() + 1]
            # Speaker tag like "ПРОФ. ОУК:" or "МАМА:" or "МЭЙ:"
            is_speaker = (after_char == ":") and at_sent_start
            if w in _KEEP_UPPER_PROSE:
                sub_out.append(w)
            elif is_speaker or at_sent_start or any(w.startswith(st) for st in _PROPER_NOUN_STEMS):
                sub_out.append(w[0] + w[1:].lower())
            else:
                sub_out.append(w.lower())
            at_sent_start = False
            pos = m.end()
        tail = part[pos:]
        if tail:
            sub_out.append(tail)
            if re.search(r"[.!?…]\s*$", tail):
                at_sent_start = True
            elif re.search(r"[А-Яа-яЁё0-9]\s*$", tail):
                at_sent_start = False
        out.append("".join(sub_out))
    return "".join(out)


def _restore_spaces(en: str, ru: str) -> str:
    """Ensure single-space boundary parity and zero glued {FD:..} placeholders."""
    if not ru:
        return ru
    # Restore single leading/trailing space (ignore multi-space fixed-width tables)
    if en.startswith(" ") and not en.startswith("  ") and not ru.startswith(" "):
        ru = " " + ru
    if en.endswith(" ") and not en.endswith("  ") and not ru.endswith(" "):
        ru = ru + " "

    # Insert missing space adjacent to {FD:XX} (or {CASE:gen}{FD:XX}) when en had a space there
    en_norm = en.replace("\\n", "\n").replace("\\l", "\v").replace("\\p", "\f")
    need_pre: set[str] = set()
    need_post: set[str] = set()
    for m in re.finditer(r"\{FD:[0-9A-F]{2}\}", en_norm):
        tok = m.group(0)
        if m.start() > 0 and en_norm[m.start() - 1] == " ":
            need_pre.add(tok)
        if m.end() < len(en_norm) and en_norm[m.end()] == " ":
            need_post.add(tok)

    for tok in need_pre:
        # Don't match \n{FD:..} or \l{FD:..} or \p{FD:..}
        ru = re.sub(
            r"(?<!\\)([А-Яа-яЁёA-Za-z])((?:\{CASE:gen\})?" + re.escape(tok) + ")",
            lambda m: m.group(0) if (m.start() > 0 and ru[m.start() - 1] == "\\" and m.group(1) in "nlp") else (m.group(1) + " " + m.group(2)),
            ru,
        )
    for tok in need_post:
        ru = re.sub(
            "(" + re.escape(tok) + r")([А-Яа-яЁёA-Za-z])",
            r"\1 \2",
            ru,
        )
    return ru


def cleanup_all_shards() -> dict[str, int]:
    """Run deterministic Task 6 cleanup & pixel-width wrapping across all 26,300 shard entries."""
    f4 = load_f4_widths()
    shard_specs: list[tuple[str, str, str, bool]] = [
        ("ui_battle", "strings_ui_battle.json", "strings_ui_battle_ru.json", False),
        ("descriptions", "strings_descriptions.json", "strings_descriptions_ru.json", False),
        ("pokedex", "strings_pokedex.json", "strings_pokedex_ru.json", False),
    ]
    for p in sorted(glob.glob(os.path.join(TRANS_DIR, "strings_scripts_*_ru.json"))):
        bn = os.path.basename(p)
        shard_specs.append((bn.replace("_ru.json", ""), bn.replace("_ru.json", ".json"), bn, True))

    stats = {"total": 0, "modified": 0, "wrapped": 0, "skipped_bin": 0}
    safe_px = DIALOG_MAX_PX["dialog_box_safe"]

    for sname, ext_fn, ru_fn, is_script in shard_specs:
        ext_map = {e["addr"]: e for e in json.load(open(os.path.join(EXT_DIR, ext_fn), encoding="utf-8"))}
        ru_path = os.path.join(TRANS_DIR, ru_fn)
        entries = json.load(open(ru_path, encoding="utf-8"))

        for e in entries:
            stats["total"] += 1
            addr_hex = e["addr"]
            addr = int(addr_hex, 16)
            en = e["en"]
            orig_ru = e["ru"]

            if sname == "ui_battle" and is_skip_ui_entry(addr, en):
                stats["skipped_bin"] += 1
                continue

            ru = orig_ru

            # 1. Manual exact overrides take precedence
            if addr_hex in MANUAL_ADDR_OVERRIDES:
                ru = MANUAL_ADDR_OVERRIDES[addr_hex]
            else:
                # 2. Broken Pokédex "<English> t<Russian>" leak fix
                if sname == "pokedex":
                    ru = re.sub(r"^.*?(?:\s|\\n)t(?=[А-ЯЁ])", "", ru, flags=re.DOTALL)
                    ru = ru.replace("Покемонов- драконов", "покемонов-драконов")

                # 3. Canonical terminology
                ru = _apply_canonical_terms(ru)

                # 4. Gender-hedge parentheses -> {G<ctx>:male|female}
                ru = _expand_gender_hedges(ru, sname)

                # 5. Possessive {FD:xx}'s -> {CASE:gen}{FD:xx}
                ru = _apply_possessive_case_gen(en, ru)

                # 6. Prose ALL-CAPS normalization (scripts, descriptions, pokedex)
                if sname != "ui_battle":
                    ru = _normalize_prose_caps(ru)

                # 7. Boundary space parity & zero glued {FD:..}
                ru = _restore_spaces(en, ru)

            # 8. Pixel-aware line wrapping using TRUE patched Russian F4 widths
            has_pos_ctrl = "{FC:11" in ru or "{FC:12" in ru or "{FC:13" in ru
            should_wrap = (
                not has_pos_ctrl
                and (
                    sname != "ui_battle"
                    or (0x197F470 <= addr <= 0x1981E50)
                )
            )
            if should_wrap:
                bs_now = encode_pcs3_with_ctrl(ru, add_end=True)
                if measure_line_px(bs_now, f4) > safe_px:
                    ru_w = wrap_ru_text(
                        ru,
                        safe_px,
                        f4,
                        dialog_paginate=is_script,
                        max_lines=(4 if sname == "pokedex" else (3 if sname == "descriptions" else None)),
                    )
                    # Keep boundary spaces if en had them
                    ru_w = _restore_spaces(en, ru_w)
                    if ru_w != ru:
                        ru = ru_w
                        stats["wrapped"] += 1

            # Verify valid PCS3 encoding & exact ctrl_sig parity!
            raw_ru = encode_pcs3_with_ctrl(ru, add_end=True)
            expected_sig = [tuple(x) for x in ext_map[addr_hex]["ctrl_sig"]]
            actual_sig = extract_ctrl_sig(raw_ru)
            if actual_sig != expected_sig:
                raise RuntimeError(
                    f"ctrl_sig mismatch in {sname} @ {addr_hex}: expected {expected_sig}, got {actual_sig}\n"
                    f"  en={en!r}\n  ru={ru!r}"
                )

            if ru != orig_ru:
                e["ru"] = ru
                stats["modified"] += 1

        with open(ru_path, "w", encoding="utf-8") as f:
            json.dump(entries, f, ensure_ascii=False, indent=1)

    return stats


def main() -> None:
    if "--cleanup" in sys.argv[1:]:
        print(json.dumps(cleanup_all_shards(), ensure_ascii=False))
        return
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
            wrap_lines=True,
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
