"""Poképedia-aligned audit and normalization for gMoveNames (901) and move descriptions (1,656)."""

from __future__ import annotations

import json
import os
import re
import struct
import zipfile

from tools.validate_translations import encode_pcs3_1byte, encode_pcs3_with_ctrl

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABLES_PATH = os.path.join(REPO_ROOT, "translations", "tables_ru.json")
DESC_PATH = os.path.join(REPO_ROOT, "translations", "strings_descriptions_ru.json")
ORIG_ZIP = os.path.join(REPO_ROOT, "Quetzal English Alpha 9v1.zip")

# Canonical Poképedia Russian names (all <= 16 1-byte PCS3 chars, zero abbreviations, unique)
MOVE_NAME_OVERRIDES: dict[str, str] = {
    # Canonical Poképedia fixes
    "Leer": "Злобный взгляд",
    "Scary Face": "Страшная гримаса",
    "Splash": "Всплеск",
    "Struggle": "Борьба",
    "Giga Drain": "Гига-дренаж",
    "Soft-Boiled": "Яйцо всмятку",
    "Foresight": "Проницание",
    # All 90 previously abbreviated move names expanded cleanly (<= 16 chars, zero dots)
    "Razor Wind": "Бритвенный ветер",
    "Rolling Kick": "Удар в перекате",
    "Seismic Toss": "Сейсмобросок",
    "Defense Curl": "Клубок защиты",
    "Mirror Move": "Зеркальный ход",
    "High Jump Kick": "Прыжковый пинок",
    "Leech Life": "Вампирский укус",
    "Dizzy Punch": "Оглушающий удар",
    "Fury Swipes": "Яростные когти",
    "Mach Punch": "Мах-удар",
    "Heal Bell": "Целебный звон",
    "Rapid Spin": "Быстрый спин",
    "Metal Claw": "Стальной коготь",
    "Mirror Coat": "Зеркальный щит",
    "Extreme Speed": "Сверхскорость",
    "Future Sight": "Предвидение",
    "Will-o-Wisp": "Блуждающий огонь",
    "Magic Coat": "Магический щит",
    "Luster Purge": "Очищающий блеск",
    "Crush Claw": "Дробящий коготь",
    "Rock Tomb": "Каменная могила",
    "Silver Wind": "Серебряный ветер",
    "Metal Sound": "Скрежет металла",
    "Sky Uppercut": "Небесный удар",
    "Sheer Cold": "Абсолютный ноль",
    "Healing Wish": "Дар исцеления",
    "Metal Burst": "Стальной всплеск",
    "Magnet Rise": "Магнитный подъём",
    "Power Gem": "Самоцвет силы",
    "Drain Punch": "Дренажный удар",
    "Mirror Shot": "Зеркальный луч",
    "Rock Wrecker": "Камнекрушитель",
    "Magnet Bomb": "Магнитная бомба",
    "Wood Hammer": "Древесный молот",
    "Head Smash": "Таран головой",
    "Spacial Rend": "Разрыв космоса",
    "Crush Grip": "Дробящая хватка",
    "Magic Room": "Комната магии",
    "Storm Throw": "Штормовой бросок",
    "Quiver Dance": "Трепетный танец",
    "Heal Pulse": "Лечебный импульс",
    "Final Gambit": "Последний гамбит",
    "Frost Breath": "Морозное дыхание",
    "Leaf Tornado": "Листный торнадо",
    "Cotton Guard": "Хлопковый щит",
    "Gear Grind": "Скрежет зубцов",
    "Phantom Force": "Призрачная сила",
    "Trick-Or-Treat": "Сладость-гадость",
    "Noble Roar": "Благородный рёв",
    "Parabolic Charge": "Заряд-парабола",
    "Parting Shot": "Прощальный выпад",
    "Draining Kiss": "Дренаж-поцелуй",
    "Play Nice": "Милая игра",
    "Mystical Fire": "Тайный огонь",
    "Magnetic Flux": "Магнитный поток",
    "Dazzling Gleam": "Яркое сияние",
    "Baby-Doll Eyes": "Кукольные глазки",
    "Hyperspace Fury": "Гиперъярость",
    "Shore Up": "Укрепление дюн",
    "First Impression": "Первый выпад",
    "Floral Healng": "Цветочный дар",
    "Strength Sap": "Откачка силы",
    "Solar Blade": "Солнечный клинок",
    "Laser Focus": "Лазерный фокус",
    "Revelation Dance": "Танец откровения",
    "Trop Kick": "Тропический удар",
    "Prismatic Laser": "Призмолазер",
    "Spectral Thief": "Призрачная кража",
    "Sunsteel Strike": "Солнцесталь",
    "Moongeist Beam": "Лунный призрак",
    "Plasma Fists": "Плазмокулаки",
    "Photon Geyser": "Фотонный гейзер",
    "Double Iron Bash": "Двойной таран",
    "Snipe Shot": "Снайперский залп",
    "Magic Powder": "Волшебная пудра",
    "Drum Beating": "Барабанная дробь",
    "Meteor Assault": "Метеорный штурм",
    "Jungle Healng": "Дар джунглей",
    "Dire Claw": "Гибельный коготь",
    "Mystical Power": "Мистическая сила",
    "Headlong Rush": "Буйный рывок",
    "Last Respects": "Поминальный удар",
    "Jet Punch": "Реактивный кулак",
    "Mortal Spin": "Смертельный спин",
    "Comeuppance": "Заслуженная кара",
    "Magical Torque": "Волшебный вираж",
    "Gmax Fireball": "Г-Макс Огнешар",
    "Gmax Gravitas": "Г-Макс Гравитон",
    "Gmax Depletion": "Г-Макс Истощение",
    "Gmax One Blow": "Г-Макс Один удар",
}

