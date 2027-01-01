"""Verified ROM/RAM anchor manifest for Pokémon Quetzal Alpha 9v1 (base untouched zip).

Every offset, opcode fingerprint, RAM address, table bound, graphic header, and
free-space candidate in this module is pinned by tests/test_rom_anchors.py against
`/home/felgyle/Рабочий стол/Quetzal English Alpha 9v1.zip`.
"""
from __future__ import annotations

# Collision-free 2-byte inline control tags for runtime Russian declension & gender.
# Verified against native ROM jump tables:
# - RenderText 0xFC switch (0x005AB4): sub r0, r2, #1; cmp r0, #0x17 -> handles 0x01..0x18 only.
# - GetStringWidth 0xFC switch (0x00623A): sub r0, #1; cmp r0, #0x15 -> handles 0x01..0x16 only.
# - StringExpandPlaceholders 0xFC switch (0x00A034): sub r0, r2, #4; cmp r0, #0x14 -> 0x04..0x18.
# - 0xF7 native subcmds used in ROM strings: 0x00..0x07 only.
# - Neither (0xFC, 0x19) nor (0xFC, 0x1A) appears in any extracted/strings_*.json ctrl_sig,
#   and 0xFC is disjoint from DTE_1BYTE_CODES, DTE_PREFIXES (0xF2..0xF4), and 0xF5/0xF6.
TAG_CASE_GEN: tuple[int, int] = (0xFC, 0x19)
TAG_GENDER_MF: tuple[int, int] = (0xFC, 0x1A)
TAG_CASE_EXT: tuple[int, int] = (0xFC, 0x1B)  # 3-byte: 0xFC 0x1B <case_id: 0=GEN,1=DAT,2=ACC,3=INS,4=PRE>

