"""Host unit tests for freestanding Russian GEN declension & gender engine."""
from __future__ import annotations

import ctypes
import subprocess
import unittest
from pathlib import Path

from tools.validate_translations import CHAR_TO_PCS3, encode_pcs3_1byte

REPO_ROOT = Path(__file__).resolve().parent.parent
DECL_C = REPO_ROOT / "quetzal_declension.c"
SO_PATH = Path("/tmp/libru_decl.so")

# Reverse map for readable assertion diffs (prefer Cyrillic over Latin only when unambiguous)
PCS3_TO_CHAR: dict[int, str] = {}
for _ch, _code in CHAR_TO_PCS3.items():
    if _code not in PCS3_TO_CHAR:
        PCS3_TO_CHAR[_code] = _ch


def _decode_pcs3(raw: bytes) -> str:
    return "".join(PCS3_TO_CHAR.get(b, f"<{b:02X}>") for b in raw)


def _assert_pcs3_eq(tc: unittest.TestCase, actual: bytes, expected_str: str, msg: str = "") -> None:
    expected = encode_pcs3_1byte(expected_str, add_end=False)
    if actual != expected:
        tc.fail(
            f"{msg}\n"
            f"  expected: {expected_str!r} ({expected.hex(' ')})\n"
            f"  actual:   {_decode_pcs3(actual)!r} ({actual.hex(' ')})"
        )