EXACT_MOVE_DESC_OVERRIDES: dict[int, str] = {
    0x12DEF3E: "Мучает цель, запрещая применять один и тот же приём дважды подряд, пока она остаётся в бою.",
    0x12DF332: "Разъяряет цель, позволяя ей использовать только атакующие приёмы три хода. Обходит Подмену.",
    0x12E37FE: "Бьёт цель дважды подряд. Способен пробить Подмену.",
    0x12E42AB: "Жидкость плавит цель, резко снижая Сп. Защ. на 2 ступени. Может обойти Подмену.",
    0x12D4C37: "Заставляет врага подражать\\nатакующему, копируя способность.",
    0x12D7601: "Атака мощным лучом.\\nАтакующий должен отдохнуть.",
    0x12D9385: "Удар электрокулаком. Шанс парализовать цель - 10%.",
    0x12D93F8: "Царапает цель острыми когтями. Наносит обычный урон.",
    0x12D94D1: "Гильотина. Нокаут с одного удара. Срабатывает, если ур. цели не выше.",
    0x12D9CE5: "Рог-сверло пронзает цель. Нокаут с одного удара при попадании.",
    0x12E6549: "Копит силу 1 ход, затем резко повышает Сп. Атк., Сп. Защ. и Скорость на 2 ступени.",
    0x12E66C3: "Атакующий испускает мощную вспышку, ранящую всех рядом. Без особых эффектов.",
}

