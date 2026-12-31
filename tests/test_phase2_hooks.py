"""Phase 2 hook integration tests: declension, battle sex lookup, DTE+tag safety, NS fixes & menu layout."""
from __future__ import annotations

import ctypes
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from tools.rom_anchors import (
    HOOK_ADDRS,
    TAG_CASE_EXT,
    TAG_CASE_GEN,
    TAG_GENDER_MF,
)
from tools.validate_translations import CHAR_TO_PCS3, encode_pcs3_1byte

EXT_C_PATH = os.path.join(REPO_ROOT, "quetzal_ext.c")
DECL_C_PATH = os.path.join(REPO_ROOT, "quetzal_declension.c")
STUBS_S_PATH = os.path.join(REPO_ROOT, "stubs.s")
LINK_LD_PATH = os.path.join(REPO_ROOT, "link.ld")
BUILD_PY_PATH = os.path.join(REPO_ROOT, "build_quetzal_ru_rom.py")
ROM_PATH = os.path.join(REPO_ROOT, "Pokemon_Quetzal_RU.gba")

GBA_ROM_BASE = 0x08000000
CODE_BASE = 0x1FF5300


def _read_text(path: str) -> str:
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _parse_data_base() -> int:
    src = _read_text(BUILD_PY_PATH)
    m = re.search(r"^DATA_BASE\s*=\s*(0x[0-9A-Fa-f]+)", src, re.MULTILINE)
    assert m is not None, "DATA_BASE not found in build_quetzal_ru_rom.py"
    return int(m.group(1), 16)


def _decode_pcs3_plain(bs: bytes) -> str:
    inv = {code: ch for ch, code in CHAR_TO_PCS3.items()}
    out = []
    for b in bs:
        if b == 0xFF:
            break
        out.append(inv.get(b, f"<{b:02X}>"))
    return "".join(out)


