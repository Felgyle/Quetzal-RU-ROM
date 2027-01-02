"""TDD tests for syncing Original Trainer (OT/) name across player-owned Pokemon on nickname change."""
from __future__ import annotations

import ctypes
import os
import shutil
import struct
import unittest

from tests.test_phase2_hooks import (
    ROM_PATH,
    _compile_host_harness,
    _decode_pcs3_plain,
)
from tools.validate_translations import encode_pcs3_with_ctrl

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLAYER_OTID = 0x6E84F207
FOREIGN_OTID = 0x12345678


def _pack_ot_name(text: str) -> bytes:
    raw = encode_pcs3_with_ctrl(text, add_end=True)
    return raw[:7].ljust(7, b"\xff")


def _write_mock_mon(
    buf: bytearray,
    off: int,
    *,
    species: int,
    ot_id: int,
    ot_name: str,
    nick: str = "Пупс",
    flags: int = 0x02,
    markings: int = 0x5A,
) -> None:
    struct.pack_into("<II", buf, off, 0xCAFEBABE, ot_id)
    nb = encode_pcs3_with_ctrl(nick, add_end=True)[:10].ljust(10, b"\xff")
    buf[off + 8 : off + 18] = nb
    buf[off + 18] = 2  # language
    buf[off + 19] = flags
    buf[off + 20 : off + 27] = _pack_ot_name(ot_name)
    buf[off + 27] = markings
    struct.pack_into("<H", buf, off + 40, species)


def _read_ot_name(buf: bytearray | bytes, off: int) -> str:
    raw = bytes(buf[off + 20 : off + 27])
    return _decode_pcs3_plain(raw + b"\xff")


def _make_sb2(name: str, ot_id: int = PLAYER_OTID) -> bytearray:
    sb2 = bytearray(b"\xff" * 32)
    raw = encode_pcs3_with_ctrl(name, add_end=True)[:8]
    sb2[: len(raw)] = raw
    sb2[8] = 0  # gender
    sb2[9] = 0
    struct.pack_into("<I", sb2, 10, ot_id)  # unaligned offset 10 (exact Quetzal SaveBlock2 layout!)
    return sb2