_YO_REPLACEMENTS: list[tuple[str, str]] = [
    (r"\bБьет\b", "Бьёт"),
    (r"\bбьет\b", "бьёт"),
    (r"\bОстается\b", "Остаётся"),
    (r"\bостается\b", "остаётся"),
    (r"\bДает\b", "Даёт"),
    (r"\bдает\b", "даёт"),
    (r"\bТрясет\b", "Трясёт"),
    (r"\bтрясет\b", "трясёт"),
    (r"\bСоздает\b", "Создаёт"),
    (r"\bсоздает\b", "создаёт"),
    (r"\bНесет\b", "Несёт"),
    (r"\bнесет\b", "несёт"),
    (r"\bИдет\b", "Идёт"),
    (r"\bидет\b", "идёт"),
    (r"\bРевет\b", "Ревёт"),
    (r"\bревет\b", "ревёт"),
    (r"\bБерет\b", "Берёт"),
    (r"\bберет\b", "берёт"),
    (r"\bПлюет\b", "Плюёт"),
    (r"\bплюет\b", "плюёт"),
    (r"\bЖдет\b", "Ждёт"),
    (r"\bждет\b", "ждёт"),
    (r"\bВстает\b", "Встаёт"),
    (r"\bвстает\b", "встаёт"),
    (r"\bРвет\b", "Рвёт"),
    (r"\bрвет\b", "рвёт"),
    (r"\bЛьет\b", "Льёт"),
    (r"\bльет\b", "льёт"),
    (r"\bПоет\b", "Поёт"),
    (r"\bпоет\b", "поёт"),
    (r"\bКлюет\b", "Клюёт"),
    (r"\bклюет\b", "клюёт"),
    (r"\bЖивет\b", "Живёт"),
    (r"\bживет\b", "живёт"),
    (r"\bЗовет\b", "Зовёт"),
    (r"\bзовет\b", "зовёт"),
    (r"\bПрием(а|у|ом|е|ы|ов|ам|ами|ах)?\b", r"Приём\1"),
    (r"\bприем(а|у|ом|е|ы|ов|ам|ами|ах)?\b", r"приём\1"),
    (r"\bЕще\b", "Ещё"),
    (r"\bеще\b", "ещё"),
    (r"\bТяжел(\w*)\b", r"Тяжёл\1"),
    (r"\bтяжел(\w*)\b", r"тяжёл\1"),
    (r"\bЧерн(\w*)\b", r"Чёрн\1"),
    (r"\bчерн(\w*)\b", r"чёрн\1"),
    (r"\bЖелт(\w*)\b", r"Жёлт\1"),
    (r"\bжелт(\w*)\b", r"жёлт\1"),
    (r"\bТемн(\w*)\b", r"Тёмн\1"),
    (r"\bтемн(\w*)\b", r"тёмн\1"),
    (r"\bМертв(\w*)\b", r"Мёртв\1"),
    (r"\bмертв(\w*)\b", r"мёртв\1"),
    (r"\bЛегк(\w*)\b", r"Лёгк\1"),
    (r"\bлегк(\w*)\b", r"лёгк\1"),
    (r"\bТверд(\w*)\b", r"Твёрд\1"),
    (r"\bтверд(\w*)\b", r"твёрд\1"),
    (r"\bПолет(\w*)\b", r"Полёт\1"),
    (r"\bполет(\w*)\b", r"полёт\1"),
    (r"\bВзлет(\w*)\b", r"Взлёт\1"),
    (r"\bвзлет(\w*)\b", r"взлёт\1"),
]


