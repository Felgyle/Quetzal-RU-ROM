"""Tests for Task 3: In-ROM DTE + 3-Prefix Dictionary Compression Engine."""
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

from tools.dte_codec import (
    DTE_1BYTE_CODES,
    DTE_2BYTE_ARGS,
    DTE_PREFIXES,
    DteTable,
    build_dictionary,
    compress_pcs3,
    decompress_pcs3,
    serialize_dte_table,
)

EXT_C_PATH = os.path.join(REPO_ROOT, "quetzal_ext.c")
ROM_PATH = os.path.join(REPO_ROOT, "Pokemon_Quetzal_RU.gba")

# Exact 1-byte PCS3 encoding table matching build_quetzal_ru_rom.py (no ROM build side effects)
SLOTS = (
    list(range(0x5E, 0x68))
    + list(range(0x69, 0x6F))
    + list(range(0x70, 0x77))
    + [0x78]
    + list(range(0x88, 0xA0))
)
UNIQUE_UP = list("БГДЁЖЗИЙЛПУФЦЧШЩЪЫЬЭЮЯ")
UNIQUE_LO = [ch for ch in "абвгдеёжзийклмнопрстуфхцчшщъыьэюя" if ch not in "аеорсух"]
UNIQUE_CYR = UNIQUE_UP + UNIQUE_LO
CHAR_TO_PCS3 = {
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
for _cyr, _lat in {
    "А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H", "О": "O",
    "Р": "P", "С": "C", "Т": "T", "Х": "X",
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x",
}.items():
    CHAR_TO_PCS3[_cyr] = CHAR_TO_PCS3[_lat]
for _ch, _code in zip(UNIQUE_CYR, SLOTS):
    CHAR_TO_PCS3[_ch] = _code


def enc_ru(s: str, add_end: bool = True) -> bytes:
    out = bytearray()
    for ch in s:
        if ch == "\n":
            out.append(0xFE)
        elif ch == "\f":
            out.append(0xFB)
        elif ch == "\v":
            out.append(0xFA)
        elif ch == "ß":
            out.extend([0xF5, 0x22])  # synthetic 0xF5 2-byte extended glyph
        elif ch == "ẞ":
            out.extend([0xF6, 0x37])  # synthetic 0xF6 2-byte extended glyph (arg in DTE_1BYTE_CODES!)
        else:
            out.append(CHAR_TO_PCS3[ch])
    if add_end:
        out.append(0xFF)
    return bytes(out)


# Representative English/Russian Pokémon dialog pairs for compression benchmarking
SAMPLE_DIALOG_PAIRS = [
    (
        "Welcome to the world of POKéMON! My name is BIRCH. People call me the POKéMON PROFESSOR.",
        "Добро пожаловать в мир покемонов! Меня зовут Берч. Все называют меня профессором покемонов.",
    ),
    (
        "This world is widely inhabited by creatures known as POKéMON. We humans live alongside POKéMON.",
        "Этот мир широко населён существами, известными как покемоны. Мы, люди, живём бок о бок с покемонами.",
    ),
    (
        "Welcome to our POKéMON CENTER! Would you like me to heal your tired POKéMON back to full health?",
        "Добро пожаловать в наш Центр покемонов! Хотите, чтобы я полностью вылечила ваших усталых покемонов?",
    ),
    (
        "Thank you for waiting. We have restored your tired POKéMON to full health. We hope to see you again!",
        "Спасибо за ожидание. Мы полностью восстановили здоровье ваших покемонов. Ждём вас снова!",
    ),
    (
        "Welcome to the POKé MART! How may I serve you today? Please take your time looking at our items.",
        "Добро пожаловать в Покемарт! Чем я могу вам помочь? Не торопитесь и выбирайте нужные предметы.",
    ),
    (
        "You can catch wild POKéMON by weakening them in battle and then throwing a POKé BALL at them!",
        "Вы можете поймать диких покемонов, ослабив их в битве, а затем бросив в них Покебол!",
    ),
    (
        "When your POKéMON gains enough experience points in battle, it will grow stronger and level up.",
        "Когда ваш покемон наберёт достаточно очков опыта в битве, он станет сильнее и повысит уровень.",
    ),
    (
        "Some POKéMON can even evolve into a completely new form when they reach a certain level or use a stone.",
        "Некоторые покемоны могут даже эволюционировать в новую форму, достигнув нужного уровня или с помощью камня.",
    ),
    (
        "A Trainer's bond with their POKéMON is the most important thing on any journey across the region.",
        "Связь тренера со своими покемонами - самая важная вещь в любом путешествии по всему региону.",
    ),
    (
        "Challenge the eight GYM LEADERS across the region to earn all eight BADGES and enter the POKéMON LEAGUE!",
        "Бросьте вызов восьми лидерам стадионов по всему региону, чтобы получить значки и попасть в Лигу покемонов!",
    ),
    (
        "If all of your POKéMON faint in battle, you will scurry back to the nearest POKéMON CENTER safely.",
        "Если все ваши покемоны потеряют сознание в битве, вы поспешите обратно в ближайший Центр покемонов.",
    ),
    (
        "Don't forget to save your adventure regularly from the START menu so you never lose your progress!",
        "Не забывайте регулярно сохранять своё приключение в меню паузы, чтобы никогда не потерять прогресс!",
    ),
    (
        "You can store extra POKéMON inside the PC Storage System whenever your party of six is completely full.",
        "Вы можете хранить лишних покемонов в системе хранения ПК, когда ваша команда из шести покемонов полна.",
    ),
    (
        "Check your POKéDEX often! It automatically records detailed information about every POKéMON you catch.",
        "Чаще проверяйте свой Покедекс! Он автоматически записывает подробные сведения о каждом пойманном покемоне.",
    ),
    (
        "Water-type moves are super effective against Fire-type POKéMON, while Grass-type moves beat Water types.",
        "Атаки водного типа суперэффективны против огненных покемонов, а травяные атаки побеждают водных покемонов.",
    ),
    (
        "Electric-type moves have no effect on Ground-type POKéMON, so always plan your team strategy carefully.",
        "Атаки электрического типа не действуют на покемонов земляного типа, поэтому всегда продумывайте стратегию команды.",
    ),
    (
        "Using a POTION during battle restores twenty HP to one of your injured POKéMON right away.",
        "Использование Зелья во время битвы сразу же восстанавливает двадцать ОЗ одному из ваших раненых покемонов.",
    ),
    (
        "Your rival has already headed north toward the next town to challenge the GYM LEADER there!",
        "Ваш соперник уже отправился на север к следующему городу, чтобы бросить вызов тамошнему лидеру стадиона!",
    ),
    (
        "Hey, wait! Don't go out into the tall grass without a POKéMON! Wild POKéMON live in the tall grass!",
        "Эй, стой! Не выходи в высокую траву без покемона! В высокой траве обитают дикие покемоны!",
    ),
    (
        "Congratulations! You defeated the GYM LEADER and earned the official GYM BADGE as proof of victory!",
        "Поздравляем! Вы победили лидера стадиона и получили официальный значок стадиона в знак вашей победы!",
    ),
    (
        "Wild PIKACHU appeared! Go, MUDKIP! What will MUDKIP do? Fight, Bag, POKéMON, or Run away safely?",
        "Появился дикий Пикачу! Вперёд, Мадкип! Что сделает Мадкип? Бой, Сумка, Покемоны или побег?",
    ),
    (
        "Team Aqua and Team Magma are plotting something dangerous near the volcano and the deep sea cavern.",
        "Команда Аква и Команда Магма замышляют что-то опасное возле вулкана и глубоководной пещеры.",
    ),
    (
        "Please bring this parcel to PROFESSOR OAK in the laboratory as soon as you arrive in the next town.",
        "Пожалуйста, доставьте эту посылку профессору Оуку в лабораторию, как только прибудете в следующий город.",
    ),
    (
        "Good morning! Your POKéMON are looking very energetic today. Have a wonderful adventure together!",
        "Доброе утро! Ваши покемоны сегодня выглядят очень бодрыми. Желаю вам чудесного приключения вместе!",
    ),
]


class PythonDteRenderModel:
    """Exact Python model of ext_render_fetch_next with sDte[32] per-window state."""

    def __init__(self, table: DteTable):
        self.table = table
        self.state = [[None, None] for _ in range(32)]  # [orig_next, (entry_bytes, pos)]

    def fetch_next(self, win_id: int, buf: bytes, cursor: int) -> tuple[int, int]:
        st = self.state[win_id & 31]
        if st[1] is not None and st[0] == (id(buf), cursor):
            entry, pos = st[1]
            ch = entry[pos]
            pos += 1
            if pos >= len(entry):
                st[1] = None
            else:
                st[1] = (entry, pos)
            return ch, cursor

        st[1] = None
        b = buf[cursor]
        cursor += 1

        if b in (0xF5, 0xF6):
            lo = buf[cursor]
            cursor += 1
            return ((2 if b == 0xF5 else 3) << 8) | lo, cursor

        if b in DTE_PREFIXES and cursor < len(buf):
            idx = self.table.index_for_2byte(b, buf[cursor])
            if idx is not None and idx < len(self.table.entries):
                entry = self.table.entries[idx]
                cursor += 1
                if len(entry) > 1:
                    st[0] = (id(buf), cursor)
                    st[1] = (entry, 1)
                return entry[0], cursor

        idx = self.table.index_for_1byte(b)
        if idx is not None and idx < len(self.table.entries):
            entry = self.table.entries[idx]
            if len(entry) > 1:
                st[0] = (id(buf), cursor)
                st[1] = (entry, 1)
            return entry[0], cursor

        return b, cursor


class TestDteCodec(unittest.TestCase):
    def test_no_token_collisions_with_vanilla_or_pcs3(self):
        # Forbidden bytes: space, vanilla icons/symbols, Pokéblock, arrows, Russian/ASCII PCS3, F5..FF
        forbidden = (
            {0x00, 0x1B, 0x2A, 0x2D, 0x2E, 0x34, 0x35, 0x36, 0x50, 0x53, 0x54, 0xEF, 0xF0}
            | set(range(0x55, 0x5A))
            | set(range(0x79, 0x7D))
            | set(range(0xF5, 0x100))
            | set(CHAR_TO_PCS3.values())
        )
        self.assertEqual(DTE_PREFIXES, (0xF2, 0xF3, 0xF4))
        self.assertGreaterEqual(len(DTE_1BYTE_CODES), 60)
        self.assertEqual(len(DTE_1BYTE_CODES), len(set(DTE_1BYTE_CODES)))

        for code in DTE_1BYTE_CODES:
            self.assertNotIn(code, forbidden, f"1-byte DTE code 0x{code:02X} collides with forbidden byte")
            self.assertNotIn(code, DTE_PREFIXES)
        for pfx in DTE_PREFIXES:
            self.assertNotIn(pfx, forbidden, f"DTE prefix 0x{pfx:02X} collides with forbidden byte")

        # 2-byte argument bytes must never be 0x00 or >= 0xF2 (safe for StringExpandPlaceholders & 0xF7)
        for arg in DTE_2BYTE_ARGS:
            self.assertGreaterEqual(arg, 0x01)
            self.assertLessEqual(arg, 0xF1)

    def test_round_trip_russian_control_codes_and_extended_glyphs(self):
        corpus = [enc_ru(ru) for _, ru in SAMPLE_DIALOG_PAIRS]
        tbl = build_dictionary(corpus)
        self.assertGreater(len(tbl.entries), 0)

        # Verify every dictionary entry is flat uncompressed 1-byte PCS3 (no control codes, no nested DTE, no F5/F6)
        dte_1_set = set(DTE_1BYTE_CODES)
        for i, entry in enumerate(tbl.entries):
            self.assertGreaterEqual(len(entry), 2, f"Entry {i} shorter than 2 bytes")
            for b in entry:
                self.assertNotIn(b, dte_1_set, f"Entry {i} contains nested 1-byte DTE 0x{b:02X}")
                self.assertLess(b, 0xF2, f"Entry {i} contains prefix/control byte 0x{b:02X}")

        # Complex edge-case strings with EVERY control code type + 0xF5/0xF6 + args matching DTE bytes!
        tricky_strings = [
            b"\xFF",
            b"",
            enc_ru("А"),
            enc_ru("МАМА: …Верно.\nВсе мальчики уходят из дома.\vТак говорили по ТВ.\fАх да, ПРОФ. ОУК рядом\nискал тебя."),
            # 0xFC with 0, 1, 2, and 3-byte args (deliberately using arg bytes in DTE_1BYTE_CODES & 0xF2..0xF4!)
            (
                b"\xFC\x01\x02"               # COLOR 0x02 (1 arg in DTE_1BYTE_CODES!)
                + enc_ru("Покемон ", False)
                + b"\xFC\x04\x01\x03\xF2"     # COLOR_HIGHLIGHT_SHADOW (3 args, includes 0x01, 0xF2!)
                + enc_ru("Пикачу", False)
                + b"\xFC\x0B\x37\x01"         # PLAY_BGM (2 args, both in DTE_1BYTE_CODES!)
                + b"\xFC\x10\xF3\x05"         # PLAY_SE (2 args, includes 0xF3!)
                + b"\xFC\x07"                 # RESET_FONT (0 args)
                + b"\xFC\x09"                 # PAUSE_UNTIL_PRESS (0 args)
                + b"\xFC\x11\x10"             # CLEAR 16 (1 arg)
                + b"\xFC\x15"                 # JPN (0 args)
                + b"\xFC\x16"                 # ENG (0 args)
                + enc_ru(" победил!", True)
            ),
            # 0xFD placeholders + 0xF7 dynamic placeholders + 0xF8/0xF9 icons
            (
                b"\xF8\x00" + enc_ru(" Привет, ", False)
                + b"\xFD\x01" + enc_ru("! ", False)
                + b"\xFD\x02" + enc_ru(" получил ", False)
                + b"\xF7\x03" + enc_ru(" и ", False)
                + b"\xF9\x04" + enc_ru(" в Покемарте!\nУдачи!\fПока!", True)
            ),
            # 0xF5 / 0xF6 extended glyphs (ß, ẞ) mixed with Russian prose
            enc_ru("Немецкая улица: Straße и GROẞE покемоны в мире покемонов!\nStraße!", True),
            # Unterminated string (no trailing 0xFF)
            enc_ru("Добро пожаловать в мир покемонов!", add_end=False),
        ]

        for raw in corpus + tricky_strings:
            comp = compress_pcs3(raw, tbl)
            self.assertLessEqual(len(comp), len(raw), f"Compression expanded string: {len(comp)} > {len(raw)}")
            decomp = decompress_pcs3(comp, tbl)
            self.assertEqual(decomp, raw, "Lossless round-trip failed!")

        # Empty table round-trip
        empty_tbl = build_dictionary([])
        self.assertEqual(empty_tbl.entries, [])
        sample = enc_ru("Добро пожаловать в мир покемонов!")
        self.assertEqual(compress_pcs3(sample, empty_tbl), sample)
        self.assertEqual(decompress_pcs3(sample, empty_tbl), sample)

    def test_compression_ratio_at_least_35_percent_and_fits_english(self):
        ru_raws = [enc_ru(ru) for _, ru in SAMPLE_DIALOG_PAIRS]
        en_raws = [enc_ru(en.replace("é", "e")) for en, _ in SAMPLE_DIALOG_PAIRS]

        tbl = build_dictionary(ru_raws)
        total_raw = sum(len(r) for r in ru_raws)
        comp_list = [compress_pcs3(r, tbl) for r in ru_raws]
        total_comp = sum(len(c) for c in comp_list)
        savings = (total_raw - total_comp) / total_raw

        self.assertGreaterEqual(
            savings,
            0.35,
            f"Expected >= 35% byte savings on Russian Pokémon corpus, got {savings*100:.1f}% ({total_comp}/{total_raw} B)",
        )

        fit_count = sum(1 for c, e in zip(comp_list, en_raws) if len(c) <= len(e))
        fit_ratio = fit_count / len(SAMPLE_DIALOG_PAIRS)
        self.assertGreaterEqual(
            fit_ratio,
            0.95,
            f"Expected >= 95% of Russian dialogs to fit in English length, got {fit_count}/{len(SAMPLE_DIALOG_PAIRS)} ({fit_ratio*100:.1f}%)",
        )

    def test_serialize_dte_table(self):
        corpus = [enc_ru(ru) for _, ru in SAMPLE_DIALOG_PAIRS]
        tbl = build_dictionary(corpus)
        raw_bin = serialize_dte_table(tbl)
        n = len(tbl.entries)
        self.assertGreater(n, 0)

        offs = struct.unpack_from(f"<{n}H", raw_bin, 0)
        blob = raw_bin[2 * n :]
        for i, expected in enumerate(tbl.entries):
            start = offs[i]
            end = blob.find(0xFF, start)
            self.assertNotEqual(end, -1, f"Entry {i} missing 0xFF terminator")
            self.assertEqual(blob[start:end], expected)

    def test_multi_window_concurrent_and_mid_token_restart_python_model(self):
        corpus = [enc_ru(ru) for _, ru in SAMPLE_DIALOG_PAIRS]
        tbl = build_dictionary(corpus)
        model = PythonDteRenderModel(tbl)

        raw_a = enc_ru("Добро пожаловать в мир покемонов! Покебол и Пикачу с ß и ẞ!")
        raw_b = enc_ru("Спасибо за ожидание. Мы полностью восстановили здоровье ваших покемонов!")
        comp_a = compress_pcs3(raw_a, tbl)
        comp_b = compress_pcs3(raw_b, tbl)

        # Ensure compression actually produced DTE tokens
        self.assertLess(len(comp_a), len(raw_a))
        self.assertLess(len(comp_b), len(raw_b))

        def expected_stream(raw: bytes) -> list[int]:
            out = []
            i = 0
            while i < len(raw):
                b = raw[i]
                if b in (0xF5, 0xF6):
                    out.append(((2 if b == 0xF5 else 3) << 8) | raw[i + 1])
                    i += 2
                else:
                    out.append(b)
                    i += 1
            return out

        exp_a = expected_stream(raw_a)
        exp_b = expected_stream(raw_b)

        # 1. Interleave window 0 and window 5 one char at a time
        cur_a, cur_b = 0, 0
        got_a, got_b = [], []
        done_a = done_b = False
        while not (done_a and done_b):
            if not done_a:
                ch, cur_a = model.fetch_next(0, comp_a, cur_a)
                got_a.append(ch)
                if ch == 0xFF:
                    done_a = True
            if not done_b:
                ch, cur_b = model.fetch_next(5, comp_b, cur_b)
                got_b.append(ch)
                if ch == 0xFF:
                    done_b = True

        self.assertEqual(got_a, exp_a)
        self.assertEqual(got_b, exp_b)

        # 2. Restart window 0 mid-token back to cursor 0 (SAME string!) while window 5 continues
        cur_a = 0
        cur_b = 0
        got_b2 = []
        # Advance win 0 until it is actively inside a DTE token (st[1] is not None)
        while model.state[0][1] is None and cur_a < len(comp_a):
            _, cur_a = model.fetch_next(0, comp_a, cur_a)
        self.assertIsNotNone(model.state[0][1], "Failed to pause mid-DTE-token")

        # Also start window 5 mid-token
        ch, cur_b = model.fetch_next(5, comp_b, cur_b)
        got_b2.append(ch)

        # Now restart window 0 from cursor 0!
        cur_a = 0
        got_a_restarted = []
        while True:
            ch, cur_a = model.fetch_next(0, comp_a, cur_a)
            got_a_restarted.append(ch)
            if ch == 0xFF:
                break
        self.assertEqual(got_a_restarted, exp_a, "Restarting window mid-token leaked stale DTE state!")

        # Finish window 5 and verify it was completely unaffected by window 0's restart
        while True:
            ch, cur_b = model.fetch_next(5, comp_b, cur_b)
            got_b2.append(ch)
            if ch == 0xFF:
                break
        self.assertEqual(got_b2, exp_b, "Window 5 state corrupted by window 0 restart!")

    def test_compiled_c_dte_runtime_multi_window_and_width(self):
        """Compile real C DTE functions from quetzal_ext.c for host and verify exact behavior."""
        with open(EXT_C_PATH, "r", encoding="utf-8") as f:
            src = f.read()

        # Verify required C symbols exist in quetzal_ext.c
        self.assertIn("ext_render_fetch_next", src)
        self.assertIn("ext_measure_dte_width", src)

        corpus = [enc_ru(ru) for _, ru in SAMPLE_DIALOG_PAIRS]
        tbl = build_dictionary(corpus)
        dte_bin = serialize_dte_table(tbl)
        n_entries = len(tbl.entries)

        def extract_fn(prefix: str) -> str:
            m = re.search(re.escape(prefix) + r"\s*\{", src)
            self.assertIsNotNone(m, f"Function `{prefix}` not found in quetzal_ext.c")
            brace = m.end() - 1
            depth = 0
            for pos in range(brace, len(src)):
                if src[pos] == "{":
                    depth += 1
                elif src[pos] == "}":
                    depth -= 1
                    if depth == 0:
                        return src[m.start() : pos + 1]
            raise AssertionError(f"Unclosed braces for `{prefix}`")

        fn_1idx = extract_fn("static inline int dte_1byte_idx(u8 b)")
        fn_2idx = extract_fn("static inline int dte_2byte_idx(u8 pfx, u8 arg)")
        fn_lookup = extract_fn("static const u8 *lookup_dte_entry(int idx)")
        fn_fetch = extract_fn("u32 ext_render_fetch_next(u8 *printer)")
        fn_width = extract_fn("u32 ext_measure_dte_width(u32 token, u32 widthFn)")

        # Verify GBA 32-bit printer windowId offset macro and verified unused EWRAM address
        self.assertRegex(
            src,
            r"#define\s+PRINTER_WIN_ID\(p\)\s+\(\(\(const u8 \*\)\(p\)\)\[4\]\s*&\s*31u\)",
            "PRINTER_WIN_ID must read windowId at printer[4] (TextPrinterTemplate.windowId)",
        )
        self.assertIn("0x0203FE00u", src, "DTE_STATE_BASE must be placed at verified unused EWRAM 0x0203FE00")
        self.assertIn("dte_offsets_addr", src)
        self.assertIn("dte_blob_addr", src)
        self.assertIn("dte_num_entries", src)

        # Compile and execute the REAL ext_render_fetch_next + lookup/index helpers on host!
        host_c = f"""
#include <stdint.h>
#include <stddef.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;

typedef struct {{
    uintptr_t dte_offsets_addr;
    uintptr_t dte_blob_addr;
    u16 dte_num_entries;
}} ExtHeader;

typedef struct {{
    const u8 *orig_next;
    const u8 *dict_ptr;
}} DteWindowState;

typedef struct {{
    const u8 *currentChar;
    u8 windowId;
}} HostPrinter;

static ExtHeader g_hdr;
static DteWindowState g_dte_state[32];

#define EXT_HDR (&g_hdr)
#define DTE_STATE_BASE (g_dte_state)
#define DTE_1BYTE_COUNT 65u
#define DTE_2BYTE_PER_PREFIX 241u
#define PRINTER_CUR_PTR(p) (&((HostPrinter *)(p))->currentChar)
#define PRINTER_WIN_ID(p)  (((const HostPrinter *)(p))->windowId & 31u)

static u32 dummy_width_fn(u32 ch, u32 isJpn) {{
    (void)isJpn;
    return (ch == 0x00u) ? 3u : (4u + (ch & 3u));
}}

#define CALL_WIDTH_FN(fn, ch, jpn) ((void)(fn), dummy_width_fn((ch), (jpn)))

{fn_1idx}
{fn_2idx}
{fn_lookup}
{fn_fetch}
{fn_width}

void host_init(const u8 *dte_bin, u16 num_entries) {{
    memset(g_dte_state, 0, sizeof(g_dte_state));
    g_hdr.dte_offsets_addr = (uintptr_t)dte_bin;
    g_hdr.dte_blob_addr = (uintptr_t)(dte_bin + (size_t)num_entries * 2u);
    g_hdr.dte_num_entries = num_entries;
}}

int host_win_active(u8 winId) {{
    return g_dte_state[winId & 31u].dict_ptr != NULL ? 1 : 0;
}}
"""
        class HostPrinter(ctypes.Structure):
            _fields_ = [("currentChar", ctypes.c_void_p), ("windowId", ctypes.c_uint8)]

        with tempfile.TemporaryDirectory() as tmpdir:
            c_path = os.path.join(tmpdir, "dte_host.c")
            so_path = os.path.join(tmpdir, "dte_host.so")
            with open(c_path, "w", encoding="utf-8") as f:
                f.write(host_c)
            subprocess.check_call(["clang", "-shared", "-fPIC", "-O2", c_path, "-o", so_path])
            lib = ctypes.CDLL(so_path)
            lib.host_init.argtypes = [ctypes.c_char_p, ctypes.c_uint16]
            lib.host_win_active.argtypes = [ctypes.c_uint8]
            lib.host_win_active.restype = ctypes.c_int
            lib.ext_render_fetch_next.argtypes = [ctypes.POINTER(HostPrinter)]
            lib.ext_render_fetch_next.restype = ctypes.c_uint32
            lib.ext_measure_dte_width.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
            lib.ext_measure_dte_width.restype = ctypes.c_uint32

            buf = ctypes.create_string_buffer(dte_bin, len(dte_bin))
            lib.host_init(buf, n_entries)

            def py_dummy_w(ch: int) -> int:
                return 3 if ch == 0x00 else (4 + (ch & 3))

            # 1. Verify EVERY SINGLE 1-byte and 2-byte entry matches exact pixel width sum
            for idx, entry in enumerate(tbl.entries):
                tok_bytes = tbl.token_for_index(idx)
                tok_val = tok_bytes[0] if len(tok_bytes) == 1 else ((tok_bytes[0] << 8) | tok_bytes[1])
                expected_w = sum(py_dummy_w(b) for b in entry)
                got_w = int(lib.ext_measure_dte_width(tok_val, 0))
                self.assertEqual(got_w, expected_w, f"Width mismatch for entry {idx} (tok=0x{tok_val:X})")

            # 1b. Verify unallocated 2-byte and 1-byte fallback matches ext_render_fetch_next!
            unalloc_2b = (0xF4 << 8) | 0xF0
            self.assertEqual(
                int(lib.ext_measure_dte_width(unalloc_2b, 0)),
                py_dummy_w(0xF4) + py_dummy_w(0xF0),
                "Unallocated 2-byte token width must sum both raw bytes",
            )
            self.assertEqual(
                int(lib.ext_measure_dte_width(0xBB, 0)),
                py_dummy_w(0xBB),
                "Non-DTE 1-byte fallback width must equal raw byte width",
            )

            # 2. Run REAL compiled C ext_render_fetch_next concurrently on two windows + mid-token restart!
            raw_a = enc_ru("Добро пожаловать в мир покемонов! Покебол и Пикачу с ß и ẞ!")
            raw_b = enc_ru("Спасибо за ожидание. Мы полностью восстановили здоровье ваших покемонов!")
            comp_a = compress_pcs3(raw_a, tbl)
            comp_b = compress_pcs3(raw_b, tbl)
            buf_a = ctypes.create_string_buffer(comp_a, len(comp_a))
            buf_b = ctypes.create_string_buffer(comp_b, len(comp_b))

            def exp_stream(raw: bytes) -> list[int]:
                out = []
                i = 0
                while i < len(raw):
                    b = raw[i]
                    if b in (0xF5, 0xF6):
                        out.append(((2 if b == 0xF5 else 3) << 8) | raw[i + 1])
                        i += 2
                    else:
                        out.append(b)
                        i += 1
                return out

            exp_a = exp_stream(raw_a)
            exp_b = exp_stream(raw_b)

            p0 = HostPrinter(ctypes.addressof(buf_a), 0)
            p5 = HostPrinter(ctypes.addressof(buf_b), 5)
            got_a, got_b = [], []
            done_a = done_b = False
            while not (done_a and done_b):
                if not done_a:
                    ch = int(lib.ext_render_fetch_next(ctypes.byref(p0)))
                    got_a.append(ch)
                    if ch == 0xFF:
                        done_a = True
                if not done_b:
                    ch = int(lib.ext_render_fetch_next(ctypes.byref(p5)))
                    got_b.append(ch)
                    if ch == 0xFF:
                        done_b = True
            self.assertEqual(got_a, exp_a)
            self.assertEqual(got_b, exp_b)

            # Mid-token restart on window 0 while window 5 runs
            p0 = HostPrinter(ctypes.addressof(buf_a), 0)
            p5 = HostPrinter(ctypes.addressof(buf_b), 5)
            while not lib.host_win_active(0):
                ch = int(lib.ext_render_fetch_next(ctypes.byref(p0)))
                self.assertNotEqual(ch, 0xFF, "Expected active DTE token before EOS")
            got_b2 = [int(lib.ext_render_fetch_next(ctypes.byref(p5)))]

            # Reset p0 back to start mid-token
            p0.currentChar = ctypes.addressof(buf_a)
            got_a2 = []
            while True:
                ch = int(lib.ext_render_fetch_next(ctypes.byref(p0)))
                got_a2.append(ch)
                if ch == 0xFF:
                    break
            self.assertEqual(got_a2, exp_a)

            while True:
                ch = int(lib.ext_render_fetch_next(ctypes.byref(p5)))
                got_b2.append(ch)
                if ch == 0xFF:
                    break
            self.assertEqual(got_b2, exp_b)

    def test_rom_dte_header_and_hooks(self):
        """Verify built Pokemon_Quetzal_RU.gba contains valid ExtHeader DTE table, hooks & compressed Mom dialogs."""
        self.assertTrue(os.path.exists(ROM_PATH), f"Built ROM not found at {ROM_PATH}")
        with open(ROM_PATH, "rb") as f:
            rom = f.read()
        self.assertEqual(len(rom), 33_554_432)

        # Verify ExtHeader @ 0x1FF9800 (44 bytes)
        DATA_BASE = 0x1FF9800
        GBA_ROM_BASE = 0x08000000
        _, _, _, _, _, _, _, _, dte_off_a, dte_blob_a, dte_num, _ = struct.unpack_from(
            "<HHIIIIIIIIHH", rom, DATA_BASE
        )
        self.assertGreater(dte_num, 0, "Expected populated DTE table in built ROM")
        self.assertGreaterEqual(dte_off_a, GBA_ROM_BASE + DATA_BASE)
        self.assertEqual(dte_blob_a, dte_off_a + 2 * dte_num)

        # Reconstruct DteTable directly from ROM bytes and verify Mom's compressed dialogs round-trip!
        dte_off = dte_off_a - GBA_ROM_BASE
        dte_blob = dte_blob_a - GBA_ROM_BASE
        offs = struct.unpack_from(f"<{dte_num}H", rom, dte_off)
        rom_entries = []
        for off in offs:
            end = rom.find(0xFF, dte_blob + off)
            self.assertNotEqual(end, -1)
            rom_entries.append(rom[dte_blob + off : end])
        rom_tbl = DteTable(entries=rom_entries)

        for addr, expected_text in (
            (0x043DCA0, "Мама: …Верно.\nВсе мальчики уходят из дома.\vТак говорили по ТВ.\fАх да, проф. Оук рядом\nискал тебя."),
            (0x043DD10, "Мама: …Верно.\nВсе девочки мечтают о пути.\vТак говорили по ТВ.\fАх да, проф. Оук рядом\nискал тебя."),
        ):
            end = rom.find(0xFF, addr)
            comp_bytes = rom[addr : end + 1]
            raw_expected = enc_ru(expected_text, add_end=True)
            self.assertLess(len(comp_bytes), len(raw_expected), "Expected Mom dialog to be DTE-compressed in ROM")
            self.assertEqual(decompress_pcs3(comp_bytes, rom_tbl), raw_expected)

        # Verify Thumb trampoline hooks for RenderText_fetch, GetStrWidth_loop, GetStrWidth_FD
        for off, label in ((0x005A4C, "RenderText_fetch"), (0x00617C, "GetStrWidth_loop"), (0x006204, "GetStrWidth_FD")):
            op0, op1, target = struct.unpack_from("<HHI", rom, off)
            self.assertEqual(op0, 0x4B00, f"{label}: expected ldr r3,[pc,#0]")
            self.assertEqual(op1, 0x4718, f"{label}: expected bx r3")
            self.assertEqual(target & 1, 1, f"{label}: missing Thumb bit")
            self.assertTrue(0x09FF5300 <= (target & ~1) < 0x09FF7A00, f"{label}: target out of hook range")

    def test_full_788_entry_all_three_prefix_banks_python_and_c(self):
        """Verify full 788-entry dictionary across 1-byte and 0xF2/0xF3/0xF4 banks in Python & compiled C."""
        # 788 unique, non-overlapping 3-byte PCS3 phrases: [A-Z][a-z][0-9]
        entries = [
            bytes((0xBB + (i // 260), 0xD5 + ((i // 10) % 26), 0xA1 + (i % 10)))
            for i in range(788)
        ]
        tbl = DteTable(entries=entries)
        self.assertEqual(len(tbl.entries), 788)

        boundary_cases = [
            (0, b"\x01"),
            (64, b"\x4F"),
            (65, b"\xF2\x01"),
            (305, b"\xF2\xF1"),
            (306, b"\xF3\x01"),
            (546, b"\xF3\xF1"),
            (547, b"\xF4\x01"),
            (787, b"\xF4\xF1"),
        ]
        for idx, expected_tok in boundary_cases:
            self.assertEqual(tbl.token_for_index(idx), expected_tok, f"Token mismatch at index {idx}")
            if len(expected_tok) == 1:
                self.assertEqual(tbl.index_for_1byte(expected_tok[0]), idx)
            else:
                self.assertEqual(tbl.index_for_2byte(expected_tok[0], expected_tok[1]), idx)

        # Compose message containing all 8 boundary entries + control codes + extended glyphs
        raw = (
            b"\x00".join(entries[idx] for idx, _ in boundary_cases)
            + b"\xFC\x01\x02"
            + entries[306]
            + b"\xFD\x01"
            + entries[547]
            + b"\xF5\x22\xF6\x37"
            + entries[787]
            + b"\xFF"
        )
        comp = compress_pcs3(raw, tbl)
        self.assertLess(len(comp), len(raw))
        for idx, expected_tok in boundary_cases:
            self.assertIn(expected_tok, comp, f"Boundary token for idx={idx} ({expected_tok.hex()}) not emitted")
        self.assertEqual(decompress_pcs3(comp, tbl), raw)

        # Compile and run real C ext_render_fetch_next + ext_measure_dte_width on full 788-entry binary!
        dte_bin = serialize_dte_table(tbl)
        with open(EXT_C_PATH, "r", encoding="utf-8") as f:
            src = f.read()

        def extract_fn(prefix: str) -> str:
            m = re.search(re.escape(prefix) + r"\s*\{", src)
            self.assertIsNotNone(m)
            depth = 0
            for pos in range(m.end() - 1, len(src)):
                if src[pos] == "{":
                    depth += 1
                elif src[pos] == "}":
                    depth -= 1
                    if depth == 0:
                        return src[m.start() : pos + 1]
            raise AssertionError(f"Unclosed braces for `{prefix}`")

        host_c = f"""
#include <stdint.h>
#include <stddef.h>
#include <string.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;

typedef struct {{
    uintptr_t dte_offsets_addr;
    uintptr_t dte_blob_addr;
    u16 dte_num_entries;
}} ExtHeader;

typedef struct {{
    const u8 *orig_next;
    const u8 *dict_ptr;
}} DteWindowState;

typedef struct {{
    const u8 *currentChar;
    u8 windowId;
}} HostPrinter;

static ExtHeader g_hdr;
static DteWindowState g_dte_state[32];

#define EXT_HDR (&g_hdr)
#define DTE_STATE_BASE (g_dte_state)
#define DTE_1BYTE_COUNT 65u
#define DTE_2BYTE_PER_PREFIX 241u
#define PRINTER_CUR_PTR(p) (&((HostPrinter *)(p))->currentChar)
#define PRINTER_WIN_ID(p)  (((const HostPrinter *)(p))->windowId & 31u)

static u32 dummy_width_fn(u32 ch, u32 isJpn) {{
    (void)isJpn;
    return (ch == 0x00u) ? 3u : (4u + (ch & 3u));
}}
#define CALL_WIDTH_FN(fn, ch, jpn) ((void)(fn), dummy_width_fn((ch), (jpn)))

{extract_fn("static inline int dte_1byte_idx(u8 b)")}
{extract_fn("static inline int dte_2byte_idx(u8 pfx, u8 arg)")}
{extract_fn("static const u8 *lookup_dte_entry(int idx)")}
{extract_fn("u32 ext_render_fetch_next(u8 *printer)")}
{extract_fn("u32 ext_measure_dte_width(u32 token, u32 widthFn)")}

void host_init(const u8 *bin, u16 num_entries) {{
    memset(g_dte_state, 0, sizeof(g_dte_state));
    g_hdr.dte_offsets_addr = (uintptr_t)bin;
    g_hdr.dte_blob_addr = (uintptr_t)(bin + (size_t)num_entries * 2u);
    g_hdr.dte_num_entries = num_entries;
}}
"""
        class HostPrinter(ctypes.Structure):
            _fields_ = [("currentChar", ctypes.c_void_p), ("windowId", ctypes.c_uint8)]

        with tempfile.TemporaryDirectory() as tmpdir:
            c_path = os.path.join(tmpdir, "dte_788.c")
            so_path = os.path.join(tmpdir, "dte_788.so")
            with open(c_path, "w", encoding="utf-8") as f:
                f.write(host_c)
            subprocess.check_call(["clang", "-shared", "-fPIC", "-O2", c_path, "-o", so_path])
            lib = ctypes.CDLL(so_path)
            lib.host_init.argtypes = [ctypes.c_char_p, ctypes.c_uint16]
            lib.ext_render_fetch_next.argtypes = [ctypes.POINTER(HostPrinter)]
            lib.ext_render_fetch_next.restype = ctypes.c_uint32
            lib.ext_measure_dte_width.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
            lib.ext_measure_dte_width.restype = ctypes.c_uint32

            bin_buf = ctypes.create_string_buffer(dte_bin, len(dte_bin))
            lib.host_init(bin_buf, 788)

            def py_w(ch: int) -> int:
                return 3 if ch == 0x00 else (4 + (ch & 3))

            # Verify ext_measure_dte_width across ALL 788 entries (including 0xF2, 0xF3, 0xF4 banks!)
            for idx, entry in enumerate(entries):
                tok = tbl.token_for_index(idx)
                tok_val = tok[0] if len(tok) == 1 else ((tok[0] << 8) | tok[1])
                self.assertEqual(
                    int(lib.ext_measure_dte_width(tok_val, 0)),
                    sum(py_w(b) for b in entry),
                    f"C width mismatch at idx={idx} (tok=0x{tok_val:X})",
                )

            # Verify ext_render_fetch_next decodes the boundary message across all 3 prefix banks
            # (modeling real RenderText, which consumes 0xFC/0xFD arg bytes directly from printer->currentChar)
            comp_buf = ctypes.create_string_buffer(comp, len(comp))
            p3 = HostPrinter(ctypes.addressof(comp_buf), 3)
            got = []
            while True:
                ch = int(lib.ext_render_fetch_next(ctypes.byref(p3)))
                got.append(ch)
                if ch == 0xFF:
                    break
                if ch == 0xFC:
                    sub = ctypes.c_uint8.from_address(p3.currentChar).value
                    p3.currentChar += 1
                    got.append(sub)
                    arg_cnt = 1 if sub == 0x01 else 0
                    for _ in range(arg_cnt):
                        got.append(ctypes.c_uint8.from_address(p3.currentChar).value)
                        p3.currentChar += 1
                elif ch in (0xFD, 0xF8, 0xF9):
                    got.append(ctypes.c_uint8.from_address(p3.currentChar).value)
                    p3.currentChar += 1

            expected = []
            i = 0
            while i < len(raw):
                if raw[i] in (0xF5, 0xF6):
                    expected.append(((2 if raw[i] == 0xF5 else 3) << 8) | raw[i + 1])
                    i += 2
                else:
                    expected.append(raw[i])
                    i += 1
            self.assertEqual(got, expected)

    def test_case_ext_tags_roundtrip_and_dte_atomic(self) -> None:
        from tools.dte_codec import fc_token_len
        from tools.extract_rom_strings import extract_ctrl_sig
        from tools.rom_anchors import TAG_CASE_EXT, TAG_CASE_GEN
        from tools.validate_translations import encode_pcs3_with_ctrl, measure_line_px

        for cname, expected_bytes in [
            ("gen", bytes(TAG_CASE_GEN)),
            ("dat", bytes((*TAG_CASE_EXT, 1))),
            ("acc", bytes((*TAG_CASE_EXT, 2))),
            ("ins", bytes((*TAG_CASE_EXT, 3))),
            ("pre", bytes((*TAG_CASE_EXT, 4))),
        ]:
            s = f"Что же делать {{CASE:{cname}}}{{FD:00}}?"
            raw = encode_pcs3_with_ctrl(s, add_end=True)
            pos = raw.index(0xFC)
            self.assertEqual(raw[pos : pos + len(expected_bytes)], expected_bytes)
            self.assertEqual(fc_token_len(raw, pos), len(expected_bytes))
            # Inline case tag does not pollute ctrl_sig
            self.assertEqual(extract_ctrl_sig(raw), [(0xFD, 0x00)])
            # Width ignores 0xFC 0x1B <case>
            plain_raw = encode_pcs3_with_ctrl("Что же делать {FD:00}?", add_end=True)
            widths = [6] * 256
            self.assertEqual(measure_line_px(raw, widths), measure_line_px(plain_raw, widths))

            # DTE must keep 0xFC 0x1B <case> atomic
            tbl = build_dictionary([raw] * 10, 16)
            comp = compress_pcs3(raw, tbl)
            self.assertIn(expected_bytes, comp)
            self.assertEqual(decompress_pcs3(comp, tbl), raw)


if __name__ == "__main__":
    unittest.main()
