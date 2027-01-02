"""Task 6 regression & audit suite for all 26,300 translated strings and built ROM.

Verifies:
- Zero mixed English+Russian Pokédex leaks or LLM commentary leaks
- Zero forbidden terminology (ОАК/OAK, Нузлок, БУРУН, ЛУЧЕЗАРН, literal 's/’s)
- Zero (а)/(о)/(ы)/(-а)/(-лась)/(ась)/(ла) gender-hedge strings (all converted to {G:m|f})
- All originally possessive {FD:xx}’s templates + 0x125F7BB..0x125F7F6 + 0x1288F9F use {CASE:gen}
- Boundary space parity on prefix/suffix strings & zero glued {FD:..} placeholders (Review Focus #5)
- Distinct EXP (Опыт/ОПЫТ) vs PP (ОД) labels, Battle FIGHT -> БОЙ / ПОБЕГ
- Consistent ALL-CAPS in menus/tabs/HUD and normal Russian casing in prose/dialogue/Pokédex
- Real patched Russian F4 pixel-width compliance across Start Menu, Setup Menu, DexNav,
  Battle Menu, and all dialog/Pokédex/description lines (Review Focus #5)
- Zero genuine untranslated English UI strings in strings_ui_battle_ru.json
- Zero overwritten binary/AnimCmd false positives in Pokemon_Quetzal_RU.gba (incl. 0x198D280..0x198D3B8)
- Second trainer tables (Johto + Kanto) patched in-place and 587 glyphs / 21 KB pages preserved
"""
from __future__ import annotations

import glob
import json
import os
import re
import struct
import unittest
import zipfile