def _compile_host_harness() -> tuple[ctypes.CDLL, str]:
    """Compile real quetzal_ext.c + quetzal_declension.c with -DQUETZAL_HOST_TEST."""
    harness_c = r"""
#include <stdint.h>
#include <string.h>
#include "quetzal_declension.h"

/* Host mock globals matching quetzal_ext.c QUETZAL_HOST_TEST hooks */
u8 host_battle_mons[4 * 0x60];
u8 host_battler_attacker;
u8 host_battler_target;
u8 host_effect_battler;
u8 host_battle_scripting[0x30];
u8 host_save_block2[0x20];
u8 *host_save_block2_ptr = host_save_block2;
u8 host_species_info[1536 * 0x24];
u8 host_string_var1[64];
u8 host_string_var2[64];
u8 host_string_var3[64];
u8 host_ns_buf[0x2000];
u8 host_ns_template[16];
const u8 *host_ns_title_ptr = 0;
u8 host_ns_last_title[96];
u8 host_species_name_buf[64];

/* Host DTE dictionary mock */
static u16 host_dte_offsets[32];
static u8  host_dte_blob[512];
static u32 host_dte_blob_len = 0;
static u16 host_dte_count = 0;

typedef struct {
    u16 num_f9;
    u16 num_pages;
    uintptr_t f9_offsets_addr;
    uintptr_t f9_blob_addr;
    uintptr_t f1_map_addr;
    uintptr_t f1_blob_addr;
    uintptr_t kb_pages_addr;
    uintptr_t kb_names_addr;
    uintptr_t dte_offsets_addr;
    uintptr_t dte_blob_addr;
    u16 dte_num_entries;
    u16 dte_reserved;
    u16 glyph_u16_intersex;
    u16 glyph_u16_nonbinary;
} HostExtHeader;

HostExtHeader host_ext_hdr;

/* Mock placeholder buffers for GetExpandedPlaceholder & call_orig_battle_str_expand */
static u8 host_placeholders[64][96];

void host_reset(void) {
    memset(host_battle_mons, 0, sizeof(host_battle_mons));
    host_battler_attacker = 0;
    host_battler_target = 1;
    host_effect_battler = 0;
    memset(host_battle_scripting, 0, sizeof(host_battle_scripting));
    memset(host_save_block2, 0, sizeof(host_save_block2));
    host_save_block2_ptr = host_save_block2;
    memset(host_species_info, 0, sizeof(host_species_info));
    memset(host_string_var1, 0xFF, sizeof(host_string_var1));
    memset(host_string_var2, 0xFF, sizeof(host_string_var2));
    memset(host_string_var3, 0xFF, sizeof(host_string_var3));
    memset(host_ns_buf, 0, sizeof(host_ns_buf));
    memset(host_ns_template, 0, sizeof(host_ns_template));
    memset(host_ns_last_title, 0xFF, sizeof(host_ns_last_title));
    memset(host_species_name_buf, 0xFF, sizeof(host_species_name_buf));
    memset(host_placeholders, 0xFF, sizeof(host_placeholders));
    memset(host_dte_offsets, 0, sizeof(host_dte_offsets));
    memset(host_dte_blob, 0xFF, sizeof(host_dte_blob));
    host_dte_blob_len = 0;
    host_dte_count = 0;
    memset(&host_ext_hdr, 0, sizeof(host_ext_hdr));
    host_ext_hdr.num_pages = 21;
    host_ext_hdr.dte_offsets_addr = (uintptr_t)host_dte_offsets;
    host_ext_hdr.dte_blob_addr = (uintptr_t)host_dte_blob;
    host_ext_hdr.dte_num_entries = 0;
}

void host_add_dte(const u8 *data, u32 len) {
    if (host_dte_count >= 32 || host_dte_blob_len + len + 1 > sizeof(host_dte_blob)) return;
    host_dte_offsets[host_dte_count] = (u16)host_dte_blob_len;
    memcpy(host_dte_blob + host_dte_blob_len, data, len);
    host_dte_blob[host_dte_blob_len + len] = 0xFFu;
    host_dte_blob_len += len + 1u;
    host_dte_count++;
    host_ext_hdr.dte_num_entries = host_dte_count;
}

void host_set_species_ratio(u16 species, u8 ratio) {
    if (species < 1536) {
        host_species_info[(u32)species * 0x24u + 0x12u] = ratio;
    }
}

void host_set_battle_mon(u8 battler, u16 species, u32 personality) {
    if (battler >= 4) return;
    u8 *m = host_battle_mons + (u32)battler * 0x60u;
    memcpy(m + 0x00u, &species, 2);
    memcpy(m + 0x4Cu, &personality, 4);
}

void host_set_battlers(u8 atk, u8 tgt, u8 eff, u8 scr) {
    host_battler_attacker = atk;
    host_battler_target = tgt;
    host_effect_battler = eff;
    host_battle_scripting[0x17u] = scr;
}

void host_set_player_gender(u8 gender, u8 null_sb2) {
    host_save_block2[0x08u] = gender;
    host_save_block2_ptr = null_sb2 ? 0 : host_save_block2;
}

void host_set_placeholder(u8 id, const u8 *data, u32 len) {
    if (id >= 64) return;
    u32 n = len < 95 ? len : 95;
    memcpy(host_placeholders[id], data, n);
    host_placeholders[id][n] = 0xFFu;
}

const u8 *host_get_expanded_placeholder(u32 id) {
    if (id == 2u) return host_string_var1;
    if (id == 3u) return host_string_var2;
    if (id == 4u) return host_string_var3;
    if (id < 64u) return host_placeholders[id];
    return host_placeholders[0];
}

u32 host_orig_battle_str_expand(const u8 *src, u8 *dst) {
    u32 out = 0;
    while (*src != 0xFFu && out < 250u) {
        u8 b = *src++;
        if (b == 0xFDu) {
            u8 pid = *src++;
            const u8 *p = (pid < 64u) ? host_placeholders[pid] : host_placeholders[0];
            while (*p != 0xFFu && out < 250u) dst[out++] = *p++;
        } else {
            dst[out++] = b;
        }
    }
    dst[out++] = 0xFFu;
    return out;
}

const u8 *host_get_species_name(u16 species) {
    (void)species;
    return host_species_name_buf;
}

void host_add_text_printer_param(u8 win, u8 font, const u8 *str, u8 x, u8 y, u8 speed, void *cb) {
    (void)win; (void)font; (void)x; (void)y; (void)speed; (void)cb;
    u32 i = 0;
    while (i < 95u && str[i] != 0xFFu) {
        host_ns_last_title[i] = str[i];
        i++;
    }
    host_ns_last_title[i] = 0xFFu;
}

void host_noop_u8_u8(u8 a, u8 b) { (void)a; (void)b; }
void host_noop_u8(u8 a) { (void)a; }
void host_noop_u16(u16 a) { (void)a; }
void host_noop_void(void) {}
void host_noop_s16_s16(s16 a, s16 b) { (void)a; (void)b; }
void host_noop_s16p_s16p(s16 *a, s16 *b) { *a = 0; *b = 0; }
void host_noop_u8_3(u8 a, u8 b, u8 c) { (void)a; (void)b; (void)c; }
u8   host_zero_void(void) { return 0; }
void host_noop_printer3(u8 a, u8 b, u8 c, u8 d, const u8 *e, s8 f, const u8 *g) {
    (void)a; (void)b; (void)c; (void)d; (void)e; (void)f; (void)g;
}
void host_noop_decomp(const u16 *a, u8 *b) { (void)a; (void)b; }

/* Pull in real quetzal_ext.c under host-test mode */
#include "quetzal_ext.c"

void host_run_ns_title(const u8 *species_name, u32 sp_len, const u8 *tmpl_title, u32 tmpl_len,
                       const u8 *init_sv1, u32 sv1_len, u8 *out_title, u8 *out_sv1) {
    u32 n = sp_len < 63 ? sp_len : 63;
    memcpy(host_species_name_buf, species_name, n);
    host_species_name_buf[n] = 0xFFu;

    static u8 tmpl_str[64];
    u32 tn = tmpl_len < 63 ? tmpl_len : 63;
    memcpy(tmpl_str, tmpl_title, tn);
    tmpl_str[tn] = 0xFFu;
    host_ns_title_ptr = tmpl_str;

    memset(host_string_var1, 0xFF, sizeof(host_string_var1));
    u32 sn = sv1_len < 63 ? sv1_len : 63;
    memcpy(host_string_var1, init_sv1, sn);
    host_string_var1[sn] = 0xFFu;

    ext_ns_print_title();

    memcpy(out_title, host_ns_last_title, 96);
    memcpy(out_sv1, host_string_var1, 64);
}

u32 host_run_str_expand_cap(const u8 *src, u8 *dst, u32 cap) {
    u8 *end = ext_str_expand_cap(dst, src, cap, 0u);
    return (u32)(end - dst);
}

u32 host_run_battle_expand(const u8 *src, u8 *dst) {
    return ext_battle_str_expand(src, dst);
}

u32 host_format_metric(u16 tenths, int is_weight, u8 *dst, u32 cap) {
    return ext_format_metric_value(tenths, is_weight, dst, cap);
}

u8 host_metric_x(u8 orig_x) {
    return ext_pokedex_metric_x(orig_x);
}

u8 host_wrap_page(const u8 *src, const u8 *widths, u32 max_px, u8 lpp, u8 page, u8 *dst, u32 cap) {
    return ext_wrap_and_slice_page(src, widths, max_px, lpp, page, dst, cap);
}
"""
    tmpdir = tempfile.mkdtemp(prefix="quetzal_phase2_")
    harness_path = os.path.join(tmpdir, "harness.c")
    so_path = os.path.join(tmpdir, "harness.so")
    with open(harness_path, "w", encoding="utf-8") as f:
        f.write(harness_c)
    subprocess.check_call(
        [
            "clang",
            "-shared",
            "-fPIC",
            "-O2",
            "-DQUETZAL_HOST_TEST",
            "-I",
            REPO_ROOT,
            harness_path,
            DECL_C_PATH,
            "-o",
            so_path,
        ]
    )
    return ctypes.CDLL(so_path), tmpdir