# Verified ROM hook/patch addresses (file offsets inside the 32 MB GBA ROM).
HOOK_ADDRS: dict[str, int] = {
    "str_expand": 0x009FDC,             # StringExpandPlaceholders(u8 *dest, const u8 *src)
    "battle_str_expand": 0x1D612C,      # BattleStringExpandPlaceholdersToDisplayedString(src, dst)
    "battle_str_expand_wrap": 0x1D5CE4, # Wrapper outputting to gDisplayedStringBattle
    "legacy_apos_fn": 0x1D6FC8,         # Legacy species 's / 'is' appender helper
    "legacy_apos_str": 0x126454D,       # PCS3 "’s\xFF" string referenced at 0x1D701C
    # Real NamingScreen_PrintPokemonTitle: StringCopy(buf, GetSpeciesName(...)) then
    # StringAppendN(buf, template->title /* 0x1288F9F */, 15) WITHOUT StringExpandPlaceholders!
    # That is why RU 0x1288F9F ("Кличка {FD:02}?") rendered as "РиолуКличка ?".
    "ns_title_fn": 0x159F3C,
    "ns_page_swap": 0x158CFE,           # Old (currentPage + 1) % 3 block in HandlePageSwap
    "ns_swap_kb_page": 0x15A4C0,        # Naming Screen SwapKeyboardPage (dual BG1/BG2 priority flip)
    "ns_swap_bg_byte": 0x15A508,        # Tilemap selector byte patched to movs r0, #0
    # AddStartMenuWindow(u8 numActions): builds inline WindowTemplate on stack:
    # bg=0 (@+0x1E), left=22 (@+0x20), top=1 (@+0x22), width=7 (@+0x24 = 56px),
    # height=numActions*2, pal=15 (@+0x16), baseBlock=0x0139 (@+0x3C).
    "start_menu_win_tmpl": 0x218120,
    "setup_menu_cols": 0x28B9E8,        # New Game Setup left-column AddTextPrinterParameterized4 (x=8)
    "dexnav_banner_ref": 0x2747A4,      # Code literal pool ptr to 0x09978B74 ("R TO REGISTER!")
    "dexnav_banner_str": 0x1978B74,     # PCS3 "R TO REGISTER!\xFF"
    "std_dialog_wt": 0x04E3294,         # Standard dialog WindowTemplate (bg=0 l=2 t=15 w=26 h=4)
    "std_dialog_wt_alt": 0x1115DD4,     # Alt standard dialog WindowTemplate (bg=0 l=2 t=15 w=26 h=4)
    "dexnav_wt": 0x1978BF0,             # DexNav WindowTemplates ([0] w=9 72px, [1] w=26 208px)
    "get_trainer_struct": 0x2A1CE0,     # GetTrainerStruct(u16 trainerId) dispatching 3 tables
    "pokedex_copy_category": 0x25F8C8,  # CopyMonCategoryText(u16 dexNum, u8 *dst); +0x1A appends " POKéMON"
    "pokedex_print_height": 0x281EEC,   # Quetzal Pokédex INFO DexScreen_PrintHeight(u16 dm, u8 x, u8 y)
    "pokedex_print_weight": 0x282040,   # Quetzal Pokédex INFO DexScreen_PrintWeight(u16 hg, u8 x, u8 y)
    "pokedex_vanilla_height": 0x11CD0C, # Vanilla Emerald Pokédex PrintHeight(u16 dm, u8 x, u8 y)
    "pokedex_vanilla_weight": 0x11CE18, # Vanilla Emerald Pokédex PrintWeight(u16 hg, u8 x, u8 y)
    "pokedex_stats_task": 0x282FA8,     # Quetzal Pokédex STATS per-frame input task (A/B/DPAD; L/R/SELECT free)
    "pokedex_stats_move_desc": 0x283668,# Quetzal Pokédex STATS move description printer (winId=7)
    "pokedex_stats_abilities": 0x2847F8,# Quetzal Pokédex STATS ability descriptions printer (winId=9)
    "buy_menu_print_desc": 0x153138,    # BuyMenuPrintItemDescriptionAndShowItemIcon tail (winId=2, r4=desc)
    "task_buy_menu": 0x153D7C,          # Task_BuyMenu(u8 taskId) main input loop (L/R/SELECT free)
    "summary_evo_x": 0x29741E,          # Summary screen SELECT EVO print X immediate (movs r2, #54 -> #70)
    "birch_gender_boy_next": 0x02E234,  # Literal task ptr after BOY selection (0x0802E291)
    "birch_gender_girl_next": 0x02E288, # Literal task ptr after GIRL selection (0x0802E4ED)
    "pokedex_size_q": 0x287A7C,         # Quetzal Pokédex SIZE StringAppend(sp+0x10, playerName)
    "pokedex_size_v": 0x11C290,         # Vanilla Pokédex SIZE StringAppend(sp+0x04, playerName)
    "other_menu_build": 0x156EF8,       # Start Menu ПРОЧЕЕ (OTHER) builder calling Multichoice_Draw
    "other_menu_task": 0x1578E4,        # Start Menu ПРОЧЕЕ (OTHER) per-frame task
    "birch_after_skins": 0x031354,      # Common exit of all 18 Birch boy/girl character skin pages
    "summary_wrap": 0x29C87C,           # Summary screen move description word-wrapper
    "dex_info_desc_q": 0x281EB2,        # Quetzal Pokédex INFO & First-Capture description printer
    "dex_info_desc_v": 0x11CCE2,        # Vanilla Pokédex INFO & First-Capture description printer
    "dex_info_browse_q": 0x280F84,      # Quetzal Pokédex INFO browse input task
    "dex_info_firstcap_q": 0x281754,    # Quetzal Pokédex First-Capture input task
    "dex_info_browse_v": 0x11B7E0,      # Vanilla Pokédex INFO browse input task
    "dex_info_firstcap_v": 0x11C9B8,    # Vanilla Pokédex First-Capture input task
    "pc_storage_action_text": 0x12A3A0, # PC Storage PrintStorageActionText(u8 textId)
}