class TestOtNameSync(unittest.TestCase):
    lib: ctypes.CDLL
    tmpdir: str
    rom: bytes

    @classmethod
    def setUpClass(cls) -> None:
        with open(ROM_PATH, "rb") as f:
            cls.rom = f.read()
        cls.lib, cls.tmpdir = _compile_host_harness()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmpdir, ignore_errors=True)

    def _call_sync(self, sb2: bytearray | None, party: bytearray | None, sb1: bytearray | None) -> int:
        fn = self.lib.ext_sync_player_ot_names
        fn.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        fn.restype = ctypes.c_uint32
        c_sb2 = (ctypes.c_ubyte * len(sb2)).from_buffer(sb2) if sb2 is not None else None
        c_party = (ctypes.c_ubyte * len(party)).from_buffer(party) if party is not None else None
        c_sb1 = (ctypes.c_ubyte * len(sb1)).from_buffer(sb1) if sb1 is not None else None
        return fn(
            ctypes.byref(c_sb2) if c_sb2 is not None else None,
            ctypes.byref(c_party) if c_party is not None else None,
            ctypes.byref(c_sb1) if c_sb1 is not None else None,
        )

    def test_syncs_matching_otid_in_party_and_preserves_traded_and_empty_slots(self) -> None:
        sb2 = _make_sb2("Феликс")
        party = bytearray(6 * 104)

        # Slot 0: own Riolu caught under old nickname "Кейн"
        _write_mock_mon(party, 0 * 104, species=447, ot_id=PLAYER_OTID, ot_name="Кейн", nick="Пупс")
        # Slot 1: own mon with longer 7-char old OT (must pad trailing byte with 0xFF, no stale tail!)
        _write_mock_mon(party, 1 * 104, species=133, ot_id=PLAYER_OTID, ot_name="Алексей", nick="Желейка")
        # Slot 2: own Egg (flags=0x06) caught under old nickname
        _write_mock_mon(party, 2 * 104, species=175, ot_id=PLAYER_OTID, ot_name="Кейн", nick="ЯЙЦО", flags=0x06)
        # Slot 3: traded/foreign mon (different otId!) -> MUST NOT be overwritten!
        _write_mock_mon(party, 3 * 104, species=25, ot_id=FOREIGN_OTID, ot_name="Блю", nick="Пикачу")
        # Slot 4: empty slot (species=0) even with stale matching otId -> MUST NOT be touched!
        struct.pack_into("<I", party, 4 * 104 + 4, PLAYER_OTID)

        updated = self._call_sync(sb2, party, None)
        self.assertEqual(updated, 3)

        self.assertEqual(_read_ot_name(party, 0 * 104), "Феликс")
        self.assertEqual(bytes(party[0 * 104 + 20 : 0 * 104 + 27]), _pack_ot_name("Феликс"))
        self.assertEqual(party[0 * 104 + 27], 0x5A, "markings byte (+27) must remain intact")
        self.assertEqual(struct.unpack_from("<H", party, 0 * 104 + 40)[0], 447)

        # Slot 1: verify byte 6 is padded 0xFF (no stale 'й' from 7-char "Алексей")
        self.assertEqual(bytes(party[1 * 104 + 20 : 1 * 104 + 27]), _pack_ot_name("Феликс"))
        self.assertEqual(party[1 * 104 + 26], 0xFF)

        # Slot 2: own Egg updated
        self.assertEqual(_read_ot_name(party, 2 * 104), "Феликс")

        # Slot 3: traded mon preserved
        self.assertEqual(_read_ot_name(party, 3 * 104), "Блю")

        # Slot 4: empty slot untouched
        self.assertEqual(bytes(party[4 * 104 + 20 : 4 * 104 + 27]), b"\x00" * 7)

    def test_syncs_sb1_party_breeding_and_extra_boxmon_regions(self) -> None:
        sb2 = _make_sb2("Феликс")
        sb1 = bytearray(0x2A00)

        # SB1 + 0x06A8 (party mirror, 6 x 104)
        _write_mock_mon(sb1, 0x06A8 + 2 * 104, species=447, ot_id=PLAYER_OTID, ot_name="Кейн")
        _write_mock_mon(sb1, 0x06A8 + 3 * 104, species=25, ot_id=FOREIGN_OTID, ot_name="Блю")
        # SB1 + 0x2334 (breeding / daycare, 6 x 92)
        _write_mock_mon(sb1, 0x2334 + 0 * 92, species=132, ot_id=PLAYER_OTID, ot_name="Кейн")
        _write_mock_mon(sb1, 0x2334 + 5 * 92, species=133, ot_id=FOREIGN_OTID, ot_name="Мэй")
        # SB1 + 0x27BC (6 extra BoxPokemon slots, 6 x 88)
        _write_mock_mon(sb1, 0x27BC + 1 * 88, species=448, ot_id=PLAYER_OTID, ot_name="Кейн")
        _write_mock_mon(sb1, 0x27BC + 5 * 88, species=150, ot_id=FOREIGN_OTID, ot_name="Оук")

        updated = self._call_sync(sb2, None, sb1)
        self.assertEqual(updated, 3)

        self.assertEqual(_read_ot_name(sb1, 0x06A8 + 2 * 104), "Феликс")
        self.assertEqual(_read_ot_name(sb1, 0x06A8 + 3 * 104), "Блю")
        self.assertEqual(_read_ot_name(sb1, 0x2334 + 0 * 92), "Феликс")
        self.assertEqual(_read_ot_name(sb1, 0x2334 + 5 * 92), "Мэй")
        self.assertEqual(_read_ot_name(sb1, 0x27BC + 1 * 88), "Феликс")
        self.assertEqual(_read_ot_name(sb1, 0x27BC + 5 * 88), "Оук")

    def test_handles_max_7byte_name_null_and_empty_safely(self) -> None:
        # Exact 7-byte name fills otName[0..6] cleanly without touching +27 markings
        sb2_7 = _make_sb2("Алексей")
        party = bytearray(6 * 104)
        _write_mock_mon(party, 0, species=447, ot_id=PLAYER_OTID, ot_name="Кейн", markings=0xA5)
        self.assertEqual(self._call_sync(sb2_7, party, None), 1)
        self.assertEqual(_read_ot_name(party, 0), "Алексей")
        self.assertEqual(party[27], 0xA5)

        # Empty playerName (0xFF or 0x00) must not overwrite anything
        sb2_empty = bytearray(b"\xff" * 32)
        struct.pack_into("<I", sb2_empty, 10, PLAYER_OTID)
        self.assertEqual(self._call_sync(sb2_empty, party, None), 0)
        self.assertEqual(_read_ot_name(party, 0), "Алексей")

        sb2_zero = bytearray(32)
        struct.pack_into("<I", sb2_zero, 10, PLAYER_OTID)
        self.assertEqual(self._call_sync(sb2_zero, party, None), 0)
        self.assertEqual(_read_ot_name(party, 0), "Алексей")

        # NULL pointers must return 0 safely
        self.assertEqual(self._call_sync(None, party, None), 0)
        self.assertEqual(self._call_sync(sb2_7, None, None), 0)

    def test_naming_callback_wired_and_pc_unpackers_use_live_player_name(self) -> None:
        with open(os.path.join(REPO_ROOT, "quetzal_ext.c"), encoding="utf-8") as f:
            c_src = f.read()
        self.assertIn("ext_other_rename_done", c_src)
        self.assertNotIn(
            "(void *)0x080C30E5u)",
            c_src.split("if (res == 2u)")[1].split("ext_other_menu_build")[0],
            "Other_DoNamingScreen must pass ext_other_rename_done callback, not raw 0x080C30E5u",
        )
        # Verify all 4 Quetzal PC Box unpackers dynamically read gSaveBlock2Ptr->playerName for MON_DATA_OT_NAME (7)
        for name, bl_addr in [
            ("unpack_31B", 0x08133400),
            ("unpack_21B", 0x08133B90),
            ("unpack_38B", 0x0813438E),
            ("unpack_28B", 0x08134BAC),
        ]:
            off = bl_addr & 0x1FFFFFF
            # Preceding 2 bytes must be `movs r1, #7` (0x2107)
            prev_op = struct.unpack_from("<H", self.rom, off - 2)[0]
            self.assertEqual(prev_op, 0x2107, f"{name} must pass MON_DATA_OT_NAME (7)")
            h1, h2 = struct.unpack_from("<HH", self.rom, off)
            imm = ((h1 & 0x7FF) << 12) | ((h2 & 0x7FF) << 1)
            if imm & (1 << 22):
                imm -= 1 << 23
            self.assertEqual(bl_addr + 4 + imm, 0x0809F340, f"{name} must call SetBoxMonData")


if __name__ == "__main__":
    unittest.main()