class TestPhase2Hooks(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom = b""
        if os.path.exists(ROM_PATH):
            with open(ROM_PATH, "rb") as f:
                cls.rom = f.read()
        cls.lib, cls._tmpdir = _compile_host_harness()

    @classmethod
    def tearDownClass(cls) -> None:
        if getattr(cls, "_tmpdir", None):
            shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def test_hook_code_fits_code_budget(self) -> None:
        """Compile stubs.s + quetzal_ext.c + quetzal_declension.c for Thumb v4T with zero warnings."""
        data_base = _parse_data_base()
        code_budget = data_base - CODE_BASE
        with tempfile.TemporaryDirectory() as tmpdir:
            o_stubs = os.path.join(tmpdir, "q_stubs.o")
            o_ext = os.path.join(tmpdir, "q_ext.o")
            o_decl = os.path.join(tmpdir, "q_decl.o")
            elf = os.path.join(tmpdir, "q_hook.elf")
            binp = os.path.join(tmpdir, "q_hook.bin")

            subprocess.check_call(
                [
                    "clang",
                    "--target=thumbv4t-none-eabi",
                    "-mcpu=arm7tdmi",
                    "-mthumb",
                    "-c",
                    STUBS_S_PATH,
                    "-o",
                    o_stubs,
                ]
            )
            for src, obj in ((EXT_C_PATH, o_ext), (DECL_C_PATH, o_decl)):
                res = subprocess.run(
                    [
                        "clang",
                        "--target=thumbv4t-none-eabi",
                        "-mcpu=arm7tdmi",
                        "-mthumb",
                        "-Os",
                        "-ffreestanding",
                        "-fno-builtin",
                        "-fno-stack-protector",
                        "-Wall",
                        "-Wextra",
                        "-Werror",
                        "-c",
                        src,
                        "-o",
                        obj,
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(res.returncode, 0, f"Thumb compile failed for {src}:\n{res.stderr}")

            subprocess.check_call(["ld.lld", "-T", LINK_LD_PATH, o_stubs, o_ext, o_decl, "-o", elf])
            subprocess.check_call(["llvm-objcopy", "-O", "binary", elf, binp])

            with open(binp, "rb") as f:
                code = f.read()

            self.assertGreater(len(code), 0)
            self.assertLess(
                len(code),
                code_budget,
                f"q_hook.bin ({len(code)} B) must fit strictly inside CODE_BUDGET ({code_budget} B)",
            )

            sym_out = subprocess.check_output(["llvm-objdump", "-t", elf], text=True)
            syms = set()
            for line in sym_out.splitlines():
                parts = line.split()
                if len(parts) >= 6 and parts[0] != "SYMBOL":
                    syms.add(parts[-1])

            for req in (
                "hook_str_expand",
                "hook_battle_str_expand",
                "ext_get_context_gender",
                "ext_ns_print_title",
                "ru_decline_gen",
                "ru_select_gender_branch",
                "hook_buy_menu_print_desc",
                "ext_buy_menu_print_desc",
                "ext_task_buy_menu",
            ):
                self.assertIn(req, syms, f"Missing required Thumb symbol: {req}")

    def test_legacy_apos_disabled(self) -> None:
        """HOOK_ADDRS['legacy_apos_fn'] must immediately bx lr without appending 0x126454D ('s)."""
        self.assertEqual(len(self.rom), 33_554_432)
        off = HOOK_ADDRS["legacy_apos_fn"]
        op0 = struct.unpack_from("<H", self.rom, off)[0]
        self.assertEqual(
            op0,
            0x4770,
            f"Expected bx lr (0x4770) at legacy_apos_fn 0x{off:06X}, got 0x{op0:04X}",
        )

    def test_naming_screen_page_swap_clean(self) -> None:
        """Page swap must NOT enter vanilla state 4 vertical scroll animation or corrupt BG1/BG2."""
        src = _read_text(EXT_C_PATH)
        self.assertNotIn(
            "NS_STATE(sNamingScreen) = 4u",
            src,
            "quetzal_ext.c must not trigger vanilla state 4 vertical flip animation",
        )
        # Verify ROM patches at ns_page_swap (26 B NOPs) and ns_swap_bg_byte (movs r0, #0)
        self.assertEqual(len(self.rom), 33_554_432)
        ps_off = HOOK_ADDRS["ns_page_swap"]
        self.assertEqual(self.rom[ps_off : ps_off + 26], struct.pack("<H", 0x46C0) * 13)
        bg_off = HOOK_ADDRS["ns_swap_bg_byte"]
        self.assertEqual(self.rom[bg_off : bg_off + 2], b"\x00\x20")

    def test_naming_screen_title_fix(self) -> None:
        """Naming Screen Pokémon title hook must output 'Кличка <GEN(species)>?' without gluing."""
        self.assertEqual(len(self.rom), 33_554_432)
        data_base = _parse_data_base()
        off = HOOK_ADDRS["ns_title_fn"]
        op0, op1, target = struct.unpack_from("<HHI", self.rom, off)
        self.assertEqual(op0, 0x4B00, f"ns_title_fn @ 0x{off:06X} not hooked")
        self.assertEqual(op1, 0x4718)
        self.assertEqual(target & 1, 1)
        self.assertTrue(GBA_ROM_BASE + CODE_BASE <= (target & ~1) < GBA_ROM_BASE + data_base)

        lib = self.lib
        lib.host_reset()

        def run_title(species: str, tmpl_bytes: bytes, init_sv1: str = "ТЕСТ") -> tuple[str, str]:
            sp_b = encode_pcs3_1byte(species, add_end=False)
            sv1_b = encode_pcs3_1byte(init_sv1, add_end=False)
            out_t = ctypes.create_string_buffer(96)
            out_sv = ctypes.create_string_buffer(64)
            lib.host_run_ns_title(
                sp_b,
                len(sp_b),
                tmpl_bytes,
                len(tmpl_bytes),
                sv1_b,
                len(sv1_b),
                out_t,
                out_sv,
            )
            return _decode_pcs3_plain(out_t.raw), _decode_pcs3_plain(out_sv.raw)

        # Case 1: Current ROM template "Кличка {FD:02}?"
        cur_tmpl = encode_pcs3_1byte("Кличка ", add_end=False) + b"\xFD\x02" + encode_pcs3_1byte("?", add_end=False)
        title, sv1_after = run_title("Сквиртл", cur_tmpl)
        self.assertEqual(title, "Кличка Сквиртла?")
        self.assertEqual(sv1_after, "ТЕСТ")

        title_riolu, _ = run_title("Риолу", cur_tmpl)
        self.assertEqual(title_riolu, "Кличка Риолу?")

        # Case 2: Task 6 template "Кличка {CASE:gen}{FD:02}?" (must not double-decline!)
        tag_tmpl = (
            encode_pcs3_1byte("Кличка ", add_end=False)
            + bytes(TAG_CASE_GEN)
            + b"\xFD\x02"
            + encode_pcs3_1byte("?", add_end=False)
        )
        title_tagged, _ = run_title("Сквиртл", tag_tmpl)
        self.assertEqual(title_tagged, "Кличка Сквиртла?")

    def test_gender_lookup_bounds_safe(self) -> None:
        """Host-test ext_get_context_gender for male, female, genderless, OOB battler, player/rival."""
        lib = self.lib
        lib.ext_get_context_gender.argtypes = [ctypes.c_uint8]
        lib.ext_get_context_gender.restype = ctypes.c_uint8
        lib.host_reset()

        # Species 1: 50/50 (ratio = 127); Species 2: all-female (0xFE);
        # Species 3: all-male (0x00); Species 4: genderless (0xFF)
        lib.host_set_species_ratio(1, 127)
        lib.host_set_species_ratio(2, 0xFE)
        lib.host_set_species_ratio(3, 0x00)
        lib.host_set_species_ratio(4, 0xFF)

        # Battler 0: female 50/50 (pid&0xFF = 10 < 127)
        lib.host_set_battle_mon(0, 1, 0x1234560A)
        # Battler 1: male 50/50 (pid&0xFF = 200 >= 127)
        lib.host_set_battle_mon(1, 1, 0x123456C8)
        # Battler 2: genderless (ratio 0xFF) -> masculine fallback 0!
        lib.host_set_battle_mon(2, 4, 0x00000001)
        # Battler 3: all-female (ratio 0xFE)
        lib.host_set_battle_mon(3, 2, 0xFFFFFFFF)

        lib.host_set_battlers(0, 1, 2, 3)
        self.assertEqual(lib.ext_get_context_gender(0), 1)  # attacker = female
        self.assertEqual(lib.ext_get_context_gender(1), 0)  # target = male
        self.assertEqual(lib.ext_get_context_gender(2), 0)  # effect = genderless -> 0
        self.assertEqual(lib.ext_get_context_gender(3), 1)  # scripting = all-female

        # All-male species
        lib.host_set_battle_mon(0, 3, 0x00000000)
        self.assertEqual(lib.ext_get_context_gender(0), 0)

        # Out-of-range battler indices >= 4 -> masculine fallback 0
        lib.host_set_battlers(4, 255, 7, 99)
        for ctx in (0, 1, 2, 3):
            self.assertEqual(lib.ext_get_context_gender(ctx), 0)

        # Empty species 0 or OOB species >= 1530 -> masculine fallback 0
        lib.host_set_battlers(0, 1, 0, 0)
        lib.host_set_battle_mon(0, 0, 0)
        lib.host_set_battle_mon(1, 1535, 0)
        self.assertEqual(lib.ext_get_context_gender(0), 0)
        self.assertEqual(lib.ext_get_context_gender(1), 0)

        # Player (ctx=4) and Rival (ctx=5)
        lib.host_set_player_gender(0, 0)  # boy player, girl rival
        self.assertEqual(lib.ext_get_context_gender(4), 0)
        self.assertEqual(lib.ext_get_context_gender(5), 1)

        lib.host_set_player_gender(1, 0)  # girl player, boy rival
        self.assertEqual(lib.ext_get_context_gender(4), 1)
        self.assertEqual(lib.ext_get_context_gender(5), 0)

        # Null gSaveBlock2Ptr -> masculine fallback 0
        lib.host_set_player_gender(1, 1)
        self.assertEqual(lib.ext_get_context_gender(4), 0)
        self.assertEqual(lib.ext_get_context_gender(5), 0)

        # Unknown context -> masculine fallback 0
        self.assertEqual(lib.ext_get_context_gender(99), 0)

    def test_player_pronoun_storage_and_str_expand(self) -> None:
        """SaveBlock2+0x0E stores 0=legacy, 1=♂, 2=♀, 3=⚥, 4=🜬 and drives {CASE:...}{FD:01}."""
        lib = self.lib
        lib.ext_get_player_pronoun.argtypes = []
        lib.ext_get_player_pronoun.restype = ctypes.c_uint8
        lib.ext_player_decl_mode.argtypes = []
        lib.ext_player_decl_mode.restype = ctypes.c_uint8
        lib.host_reset()

        sb2 = (ctypes.c_uint8 * 0x20).in_dll(lib, "host_save_block2")
        # Legacy .sav (sb2[0x0E] == 0): falls back to playerGender (0 -> ♂, 1 -> ♀)
        sb2[0x08] = 0
        sb2[0x0E] = 0
        self.assertEqual(lib.ext_get_player_pronoun(), 0)
        self.assertEqual(lib.ext_player_decl_mode(), 0)
        sb2[0x08] = 1
        self.assertEqual(lib.ext_get_player_pronoun(), 1)
        self.assertEqual(lib.ext_player_decl_mode(), 1)

        # Explicit 1..4 override playerGender independently
        for raw, exp_p, exp_mode in ((1, 0, 0), (2, 1, 1), (3, 2, 0), (4, 3, 2)):
            sb2[0x08] = 0
            sb2[0x0E] = raw
            self.assertEqual(lib.ext_get_player_pronoun(), exp_p)
            self.assertEqual(lib.ext_player_decl_mode(), exp_mode)

        # Verify ext_str_expand({CASE:ins}{FD:01}) for "Бурмалд" and "Анна" across all 4 pronouns
        src_ins = bytes(TAG_CASE_EXT) + bytes([3, 0xFD, 0x01, 0xFF])
        for name, expected_by_raw in (
            ("Бурмалд", {1: "Бурмалдом", 2: "Бурмалд", 3: "Бурмалдом", 4: "Бурмалд"}),
            ("Анна", {1: "Анной", 2: "Анной", 3: "Анной", 4: "Анна"}),
        ):
            nb = encode_pcs3_1byte(name, add_end=False)
            lib.host_set_placeholder(1, nb, len(nb))
            for raw, exp in expected_by_raw.items():
                sb2[0x0E] = raw
                out = ctypes.create_string_buffer(64)
                lib.ext_str_expand(out, src_ins)
                self.assertEqual(_decode_pcs3_plain(out.raw), exp, f"name={name} pronoun_raw={raw}")

    def test_pokedex_size_format_all_pronouns(self) -> None:
        """Pokédex РАЗМ formatter declines species (GEN) & player (INS per pronoun) and enforces width."""
        lib = self.lib
        fn = lib.ext_pokedex_size_format_buf
        fn.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint8, ctypes.c_char_p, ctypes.c_uint32]
        fn.restype = ctypes.c_uint32
        lib.host_reset()

        # Populate host_f4_widths with realistic ~6px widths so overflow fallback triggers on ultra-long names
        f4w = (ctypes.c_uint8 * 256).in_dll(lib, "host_f4_widths")
        for i in range(256):
            f4w[i] = 6
        f4w[0] = 3  # space

        cases = [
            # (species, player, pronoun: 0=♂ 1=♀ 2=⚥ 3=🜬, expected)
            ("Пупс", "Бурмалд", 0, "Рост Пупса по сравнению с Бурмалдом"),
            ("Пупс", "Бурмалд", 1, "Рост Пупса по сравнению с Бурмалд"),
            ("Пупс", "Бурмалд", 2, "Рост Пупса по сравнению с Бурмалдом"),
            ("Пупс", "Бурмалд", 3, "Рост Пупса по сравнению с Бурмалд"),
            ("Пупс", "Анна", 0, "Рост Пупса по сравнению с Анной"),
            ("Пупс", "Анна", 1, "Рост Пупса по сравнению с Анной"),
            ("Пупс", "Анна", 2, "Рост Пупса по сравнению с Анной"),
            ("Пупс", "Анна", 3, "Рост Пупса по сравнению с Анна"),
            ("Риолу", "Адель", 1, "Рост Риолу по сравнению с Аделью"),
            ("Риолу", "Адель", 3, "Рост Риолу по сравнению с Адель"),
        ]
        for sp, pl, pr, exp in cases:
            with self.subTest(sp=sp, pl=pl, pr=pr):
                out = ctypes.create_string_buffer(80)
                fn(encode_pcs3_1byte(sp, True), encode_pcs3_1byte(pl, True), pr, out, 80)
                self.assertEqual(_decode_pcs3_plain(out.raw), exp)

        # Ultra-long species + 7-char player name must gracefully shorten to stay <= 232px
        out_long = ctypes.create_string_buffer(80)
        fn(encode_pcs3_1byte("Крабинейбл", True), encode_pcs3_1byte("Бурмалд", True), 0, out_long, 80)
        dec_long = _decode_pcs3_plain(out_long.raw)
        self.assertIn("Бурмалдом", dec_long)
        px = sum(3 if ch == " " else 6 for ch in dec_long)
        self.assertLessEqual(px, 232, f"Banner too wide ({px}px): {dec_long!r}")

        # NULL/empty species fallback ("Сравнение роста с <player>")
        out_null = ctypes.create_string_buffer(80)
        fn(None, encode_pcs3_1byte("Бурмалд", True), 0, out_null, 80)
        self.assertEqual(_decode_pcs3_plain(out_null.raw), "Сравнение роста с Бурмалдом")

    def test_dte_plus_tag_safety(self) -> None:
        """Review Focus #1, #2, #3: DTE expanded before ru_decline_gen, gender branch & cap safety."""
        lib = self.lib
        lib.host_reset()

        # Register 1-byte DTE code 0x01 -> "Вражеский "
        foe_pfx = encode_pcs3_1byte("Вражеский ", add_end=False)
        lib.host_add_dte(foe_pfx, len(foe_pfx))

        # Placeholder 0x0F holds DTE token 0x01 + plain "Сквиртл"
        ph_0f = b"\x01" + encode_pcs3_1byte("Сквиртл", add_end=False)
        lib.host_set_placeholder(0x0F, ph_0f, len(ph_0f))

        # Setup attacker = female, target = genderless
        lib.host_set_species_ratio(1, 0xFE)
        lib.host_set_species_ratio(2, 0xFF)
        lib.host_set_battle_mon(0, 1, 0)
        lib.host_set_battle_mon(1, 2, 0)
        lib.host_set_battlers(0, 1, 0, 0)

        # 1. Battle expander with TAG_CASE_GEN before DTE-containing placeholder 0xFD 0x0F
        #    + TAG_GENDER_MF ctx=0 ("", "а") + ctx=1 ("ел", "ела")
        a_byte = encode_pcs3_1byte("а", add_end=False)
        m_el = encode_pcs3_1byte("ел", add_end=False)
        f_ela = encode_pcs3_1byte("ела", add_end=False)
        src = (
            encode_pcs3_1byte("Атака ", add_end=False)
            + bytes(TAG_CASE_GEN)
            + b"\xFD\x0F"
            + encode_pcs3_1byte(" попал", add_end=False)
            + bytes(TAG_GENDER_MF)
            + bytes([0, 0, len(a_byte)])
            + a_byte
            + encode_pcs3_1byte(" ", add_end=False)
            + bytes(TAG_GENDER_MF)
            + bytes([1, len(m_el), len(f_ela)])
            + m_el
            + f_ela
            + b"\xFF"
        )
        dst = ctypes.create_string_buffer(256)
        ret_len = lib.host_run_battle_expand(src, dst)
        out_bytes = dst.raw[:ret_len]
        self.assertEqual(out_bytes[-1], 0xFF)
        # Zero leaked TAG_CASE_GEN / TAG_GENDER_MF bytes
        self.assertNotIn(bytes(TAG_CASE_GEN), out_bytes)
        self.assertNotIn(bytes(TAG_GENDER_MF), out_bytes)
        self.assertEqual(_decode_pcs3_plain(out_bytes), "Атака Вражеского Сквиртла попала ел")

        # 2. StringExpandPlaceholders cap safety + 2-byte 0xF5 0xFD glyph safety
        lib.host_set_placeholder(10, ph_0f, len(ph_0f))
        src_se = bytes(TAG_CASE_GEN) + b"\xFD\x0A\xFF"
        tiny_dst = ctypes.create_string_buffer(b"\xAA" * 32)
        written = lib.host_run_str_expand_cap(src_se, tiny_dst, 8)
        self.assertLessEqual(written, 7)
        self.assertEqual(tiny_dst.raw[written], 0xFF)
        # Canary past cap must be completely untouched!
        self.assertEqual(tiny_dst.raw[8:16], b"\xAA" * 8)

        # 0xF5 0xFD extended glyph must NOT trigger 0xFD placeholder expansion!
        src_ext = b"\xF5\xFD\xFF"
        dst_ext = ctypes.create_string_buffer(32)
        w_ext = lib.host_run_str_expand_cap(src_ext, dst_ext, 32)
        self.assertEqual(dst_ext.raw[: w_ext + 1], b"\xF5\xFD\xFF")

    def test_nested_tags_inside_battle_placeholders(self) -> None:
        """Shared Foe/Wild prefixes emitting TAG_GENDER_MF(ctx=ACTIVE=6) inside 0xFD placeholders."""
        lib = self.lib
        lib.host_reset()

        # Species 1 = all-male (0x00), Species 2 = all-female (0xFE)
        lib.host_set_species_ratio(1, 0x00)
        lib.host_set_species_ratio(2, 0xFE)

        def mk_gender_tag(ctx: int, male: str, female: str) -> bytes:
            mb = encode_pcs3_1byte(male, add_end=False)
            fb = encode_pcs3_1byte(female, add_end=False)
            return bytes(TAG_GENDER_MF) + bytes([ctx, len(mb), len(fb)]) + mb + fb

        # Shared prefix "{G6:Вражеский|Вражеская} " (ctx = RU_GENDER_CTX_ACTIVE = 6)
        foe_active = mk_gender_tag(6, "Вражеский", "Вражеская") + encode_pcs3_1byte(" ", add_end=False)
        ph_0f = foe_active + encode_pcs3_1byte("Сквиртл", add_end=False)
        ph_10 = foe_active + encode_pcs3_1byte("Чикорита", add_end=False)
        lib.host_set_placeholder(0x0F, ph_0f, len(ph_0f))
        lib.host_set_placeholder(0x10, ph_10, len(ph_10))

        # 1. No top-level tag in src: "{FD:0F} поразил {FD:10}!" with male attacker (0) & female target (1)
        lib.host_set_battle_mon(0, 1, 0)  # male
        lib.host_set_battle_mon(1, 2, 0)  # female
        lib.host_set_battlers(0, 1, 0, 0)
        src_untagged = (
            b"\xFD\x0F"
            + encode_pcs3_1byte(" поразил ", add_end=False)
            + b"\xFD\x10"
            + encode_pcs3_1byte("!", add_end=False)
            + b"\xFF"
        )
        dst = ctypes.create_string_buffer(256)
        n = lib.host_run_battle_expand(src_untagged, dst)
        raw = dst.raw[:n]
        self.assertEqual(raw[-1], 0xFF)
        self.assertNotIn(bytes(TAG_GENDER_MF), raw)
        self.assertEqual(_decode_pcs3_plain(raw), "Вражеский Сквиртл поразил Вражеская Чикорита!")

        # 2. {CASE:gen}{FD:0F} with male attacker -> "Вражеского Сквиртла", female attacker -> "Вражеской Сквиртл"
        src_gen = bytes(TAG_CASE_GEN) + b"\xFD\x0F\xFF"
        n_m = lib.host_run_battle_expand(src_gen, dst)
        raw_m = dst.raw[:n_m]
        self.assertNotIn(bytes(TAG_GENDER_MF), raw_m)
        self.assertNotIn(bytes(TAG_CASE_GEN), raw_m)
        self.assertEqual(_decode_pcs3_plain(raw_m), "Вражеского Сквиртла")

        lib.host_set_battle_mon(0, 2, 0)  # attacker now female
        n_f = lib.host_run_battle_expand(src_gen, dst)
        raw_f = dst.raw[:n_f]
        self.assertNotIn(bytes(TAG_GENDER_MF), raw_f)
        self.assertNotIn(bytes(TAG_CASE_GEN), raw_f)
        self.assertEqual(_decode_pcs3_plain(raw_f), "Вражеской Сквиртл")

        # 3. Plain {FD:0F} inside a tagged battle string: "{FD:0F} {G0:использовал|использовала} толчок!"
        src_mixed = (
            b"\xFD\x0F"
            + encode_pcs3_1byte(" ", add_end=False)
            + mk_gender_tag(0, "использовал", "использовала")
            + encode_pcs3_1byte(" толчок!", add_end=False)
            + b"\xFF"
        )
        n_mf = lib.host_run_battle_expand(src_mixed, dst)
        raw_mf = dst.raw[:n_mf]
        self.assertNotIn(bytes(TAG_GENDER_MF), raw_mf)
        self.assertEqual(_decode_pcs3_plain(raw_mf), "Вражеская Сквиртл использовала толчок!")

        lib.host_set_battle_mon(0, 1, 0)  # attacker back to male
        n_mm = lib.host_run_battle_expand(src_mixed, dst)
        raw_mm = dst.raw[:n_mm]
        self.assertNotIn(bytes(TAG_GENDER_MF), raw_mm)
        self.assertEqual(_decode_pcs3_plain(raw_mm), "Вражеский Сквиртл использовал толчок!")

        # 4. {FD:10} (female target) + {FD:14} (move name) + {G6:...} preserves last_ctx == TARGET
        lib.host_set_battle_mon(0, 1, 0)  # attacker = male
        lib.host_set_battle_mon(1, 2, 0)  # target = female
        lib.host_set_battlers(0, 1, 0, 0)
        move_b = encode_pcs3_1byte("Толчок", add_end=False)
        lib.host_set_placeholder(0x14, move_b, len(move_b))
        src_keep_ctx = (
            b"\xFD\x10"
            + encode_pcs3_1byte(" от ", add_end=False)
            + b"\xFD\x14"
            + encode_pcs3_1byte(" ", add_end=False)
            + mk_gender_tag(6, "увернулся", "увернулась")
            + encode_pcs3_1byte("!", add_end=False)
            + b"\xFF"
        )
        n_kc = lib.host_run_battle_expand(src_keep_ctx, dst)
        raw_kc = dst.raw[:n_kc]
        self.assertNotIn(bytes(TAG_GENDER_MF), raw_kc)
        self.assertEqual(_decode_pcs3_plain(raw_kc), "Вражеская Чикорита от Толчок увернулась!")

        # 5. {FD:26} (exp-getter mon) resolves to RU_GENDER_CTX_SCRIPTING
        lib.host_set_battle_mon(0, 1, 0)  # attacker = male
        lib.host_set_battle_mon(3, 2, 0)  # scripting = female
        lib.host_set_battlers(0, 0, 0, 3)
        ph_26 = mk_gender_tag(6, "Дикий", "Дикая") + encode_pcs3_1byte(" Пикачу", add_end=False)
        lib.host_set_placeholder(0x26, ph_26, len(ph_26))
        src_26 = (
            b"\xFD\x26"
            + encode_pcs3_1byte(" ", add_end=False)
            + mk_gender_tag(6, "получил", "получила")
            + encode_pcs3_1byte(" опыт!", add_end=False)
            + b"\xFF"
        )
        n_26 = lib.host_run_battle_expand(src_26, dst)
        raw_26 = dst.raw[:n_26]
        self.assertNotIn(bytes(TAG_GENDER_MF), raw_26)
        self.assertEqual(_decode_pcs3_plain(raw_26), "Дикая Пикачу получила опыт!")

        # 6. TAG_CASE_GEN literal truncation at 2-byte 0xF5 boundary must NOT orphan the 2nd byte
        #    str_expand_case_gen has raw_tmp[96] -> max_len = 95; place 0xF5 0x10 at offset 94.
        pad94 = encode_pcs3_1byte("a" * 94, add_end=False)
        src_trunc = bytes(TAG_CASE_GEN) + pad94 + b"\xF5\x10" + encode_pcs3_1byte("!", add_end=False) + b"\xFF"
        dst_trunc = ctypes.create_string_buffer(256)
        w_tr = lib.host_run_str_expand_cap(src_trunc, dst_trunc, 256)
        out_tr = dst_trunc.raw[:w_tr]
        # Intact 0xF5 0x10 pair must survive immediately after the 94-byte prefix (never lone 0x10!)
        self.assertEqual(out_tr, pad94 + b"\xF5\x10" + encode_pcs3_1byte("!", add_end=False))

        # 7. Atomic 2-byte 0xF8/0xF9 control codes with high/special arg bytes are not misparsed
        src_f8 = b"\xF8\xFD\xFF"
        w_f8 = lib.host_run_str_expand_cap(src_f8, dst_trunc, 64)
        self.assertEqual(dst_trunc.raw[: w_f8 + 1], b"\xF8\xFD\xFF")

        # 8. {FD:06} (opponent mon 1) resolves to RU_GENDER_CTX_OPPONENT1 (female vs male wild intro)
        lib.host_set_battle_mon(0, 1, 0)  # player = male
        lib.host_set_battle_mon(1, 2, 0)  # opponent1 = female
        lib.host_set_battlers(0, 0, 0, 0)
        pidgey_b = encode_pcs3_1byte("Пиджи", add_end=False)
        lib.host_set_placeholder(0x06, pidgey_b, len(pidgey_b))
        src_wild = (
            mk_gender_tag(7, "Появился дикий", "Появилась дикая")
            + encode_pcs3_1byte(" ", add_end=False)
            + b"\xFD\x06"
            + encode_pcs3_1byte("!", add_end=False)
            + b"\xFF"
        )
        n_wf = lib.host_run_battle_expand(src_wild, dst)
        self.assertEqual(_decode_pcs3_plain(dst.raw[:n_wf]), "Появилась дикая Пиджи!")

        lib.host_set_battle_mon(1, 1, 0)  # opponent1 = male
        n_wm = lib.host_run_battle_expand(src_wild, dst)
        self.assertEqual(_decode_pcs3_plain(dst.raw[:n_wm]), "Появился дикий Пиджи!")

    def test_fc_0a_and_fc_10_arg_lengths(self) -> None:
        """Regression test: 0xFC 0x0A (0 args) and 0xFC 0x10 (2 args) preserve following tags/text."""
        lib = self.lib
        lib.host_reset()

        # Species 1 = all-male (0x00), Species 2 = all-female (0xFE)
        lib.host_set_species_ratio(1, 0x00)
        lib.host_set_species_ratio(2, 0xFE)
        lib.host_set_battle_mon(0, 2, 0)  # attacker = female
        lib.host_set_battlers(0, 0, 0, 0)

        pidgey_b = encode_pcs3_1byte("Пиджи", add_end=False)
        lib.host_set_placeholder(0x0F, pidgey_b, len(pidgey_b))
        lib.host_set_placeholder(10, pidgey_b, len(pidgey_b))

        def mk_gender_tag(ctx: int, male: str, female: str) -> bytes:
            mb = encode_pcs3_1byte(male, add_end=False)
            fb = encode_pcs3_1byte(female, add_end=False)
            return bytes(TAG_GENDER_MF) + bytes([ctx, len(mb), len(fb)]) + mb + fb

        # 1. 0xFC 0x0A (WAIT_SE, 0 args) immediately before 0xFD and TAG_GENDER_MF
        src_0a_fd = b"\xFC\x0A\xFD\x0F\xFF"
        dst = ctypes.create_string_buffer(128)
        n = lib.host_run_battle_expand(src_0a_fd, dst)
        self.assertEqual(dst.raw[:n], b"\xFC\x0A" + pidgey_b + b"\xFF")

        src_0a_g = b"\xFC\x0A" + mk_gender_tag(0, "он", "она") + b"\xFF"
        n2 = lib.host_run_battle_expand(src_0a_g, dst)
        self.assertEqual(dst.raw[:n2], b"\xFC\x0A" + encode_pcs3_1byte("она", add_end=True))

        # Also via ext_str_expand_cap (which calls fc_arg_count independently)
        w = lib.host_run_str_expand_cap(b"\xFC\x0A\xFD\x0A\xFF", dst, 128)
        self.assertEqual(dst.raw[: w + 1], b"\xFC\x0A" + pidgey_b + b"\xFF")

        # 2. 0xFC 0x10 0x11 0x02 (PLAY_SE with non-zero high byte 0x02) followed by text & tags
        lib.host_set_player_gender(1, 0)  # female player
        src_10 = (
            b"\xFC\x10\x11\x02"
            + encode_pcs3_1byte("Ок ", add_end=False)
            + mk_gender_tag(4, "пошёл", "пошла")
            + b"\xFF"
        )
        n3 = lib.host_run_battle_expand(src_10, dst)
        expected_10 = b"\xFC\x10\x11\x02" + encode_pcs3_1byte("Ок пошла", add_end=True)
        self.assertEqual(dst.raw[:n3], expected_10)

        w2 = lib.host_run_str_expand_cap(src_10, dst, 128)
        self.assertEqual(dst.raw[: w2 + 1], expected_10)

        # Ensure src_needs_battle_hook skips 2 args of 0xFC 0x10 cleanly when 0xFC 0x10 precedes TAG_GENDER_MF
        src_10_tag = b"\xFC\x10\x11\x02" + mk_gender_tag(0, "да", "нет") + b"\xFF"
        n4 = lib.host_run_battle_expand(src_10_tag, dst)
        self.assertEqual(dst.raw[:n4], b"\xFC\x10\x11\x02" + encode_pcs3_1byte("нет", add_end=True))

        # Test case where 0xFC 0x10 high byte is 0xFC (must not be treated as a new FC command!)
        src_10_fc = b"\xFC\x10\x11\xFC" + mk_gender_tag(0, "А", "Б") + b"\xFF"
        n5 = lib.host_run_battle_expand(src_10_fc, dst)
        self.assertEqual(dst.raw[:n5], b"\xFC\x10\x11\xFC" + encode_pcs3_1byte("Б", add_end=True))

    def test_start_menu_and_setup_menu_layout_patches(self) -> None:
        """Verify ROM trampolines for str_expand/battle_str_expand and Start/Setup menu coords."""
        self.assertEqual(len(self.rom), 33_554_432)
        data_base = _parse_data_base()

        for key in ("str_expand", "battle_str_expand", "ns_title_fn"):
            off = HOOK_ADDRS[key]
            op0, op1, target = struct.unpack_from("<HHI", self.rom, off)
            self.assertEqual(op0, 0x4B00, f"{key} @ 0x{off:06X}: missing ldr r3,[pc,#0]")
            self.assertEqual(op1, 0x4718, f"{key} @ 0x{off:06X}: missing bx r3")
            self.assertEqual(target & 1, 1, f"{key} @ 0x{off:06X}: missing Thumb bit")
            self.assertTrue(
                GBA_ROM_BASE + CODE_BASE <= (target & ~1) < GBA_ROM_BASE + data_base,
                f"{key} @ 0x{off:06X}: target 0x{target:08X} outside code range",
            )

        # AddStartMenuWindow @ 0x218120: left=21 (@0x218140), width=8 (@0x218144)
        sm = HOOK_ADDRS["start_menu_win_tmpl"]
        self.assertEqual(self.rom[sm + 0x20 : sm + 0x22], b"\x15\x21", "Start Menu left != 21")
        self.assertEqual(self.rom[sm + 0x24 : sm + 0x26], b"\x08\x23", "Start Menu width != 8")

        # Setup menu left column X = 4 (@0x28B9F0 and @0x28BA18)
        self.assertEqual(self.rom[0x28B9F0:0x28B9F2], b"\x04\x22", "Setup menu left X (selected) != 4")
        self.assertEqual(self.rom[0x28BA18:0x28BA1A], b"\x04\x22", "Setup menu left X (normal) != 4")

        # Naming Screen SetCursorPos colCount forced to 8 for all 21 pages (@0x1593E8)
        self.assertEqual(self.rom[0x1593E8:0x1593EC], b"\x08\x20\xc0\x46", "NS SetCursorPos colCount != 8")

    def test_case_ext_five_cases_battle_and_script_expand(self) -> None:
        """0xFC 0x1B <case_id> declines Pokémon nicknames and player names in battle and script expanders."""
        lib = self.lib
        lib.host_reset()

        nick = encode_pcs3_1byte("Чмошник", add_end=False)
        player = encode_pcs3_1byte("Бурмалд", add_end=False)
        riolu = encode_pcs3_1byte("Риолу", add_end=False)
        lib.host_set_placeholder(0x00, nick, len(nick))
        lib.host_set_placeholder(0x01, player, len(player))
        lib.host_set_placeholder(0x23, player, len(player))
        lib.host_set_placeholder(0x0F, riolu, len(riolu))

        dst = ctypes.create_string_buffer(256)
        src_bat = (
            encode_pcs3_1byte("Что же делать", add_end=False)
            + b"\xFE"
            + bytes((*TAG_CASE_EXT, 1))
            + b"\xFD\x00"
            + encode_pcs3_1byte("?", add_end=True)
        )
        n = lib.host_run_battle_expand(src_bat, dst)
        self.assertEqual(
            dst.raw[:n],
            encode_pcs3_1byte("Что же делать", add_end=False)
            + b"\xFE"
            + encode_pcs3_1byte("Чмошнику?", add_end=True),
        )

        src_pl = bytes((*TAG_CASE_EXT, 1)) + b"\xFD\x23" + encode_pcs3_1byte("!", add_end=True)
        n2 = lib.host_run_battle_expand(src_pl, dst)
        self.assertEqual(_decode_pcs3_plain(dst.raw[:n2]), "Бурмалду!")

        src_ins = encode_pcs3_1byte("с ", add_end=False) + bytes((*TAG_CASE_EXT, 3)) + b"\xFD\x0F\xFF"
        n3 = lib.host_run_battle_expand(src_ins, dst)
        self.assertEqual(_decode_pcs3_plain(dst.raw[:n3]), "с Риолу")

        for cid, exp in [(1, "Бурмалду"), (2, "Бурмалда"), (3, "Бурмалдом"), (4, "Бурмалде")]:
            src_sc = bytes((*TAG_CASE_EXT, cid)) + b"\xFD\x01\xFF"
            w = lib.host_run_str_expand_cap(src_sc, dst, 128)
            self.assertEqual(_decode_pcs3_plain(dst.raw[:w]), exp)

    def test_pokedex_metric_height_weight_formatter(self) -> None:
        """Native dm/hg values format to decimal-dot metric strings cleanly across boundaries."""
        lib = self.lib
        lib.host_format_metric.argtypes = [ctypes.c_uint16, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
        lib.host_format_metric.restype = ctypes.c_uint32
        dst = ctypes.create_string_buffer(64)
        cases = [
            (0, 0, "??.? м"),
            (1, 0, "0.1 м"),
            (7, 0, "0.7 м"),
            (10, 0, "1.0 м"),
            (145, 0, "14.5 м"),
            (0, 1, "???.? кг"),
            (1, 1, "0.1 кг"),
            (42, 1, "4.2 кг"),
            (202, 1, "20.2 кг"),
            (9999, 1, "999.9 кг"),
        ]
        for val, is_wt, exp in cases:
            with self.subTest(val=val, is_wt=is_wt):
                w = lib.host_format_metric(val, is_wt, dst, 64)
                self.assertEqual(dst.raw[w], 0xFF)
                self.assertEqual(_decode_pcs3_plain(dst.raw[:w]), exp)

        # Metric X offset clears Russian "РОСТ" label (~23 px vs English "HT" 12 px)
        # while keeping max "999.9 кг" (~44 px) inside the 236 px Quetzal info box.
        lib.host_metric_x.argtypes = [ctypes.c_uint8]
        lib.host_metric_x.restype = ctypes.c_uint8
        qx = lib.host_metric_x(0xB4)
        self.assertGreaterEqual(qx, 185, f"Quetzal metric x={qx} crowds РОСТ ending at 177")
        self.assertLessEqual(qx + 44, 234, f"Quetzal metric x={qx} risks clipping 999.9 кг")
        vx = lib.host_metric_x(0x81)
        self.assertGreaterEqual(vx, 134, f"Vanilla metric x={vx} overlaps РОСТ ending at 131")

    def test_pokedex_stats_word_wrap_and_paging(self) -> None:
        """Runtime word-wrapper keeps every line within max_px and slices multi-page text cleanly."""
        lib = self.lib
        lib.host_wrap_page.argtypes = [
            ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint32,
            ctypes.c_uint8, ctypes.c_uint8, ctypes.c_char_p, ctypes.c_uint32,
        ]
        lib.host_wrap_page.restype = ctypes.c_uint8
        widths = bytes([5] * 256)
        dst = ctypes.create_string_buffer(256)

        short = encode_pcs3_1byte("Укрепляет тело для", add_end=False) + b"\xFE" + encode_pcs3_1byte("роста Защиты.", add_end=True)
        pages = lib.host_wrap_page(short, widths, 120, 2, 0, dst, 256)
        self.assertEqual(pages, 1)
        out = dst.raw[: dst.raw.index(0xFF)]
        for line in out.split(b"\xFE"):
            self.assertLessEqual(len(line) * 5, 120)

        long_txt = encode_pcs3_1byte(
            "Наносит мощный урон врагу и резко повышает Защиту владельца в следующем раунде боя.",
            add_end=True,
        )
        p0 = lib.host_wrap_page(long_txt, widths, 120, 2, 0, dst, 256)
        self.assertGreaterEqual(p0, 2)
        out0 = dst.raw[: dst.raw.index(0xFF)]
        lines0 = out0.split(b"\xFE")
        self.assertEqual(len(lines0), 2)
        self.assertLessEqual(len(lines0[0]) * 5, 120)
        # Bottom line reserves 36 px for native [R]1/2 page button indicator
        self.assertLessEqual(len(lines0[1]) * 5, 120 - 36)

        p1 = lib.host_wrap_page(long_txt, widths, 120, 2, 1, dst, 256)
        self.assertEqual(p1, p0)
        out1 = dst.raw[: dst.raw.index(0xFF)]
        self.assertNotEqual(out0, out1)
        for line in out1.split(b"\xFE"):
            self.assertLessEqual(len(line) * 5, 120)

        # Poké Mart 104 px 3-line wrap & paging check: a normal word <= 104 px must NOT split
        # mid-word just because the bottom line reserves space for R:1/2.
        widths6 = bytes([6] * 256)
        mart_txt = encode_pcs3_1byte(
            "Редкий шар, созданный в ознаменование какого-то события.",
            add_end=True,
        )
        mp0 = lib.host_wrap_page(mart_txt, widths6, 104, 3, 0, dst, 256)
        self.assertGreaterEqual(mp0, 2)
        p0_str = _decode_pcs3_plain(dst.raw[: dst.raw.index(0xFF)])
        self.assertNotIn("ознаменован", p0_str)
        mp1 = lib.host_wrap_page(mart_txt, widths6, 104, 3, 1, dst, 256)
        self.assertEqual(mp1, mp0)
        p1_str = _decode_pcs3_plain(dst.raw[: dst.raw.index(0xFF)])
        self.assertIn("ознаменование", p1_str)

        # Single-line-per-page (lpp=1) with a word > (max_px - reserve) must still terminate cleanly!
        sp1 = lib.host_wrap_page(mart_txt, widths6, 104, 1, 0, dst, 256)
        self.assertGreaterEqual(sp1, 2)

        giant = encode_pcs3_1byte("Абвгдежзийклмнопрстуфхцчшщъыьэюя", add_end=True)
        pg = lib.host_wrap_page(giant, widths, 60, 2, 0, dst, 256)
        self.assertGreaterEqual(pg, 2)
        for line in dst.raw[: dst.raw.index(0xFF)].split(b"\xFE"):
            self.assertLessEqual(len(line) * 5, 60)


if __name__ == "__main__":
    unittest.main()