class TestDeclensionC(unittest.TestCase):
    lib: ctypes.CDLL

    @classmethod
    def setUpClass(cls) -> None:
        if not DECL_C.exists():
            raise FileNotFoundError(f"Missing {DECL_C}")
        cmd = [
            "clang",
            "-shared",
            "-fPIC",
            "-O2",
            "-Wall",
            "-Wextra",
            "-Werror",
            str(DECL_C),
            "-o",
            str(SO_PATH),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"Host compile failed:\n{res.stdout}\n{res.stderr}")
        cls.lib = ctypes.CDLL(str(SO_PATH))
        cls.lib.ru_decline_gen.argtypes = [
            ctypes.c_char_p,
            ctypes.c_uint32,
            ctypes.c_char_p,
            ctypes.c_uint32,
        ]
        cls.lib.ru_decline_gen.restype = ctypes.c_uint32

        cls.lib.ru_decline_case.argtypes = [
            ctypes.c_char_p,
            ctypes.c_uint32,
            ctypes.c_uint8,
            ctypes.c_char_p,
            ctypes.c_uint32,
        ]
        cls.lib.ru_decline_case.restype = ctypes.c_uint32

        cls.lib.ru_select_gender_branch.argtypes = [
            ctypes.c_char_p,
            ctypes.c_uint32,
            ctypes.c_char_p,
            ctypes.c_uint32,
            ctypes.c_uint8,
            ctypes.c_char_p,
            ctypes.c_uint32,
        ]
        cls.lib.ru_select_gender_branch.restype = ctypes.c_uint32

    def _decline(self, text: str, cap: int = 128, add_end_src: bool = False) -> bytes:
        src = encode_pcs3_1byte(text, add_end=add_end_src)
        buf = ctypes.create_string_buffer(b"\xAA" * (cap + 8), cap + 8)
        written = self.lib.ru_decline_gen(src, len(src), buf, cap)
        raw = buf.raw
        if cap > 0:
            self.assertLess(written, cap, f"written={written} must be < dst_cap={cap}")
            self.assertEqual(raw[written], 0xFF, f"Missing 0xFF terminator at index {written}")
            # Sentinel guard bytes past dst_cap must stay untouched
            self.assertEqual(raw[cap:], b"\xAA" * 8, "Buffer overflow past dst_cap!")
        return raw[:written]

    def _select_gender(self, male: str, female: str, is_female: int, cap: int = 64) -> bytes:
        m = encode_pcs3_1byte(male, add_end=False)
        f = encode_pcs3_1byte(female, add_end=False)
        buf = ctypes.create_string_buffer(b"\xAA" * (cap + 8), cap + 8)
        written = self.lib.ru_select_gender_branch(m, len(m), f, len(f), is_female, buf, cap)
        raw = buf.raw
        if cap > 0:
            self.assertLess(written, cap)
            self.assertEqual(raw[written], 0xFF)
            self.assertEqual(raw[cap:], b"\xAA" * 8)
        return raw[:written]

    def test_single_word_cases(self) -> None:
        cases = [
            ("Сквиртл", "Сквиртла"),
            ("Бульбазавр", "Бульбазавра"),
            ("Чармандер", "Чармандера"),
            ("Мяут", "Мяута"),
            ("Псайдак", "Псайдака"),
            ("Оникс", "Оникса"),
            ("Оук", "Оука"),
            ("Бурмалд", "Бурмалда"),
            ("Гардевуар", "Гардевуара"),
            ("Джоли", "Джоли"),
            ("Синтия", "Синтии"),
            ("Лапрас", "Лапраса"),
            ("Фенек", "Фенека"),
            ("Кроль", "Кроля"),
            ("Мышь", "Мыши"),
        ]
        for src, exp in cases:
            with self.subTest(src=src):
                _assert_pcs3_eq(self, self._decline(src), exp, f"{src} -> {exp}")

    def test_uppercase_cases(self) -> None:
        cases = [
            ("СКВИРТЛ", "СКВИРТЛА"),
            ("ОУК", "ОУКА"),
            ("БЛЮ", "БЛЮ"),
            ("МЭЙ", "МЭЙ"),
            ("АТАКА", "АТАКИ"),
            ("ВРАЖЕСКИЙ СКВИРТЛ", "ВРАЖЕСКОГО СКВИРТЛА"),
            ("ОГНЕННЫЙ УДАР", "ОГНЕННОГО УДАРА"),
            ("БЫСТРАЯ АТАКА", "БЫСТРОЙ АТАКИ"),
            ("КАМЕНЬ ОГНЯ", "КАМНЯ ОГНЯ"),
            ("ПОЛИЦЕЙСКИЙ", "ПОЛИЦЕЙСКОГО"),
        ]
        for src, exp in cases:
            with self.subTest(src=src):
                _assert_pcs3_eq(self, self._decline(src), exp, f"{src} -> {exp}")

    def test_indeclinables(self) -> None:
        names = [
            "Пикачу",
            "Риолу",
            "Иви",
            "Тогепи",
            "Кваксли",
            "Мэй",
            "Блю",
            "Миью",
            "Мью",
            "Пиджеотто",
            "Дитто",
            "Ломбре",
            "Деденне",
            "Флабебе",
            "Хердье",
            "Эскавалье",
            "Мэи",
        ]
        for name in names:
            with self.subTest(name=name):
                _assert_pcs3_eq(self, self._decline(name), name, f"indeclinable {name}")

    def test_multiword_phrases(self) -> None:
        cases = [
            ("Вражеский Сквиртл", "Вражеского Сквиртла"),
            ("Дикий Пикачу", "Дикого Пикачу"),
            ("Вражеская Вульпикс", "Вражеской Вульпикс"),
            ("Камень огня", "Камня огня"),
            ("Чёрный пояс", "Чёрного пояса"),
            ("Юный Джоуи", "Юного Джоуи"),
            ("Огненный удар", "Огненного удара"),
            ("Быстрая атака", "Быстрой атаки"),
            ("Макс. зелье", "Макс. зелья"),
            ("Полное лечение", "Полного лечения"),
            ("Сладкое сердце", "Сладкого сердца"),
            ("Большой корень", "Большого корня"),
            ("Священный огонь", "Священного огня"),
            ("Солнечный день", "Солнечного дня"),
            ("Ночная тень", "Ночной тени"),
            ("Звёздная пыль", "Звёздной пыли"),
            ("Древняя медь", "Древней меди"),
            ("Свежая вода", "Свежей воды"),
            ("Древнее серебро", "Древнего серебра"),
        ]
        for src, exp in cases:
            with self.subTest(src=src):
                _assert_pcs3_eq(self, self._decline(src), exp, f"{src} -> {exp}")

    def test_fleeting_vowels_and_irregulars(self) -> None:
        cases = [
            ("Лёд", "Льда"),
            ("Огонь", "Огня"),
            ("Пёс", "Пса"),
            ("Ветер", "Ветра"),
            ("Боец", "Бойца"),
            ("Пинок", "Пинка"),
            ("Тень", "Тени"),
            ("Перо", "Пера"),
            ("Кольцо", "Кольца"),
            ("парень", "парня"),
            ("Парень", "Парня"),
            ("кровь", "крови"),
            ("песнь", "песни"),
            ("путь", "пути"),
        ]
        for src, exp in cases:
            with self.subTest(src=src):
                _assert_pcs3_eq(self, self._decline(src), exp, f"{src} -> {exp}")

    def test_preposition_hyphen_latin_and_empty(self) -> None:
        cases = [
            ("Покебол с сетью", "Покебола с сетью"),
            ("Мазь от ожогов", "Мази от ожогов"),
            ("Пинок в прыжке", "Пинка в прыжке"),
            ("В панцирь", "В панцирь"),
            ("Удар-пуля", "Удара-пули"),
            ("Мастер-бол", "Мастер-бола"),
            ("Ультра-бол", "Ультра-бола"),
            ("Супер-зелье", "Супер-зелья"),
            ("МАСТЕР-БОЛ", "МАСТЕР-БОЛА"),
            ("Мастер", "Мастера"),
            ("Ярко-красный луч", "Ярко-красного луча"),
            ("Тёмно-синяя атака", "Тёмно-синей атаки"),
            ("Тёмно-голубой шар", "Тёмно-голубого шара"),
            ("-", "-"),
            ("Джангмо-о", "Джангмо-о"),
            ("TM-01", "TM-01"),
            ("A-B", "A-B"),
            ("Зелье +", "Зелья +"),
            (" Сквиртл ", " Сквиртла "),
            ("BLUE", "BLUE"),
            ("A", "A"),
            ("", ""),
            ("TM01", "TM01"),
            ("X", "X"),
            ("HP", "HP"),
        ]
        for src, exp in cases:
            with self.subTest(src=src):
                _assert_pcs3_eq(self, self._decline(src), exp, f"{src} -> {exp}")

    def test_stops_at_0xff_within_src_len(self) -> None:
        src = encode_pcs3_1byte("Сквиртл", add_end=True) + encode_pcs3_1byte("Иви", add_end=False)
        buf = ctypes.create_string_buffer(64)
        written = self.lib.ru_decline_gen(src, len(src), buf, 64)
        _assert_pcs3_eq(self, buf.raw[:written], "Сквиртла", "must stop at embedded 0xFF")

    def test_tight_buffer_cap_truncation(self) -> None:
        src = encode_pcs3_1byte("Вражеский Сквиртл", add_end=False)
        for cap in (1, 2, 3, 4, 8, 12):
            with self.subTest(cap=cap):
                buf = ctypes.create_string_buffer(b"\xAA" * (cap + 8), cap + 8)
                written = self.lib.ru_decline_gen(src, len(src), buf, cap)
                self.assertLessEqual(written, cap - 1)
                self.assertEqual(buf.raw[written], 0xFF)
                self.assertEqual(buf.raw[cap:], b"\xAA" * 8)

        # cap == 0 must write nothing and return 0
        buf0 = ctypes.create_string_buffer(b"\xAA" * 8, 8)
        self.assertEqual(self.lib.ru_decline_gen(src, len(src), buf0, 0), 0)
        self.assertEqual(buf0.raw, b"\xAA" * 8)

        # Exact-fit boundary when GEN adds +1 byte ("Мяут" 4B -> "Мяута" 5B)
        myaut = encode_pcs3_1byte("Мяут", add_end=False)
        buf5 = ctypes.create_string_buffer(b"\xAA" * 13, 13)
        w5 = self.lib.ru_decline_gen(myaut, len(myaut), buf5, 5)
        self.assertEqual(w5, 4)
        self.assertEqual(buf5.raw[4], 0xFF)
        self.assertEqual(buf5.raw[5:], b"\xAA" * 8)
        _assert_pcs3_eq(self, buf5.raw[:4], "Мяут")

        buf6 = ctypes.create_string_buffer(b"\xAA" * 14, 14)
        w6 = self.lib.ru_decline_gen(myaut, len(myaut), buf6, 6)
        self.assertEqual(w6, 5)
        self.assertEqual(buf6.raw[5], 0xFF)
        self.assertEqual(buf6.raw[6:], b"\xAA" * 8)
        _assert_pcs3_eq(self, buf6.raw[:5], "Мяута")

        # NULL src with valid dst writes empty 0xFF string; NULL dst returns 0
        buf_null = ctypes.create_string_buffer(b"\xAA" * 8, 8)
        self.assertEqual(self.lib.ru_decline_gen(None, 5, buf_null, 4), 0)
        self.assertEqual(buf_null.raw[0], 0xFF)
        self.assertEqual(self.lib.ru_decline_gen(src, len(src), None, 8), 0)

    def test_gender_branch_selection(self) -> None:
        _assert_pcs3_eq(self, self._select_gender("использовал", "использовала", 0), "использовал")
        _assert_pcs3_eq(self, self._select_gender("использовал", "использовала", 1), "использовала")
        _assert_pcs3_eq(self, self._select_gender("использовал", "использовала", 2), "использовал")
        _assert_pcs3_eq(self, self._select_gender("использовал", "использовала", 255), "использовал")

        # Empty masculine branch (e.g. "поймал{G:|а}")
        _assert_pcs3_eq(self, self._select_gender("", "а", 0), "")
        _assert_pcs3_eq(self, self._select_gender("", "а", 1), "а")
        _assert_pcs3_eq(self, self._select_gender("", "а", 2), "")

        # Embedded 0xFF stops copy early
        m_ff = encode_pcs3_1byte("ушёл", add_end=True) + encode_pcs3_1byte("хвост", add_end=False)
        f_ff = encode_pcs3_1byte("ушла", add_end=True) + encode_pcs3_1byte("хвост", add_end=False)
        buf_ff = ctypes.create_string_buffer(b"\xAA" * 32, 32)
        wm = self.lib.ru_select_gender_branch(m_ff, len(m_ff), f_ff, len(f_ff), 0, buf_ff, 32)
        _assert_pcs3_eq(self, buf_ff.raw[:wm], "ушёл")
        self.assertEqual(buf_ff.raw[wm], 0xFF)
        wf = self.lib.ru_select_gender_branch(m_ff, len(m_ff), f_ff, len(f_ff), 1, buf_ff, 32)
        _assert_pcs3_eq(self, buf_ff.raw[:wf], "ушла")
        self.assertEqual(buf_ff.raw[wf], 0xFF)

        # NULL male/female/dst safety
        buf_n = ctypes.create_string_buffer(b"\xAA" * 8, 8)
        self.assertEqual(self.lib.ru_select_gender_branch(None, 5, f_ff, len(f_ff), 0, buf_n, 8), 0)
        self.assertEqual(buf_n.raw[0], 0xFF)
        self.assertEqual(self.lib.ru_select_gender_branch(m_ff, len(m_ff), None, 5, 1, buf_n, 8), 0)
        self.assertEqual(buf_n.raw[0], 0xFF)
        self.assertEqual(self.lib.ru_select_gender_branch(m_ff, len(m_ff), f_ff, len(f_ff), 0, None, 8), 0)

        # Tight cap on gender branch (cap=4, cap=1, cap=0)
        m = encode_pcs3_1byte("использовал", add_end=False)
        f = encode_pcs3_1byte("использовала", add_end=False)
        buf = ctypes.create_string_buffer(b"\xAA" * 12, 12)
        w = self.lib.ru_select_gender_branch(m, len(m), f, len(f), 1, buf, 4)
        self.assertEqual(w, 3)
        self.assertEqual(buf.raw[3], 0xFF)
        self.assertEqual(buf.raw[4:], b"\xAA" * 8)

        buf1 = ctypes.create_string_buffer(b"\xAA" * 9, 9)
        self.assertEqual(self.lib.ru_select_gender_branch(m, len(m), f, len(f), 1, buf1, 1), 0)
        self.assertEqual(buf1.raw[0], 0xFF)
        self.assertEqual(buf1.raw[1:], b"\xAA" * 8)

        buf0 = ctypes.create_string_buffer(b"\xAA" * 8, 8)
        self.assertEqual(self.lib.ru_select_gender_branch(m, len(m), f, len(f), 1, buf0, 0), 0)
        self.assertEqual(buf0.raw, b"\xAA" * 8)

    def _decline_case(self, text: str, case_id: int, cap: int = 128, add_end_src: bool = False) -> bytes:
        src = encode_pcs3_1byte(text, add_end=add_end_src)
        buf = ctypes.create_string_buffer(b"\xAA" * (cap + 8), cap + 8)
        written = self.lib.ru_decline_case(src, len(src), case_id, buf, cap)
        raw = buf.raw
        if cap > 0:
            self.assertLess(written, cap, f"written={written} must be < dst_cap={cap}")
            self.assertEqual(raw[written], 0xFF, f"Missing 0xFF terminator at index {written}")
            self.assertEqual(raw[cap:], b"\xAA" * 8, "Buffer overflow past dst_cap!")
        return raw[:written]

    def test_exceptions_symbol_exported(self) -> None:
        count = ctypes.c_uint32.in_dll(self.lib, "kDeclExceptionsCount").value
        self.assertGreater(count, 10)
        # Ensure kDeclExceptions symbol exists
        _ = ctypes.c_void_p.in_dll(self.lib, "kDeclExceptions")

    def test_five_oblique_cases_nicknames_and_names(self) -> None:
        # case_id: 0=GEN, 1=DAT, 2=ACC(anim), 3=INS, 4=PRE
        rows = [
            # (nom, GEN, DAT, ACC, INS, PRE)
            ("Чмошник", "Чмошника", "Чмошнику", "Чмошника", "Чмошником", "Чмошнике"),
            ("Бурмалд", "Бурмалда", "Бурмалду", "Бурмалда", "Бурмалдом", "Бурмалде"),
            ("Оук", "Оука", "Оуку", "Оука", "Оуком", "Оуке"),
            ("Бульбазавр", "Бульбазавра", "Бульбазавру", "Бульбазавра", "Бульбазавром", "Бульбазавре"),
            ("ЧМОШНИК", "ЧМОШНИКА", "ЧМОШНИКУ", "ЧМОШНИКА", "ЧМОШНИКОМ", "ЧМОШНИКЕ"),
            ("Аня", "Ани", "Ане", "Аню", "Аней", "Ане"),
            ("Маша", "Маши", "Маше", "Машу", "Машей", "Маше"),
            ("Катя", "Кати", "Кате", "Катю", "Катей", "Кате"),
            ("Синтия", "Синтии", "Синтии", "Синтию", "Синтией", "Синтии"),
            ("Кроль", "Кроля", "Кролю", "Кроля", "Кролем", "Кроле"),
            ("Мышь", "Мыши", "Мыши", "Мышь", "Мышью", "Мыши"),
            ("Боец", "Бойца", "Бойцу", "Бойца", "Бойцом", "Бойце"),
            ("Пёс", "Пса", "Псу", "Пса", "Псом", "Псе"),
            ("Лев", "Льва", "Льву", "Льва", "Львом", "Льве"),
            ("путь", "пути", "пути", "путь", "путём", "пути"),
            ("Путь", "Пути", "Пути", "Путь", "Путём", "Пути"),
            ("Алё", "Алё", "Алё", "Алё", "Алё", "Алё"),
            ("Вражеский Сквиртл", "Вражеского Сквиртла", "Вражескому Сквиртлу", "Вражеского Сквиртла", "Вражеским Сквиртлом", "Вражеском Сквиртле"),
            ("Дикая Пиджи", "Дикой Пиджи", "Дикой Пиджи", "Дикую Пиджи", "Дикой Пиджи", "Дикой Пиджи"),
            # Indeclinables & Latin/digit nicknames stay untouched in all 5 cases
            ("Риолу", "Риолу", "Риолу", "Риолу", "Риолу", "Риолу"),
            ("Пикачу", "Пикачу", "Пикачу", "Пикачу", "Пикачу", "Пикачу"),
            ("Иви", "Иви", "Иви", "Иви", "Иви", "Иви"),
            ("Мэй", "Мэй", "Мэй", "Мэй", "Мэй", "Мэй"),
            ("Блю", "Блю", "Блю", "Блю", "Блю", "Блю"),
            ("Ash", "Ash", "Ash", "Ash", "Ash", "Ash"),
            ("Pikachu2", "Pikachu2", "Pikachu2", "Pikachu2", "Pikachu2", "Pikachu2"),
        ]
        for nom, gen, dat, acc, ins, pre in rows:
            for cid, exp in enumerate((gen, dat, acc, ins, pre)):
                with self.subTest(nom=nom, case_id=cid):
                    _assert_pcs3_eq(self, self._decline_case(nom, cid), exp, f"{nom} case={cid}")

        # Unknown case_id >= 5 passes input through unchanged and respects tight cap
        _assert_pcs3_eq(self, self._decline_case("Чмошник", 99), "Чмошник")
        _assert_pcs3_eq(self, self._decline_case("Чмошник", 1, cap=5), "Чмош")

    def _decline_mode(self, text: str, case_id: int, mode: int, cap: int = 128) -> bytes:
        fn = self.lib.ru_decline_case_with_mode
        fn.argtypes = [ctypes.c_char_p, ctypes.c_uint32, ctypes.c_uint8, ctypes.c_uint8, ctypes.c_char_p, ctypes.c_uint32]
        fn.restype = ctypes.c_uint32
        src = encode_pcs3_1byte(text, add_end=False)
        buf = ctypes.create_string_buffer(b"\xAA" * (cap + 8), cap + 8)
        written = fn(src, len(src), case_id, mode, buf, cap)
        self.assertLess(written, cap)
        self.assertEqual(buf.raw[written], 0xFF)
        self.assertEqual(buf.raw[cap:], b"\xAA" * 8)
        return buf.raw[:written]

    def test_four_pronoun_declension_modes(self) -> None:
        # Modes: 0=DEFAULT (♂/⚥), 1=FEM (♀), 2=INDECL (🜬)
        # Cases: 0=GEN, 1=DAT, 2=ACC, 3=INS, 4=PRE
        # 1. RU_DECL_MODE_FEM (1): consonant & -й names stay indeclinable; -а/-я use 1st; -ь uses 3rd fem
        fem_cases = [
            ("Бурмалд", 3, "Бурмалд"),
            ("Бурмалд", 0, "Бурмалд"),
            ("Лиф", 3, "Лиф"),
            ("Дон", 3, "Дон"),
            ("Джой", 3, "Джой"),
            ("Анна", 0, "Анны"),
            ("Анна", 3, "Анной"),
            ("Саша", 3, "Сашей"),
            ("Адель", 0, "Адели"),
            ("Адель", 3, "Аделью"),
            ("Риолу", 3, "Риолу"),
        ]
        for nom, cid, exp in fem_cases:
            with self.subTest(mode="FEM", nom=nom, cid=cid):
                _assert_pcs3_eq(self, self._decline_mode(nom, cid, 1), exp)

        # 2. RU_DECL_MODE_DEFAULT (0): masculine/natural declension
        def_cases = [
            ("Бурмалд", 3, "Бурмалдом"),
            ("Анна", 3, "Анной"),
            ("Саша", 3, "Сашей"),
            ("Адель", 3, "Аделем"),
            ("Андрей", 3, "Андреем"),
            ("Риолу", 3, "Риолу"),
        ]
        for nom, cid, exp in def_cases:
            with self.subTest(mode="DEFAULT", nom=nom, cid=cid):
                _assert_pcs3_eq(self, self._decline_mode(nom, cid, 0), exp)

        # 3. RU_DECL_MODE_INDECL (2): strictly unchanged in ALL 5 cases for ANY name
        for nom in ("Бурмалд", "Анна", "Саша", "Адель", "Андрей", "Риолу"):
            for cid in range(5):
                with self.subTest(mode="INDECL", nom=nom, cid=cid):
                    _assert_pcs3_eq(self, self._decline_mode(nom, cid, 2), nom)


if __name__ == "__main__":
    unittest.main()
