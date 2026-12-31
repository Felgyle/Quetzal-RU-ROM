import glob
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROM_PATH = os.path.join(ROOT, "Pokemon_Quetzal_RU.gba")
EXT_C_PATH = os.path.join(ROOT, "quetzal_ext.c")
DECL_C_PATH = os.path.join(ROOT, "quetzal_declension.c")


class TestBattleOverflowAndPronouns(unittest.TestCase):
    def test_battle_expand_long_trainer_defeat_speech_no_stack_overflow(self) -> None:
        """Reproduces Brock's 239+ byte defeat speech crash under AddressSanitizer."""
        harness_c = r'''
#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include "quetzal_declension.h"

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

static u16 host_dte_offsets[32];
static u8  host_dte_blob[512];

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

static u8 mock_long_speech[320];
static u32 mock_long_len = 0;

const u8 *host_get_expanded_placeholder(u32 id) {
    (void)id;
    static const u8 empty[1] = {0xFF};
    return empty;
}
const u8 *host_get_species_name(u16 s) { (void)s; return host_species_name_buf; }
void host_add_text_printer_param(u8 w, u8 f, const u8 *s, u8 x, u8 y, u8 sp, void *cb) {
    (void)w; (void)f; (void)s; (void)x; (void)y; (void)sp; (void)cb;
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

u32 host_orig_battle_str_expand(const u8 *src, u8 *dst) {
    if (src[0] == 0xFDu && src[1] == 0x30u) {
        memcpy(dst, mock_long_speech, mock_long_len);
        dst[mock_long_len] = 0xFFu;
        return mock_long_len + 1u;
    }
    u32 i = 0;
    while (src[i] != 0xFFu) { dst[i] = src[i]; i++; }
    dst[i] = 0xFFu;
    return i + 1u;
}

#include "quetzal_ext.c"

int main(void) {
    memset(host_save_block2, 0, sizeof(host_save_block2));
    memset(&host_ext_hdr, 0, sizeof(host_ext_hdr));
    host_ext_hdr.dte_offsets_addr = (uintptr_t)host_dte_offsets;
    host_ext_hdr.dte_blob_addr = (uintptr_t)host_dte_blob;
    host_save_block2[SAVEBLOCK2_PRONOUN_OFF] = 2u; /* ♀ female */

    /* 1. Build a 282-byte trainer defeat speech (> old 192B stack raw_tmp) with {G4:...} */
    u32 p = 0;
    for (u32 i = 0; i < 120; i++) mock_long_speech[p++] = 0xBBu;
    mock_long_speech[p++] = 0xFCu;
    mock_long_speech[p++] = 0x1Au;
    mock_long_speech[p++] = 4u;
    mock_long_speech[p++] = 3u;
    mock_long_speech[p++] = 4u;
    mock_long_speech[p++] = 0xBBu; mock_long_speech[p++] = 0xBCu; mock_long_speech[p++] = 0xBDu;
    mock_long_speech[p++] = 0xBEu; mock_long_speech[p++] = 0xBFu; mock_long_speech[p++] = 0xC0u; mock_long_speech[p++] = 0xC1u;
    for (u32 i = 0; i < 150; i++) mock_long_speech[p++] = 0xBCu;
    mock_long_len = p;

    u8 src1[3] = { 0xFDu, 0x30u, 0xFFu };
    u8 dst1[512];
    memset(dst1, 0xAA, sizeof(dst1));
    u32 out_len = ext_battle_str_expand(src1, dst1);
    if (out_len != 120u + 4u + 150u + 1u) {
        fprintf(stderr, "plain_fd unexpected len=%u\n", out_len);
        return 2;
    }
    if (dst1[120] != 0xBEu || dst1[123] != 0xC1u || dst1[out_len - 1u] != 0xFFu) {
        fprintf(stderr, "plain_fd gender tag mismatch\n");
        return 3;
    }

    /* 2. Test battle_expand_case with >128-byte payload (200 bytes) */
    mock_long_len = 200u;
    for (u32 i = 0; i < 200u; i++) mock_long_speech[i] = 0xBBu;
    u8 src2[5] = { 0xFCu, 0x19u, 0xFDu, 0x30u, 0xFFu };
    u8 dst2[512];
    memset(dst2, 0xAA, sizeof(dst2));
    u32 out_len2 = ext_battle_str_expand(src2, dst2);
    if (out_len2 < 10u || dst2[out_len2 - 1u] != 0xFFu) {
        fprintf(stderr, "case_fd unexpected len=%u\n", out_len2);
        return 4;
    }
    return 0;
}
'''
        tmpdir = tempfile.mkdtemp(prefix="quetzal_asan_")
        try:
            src_path = os.path.join(tmpdir, "asan_battle.c")
            bin_path = os.path.join(tmpdir, "asan_battle")
            with open(src_path, "w", encoding="utf-8") as f:
                f.write(harness_c)
            subprocess.check_call(
                [
                    "clang",
                    "-O1",
                    "-g",
                    "-fsanitize=address",
                    "-fno-omit-frame-pointer",
                    "-DQUETZAL_HOST_TEST",
                    "-I",
                    ROOT,
                    src_path,
                    DECL_C_PATH,
                    "-o",
                    bin_path,
                ]
            )
            proc = subprocess.run([bin_path], capture_output=True, text=True)
            self.assertEqual(
                proc.returncode,
                0,
                f"ASan detected memory error / failure in ext_battle_str_expand:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
            )
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_quetzal_ext_battle_buffers_use_ewram_and_bounded_dest_cap(self) -> None:
        with open(EXT_C_PATH, encoding="utf-8") as f:
            src = f.read()
        self.assertIn("BATTLE_RAW_TMP", src, "battle_expand_* must use EWRAM BATTLE_RAW_TMP instead of stack raw_tmp")
        self.assertNotIn("u8 raw_tmp[192]", src, "Stack raw_tmp[192] in battle_expand_plain_fd causes Brock defeat crash")
        self.assertNotIn("u8 raw_tmp[128]", src, "Stack raw_tmp[128] in battle_expand_case risks stack overflow")
        self.assertNotIn("u32 cap = 384u;", src, "ext_battle_str_expand should use infer_dest_cap(dst)")

    def test_zero_broken_unbraced_tags_or_draft_leaks_across_all_shards(self) -> None:
        broken_tags = []
        malformed_g = []
        draft_leaks = []
        by_addr = {}

        valid_tag_re = re.compile(
            r"\{(?:FD:[0-9A-Fa-f]{2}|FC:[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]+)?|F[789]:[0-9A-Fa-f]{2}|RAW:[0-9A-Fa-f]{2}|G[0-7]:[^|\\{}]*\|[^|\\{}]*|CASE:(?:gen|dat|acc|ins|pre))\}"
        )
        for p in sorted(glob.glob(os.path.join(ROOT, "translations", "*.json"))):
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, list):
                continue
            fn = os.path.basename(p)
            for e in data:
                ru = e.get("ru", "")
                en = e.get("en", "")
                by_addr[e["addr"]] = ru
                for m in re.finditer(r"\{G[^}]*\}", ru):
                    s = m.group(0)
                    if not re.match(r"^\{G[0-7]:[^|\\{}]*\|[^|\\{}]*\}$", s):
                        malformed_g.append((fn, e["addr"], s))
                cleaned = valid_tag_re.sub("", ru)
                if re.search(r"(?:G\d+:|CASE:|FD:|FC:|F[789]:|RAW:|[{}|])", cleaned):
                    broken_tags.append((fn, e["addr"], ru[:90]))
                if re.search(r"\b(?:Or |TODO|FIXME|NOTE:)", ru) and not re.search(r"\b(?:Or |TODO|FIXME|NOTE:)", en):
                    draft_leaks.append((fn, e["addr"], ru[:90]))
                if "None" in ru and "None" not in en:
                    draft_leaks.append((fn, e["addr"], f"None leak: {ru[:90]}"))
                if re.search(r"\{G[0-7]:[^|{}]+\|[^|{}]+\}[А-ЯЁа-яёA-Za-z]", ru):
                    broken_tags.append((fn, e["addr"], f"Missing space after G tag: {ru[:90]}"))

        self.assertEqual(broken_tags, [], f"{len(broken_tags)} unbraced/broken control tags: {broken_tags[:10]}")
        self.assertEqual(malformed_g, [], f"{len(malformed_g)} malformed braced G tags: {malformed_g[:10]}")
        self.assertEqual(draft_leaks, [], f"{len(draft_leaks)} leaked translation notes: {draft_leaks[:10]}")
        self.assertIn("{G4:способен|способна}!", by_addr["0x0441743"])
        self.assertIn("{G4:получил|получила}", by_addr["0x04418BE"])

    def test_built_rom_brock_tags_compiled_as_gender_ctrl_codes(self) -> None:
        with open(ROM_PATH, "rb") as f:
            rom = f.read()
        for addr in (0x0441743, 0x04418BE):
            end = rom.find(b"\xFF", addr)
            chunk = rom[addr:end]
            self.assertIn(
                b"\xFC\x1A\x04",
                chunk,
                f"Brock string 0x{addr:06X} missing compiled RU_TAG_GENDER_MF (FC 1A 04)",
            )
            self.assertNotIn(
                b"\xC1\xA5\xF0",
                chunk,
                f"Brock string 0x{addr:06X} still contains literal 'G4:' bytes in ROM!",
            )


if __name__ == "__main__":
    unittest.main()