# Exact original bytes at each HOOK_ADDRS entry so hooks never drift silently.
HOOK_OPCODES: dict[str, bytes] = {
    "str_expand": bytes.fromhex("30b5041c0d1c2a78"),
    "battle_str_expand": bytes.fromhex("f0b54f464646c0b4"),
    "battle_str_expand_wrap": bytes.fromhex("00b5024900f020fa"),
    "legacy_apos_fn": bytes.fromhex("30b5041c00220b4d"),
    "legacy_apos_str": bytes.fromhex("b4e7ffd500c8c9cc"),
    "ns_title_fn": bytes.fromhex("30b58bb0184d2868"),
    "ns_page_swap": bytes.fromhex("11680b4bc9180878"),
    "ns_swap_kb_page": bytes.fromhex("70b50a20a6f6d8fe"),
    "ns_swap_bg_byte": bytes.fromhex("0078800040180168"),
    "start_menu_win_tmpl": bytes.fromhex("10b583b00006010e"),
    "setup_menu_cols": bytes.fromhex("0391049001200121"),
    "dexnav_banner_ref": bytes.fromhex("748b97090f4c281c"),
    "dexnav_banner_str": bytes.fromhex("cc00cec900ccbfc1"),
    "std_dialog_wt": bytes.fromhex("00020f1a040f6d01"),
    "std_dialog_wt_alt": bytes.fromhex("00020f1a040f9401"),
    "dexnav_wt": bytes.fromhex("00150409100f0100"),
    "get_trainer_struct": bytes.fromhex("00b50004020c0348"),
    "pokedex_copy_category": bytes.fromhex("00b50b1c0004000c"),
    "pokedex_print_height": bytes.fromhex("f0b54f464646c0b4"),
    "pokedex_print_weight": bytes.fromhex("f0b557464e464546"),
    "pokedex_vanilla_height": bytes.fromhex("f0b54f464646c0b4"),
    "pokedex_vanilla_weight": bytes.fromhex("f0b557464e464546"),
    "pokedex_stats_task": bytes.fromhex("70b582b00006060e"),
    "pokedex_stats_move_desc": bytes.fromhex("10b50006000e1149"),
    "pokedex_stats_abilities": bytes.fromhex("70b5041c2406240e"),
    "buy_menu_print_desc": bytes.fromhex("0021b0f6e5fd0020"),
    "task_buy_menu": bytes.fromhex("f0b557464e464546"),
    "summary_evo_x": bytes.fromhex("36220623"),
    "birch_gender_boy_next": bytes.fromhex("91e20208"),
    "birch_gender_girl_next": bytes.fromhex("ede40208"),
    "pokedex_size_q": bytes.fromhex("04a8111c82f5f4f8"),
    "pokedex_size_v": bytes.fromhex("0b48016801a8edf6"),
    "other_menu_build": bytes.fromhex("30b595b003a80021"),
    "other_menu_task": bytes.fromhex("30b50e4a1378002b"),
    "birch_after_skins": bytes.fromhex("10b5041c2406240e"),
    "summary_wrap": bytes.fromhex("f0b557464e464546"),
    "dex_info_desc_q": bytes.fromhex("0120211cf022ddf7"),
    "dex_info_desc_v": bytes.fromhex("0120211cf02242f1"),
    "dex_info_browse_q": bytes.fromhex("30b581b00006000e"),
    "dex_info_firstcap_q": bytes.fromhex("10b581b00006040e"),
    "dex_info_browse_v": bytes.fromhex("70b581b00006000e"),
    "dex_info_firstcap_v": bytes.fromhex("10b581b00006040e"),
    "pc_storage_action_text": bytes.fromhex("70b583b00006060e"),
}

# Inline stack-constructed WindowTemplate immediates inside AddStartMenuWindow @ 0x218120.
START_MENU_WIN_FIELDS: dict[str, int] = {
    "bg": 0,            # 0x21813E: movs r0, #0
    "left": 22,         # 0x218140: movs r1, #22
    "top": 1,           # 0x218142: movs r2, #1
    "width": 7,         # 0x218144: movs r3, #7 (56 px)
    "pal": 15,          # 0x218136: movs r0, #15
    "base_block": 0x139, # 0x21815C: .word 0x00000139
}

# Verified runtime RAM globals, struct strides/offsets, and ROM helper addresses.
BATTLE_RAM: dict[str, int] = {
    "gBattleMons": 0x0202305C,              # Array of 4 BattlePokemon (verified @ 0x06A608 & 0x060692)
    "gBattleMons_stride": 0x60,             # sizeof(struct BattlePokemon) = 96 bytes
    "gBattleMons_species_off": 0x00,        # u16 species
    "gBattleMons_personality_off": 0x4C,    # u32 personality
    "gBattlerAttacker": 0x02023204,         # u8
    "gBattlerTarget": 0x02023205,           # u8
    "gEffectBattler": 0x02023207,           # u8
    "gBattlerPartyIndexes": 0x02023046,     # u16[4]
    "gBattlerPositions": 0x0202304E,        # u8[4] (position & 1 == side)
    "gBattleTypeFlags": 0x02022FBC,         # u32
    "gBattleScripting": 0x020234F0,         # struct BattleScripting
    "gBattleScripting_battler_off": 0x17,   # u8 battler (verified @ 0x1D64A0)
    "gBattleStruct": 0x0202352C,            # ptr to heap BattleStruct
    "gPlayerParty": 0x020235CC,             # Pokemon[12] (verified 1092 refs, @ 0x0A0176)
    "gEnemyParty": 0x02023AAC,              # Pokemon[6..12] (0x020235CC + 12*0x68, verified @ 0x1D68A8)
    "gParty_stride": 0x68,                  # sizeof(struct Pokemon) = 104 bytes
    "gSaveBlock1Ptr": 0x030055BC,           # ptr to SaveBlock1
    "gSaveBlock2Ptr": 0x030055C0,           # ptr to SaveBlock2 (verified @ 0x03140C)
    "gSaveBlock2_playerGender_off": 0x08,   # u8 playerGender (0=male, 1=female)
    "gSpeciesInfo": 0x085520A8,             # Base stats/species info array (verified @ 0x09E858)
    "gSpeciesInfo_stride": 0x24,            # sizeof(struct SpeciesInfo) = 36 bytes
    "gSpeciesInfo_genderRatio": 0x12,       # u8 genderRatio offset (0x00=M, 0xFE=F, 0xFF=genderless)
    "GetMonData": 0x0809EAE9,               # Thumb fn (0x09EAE8)
    "GetMonGender": 0x0809E82D,             # Thumb fn (0x09E82C)
    "GetGenderFromSpeciesAndPersonality": 0x0809E899,  # Thumb fn (0x09E898)
    "GetBattlerGender": 0x0806A609,         # Thumb fn (0x06A608)
    "gWindows": 0x02020004,                 # Window[32], stride 12 (width@+3, height@+4, tileData@+8)
    "gMain": 0x03002660,                    # Main struct (newKeys@+0x2E, newAndRepeatedKeys@+0x30)
    "gTasks": 0x03005640,                   # Task[16], stride 0x28
    "gPokedexEntries": 0x091C5BA8,          # PokedexEntry[] stride 12: ptr cat@+0, u16 dm@+4, u16 hg@+6, ptr desc@+8
}