def clean_move_description(ru: str, en: str, is_long_summary: bool) -> str:
    """Normalize terminology, grammar, ё, and wrapping for a single move description."""
    s = ru
    # Strip erroneous hard \\n in long Summary move descriptions when EN is a single paragraph
    # (Quetzal's Summary box auto-wraps by pixel width; hard \\n breaks its layout).
    if is_long_summary and "\\n" not in en:
        s = re.sub(r"\s*\\n\s*", " ", s)
        s = re.sub(r" {2,}", " ", s).strip()

    # Unify robotic "Пользователь" -> natural "Атакующий" (handles literal \\n boundary too!)
    _WB = r"(?<![А-Яа-яЁё])"
    _WE = r"(?![А-Яа-яЁё])"
    s = re.sub(rf"{_WB}Пользователь{_WE}", "Атакующий", s)
    s = re.sub(rf"{_WB}пользователь{_WE}", "атакующий", s)
    s = re.sub(rf"{_WB}Пользователя{_WE}", "Атакующего", s)
    s = re.sub(rf"{_WB}пользователя{_WE}", "атакующего", s)
    s = re.sub(rf"{_WB}Пользователю{_WE}", "Атакующему", s)
    s = re.sub(rf"{_WB}пользователю{_WE}", "атакующему", s)
    s = re.sub(rf"{_WB}Пользователем{_WE}", "Атакующим", s)
    s = re.sub(rf"{_WB}пользователем{_WE}", "атакующим", s)

    # Unify flinch terminology -> "испуг" / "пугается"
    s = re.sub(rf"{_WB}дающая(\s+|\\n)вздрагивание{_WE}", r"вызывающая\1испуг", s)
    s = re.sub(rf"{_WB}вздрагивает{_WE}", "пугается", s)
    s = re.sub(rf"{_WB}вздрагивания{_WE}", "испуга", s)
    s = re.sub(rf"{_WB}вздрагивание{_WE}", "испуг", s)
    s = re.sub(rf"{_WB}и страх цели{_WE}", "и испуг цели", s)
    s = re.sub(rf"{_WB}вызвать страх{_WE}", "вызвать испуг", s)

    # Unify Substitute references -> "Подмена" (matching gMoveNames[164] = "Подмена")
    if "substitute" in en.lower():
        s = re.sub(r"Защиту\s*\(Substitute\)", "Подмену", s)
        s = re.sub(r"“Замена”", "Подмену", s)
        s = re.sub(r"“Замену”", "Подмену", s)
        s = re.sub(rf"{_WB}Заменитель{_WE}", "Подмену", s)
        s = re.sub(rf"{_WB}Заменителя{_WE}", "Подмены", s)
        s = re.sub(rf"{_WB}Заменители{_WE}", "Подмены", s)
        s = re.sub(rf"{_WB}Замену{_WE}", "Подмену", s)

    # Replace anglicism "статы" -> "параметры"
    s = re.sub(rf"{_WB}Стат(ы|ов|ам|ами|ах)?{_WE}", lambda m: "Параметр" + (m.group(1) or ""), s)
    s = re.sub(rf"{_WB}стат(ы|ов|ам|ами|ах)?{_WE}", lambda m: "параметр" + (m.group(1) or ""), s)

    # Restore ё in common move description verbs/nouns (respecting \\n literal prefix)
    for pat, repl in _YO_REPLACEMENTS:
        pat_ru = pat.replace(r"\b", _WB, 1).replace(r"\b", _WE, 1)
        s = re.sub(pat_ru, repl, s)

    # Normalize Sp. Atk / Sp. Def punctuation cleanly
    s = re.sub(r"Сп\.\s*Атк(?!\.)", "Сп. Атк.", s)
    s = re.sub(r"Сп\.\s*Защ(?!\.)", "Сп. Защ.", s)

    return s


def run_audit() -> tuple[int, int]:
    with open(TABLES_PATH, encoding="utf-8") as f:
        tables = json.load(f)

    moves_changed = 0
    for m in tables["gMoveNames"]["entries"]:
        en = m["en"]
        if en in MOVE_NAME_OVERRIDES:
            new_ru = MOVE_NAME_OVERRIDES[en]
            bs = encode_pcs3_1byte(new_ru, add_end=True)
            assert len(bs) <= int(m["max_len"]), f"Overflow: {en} -> {new_ru!r}"
            if m["ru"] != new_ru:
                m["ru"] = new_ru
                moves_changed += 1

    with open(TABLES_PATH, "w", encoding="utf-8") as f:
        json.dump(tables, f, ensure_ascii=False, indent=2)

    with zipfile.ZipFile(ORIG_ZIP) as z:
        gba = [n for n in z.namelist() if n.lower().endswith(".gba")][0]
        orig = z.read(gba)
    long_addrs = {
        struct.unpack_from("<I", orig, 0x12ECCD8 + i * 4)[0] - 0x08000000
        for i in range(900)
    }

    with open(DESC_PATH, encoding="utf-8") as f:
        descs = json.load(f)

    descs_changed = 0
    for e in descs:
        addr = int(e["addr"], 16)
        if not (0x12CF020 <= addr <= 0x12EBFFF):
            continue
        if addr in EXACT_MOVE_DESC_OVERRIDES:
            new_ru = EXACT_MOVE_DESC_OVERRIDES[addr]
        else:
            new_ru = clean_move_description(e["ru"], e["en"], addr in long_addrs)
        encode_pcs3_with_ctrl(new_ru, add_end=True)
        if e["ru"] != new_ru:
            e["ru"] = new_ru
            descs_changed += 1

    with open(DESC_PATH, "w", encoding="utf-8") as f:
        json.dump(descs, f, ensure_ascii=False, indent=2)

    return moves_changed, descs_changed


if __name__ == "__main__":
    mc, dc = run_audit()
    print(f"Poképedia move audit applied: {mc} move names updated, {dc} move descriptions cleaned.")