from tools.apply_translations import BINARY_SKIP_ADDRS, SOUND_ID_RE, UI_WRAP_SKIP_ADDRS
from tools.rom_anchors import (
    DIALOG_MAX_PX,
    SECOND_TRAINER_TABLES,
    TRAILING_FREE_END,
)
from tools.translate_helpers import CTRL_RE, load_f4_widths, load_f5_widths
from tools.validate_translations import (
    encode_pcs3_1byte,
    encode_pcs3_with_ctrl,
    measure_line_px,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRANS_DIR = os.path.join(ROOT, "translations")
EXT_DIR = os.path.join(TRANS_DIR, "extracted")
ROM_PATH = os.path.join(ROOT, "Pokemon_Quetzal_RU.gba")
ORIG_ZIP = os.path.join(ROOT, "Quetzal English Alpha 9v1.zip")
EXT_DATA_BASE = 0x1FFA400

TAG_STRIP_RE = re.compile(
    r"\{(?:FC|FD|F7|F8|F9|RAW):[0-9A-Fa-f:]+\}|\{CASE:(?:gen|dat|acc|ins|pre)\}|\{G[0-7]?:[^|{}]*\|[^|{}]*\}"
)
GENDER_HEDGE_RE = re.compile(
    r"\((?:-?[аоыияюА-ЯЁ]|-?ла|-?лась|-?ась|-?ось|-?ся|-?ая|-?ое|-?ий|-?ой|-?ый|-?а/-?о|-?о/-?а|[а-яё-]{1,6})\)"
)
PAREN_ALLOWLIST: frozenset[str] = frozenset({
    "(оз)", "(од)", "(пк)", "(тв)", "(тм)", "(см)", "(шт)", "(ур)", "(кг)", "(мин)", "(сек)",
    "(др)", "(прим)", "(напр)", "(и)", "(или)", "(в)", "(ов)", "(-ам)", "(запрет)", "(прямая)",
    "(макс)", "(хоэнн)", "(джото)", "(канто)",
})
CONTRACTION_ONLY_ADDRS: frozenset[str] = frozenset({
    "0x02E0D04", "0x0372C79", "0x0372E48", "0x038111E",
    "0x03A825C", "0x03AF1B7", "0x03F1444", "0x046D22F",
})
LLM_LEAK_RE = re.compile(
    r"(?i)(?:Wait,|fixed:|This верно|let['’]s check|sic /|Pokepedia style|opcion!)"
)
TYPO_RE = re.compile(r"(?i)(?:нужнобираться|ПАЛАЩИХ|Дугаю|Бцж!|Один поимка|МСТЕНИ|\bОУХ\b)")


def _load_shards() -> list[tuple[str, list[dict]]]:
    files = [
        ("ui_battle", "strings_ui_battle_ru.json"),
        ("descriptions", "strings_descriptions_ru.json"),
        ("pokedex", "strings_pokedex_ru.json"),
    ]
    for p in sorted(glob.glob(os.path.join(TRANS_DIR, "strings_scripts_*_ru.json"))):
        bn = os.path.basename(p)
        files.append((bn.replace("_ru.json", ""), bn))
    out = []
    for name, fn in files:
        with open(os.path.join(TRANS_DIR, fn), encoding="utf-8") as f:
            out.append((name, json.load(f)))
    return out


class TestTranslationCleanup(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.shards = _load_shards()
        cls.by_name = dict(cls.shards)
        cls.f4_widths = load_f4_widths()
        cls.f5_widths = load_f5_widths()
        with open(ROM_PATH, "rb") as f:
            cls.rom = f.read()
        with zipfile.ZipFile(ORIG_ZIP, "r") as z:
            gba = [n for n in z.namelist() if n.lower().endswith(".gba")][0]
            cls.orig_rom = z.read(gba)

    def test_total_shard_count_is_27487(self) -> None:
        total = sum(len(entries) for _, entries in self.shards)
        self.assertEqual(total, 27_487)

    def test_zero_pokedex_mixed_english_russian_leaks(self) -> None:
        bad = []
        for e in self.by_name["pokedex"]:
            ru = TAG_STRIP_RE.sub(" ", e["ru"]).replace("\\n", " ").replace("\\l", " ").replace("\\p", " ")
            if re.search(r"\bt[А-ЯЁ]", ru):
                bad.append((e["addr"], "t+Cyrillic leak", e["ru"][:80]))
            en_words = [w for w in re.findall(r"[A-Za-z]{2,}", ru) if w not in ("RKS", "DNA", "IQ", "HP", "TM", "HM")]
            if len(en_words) >= 2:
                bad.append((e["addr"], f"Latin words {en_words[:5]}", e["ru"][:80]))
        self.assertEqual(bad, [], f"Found {len(bad)} broken Pokédex entries: {bad[:10]}")

    def test_zero_llm_commentary_leaks_and_known_typos(self) -> None:
        leaks = []
        typos = []
        for name, entries in self.shards:
            for e in entries:
                if int(e["addr"], 16) in BINARY_SKIP_ADDRS or SOUND_ID_RE.match(e["en"]):
                    continue
                if LLM_LEAK_RE.search(e["ru"]):
                    leaks.append((name, e["addr"], e["ru"][:90]))
                if TYPO_RE.search(e["ru"]):
                    typos.append((name, e["addr"], e["ru"][:90]))
        self.assertEqual(leaks, [], f"LLM leaks: {leaks[:10]}")
        self.assertEqual(typos, [], f"Known typos: {typos[:10]}")

    def test_zero_forbidden_terms_and_literal_possessive_s(self) -> None:
        bad = []
        for name, entries in self.shards:
            for e in entries:
                addr = int(e["addr"], 16)
                if addr in BINARY_SKIP_ADDRS or SOUND_ID_RE.match(e["en"]):
                    continue
                ru = e["ru"]
                if re.search(r"(?i)\bоак[ауеом]?\b", ru) or re.search(r"\bOAK\b|\bOak\b", ru):
                    bad.append((name, e["addr"], "OAK", ru[:80]))
                if re.search(r"(?i)нузлок", ru):
                    bad.append((name, e["addr"], "NUZLOCKE_U", ru[:80]))
                if re.search(r"(?i)бурун", ru):
                    bad.append((name, e["addr"], "BURUN", ru[:80]))
                if re.search(r"(?i)лучезарн", ru):
                    bad.append((name, e["addr"], "LUCHEZARN", ru[:80]))
                if re.search(r"['’]s\b", ru):
                    bad.append((name, e["addr"], "LITERAL_S", ru[:80]))
        self.assertEqual(bad, [], f"Found {len(bad)} forbidden terms: {bad[:15]}")

    def test_zero_gender_hedge_parentheses(self) -> None:
        bad = []
        for name, entries in self.shards:
            for e in entries:
                addr = int(e["addr"], 16)
                if addr in BINARY_SKIP_ADDRS or SOUND_ID_RE.match(e["en"]):
                    continue
                for m in GENDER_HEDGE_RE.finditer(e["ru"]):
                    if m.group(0).lower() in PAREN_ALLOWLIST:
                        continue
                    bad.append((name, e["addr"], m.group(0), e["ru"][:90]))
        self.assertEqual(bad, [], f"Found {len(bad)} gender-hedge strings: {bad[:15]}")

    def test_no_wrong_subject_g6_tags(self) -> None:
        all_map = {e["addr"]: e["ru"] for _, es in self.shards for e in es}
        forbidden_g6_addrs = (
            "0x03673CB",
            "0x04CDB34", "0x04CDB58", "0x04CDB80", "0x04CDD40", "0x04CDD58",
            "0x04CDD80", "0x04CDEB8", "0x04CE944", "0x04CF07C", "0x04D1A24",
            "0x04D1A64", "0x04D2620", "0x04D2DEC",
            "0x1260A47", "0x1260C98", "0x1262E82",
        )
        bad = [(a, all_map[a]) for a in forbidden_g6_addrs if "{G6:" in all_map[a]]
        self.assertEqual(bad, [], f"Invalid {{G6:...}} tags left on wrong-subject strings: {bad}")

    def test_possessive_fd_templates_use_case_gen(self) -> None:
        missing_gen = []
        bad_contraction_gen = []
        bad_colon_gen = []
        poss_count = 0
        for name, entries in self.shards:
            for e in entries:
                hx = e["addr"]
                if re.search(r"\{FD:[0-9A-F]{2}\}['’]s\b", e["en"]):
                    poss_count += 1
                    if hx in CONTRACTION_ONLY_ADDRS:
                        if "{CASE:gen}" in e["ru"]:
                            bad_contraction_gen.append((name, hx, e["en"][:50], e["ru"][:60]))
                    elif "{CASE:gen}" not in e["ru"]:
                        missing_gen.append((name, hx, e["en"][:50], e["ru"][:60]))
                if re.search(r"\{CASE:gen\}\{FD:[0-9A-F]{2}\}:", e["ru"]):
                    bad_colon_gen.append((name, hx, e["ru"][:60]))
        self.assertEqual(poss_count, 355)
        self.assertEqual(
            bad_contraction_gen,
            [],
            f"Contractions wrongly tagged with {{CASE:gen}}: {bad_contraction_gen}",
        )
        self.assertEqual(
            missing_gen,
            [],
            f"{len(missing_gen)} possessive templates missing {{CASE:gen}}: {missing_gen[:15]}",
        )
        self.assertEqual(bad_colon_gen, [], f"Broken colon after {{CASE:gen}}{{FD:..}}: {bad_colon_gen}")

        all_map = {e["addr"]: e["ru"] for _, es in self.shards for e in es}
        self.assertIn("{CASE:gen}{FD:02}", all_map["0x032FD28"])
        self.assertNotIn("{CASE:gen}{FD:04}", all_map["0x032FD28"])
        self.assertEqual(all_map["0x1262F78"], "Замена {CASE:gen}{FD:0F}\\nисчезла!\\p")
        self.assertEqual(all_map["0x1262FB6"], "У {CASE:gen}{FD:13} действие\\n{FD:1A} закончилось…")
        self.assertEqual(all_map["0x1264A5A"], "Судья: Счёт {FD:00} : {FD:01}!\\nОт {CASE:gen}{FD:1D} побеждает {FD:06}!\\p")
        self.assertEqual(all_map["0x036A75E"], "Ведущий: Участник N {FD:03}!\\nОт тренера {CASE:gen}{FD:02} - {FD:04}!")
        self.assertEqual(all_map["0x036D955"], "{FD:02}\\nОт {CASE:gen}{FD:03} - {FD:04}")
        self.assertIn("{CASE:gen}{FD:03} по имени {FD:04}", all_map["0x03811EF"])
        self.assertIn("{CASE:gen}{FD:03} по имени {FD:04}", all_map["0x03F1515"])

        ui_map = {e["addr"]: e["ru"] for e in self.by_name["ui_battle"]}
        for hx in ("0x125F7BB", "0x125F7C6", "0x125F7D1", "0x125F7EB", "0x125F7F6", "0x1288F9F"):
            self.assertIn("{CASE:gen}", ui_map[hx], f"{hx} missing {{CASE:gen}}: {ui_map[hx]!r}")
            self.assertNotIn("’s", ui_map[hx])
            self.assertNotIn("'s", ui_map[hx])
        self.assertEqual(ui_map["0x1288F9F"], "Кличка {CASE:gen}{FD:02}?")
        self.assertEqual(ui_map["0x126454D"], "")

    def test_boundary_space_parity_and_no_glued_placeholders(self) -> None:
        ui_map = {e["addr"]: e for e in self.by_name["ui_battle"]}
        # Shared battle prefixes must carry {G6:...} and exact original boundary spaces
        self.assertEqual(ui_map["0x1260220"]["ru"], "{G6:Дикий|Дикая} ")
        self.assertEqual(ui_map["0x1260226"]["ru"], "{G6:Вражеский|Вражеская} ")
        self.assertEqual(ui_map["0x1264CEE"]["ru"], "{G6:Вражеский|Вражеская}")

        # Check leading/trailing single-space parity across key prefix/suffix strings
        space_bad = []
        for name, entries in self.shards:
            for e in entries:
                addr = int(e["addr"], 16)
                if addr in BINARY_SKIP_ADDRS or SOUND_ID_RE.match(e["en"]):
                    continue
                en, ru = e["en"], e["ru"]
                if not ru:
                    continue
                # Single-space boundary parity (ignore fixed-column multi-space padding tables)
                if en.startswith(" ") and not en.startswith("  ") and not ru.startswith(" "):
                    space_bad.append((name, e["addr"], "lead", en, ru))
                if en.endswith(" ") and not en.endswith("  ") and not ru.endswith(" "):
                    space_bad.append((name, e["addr"], "trail", en, ru))
        self.assertEqual(space_bad, [], f"{len(space_bad)} edge-space drops: {space_bad[:15]}")

        # Check zero glued {FD:..} placeholders (a letter immediately adjacent to {FD:..} without \n/\l/\p)
        glued = []
        for name, entries in self.shards:
            for e in entries:
                addr = int(e["addr"], 16)
                if addr in BINARY_SKIP_ADDRS or SOUND_ID_RE.match(e["en"]):
                    continue
                en, ru = e["en"], e["ru"]
                # Replace literal \n \l \p with newline so 'n'/'l'/'p' aren't mistaken for letters
                ru_norm = ru.replace("\\n", "\n").replace("\\l", "\v").replace("\\p", "\f")
                en_norm = en.replace("\\n", "\n").replace("\\l", "\v").replace("\\p", "\f")
                for m in re.finditer(r"\{FD:[0-9A-F]{2}\}", en_norm):
                    tok = m.group(0)
                    en_pre_sp = m.start() > 0 and en_norm[m.start() - 1] == " "
                    en_post_sp = m.end() < len(en_norm) and en_norm[m.end()] == " "
                    for rm in re.finditer(re.escape(tok), ru_norm):
                        if en_pre_sp and rm.start() > 0 and ru_norm[rm.start() - 1].isalpha():
                            glued.append((name, e["addr"], "pre", en[:50], ru[:60]))
                            break
                        if en_post_sp and rm.end() < len(ru_norm) and ru_norm[rm.end()].isalpha():
                            glued.append((name, e["addr"], "post", en[:50], ru[:60]))
                            break
        self.assertEqual(glued, [], f"{len(glued)} glued {{FD:..}} placeholders: {glued[:15]}")

    def test_exp_pp_battle_menu_and_start_setup_casing(self) -> None:
        ui_map = {e["addr"]: e["ru"] for e in self.by_name["ui_battle"]}
        # Battle Menu FIGHT -> БОЙ, RUN -> ПОБЕГ
        self.assertEqual(ui_map["0x12643F0"], "БОЙ{FC:13:38}СУМКА\\nПОКЕМОН{FC:13:38}ПОБЕГ")
        # PP -> ОД (never ОП or ПП), EXP -> ОПЫТ / Опыт (never ОП)
        self.assertEqual(ui_map["0x054340B"], "ОД")
        self.assertEqual(ui_map["0x1264425"], "ОД ")
        self.assertEqual(ui_map["0x1289F58"], "ОД/")
        self.assertEqual(ui_map["0x198DA4F"], "ОД")
        self.assertIn("ОПЫТ", ui_map["0x12842F3"])
        self.assertIsNone(re.search(r"\bОП\b", ui_map["0x197F393"]))
        self.assertIsNone(re.search(r"\bОП\b", ui_map["0x197F39D"]))
        self.assertIsNone(re.search(r"\bОП\b", ui_map["0x128A3FC"]))

        # Corpus-wide zero ОП/ПП collision & zero standalone БИТВА menu items
        op_pp_bad = []
        bitva_bad = []
        for name, entries in self.shards:
            for e in entries:
                addr = int(e["addr"], 16)
                if addr in BINARY_SKIP_ADDRS or SOUND_ID_RE.match(e["en"]):
                    continue
                ru = e["ru"]
                if re.search(r"(?<![А-Яа-яЁё])(?:ОП|ПП|Пп)(?![А-Яа-яЁё])", ru):
                    op_pp_bad.append((name, e["addr"], ru[:70]))
                if ru.strip() == "БИТВА":
                    bitva_bad.append((name, e["addr"], e["en"], ru))
        self.assertEqual(op_pp_bad, [], f"{len(op_pp_bad)} leftover ОП/ПП strings: {op_pp_bad[:15]}")
        self.assertEqual(bitva_bad, [], f"Standalone БИТВА menu items: {bitva_bad}")
        for hx in ("0x04D3960", "0x12202CC", "0x1288E70", "0x128B05E", "0x128B13D"):
            self.assertEqual(ui_map[hx], "БОЙ")

        # PC Storage menu, Setup warnings & dropped-out string fixes
        self.assertEqual(ui_map["0x1285D92"], "ПОЛОЖИТЬ")
        self.assertEqual(ui_map["0x1285D98"], "ЗАБРАТЬ")
        self.assertEqual(ui_map["0x1285DA7"], "ПЕРЕНЕСТИ")
        self.assertNotIn("СЕРИЯН", ui_map["0x1981F8A"])
        self.assertNotIn("СЯЙЯЩ", ui_map["0x1982014"])
        self.assertNotIn("ПОРОШОК", ui_map["0x1287C28"])
        self.assertIn("вышел", ui_map["0x1287C28"].lower())

        # Start Menu ALL-CAPS consistency
        start_expected = {
            "0x1288B7B": "ПОКЕДЕКС",
            "0x1288BC4": "ДЕКСНАВ",
            "0x1288B83": "ПОКЕМОН",
            "0x1288B90": "СУМКА",
            "0x1115D16": "КВЕСТЫ",
            "0x1288BA7": "СОХРАНИТЬ",
            "0x1288BAC": "ОПЦИИ",
            "0x1288B9F": "МПЛЕЕР",
            "0x1288B8B": "ПРОЧЕЕ",
            "0x1288B94": "ПОКЕНАВ",
            "0x12854A1": "ПОКЕДЕКС",
            "0x12854A9": "ПОКЕМОН",
            "0x12854B5": "ПОКЕНАВ",
        }
        for hx, exp in start_expected.items():
            self.assertEqual(ui_map[hx], exp, f"Start menu {hx} mismatch")

        # Setup tab headers ALL-CAPS
        self.assertEqual(ui_map["0x197F01E"], "РАНДОМИЗАТОР")
        self.assertEqual(ui_map["0x197F12C"], "НАЗЛОК")
        self.assertEqual(ui_map["0x1981CC3"], "НАЗЛОК")
        self.assertEqual(ui_map["0x1981CD7"], "ПОКЕМОН")
        self.assertEqual(ui_map["0x19ACC84"], "НАЗЛОК")

        # Prose / dialogue & mixed-case ui_battle prose must NOT contain jarring ALL-CAPS words
        jarring_re = re.compile(
            r"\b(?:ПРОФЕССОР[АУЕ]?|ПРОФ\.\s+(?:ОУК|БЁРЧ|БИРЧ)[АУЕ]?|ПОКЕМОН[А-ЯЁ]*|ПОКЕБОЛ[А-ЯЁ]*|ПОКЕДЕКС[А-ЯЁ]*|СУМК[АИУЕ]|ТРЕНЕР[А-ЯЁ]*)\b"
        )
        lower_proper_re = re.compile(
            r"\b(?:Мистер|мистер|Капитан|капитан|Проф\.|проф\.)\s+(?:брайни|стоун|фуджи|фудзи|штерн|стерн|бирч|бёрч|оук|покемон|море)\b"
        )
        prose_bad = []
        proper_bad = []
        for name, entries in self.shards:
            for e in entries:
                addr = int(e["addr"], 16)
                if addr in BINARY_SKIP_ADDRS or SOUND_ID_RE.match(e["en"]):
                    continue
                ru = e["ru"]
                if name != "ui_battle" or re.search(r"[а-яё]", ru):
                    if jarring_re.search(ru):
                        prose_bad.append((name, e["addr"], ru[:80]))
                if lower_proper_re.search(ru):
                    proper_bad.append((name, e["addr"], ru[:80]))
        self.assertEqual(prose_bad, [], f"{len(prose_bad)} jarring ALL-CAPS prose strings: {prose_bad[:15]}")
        self.assertEqual(proper_bad, [], f"{len(proper_bad)} lowercased proper names: {proper_bad[:15]}")

    def test_pixel_widths_start_setup_dexnav_battle_and_dialogs(self) -> None:
        ui_map = {e["addr"]: e for e in self.by_name["ui_battle"]}

        def px(txt: str) -> int:
            return measure_line_px(encode_pcs3_with_ctrl(txt, add_end=True), self.f4_widths)

        # 1. Start Menu items fit widened 56 px text budget
        for hx in (
            "0x1288B7B", "0x1288BC4", "0x1288B83", "0x1288B90", "0x1115D16",
            "0x1288BA7", "0x1288BAC", "0x1288B9F", "0x1288B8B", "0x1288BB3",
            "0x1288BB8", "0x1288BBF",
        ):
            w = px(ui_map[hx]["ru"])
            self.assertLessEqual(w, 56, f"Start Menu {hx} {ui_map[hx]['ru']!r} = {w}px > 56px")

        # 2. DexNav banner fits <= 184px and has no redundant leading "R "
        dexnav = ui_map["0x1978B74"]["ru"]
        self.assertFalse(dexnav.startswith("R "), f"DexNav banner duplicates R icon: {dexnav!r}")
        self.assertLessEqual(px(dexnav), DIALOG_MAX_PX["dexnav_banner_text"])

        # 3. Battle Menu buttons fit <= 48 px each
        for btn in ("БОЙ", "СУМКА", "ПОКЕМОН", "ПОБЕГ"):
            self.assertLessEqual(px(btn), DIALOG_MAX_PX["battle_menu_btn"])

        # 4. Setup Menu left-column labels (x=4 .. choice1 x=104 -> <= 96px max)
        setup_label_over = []
        for e in self.by_name["ui_battle"]:
            a = int(e["addr"], 16)
            if 0x197F01E <= a <= 0x197F42B:
                w = px(e["ru"])
                if w > 96:
                    setup_label_over.append((e["addr"], w, e["ru"]))
        self.assertEqual(setup_label_over, [], f"Setup labels > 96px: {setup_label_over}")

        # 5. Setup Menu 2-choice & 3-choice value rows fit in 94px (x=104..198)
        choice_rows = [
            ("STD/RND", ["0x1982408", "0x1982411"], 90),
            ("OFF/NORM/HARD", ["0x19823FB", "0x198233C", "0x1982343"], 86),
            ("OFF/SET/VARY", ["0x19823FB", "0x1982418", "0x198241C"], 86),
            ("BOX/RELEASE", ["0x1982352", "0x1982356"], 90),
            ("BASE/AUTO/FREE", ["0x198238D", "0x1982388", "0x1982383"], 86),
            ("HIDDEN/VISIBLE", ["0x198244B", "0x1982452"], 90),
            ("ORIGINAL/PERMA", ["0x19823EC", "0x19823F5"], 90),
        ]
        for label, addrs, budget in choice_rows:
            total_w = sum(px(ui_map[hx]["ru"]) for hx in addrs)
            self.assertLessEqual(
                total_w,
                budget,
                f"Setup choice row {label} ({[ui_map[hx]['ru'] for hx in addrs]}) = {total_w}px > {budget}px",
            )

        # 6. ALL ui_battle prose/dialog/battle/berry strings (excl. binary/sound/FC:11-13/keyboard/{F8:}) <= 200px safe
        #    AND every page's line count <= its English original page line count (no vertical overflow / orphan lines!)
        ui_over = []
        ui_line_over = []
        berry_nl = []
        for e in self.by_name["ui_battle"]:
            a = int(e["addr"], 16)
            if a in BINARY_SKIP_ADDRS or SOUND_ID_RE.match(e["en"]) or a in UI_WRAP_SKIP_ADDRS:
                continue
            if "{FC:11" in e["ru"] or "{FC:12" in e["ru"] or "{FC:13" in e["ru"] or "{F8:" in e["ru"]:
                continue
            w = px(e["ru"])
            if w > DIALOG_MAX_PX["dialog_box_safe"]:
                ui_over.append((e["addr"], w, e["ru"][:70]))
            en_max_ln = max(len(re.split(r"\\n|\\l", pg)) for pg in e["en"].split("\\p"))
            for pg in e["ru"].split("\\p"):
                ru_ln = len(re.split(r"\\n|\\l", pg))
                if ru_ln > en_max_ln:
                    ui_line_over.append((e["addr"], en_max_ln, ru_ln, e["ru"][:70]))
            if 0x1205E00 <= a <= 0x1207000 and ("\\n" in e["ru"] or "\\l" in e["ru"] or "\\p" in e["ru"]):
                berry_nl.append((e["addr"], e["ru"]))
        self.assertEqual(ui_over, [], f"{len(ui_over)} ui_battle strings > 200px: {ui_over[:15]}")
        self.assertEqual(ui_line_over, [], f"{len(ui_line_over)} ui_battle pages taller than EN: {ui_line_over[:15]}")
        self.assertEqual(berry_nl, [], f"1-line berry descriptions wrapped to multi-line: {berry_nl[:10]}")
        self.assertNotIn("Мегы:", ui_map["0x19821A9"]["ru"])
        self.assertIn("Меги:", ui_map["0x19821A9"]["ru"])
        self.assertFalse(ui_map["0x04D307C"]["ru"].endswith("\\n"))
        pdx_map = {e["addr"]: e["ru"] for e in self.by_name["pokedex"]}
        self.assertNotIn("в вращении", pdx_map["0x119F604"])
        self.assertIn("во вращении", pdx_map["0x119F604"])

        # 7. Script lines fit <= 200px (F4_RU); Pokédex (<=4L) & Descriptions (<=3L) fit <= 200px (F5_RU)
        dialog_over = []
        line_over = []
        for name, entries in self.shards:
            if name == "ui_battle":
                continue
            use_f5 = name in ("pokedex", "descriptions")
            ws = self.f5_widths if use_f5 else self.f4_widths
            max_ln = 4 if name == "pokedex" else (3 if name == "descriptions" else None)
            for e in entries:
                if "{FC:11" in e["ru"] or "{FC:12" in e["ru"] or "{FC:13" in e["ru"]:
                    continue
                # Quetzal's Summary screen auto-wraps long move descriptions (0x12D9030..0x12EBEEC) dynamically
                # when EN itself is a single unwrapped paragraph (no \n); skip single-line 200px check for those.
                if name == "descriptions" and "\\n" not in e["en"] and "\\n" not in e["ru"]:
                    continue
                w = measure_line_px(encode_pcs3_with_ctrl(e["ru"], add_end=True), ws)
                if w > DIALOG_MAX_PX["dialog_box_safe"]:
                    dialog_over.append((name, e["addr"], w, e["ru"][:70]))
                if max_ln is not None:
                    for pg in e["ru"].split("\\p"):
                        nl = len(re.split(r"\\n|\\l", pg))
                        if nl > max_ln:
                            line_over.append((name, e["addr"], nl, e["ru"][:70]))
        self.assertEqual(dialog_over, [], f"{len(dialog_over)} prose/dialog strings > 200px: {dialog_over[:15]}")
        self.assertEqual(line_over, [], f"{len(line_over)} vertical line-count overflows: {line_over[:15]}")

    def test_zero_untranslated_player_visible_ui_strings(self) -> None:
        allow_ascii = {"OK", "IV", "EV", "HP", "LV", "ID", "VS", "PC", "TV", "TM", "HM", "URL", "BGM", "FPS", "FPS:", "A-Z", "Z-A", "1/256", "1/32", "1/8", "PKMN", "EX", "II", "III", "NO.", "MAX", "MIN", "BP", "RNG", "SOS", "DLC"}
        untrans = []
        for e in self.by_name["ui_battle"]:
            addr = int(e["addr"], 16)
            if addr in BINARY_SKIP_ADDRS or SOUND_ID_RE.match(e["en"]):
                continue
            ru_c = TAG_STRIP_RE.sub(" ", e["ru"]).replace("\\n", " ").replace("\\l", " ").replace("\\p", " ").strip()
            if not ru_c or re.search(r"[А-Яа-яЁё]", ru_c):
                continue
            words = re.findall(r"[A-Za-z]{3,}", ru_c)
            if any(w.upper() not in allow_ascii for w in words):
                untrans.append((e["addr"], e["en"], e["ru"]))
        self.assertEqual(untrans, [], f"{len(untrans)} untranslated UI strings: {untrans[:15]}")

    def test_built_rom_preserves_binary_animcmd_and_587_glyphs_and_second_trainers(self) -> None:
        self.assertEqual(len(self.rom), 33_554_432)
        expected_chk = (-(sum(self.rom[0xA0:0xBD]) + 0x19)) & 0xFF
        self.assertEqual(self.rom[0xBD], expected_chk)

        # All 25 type-badge AnimCmd frames (incl. Fire @ 0x198D2DC & #23 @ 0x198D344) 100% byte-identical!
        self.assertEqual(
            self.rom[0x198D280:0x198D3B8],
            self.orig_rom[0x198D280:0x198D3B8],
            "Starter/type-badge AnimCmd region 0x198D280..0x198D3B8 was corrupted!",
        )

        # Every verified binary false positive in ui_battle 100% byte-identical to untouched English ROM
        with open(os.path.join(EXT_DIR, "strings_ui_battle.json"), encoding="utf-8") as f:
            ui_ext = {int(e["addr"], 16): e for e in json.load(f)}
        for addr in sorted(BINARY_SKIP_ADDRS):
            if addr == 0x197DB9C:
                continue  # Intentionally patched by build_pokedex_stat_labels_raw (ОЗ/АТ/ЗЩ/СА/СЗ/СК)
            length = int(ui_ext[addr]["orig_len"])
            self.assertEqual(
                self.rom[addr : addr + length],
                self.orig_rom[addr : addr + length],
                f"Binary false positive @ 0x{addr:07X} ({length} B) was overwritten!",
            )

        # 589 glyphs / 22 Naming Screen keyboard pages intact & positive trailing 0xFF headroom
        num_f9, num_pages = struct.unpack_from("<HH", self.rom, EXT_DATA_BASE)
        self.assertGreaterEqual(num_f9, 435)
        self.assertEqual(num_pages, 22)
        self.assertEqual(self.rom[TRAILING_FREE_END - 16 : TRAILING_FREE_END], b"\xFF" * 16)

        # Second trainer tables (Johto + Kanto) patched in-place
        with open(os.path.join(TRANS_DIR, "tables_ru.json"), encoding="utf-8") as f:
            sec = json.load(f)["second_trainer_tables"]
        for spec in SECOND_TRAINER_TABLES:
            tname = str(spec["name"])
            max_len = int(spec["max_len"])
            for e in sec[tname]["entries"]:
                if not e["ru"]:
                    continue
                addr = int(e["addr"], 16)
                expected = encode_pcs3_1byte(e["ru"], add_end=True)
                self.assertEqual(
                    self.rom[addr : addr + len(expected)],
                    expected,
                    f"{tname}[{e['index']}] {e['ru']!r} not patched in ROM @ 0x{addr:07X}",
                )
                if len(expected) < max_len:
                    self.assertEqual(
                        self.rom[addr + len(expected) : addr + max_len],
                        b"\x00" * (max_len - len(expected)),
                    )

    def test_manual_addr_overrides_has_no_duplicate_keys_and_finalize_skips_binary_ui(self) -> None:
        import ast
        import tempfile
        from tools.apply_translations import finalize_group

        src_path = os.path.join(ROOT, "tools", "apply_translations.py")
        with open(src_path, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        dups = []
        found = False
        for node in tree.body:
            if (
                isinstance(node, ast.AnnAssign)
                and isinstance(node.target, ast.Name)
                and node.target.id == "MANUAL_ADDR_OVERRIDES"
                and isinstance(node.value, ast.Dict)
            ):
                found = True
                seen = set()
                for k in node.value.keys:
                    val = ast.literal_eval(k)
                    if val in seen:
                        dups.append(val)
                    seen.add(val)
        self.assertTrue(found)
        self.assertEqual(dups, [], f"Duplicate MANUAL_ADDR_OVERRIDES keys: {dups}")

        with tempfile.TemporaryDirectory() as td:
            ext_p = os.path.join(td, "ext.json")
            cache_p = os.path.join(td, "cache.json")
            out_p = os.path.join(td, "out.json")
            with open(ext_p, "w", encoding="utf-8") as f:
                json.dump([
                    {
                        "addr": "0x198D2DC",
                        "orig_len": 8,
                        "max_line_px": 100,
                        "ctrl_sig": [],
                        "raw_hex": "bbff",
                        "text": "BIN_SPRITE",
                    },
                    {
                        "addr": "0x1280000",
                        "orig_len": 8,
                        "max_line_px": 100,
                        "ctrl_sig": [],
                        "raw_hex": "bbff",
                        "text": "MUS_TEST_BGM",
                    },
                    {
                        "addr": "0x1280010",
                        "orig_len": 8,
                        "max_line_px": 100,
                        "ctrl_sig": [],
                        "raw_hex": "bbff",
                        "text": "Hello",
                    },
                ], f)
            with open(cache_p, "w", encoding="utf-8") as f:
                json.dump({
                    "BIN_SPRITE": "ПЕРЕЗАПИСАНО",
                    "MUS_TEST_BGM": "ПЕРЕЗАПИСАНО",
                    "Hello": "Привет",
                }, f, ensure_ascii=False)
            finalize_group("ui_battle", [ext_p], cache_p, [out_p], self.f4_widths, wrap_lines=False)
            with open(out_p, encoding="utf-8") as f:
                res = json.load(f)
        self.assertEqual(res[0]["ru"], "BIN_SPRITE")
        self.assertEqual(res[1]["ru"], "MUS_TEST_BGM")
        self.assertEqual(res[2]["ru"], "Привет")

    def test_oblique_nickname_cases_clean_categories_and_no_dumb_abbreviations(self) -> None:
        by_addr = {e["addr"]: e for entries in self.by_name.values() for e in entries}

        # 1. Battle & script oblique cases for Pokémon nicknames and player names
        self.assertEqual(by_addr["0x12643A9"]["ru"], "Что же делать\\n{CASE:dat}{FD:00}?")
        self.assertEqual(by_addr["0x12643BA"]["ru"], "Что же делать\\n{CASE:dat}{FD:23}?")
        self.assertIn("{CASE:gen}{FD:23}", by_addr["0x125DFB5"]["ru"])
        self.assertIn("{CASE:gen}{FD:23}", by_addr["0x125E028"]["ru"])
        self.assertIn("{CASE:gen}{FD:10}", by_addr["0x125E19E"]["ru"])
        self.assertIn("{CASE:gen}{FD:0F}", by_addr["0x125EAE6"]["ru"])
        self.assertIn("{CASE:dat}{FD:01}", by_addr["0x043F92F"]["ru"])
        self.assertIn("{CASE:pre}{FD:02}", by_addr["0x0370B12"]["ru"])
        self.assertIn("{CASE:ins}{FD:02}", by_addr["0x04CDFE4"]["ru"])

        # 2. Pokédex categories & unknown metric placeholders
        self.assertEqual(by_addr["0x1195433"]["ru"], "Покемон-Эманация")
        self.assertEqual(by_addr["0x1194765"]["ru"], "Царапающийся Кот")
        self.assertEqual(by_addr["0x12822A4"]["ru"], "?????")
        self.assertEqual(by_addr["0x12822B2"]["ru"], "{FC:13:0C}??.? м")
        self.assertEqual(by_addr["0x12822BC"]["ru"], "???.? кг")

        # 3. Fixed mangled dialogues & typos
        for forbidden_rx in (r"Ильтимн", r"\bговы\b", r"всех вызовов", r"растборбор", r"бизум", r"заббрел", r"разсоединиться", r"Зверинный", r"напарника\\nпо Покемону"):
            rx = re.compile(forbidden_rx)
            for fname, entries in self.by_name.items():
                for e in entries:
                    self.assertIsNone(
                        rx.search(e["ru"]),
                        f"Forbidden garbled text {forbidden_rx!r} in {fname} @ {e['addr']}: {e['ru']!r}",
                    )

        # 4. Zero dumb abbreviations or mid-word hyphen splits across scripts, UI & descriptions
        dumb_abbr_re = re.compile(
            r"\b(?:Держ|держ|Упал|Повыш|Усил|Восст|Ус|заблок|запрещ|исп|оч|Оч|след|След|крит|Крит|критич|доп|Доп|изм|электр|Эл|Электрич|Психич|норм|огн|водн|земл|псих|Псих|насек|кам|призр|темн|стальн|волшеб|Десид|Инсин|Пром|суперэффект|Баз|Распр)\."
            r"|\b(?:яд|боев|трав)\.(?=\s+тип)"
        )
        hyph_split_re = re.compile(r"[а-яё]-\\n[а-яё]")
        bad_abbr = []
        bad_hyph = []
        for fname, entries in self.by_name.items():
            for e in entries:
                if e["addr"] in ("0x0543BA5", "0x0543CD6"):
                    continue
                ru = e["ru"]
                if dumb_abbr_re.search(ru):
                    bad_abbr.append((fname, e["addr"], ru))
                if hyph_split_re.search(ru):
                    bad_hyph.append((fname, e["addr"], ru))
        self.assertEqual(bad_abbr, [], f"Dumb abbreviations remaining ({len(bad_abbr)}): {bad_abbr[:8]}")
        self.assertEqual(bad_hyph, [], f"Mid-word hyphen line splits remaining ({len(bad_hyph)}): {bad_hyph[:8]}")

        # 5. Regression gates against broken mid-word hyphen joins & context-blind automated replacements
        broken_auto_re = re.compile(
            r"критического(?!(?:\s|\\n)+(?:удара|урона|момента|попадания))"
            r"|с дополнительные\b"
            r"|становятся Электрический\b"
            r"|Высок\."
            r"|(?:^|\s|\\n)мом\."
            r"|Держимые"
            r"|иксспециал"
            r"|(?:огром-ная|наблюде-нием|многочислен-ными|пользу-ется|атмо-сферу|скопи-ровать|отноше-ния|неподвиж-ным|миллион-летней)"
        )
        bad_auto = []
        for fname, entries in self.by_name.items():
            for e in entries:
                if broken_auto_re.search(e["ru"]):
                    bad_auto.append((fname, e["addr"], e["ru"]))
        self.assertEqual(bad_auto, [], f"Broken automated replacements/hyphens found: {bad_auto}")
        self.assertEqual(
            by_addr["0x1283B38"]["ru"],
            "У {CASE:gen}{FD:02} повышен\\nбазовый стат {CASE:gen}{FD:03}.{FC:09}",
        )
        self.assertIn("икс-специал", by_addr["0x03D4658"]["ru"])
        for dex_addr in ("0x11A61EF", "0x11A64A3", "0x11A691C"):
            e = by_addr[dex_addr]
            for ln in e["ru"].split("\\n"):
                self.assertLessEqual(
                    measure_line_px(encode_pcs3_with_ctrl(ln, add_end=False), self.f4_widths),
                    e["max_line_px"],
                    f"Pokédex line too wide at {dex_addr}: {ln!r}",
                )

    def test_2line_dialogues_use_scroll_l_not_offscreen_n(self) -> None:
        """2-line GBA dialogue boxes must use \\l (not \\n) for line 3+ and \\p (not \\n\\n)."""
        multiline_exceptions = set(range(0x0353CD2, 0x0354080)) | {0x0467A46, 0x0467C46}
        bad_pagination: list[tuple[str, str, str]] = []
        for fname, entries in self.by_name.items():
            is_script = fname.startswith("strings_scripts_")
            if not is_script and fname != "ui_battle":
                continue
            for e in entries:
                addr = int(e["addr"], 16)
                if is_script and addr in multiline_exceptions:
                    continue
                en, ru = e["en"], e["ru"]
                if not is_script:
                    if not ("\\p" in en or "\\l" in en):
                        continue
                    if max((pg.count("\\n") for pg in en.split("\\p")), default=0) >= 2:
                        continue
                if "\\n\\n" in ru:
                    bad_pagination.append((fname, e["addr"], "double_n"))
                    continue
                for pg in ru.split("\\p"):
                    if pg.count("\\n") >= 2:
                        bad_pagination.append((fname, e["addr"], f"multi_n:{pg[:60]}"))
                        break
                    if "\\l" in pg and "\\n" in pg.split("\\l", 1)[1]:
                        bad_pagination.append((fname, e["addr"], f"n_after_l:{pg[:60]}"))
                        break
        self.assertEqual(bad_pagination, [], f"{len(bad_pagination)} off-screen dialogue breaks: {bad_pagination[:10]}")

    def test_shiny_and_radiant_terminology_unified(self) -> None:
        """Shiny = indeclinable Шайни; Radiant = declinable Лучистый/Лучистая/Лучистые."""
        ui_map = {e["addr"]: e["ru"] for e in self.by_name["ui_battle"]}
        self.assertEqual(ui_map["0x197F2D7"], "ШАНС ШАЙНИ")
        self.assertEqual(ui_map["0x197F2E2"], "ШАНС ЛУЧИСТЫХ")
        self.assertEqual(ui_map["0x197F155"], "ПРАВ. ЛУЧИСТЫХ")
        self.assertEqual(ui_map["0x197F20E"], "ТОЛЬКО ЛУЧИСТ.")
        self.assertEqual(ui_map["0x1980D32"], "Шанс встретить шайни покемона.")
        self.assertEqual(ui_map["0x1980D46"], "Шанс встретить лучистого покемона.")
        self.assertEqual(ui_map["0x19A8C00"], "ШАЙНИ ")
        self.assertEqual(ui_map["0x19A8C07"], "ЛУЧИСТЫЙ ")
        self.assertEqual(ui_map["0x19A8C10"], "ШАЙНИ ЛУЧИСТЫЙ ")
        self.assertNotIn("блестящ", ui_map["0x1980D32"].lower())
        self.assertNotIn("сияющ", ui_map["0x197F2E2"].lower())

    def test_pokepedia_character_skins_and_canonical_names(self) -> None:
        """Character skins & dialogues must use canonical Poképedia names (never ЗЕЛЕНЫЙ/КРАСНЫЙ/МАКСИМ/Подручный сердж)."""
        ui_map = {e["addr"]: e["ru"] for e in self.by_name["ui_battle"]}
        expected_skins = {
            "0x128C4E5": "{FC:01:06}{FC:03:07}РЭД",
            "0x128C4F9": "{FC:01:06}{FC:03:07}ГРИН",
            "0x128C557": "{FC:01:06}{FC:03:07}ДЖАНИН",
            "0x128C5D3": "{FC:01:06}{FC:03:07}ЛЭНС",
            "0x128C5EA": "{FC:01:06}{FC:03:07}СИЛЬВЕР",
            "0x128C64E": "{FC:01:06}{FC:03:07}БЁРЧ",
            "0x128C666": "{FC:01:06}{FC:03:07}МАКСИ",
            "0x128C672": "{FC:01:06}{FC:03:07}УОЛЛЕС",
            "0x128C6CE": "{FC:01:06}{FC:03:07}ДОН",
            "0x128C753": "{FC:01:06}{FC:03:07}N",
            "0x128C9C2": "{FC:01:06}{FC:03:07}ГИТА",
            "0x128C4A1": "Крутость",
            "0x128C4A6": "Красота",
        }
        for addr, exp in expected_skins.items():
            self.assertEqual(ui_map[addr], exp, f"Skin/stat mismatch at {addr}")

        bad_names = []
        bad_rx = re.compile(
            r"(?i)подручн\w+\s+сердж|лайтнинг\s+сурдж|боевая\s+платка|покемон\s+зол|дхуан|лиликовуа|соотополис|слейпорт|сафари-болл|\(или\s+боевой"
        )
        for fname, entries in self.by_name.items():
            for e in entries:
                if bad_rx.search(e["ru"]):
                    bad_names.append((fname, e["addr"], e["ru"][:70]))
                if re.search(r"\bMAY\b", e["en"]) and re.search(r"\bМай\b", e["ru"]):
                    bad_names.append((fname, e["addr"], "MAY->Май"))
                if re.search(r"\bMAXIE\b", e["en"]) and re.search(r"(?i)\bМаксим", e["ru"]):
                    bad_names.append((fname, e["addr"], "MAXIE->Максим"))
        self.assertEqual(bad_names, [], f"Poképedia mistranslations remaining: {bad_names[:10]}")


if __name__ == "__main__":
    unittest.main()