# Additional fixed-stride trainer tables beyond base gTrainers (0x05107FC, 974 entries in tables_ru.json).
# Verified from GetTrainerStruct @ 0x2A1CD8:
# - Johto table (trainerId 0x1000..0x1380): 0x1991270..0x1998290 (897 entries, 311 nonempty), valid flags @ 0x1998290
# - Kanto table (trainerId 0x2000..0x22E8): 0x199C7C4..0x19A24E4 (745 entries, 482 nonempty), valid flags @ 0x19A24E4
SECOND_TRAINER_TABLES: list[dict[str, int | str]] = [
    {
        "name": "gTrainers_Johto",
        "start": 0x1991270,
        "end": 0x1998290,
        "stride": 0x20,
        "name_off": 0x13,
        "count": 897,
        "max_len": 11,
    },
    {
        "name": "gTrainers_Kanto",
        "start": 0x199C7C4,
        "end": 0x19A24E4,
        "stride": 0x20,
        "name_off": 0x13,
        "count": 745,
        "max_len": 11,
    },
]

# Verified UI tile graphics anchors (raw 4bpp or LZ77 0x10).
GFX_ANCHORS: dict[str, dict] = {
    "ns_btn_back": {
        "off": 0x1FE4D24,
        "size": 480,
        "compressed": False,
        "width": 40,
        "height": 24,
        "tbl_ptr": 0x120CF90,
    },
    "ns_btn_ok": {
        "off": 0x1FE4F04,
        "size": 480,
        "compressed": False,
        "width": 40,
        "height": 24,
        "tbl_ptr": 0x120CF98,
    },
    "ns_btn_select": {
        "off": 0x1FE4AA4,
        "size": 640,
        "compressed": False,
        "width": 40,
        "height": 32,
        "tbl_ptr": 0x120CFA0,
    },
    "ns_tab_upper": {
        "off": 0x1FE50E4,
        "size": 96,
        "compressed": False,
        "width": 24,
        "height": 8,
        "tbl_ptr": 0x120CFB0,
    },
    "ns_tab_lower": {
        "off": 0x1FE5184,
        "size": 96,
        "compressed": False,
        "width": 24,
        "height": 8,
        "tbl_ptr": 0x120CFB8,
    },
    "ns_tab_others": {
        "off": 0x1FE5224,
        "size": 96,
        "compressed": False,
        "width": 24,
        "height": 8,
        "tbl_ptr": 0x120CFC0,
    },
    "dexnav_ui_main": {
        "off": 0x1977F2C,
        "size": 1875,
        "decomp_size": 5632,
        "compressed": True,
        "width": 128,
        "height": 88,
        "tbl_ptr": 0x272F10,
    },
    "dexnav_ui_extra": {
        "off": 0x1978680,
        "size": 519,
        "decomp_size": 1280,
        "compressed": True,
        "width": 80,
        "height": 32,
        "tbl_ptr": 0x272F2C,
    },
    "dexnav_radar_icon": {
        "off": 0x19789D4,
        "size": 319,
        "decomp_size": 512,
        "compressed": True,
        "width": 64,
        "height": 16,
        "tbl_ptr": 0x275B0C,
    },
    # Non-text DexNav sprite sheets adjacent to dexnav_radar_icon:
    "dexnav_circle_icon": {
        "off": 0x19788A8,
        "size": 106,
        "decomp_size": 512,
        "compressed": True,
        "width": 64,
        "height": 16,
        "tbl_ptr": 0x2730B0,
    },
    "dexnav_x_icon": {
        "off": 0x1978958,
        "size": 92,
        "decomp_size": 512,
        "compressed": True,
        "width": 64,
        "height": 16,
        "tbl_ptr": 0x1978D28,
    },
    # Starter Select / global 25-badge type icon sheets (18 types + contest/???, 32x16 each = 6400 B).
    # Referenced from CHOOSE STARTER code @ 0x2B2E50..0x2B2ED8 (tag=0x7532); 4 language/variant sheets.
    "starter_type_badges_0": {
        "off": 0x1F86330,
        "size": 2848,
        "decomp_size": 6400,
        "compressed": True,
        "width": 32,
        "height": 400,
        "tbl_ptr": 0x198D3B8,
    },
    "starter_type_badges_1": {
        "off": 0x1F86E50,
        "size": 2854,
        "decomp_size": 6400,
        "compressed": True,
        "width": 32,
        "height": 400,
        "tbl_ptr": 0x198D3C0,
    },
    "starter_type_badges_2": {
        "off": 0x1F87978,
        "size": 2859,
        "decomp_size": 6400,
        "compressed": True,
        "width": 32,
        "height": 400,
        "tbl_ptr": 0x198D3C8,
    },
    "starter_type_badges_3": {
        "off": 0x1F884A4,
        "size": 2867,
        "decomp_size": 6400,
        "compressed": True,
        "width": 32,
        "height": 400,
        "tbl_ptr": 0x198D3D0,
    },
}

# True runtime pixel width budgets (F4_NORM_DLG 0x1325BD0 metrics).
# - std_dialog_wt (0x04E3294 / 0x1115DD4): w=26 tiles = 208 px raw window width
#   ('на кнопку “SELECT” для быстрого использов' measures ~216 px, explaining clip at 'использов'!).
# - Start Menu: 7-tile vanilla window (56 px) minus ~8 px cursor = 48 px text budget
#   ('СОХРАНИТЬ' = 52 px clips; 'ПОКЕДЕКС' = 47 px is tight; 'СОХР.' = 27 px fits comfortably).
# - DexNav WT @ 0x1978BF0[1]: l=4, w=26 tiles = 208 px (minus ~18 px R icon margin).
DIALOG_MAX_PX: dict[str, int] = {
    "dialog_box_raw": 208,
    "dialog_box_safe": 200,
    "start_menu_text": 48,
    "setup_menu_label": 112,
    "setup_menu_value": 88,
    "setup_menu_desc": 208,
    "dexnav_banner_raw": 208,
    "dexnav_banner_text": 184,
    "dexnav_sidebar": 72,
    "battle_menu_btn": 48,
}

# Base-ROM trailing 0xFF region (used by build_quetzal_ru_rom.py).
TRAILING_FREE_START: int = 0x1FF5190
TRAILING_FREE_END: int = 0x02000000

# Measured DTE dictionary sweep across current 26,300 shard strings (raw=1,674,165 B).
# Shrinking dte_num below 788 increases net (tbl + ovf); keeping n=788 and packing
# more overflow into the 547 KB verified-unreferenced in-place slack pool is strictly better.
DTE_TUNING_BASELINE: list[dict[str, int]] = [
    {"entries": 256, "tbl_bytes": 1782, "cmp_bytes": 1179051, "ovf_count": 2266, "ovf_bytes": 39508, "slack_bytes": 501275},
    {"entries": 512, "tbl_bytes": 3586, "cmp_bytes": 1148389, "ovf_count": 1862, "ovf_bytes": 32169, "slack_bytes": 530192},
    {"entries": 788, "tbl_bytes": 5499, "cmp_bytes": 1130218, "ovf_count": 1622, "ovf_bytes": 27987, "slack_bytes": 547314},
]

# Provably zero-ref (both 4-byte aligned and unaligned 32-bit ROM pointer scan) base-ROM gaps.
# NOTE: 0x04CF200..0x04CF8F0 sits immediately after a 7-entry pointer table @ 0x04CF1E0..0x04CF1FF
# and before a PCS3 string @ 0x04CF8F0; treat as last-resort slack only after DTE re-tuning.
FREE_SPACE_CANDIDATES: list[dict[str, int]] = [
    {
        "start": 0x04CF200,
        "end": 0x04CF8F0,
        "size": 0x04CF8F0 - 0x04CF200,
        "fill": 0x00,
    },
]
