# Pokémon Quetzal Alpha 9v1 — Naming Screen Fix, Eszett & Full Russian Localization Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the Naming Screen character-placement and background bug, expand the custom font from 585 to 587 glyphs with German Eszett (`ß`, `ẞ`), and localize all text and key UI graphics in Pokémon Quetzal Alpha 9v1 into canonical Poképedia Russian natively inside the 32 MB GBA ROM.

**Architecture:** Phase 1 repairs `ext_ns_print_buf` and caret alignment in Thumb C (`quetzal_ext.c` + `stubs.s`) and injects pixel-matched `ß`/`ẞ` glyphs into both 9px (`F9`) and 7px (`F1`) font tables on keyboard page `LAT3`. Phase 2 introduces transparent DTE + 3-prefix dictionary decompression (`0xF2`/`0xF3`/`0xF4` + unused 1-byte bigram slots) inside `RenderText` and `GetStringWidth`, extracts all fixed-stride tables and pointer/script strings from the English ROM into JSON shards, translates every shard using canonical Russian Poképedia terminology with automated control-code/width/size validation, localizes Naming Screen button tiles, and compiles everything into `Pokemon_Quetzal_RU.gba`.

**Architecture Diagram:**

```mermaid
graph TD
    subgraph "Source Inputs (Read-Only)"
        ZIP["Quetzal English Alpha 9v1.zip (32 MB)"]
        LUA["fonts_quetzal_extended.lua & hp_f1.lua (585 glyphs)"]
    end

    subgraph "Build Pipeline (Quetzal-RU-ROM)"
        EXT["tools/extract_rom_strings.py"]
        JSON["translations/*.json (tables, UI, battle, dex, scripts)"]
        DICT["tools/dte_codec.py (bigram + 0xF2/F3/F4 dict)"]
        GFX["tools/patch_ui_graphics.py (NS buttons & UI tiles)"]
        C["quetzal_ext.c + stubs.s + link.ld"]
        BUILD["build_quetzal_ru_rom.py (+ ß/ẞ = 587 glyphs)"]
        TEST["tests/test_rom_build.py"]
    end

    subgraph "Output"
        ROM["Pokemon_Quetzal_RU.gba (32 MB native)"]
    end

    ZIP --> EXT --> JSON
    JSON --> DICT --> BUILD
    LUA --> BUILD
    C --> BUILD
    GFX --> BUILD
    ZIP --> BUILD
    BUILD --> ROM --> TEST
```

**Tech Stack:** Python 3, Clang (`--target=thumbv4t-none-eabi -mcpu=arm7tdmi -mthumb -Os`), `ld.lld`, `llvm-objcopy`, `llvm-mc`, Lua 5.4, `pytest`, mGBA 0.11.0 (visual verification).

**Spec:** [2026-12-29-quetzal-ru-full-localization-design.md](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/docs/superpowers/specs/2026-12-29-quetzal-ru-full-localization-design.md)

## Global Constraints

- Original `/home/felgyle/Рабочий стол/Quetzal English Alpha 9v1.zip` is NEVER modified.
- Output ROM `Pokemon_Quetzal_RU.gba` MUST stay strictly `33,554,432` bytes (32 MB) with `ExtData` + hooks + repointed overflow pool strictly `<= 0x2000000`.
- Hook code section MUST fit within `link.ld` budget (`CODE_BASE`..`DATA_BASE`; expandable only by shifting `CODE_BASE`/`DATA_BASE` cleanly within trailing `0xFF` free space).
- `.sav` binary compatibility MUST be preserved: fixed-stride name tables (`gSpeciesNames`, `gMoveNames`, `gAbilityNames`, `gItems`, `gNatureNames`, `gTypeNames`) and Naming Screen input buffers use uncompressed native 1-byte Russian PCS3 (plus `0xF5`/`0xF6` for extended glyphs), NEVER DTE tokens.
- All Russian names follow canonical Russian Poképedia conventions (e.g., *Покебол, Пикачу, Мяут, Генгар, Камень эволюции*); never leave English untranslated in shipped text.
- Every translated string MUST preserve exact control-code sequence (`0xFC`, `0xFD`, `0xF8`, `0xF9`, and their parameter bytes) and fit within its original ROM byte slot (via DTE compression) or verified repoint pool.
- Zero runtime Lua overlays; everything runs natively in `Pokemon_Quetzal_RU.gba`.

## Review Focus

1. **Multi-window concurrent typewriter rendering with DTE:** Two active text windows printing simultaneously (e.g., battle HUD + battle message box, or dialog + choice box) must never corrupt each other's DTE expansion state (`sDte[32]` indexed by `windowId` and validated against `printer->currentChar`) — tested in Task 3.
2. **Naming Screen 2-byte glyph edge cases:** Typing `ß` or `ẞ` (2 bytes) at position 0, mixing 1-byte Russian + 2-byte `ß`/`ẞ`, deleting with B/BACK, and attempting to insert a 2-byte glyph when only 1 byte remains in the 7-byte trainer name buffer must never desync underscores, draw left of `▶`, or overflow `textBuffer` — tested in Task 1 & Task 2.
3. **Vanilla Emerald special byte collision with DTE tokens:** Existing ROM icons (`0x1B` `é` in any untouched string, `0x2D` `&`, `0x2E` `+`, `0x34` `Lv`, `0x35` `=`, `0x53`/`0x54` `PK`/`MN`, `0x79..0x7C` arrows, `0xEF` `▶`, `0xF0` `:`, `0xF5..0xFF` extended/control codes) must NEVER be reassigned as DTE tokens — tested in Task 3.
4. **Control-code & placeholder corruption during translation:** Losing or reordering a `0xFD` variable placeholder (`{PLAYER}`, `{STR_VAR_1}`, `{B_ATK_NAME}`), `0xFC` color/pause/wait command, or `0xF8`/`0xF9` button icon crashes or softlocks battle/event scripts — tested in Task 4, Task 6, Task 7, Task 8.
5. **Line-width overflow in 208px dialog boxes & narrow battle/summary windows:** Russian lines that exceed box pixel width silently clip off-screen or wrap into neighboring tiles — tested by exact `F4`/`F1` pixel-width audit in Task 6, Task 7, Task 8, and Task 9.

---

### Task 1: Fix Naming Screen Input Position, White Background, Text Color & 2-Byte Caret Alignment

**Files:**
- Modify: [quetzal_ext.c](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/quetzal_ext.c)
- Modify: [build_quetzal_ru_rom.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/build_quetzal_ru_rom.py)
- Create: `tests/test_phase1_naming_and_eszett.py`

**Interfaces:**
- Consumes: `sNamingScreen` (`0x0203BAE8`), `nameLeftOffset` at `*(u16 *)(ns + 0x1E16u)`, `NS_INPUT_WIN` at `ns + 0x1E13u`, `NS_TEXT_BUF` at `ns + 0x1800u`, `FillWindowPixelBuffer` (`0x08003D09u`), `AddTextPrinterParameterized3` (`0x0821A605u`), `NS_PrintUnderscores` (`0x08159FDDu`).
- Produces: Fixed `void ext_ns_print_buf(void)` and `u8 ext_ns_get_caret_pos(void)` (hooked at `0x15A0B0`), exported in compiled Thumb ELF and patched into `Pokemon_Quetzal_RU.gba`.

- [ ] **Step 1: Write failing structural & disassembly verification tests for the Naming Screen fix**

Create `tests/test_phase1_naming_and_eszett.py` verifying:
- `quetzal_ext.c` computes `x` from `*(const u16 *)(ns + 0x1E16u) - 64u` (no `int x = 0;`).
- `ext_ns_print_buf` fills `NS_INPUT_WIN` with `0x11u` (white) and uses `{1u, 2u, 3u}` text color (white bg, dark gray fg, light gray shadow).
- `ext_ns_get_caret_pos` is exported and hooked at `0x15A0B0`, counting visual glyphs (1 for 1-byte, 1 for 2-byte `0xF5`/`0xF6`) so underscores align cleanly without empty gaps while returning `0` on empty buffer and clamping to `maxChars - 1`.
- Compiled `Pokemon_Quetzal_RU.gba` contains trampoline hooks at `0x15A374` and `0x15A0B0`.

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_phase1_naming_and_eszett.py -k naming -v`
Expected: FAIL because `ext_ns_print_buf` still uses `x = 0`, `FillWindowPixelBuffer(win, 0x00u)`, `{0u, 2u, 3u}`, and `ext_ns_get_caret_pos` is not implemented or hooked.

- [ ] **Step 3: Fix `ext_ns_print_buf` and add `ext_ns_get_caret_pos` in [quetzal_ext.c](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/quetzal_ext.c)**

Implement in `quetzal_ext.c`:
- Macro `#define NS_NAME_LEFT_OFF(ns) (*(const u16 *)((ns) + 0x1E16u))`
- In `void ext_ns_print_buf(void)`:
  - `FillWindowPixelBuffer(win, 0x11u);` (matches original `0x0815A3A0: movs r1, #17`)
  - `static const u8 dark_col[3] = { 1u, 2u, 3u };` (white bg, dark gray fg, light shadow — matching `ТВОЁ ИМЯ?`)
  - `int x = (int)(NS_NAME_LEFT_OFF(ns) - 64u);` (matches original `0x0815A390..0x0815A398`)
  - For each glyph in `NS_TEXT_BUF(ns)`: decode 1-byte or 2-byte (`0xF5`/`0xF6`), compute `adv = ext_glyph_adv_f4(code)`, center narrow glyphs within their 8px underscore cell (`int pad = (adv <= 4u) ? 2 : ((adv <= 6u) ? 1 : 0);`), print at `(u8)(x + pad), 1u`, and advance `x += (adv > 8u) ? (int)adv : 8;`
  - Call `NS_PrintUnderscores()`, `CopyWindowToVram(win, 2u)`, `PutWindowTilemap(win)`, `ScheduleBgCopyTilemapToVram(3u)`.
- Add `u8 ext_ns_get_caret_pos(void)`:
  - Walk `NS_TEXT_BUF(ns)` up to `maxChars` counting visual glyphs (skipping 2 bytes on `0xF5`/`0xF6` pairs); if byte length reaches `maxChars`, return `maxChars - 1` (or visual count clamped to `maxChars - 1`), else return visual glyph count (`0` when empty).
- In [build_quetzal_ru_rom.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/build_quetzal_ru_rom.py): require symbol `"ext_ns_get_caret_pos"` and install `write_jump_hook(0x15A0B0, syms["ext_ns_get_caret_pos"], 12, "NS_GetCaretPos")` (verified 4-byte aligned, original function starts at `0x15A0B0` and is 78 bytes long).

- [ ] **Step 4: Rebuild ROM and verify tests pass**

Run: `python3 build_quetzal_ru_rom.py && pytest tests/test_phase1_naming_and_eszett.py -k naming -v`
Expected: Build exits 0 with zero compiler warnings and all naming tests PASS.

---

### Task 2: Add German Eszett (`ß` U+00DF & `ẞ` U+1E9E) to Expand 585 -> 587 Glyphs

**Files:**
- Create: `extra_glyphs.py` (clean pixel-art definitions for `ß` `0x00DF` and `ẞ` `0x1E9E` in both `F9` 9px and `F1` 7px metrics)
- Modify: [build_quetzal_ru_rom.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/build_quetzal_ru_rom.py)
- Modify: `tests/test_phase1_naming_and_eszett.py`

**Interfaces:**
- Consumes: `F9` and `F1` glyph dictionaries loaded from `LUA_F9` and `LUA_F1`.
- Produces: `EXTRA_F9_GLYPHS` and `EXTRA_F1_GLYPHS` merged into `F9`/`F1` -> 587 total `F9` glyphs (`434` extended 2-byte glyphs in `ExtHeader.num_f9`), with `ß` and `ẞ` placed on Latin Extended page `LAT3` (still 21 pages total).

- [ ] **Step 1: Write failing tests for Eszett glyphs in `tests/test_phase1_naming_and_eszett.py`**

Add tests asserting:
- `extra_glyphs.EXTRA_F9_GLYPHS` and `EXTRA_F1_GLYPHS` define `0x00DF` (`ß`) and `0x1E9E` (`ẞ`) with valid `adv` (4..8), `y0`, `w`, non-empty `fg_rows`, and 3-direction `sh` matching Quetzal's exact shadow rule `{(x+1,y), (x,y+1), (x+1,y+1)} - fg`.
- Built `Pokemon_Quetzal_RU.gba` has `ExtHeader.num_f9 == 434` (up from 432) and `ExtHeader.num_pages == 21`.
- Both `ß` and `ẞ` u16 glyph IDs appear on the `LAT3` keyboard page (page index 9, 0-based) and NOT on `СИМ`.
- Both `ß` and `ẞ` decode to non-empty 1bpp glyph records in `f9_blob` and `f1_blob`.

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_phase1_naming_and_eszett.py -k eszett -v`
Expected: FAIL (`ModuleNotFoundError: extra_glyphs` and `num_f9 == 432 != 434`).

- [ ] **Step 3: Create `extra_glyphs.py` and integrate into [build_quetzal_ru_rom.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/build_quetzal_ru_rom.py)**

Implement:
- `extra_glyphs.py`: crisp pixel-art bitmaps matching Quetzal's 9px (`F9`, cap height 9px `y=3..11`, lowercase/ascender `y=3..11` with descender `y=12` for `ß`, uppercase `ẞ` `y=3..11`, width 6px `adv=7`) and 7px (`F1`, `y=4..10`, width 5px `adv=6`), computing `fg_rows`, `fg`, and `sh` sets.
- In `build_quetzal_ru_rom.py`:
  - Merge `EXTRA_F9_GLYPHS` into `F9` and `EXTRA_F1_GLYPHS` into `F1` immediately after `load_lua_font`.
  - Update `gen_sym` exclusion and `lat_ext` predicate to include `0x1E00 <= cp <= 0x1EFF` so `ẞ` (`U+1E9E`) joins `ß` (`U+00DF`) on the `LAT` pages (`LAT3` goes from 21/32 -> 23/32 glyphs).

- [ ] **Step 4: Rebuild ROM and verify all Phase 1 tests pass**

Run: `python3 build_quetzal_ru_rom.py && pytest tests/test_phase1_naming_and_eszett.py -v`
Expected: Build prints `587/587 F9 glyphs`, `num_f9=434`, 21 pages, and ALL Phase 1 tests PASS.

---

### Task 3: Build In-ROM DTE + 3-Prefix Dictionary Compression Engine

**Files:**
- Create: `tools/dte_codec.py`
- Modify: [stubs.s](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/stubs.s)
- Modify: [quetzal_ext.c](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/quetzal_ext.c)
- Modify: [link.ld](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/link.ld)
- Modify: [build_quetzal_ru_rom.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/build_quetzal_ru_rom.py)
- Create: `tests/test_dte_codec.py`

**Interfaces:**
- Consumes: `CHAR_TO_U16`, `enc_bytes` from `build_quetzal_ru_rom.py`, and full Russian string corpus.
- Produces:
  - `tools/dte_codec.py`: `DTE_1BYTE_CODES` (verified collision-free unused PCS3 bytes), `DTE_PREFIXES = (0xF2, 0xF3, 0xF4)`, `build_dictionary(strings_bytes: list[bytes]) -> DteTable`, `compress_pcs3(raw: bytes, table: DteTable) -> bytes`, `decompress_pcs3(comp: bytes, table: DteTable) -> bytes`, `serialize_dte_table(table: DteTable) -> bytes`.
  - Thumb C functions in `quetzal_ext.c` called from `stubs.s`: `u32 ext_render_fetch_next(u8 *printer)` (handles `sDte[32]` per-window expansion + `0xF5`/`0xF6` extended glyphs) and `u32 ext_measure_dte_width(u32 token, u32 widthFn)` for `GetStringWidth` + `0xFD` loops.

- [ ] **Step 1: Inspect ROM for verified unused PCS3 bytes and verified unused 256-byte EWRAM region**

Run a read-only Python probe against `Pokemon_Quetzal_RU.gba` to:
1. Confirm zero occurrences of candidate `DTE_1BYTE_CODES` (`0x37..0x50` = 26 bytes, `0x01..0x1A` = 26 bytes, `0x1C..0x2A` = 15 bytes -> 67 single-byte bigram codes) and `0xF2`, `0xF3`, `0xF4` in any vanilla UI/control/icon sequence.
2. Verify an unused 256-byte EWRAM slot for `sDte[32]` (`struct { const u8 *orig_next; const u8 *dict_ptr; }` = 8 bytes * 32 windows = 256 bytes, e.g. checking BSS/EWRAM top `0x0203FE00..0x0203FEFF` has zero ROM references).

- [ ] **Step 2: Write failing tests in `tests/test_dte_codec.py`**

Test:
- Round-trip lossless `decompress_pcs3(compress_pcs3(raw, tbl), tbl) == raw` across Russian prose, strings with `0xFC` (with 0/1/2/3-byte args), `0xFD` placeholders, `0xF8`/`0xF9` icons, `0xF5`/`0xF6` extended glyphs (`ß`, `ẞ`), and `\n`/`\l`/`\p`.
- Zero DTE tokens ever collide with control codes (`0xF5..0xFF`), `0x1B` (`é`), `0x2D` (`&`), `0x2E` (`+`), `0x34` (`Lv`), `0x35` (`=`), `0x36` (`;`), `0x53`/`0x54` (`PK`/`MN`), `0x79..0x7C` arrows, `0xEF` (`▶`), `0xF0` (`:`), or any 1-byte Russian/Latin char.
- Compression achieves >= 35% byte savings on representative Russian Pokémon dialog corpus (so Russian compressed <= original English length on >= 95% of dialogs).
- Multi-window state machine simulation (Python model of `ext_render_fetch_next` with `sDte[32]`): interleaving two simultaneous windows printing DTE-compressed strings 1 char at a time AND restarting a window mid-token produces exact expected character streams.

- [ ] **Step 3: Run test to verify it fails**

Run: `pytest tests/test_dte_codec.py -v`
Expected: FAIL (`ModuleNotFoundError: tools.dte_codec`).

- [ ] **Step 4: Implement `tools/dte_codec.py`, Thumb hooks in [stubs.s](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/stubs.s) + [quetzal_ext.c](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/quetzal_ext.c), and serialize DTE table into `ExtHeader`**

- Implement `tools/dte_codec.py`: greedy iterative byte-pair / phrase frequency builder selecting up to 67 1-byte bigrams and up to 762 2-byte (`0xF2`/`0xF3`/`0xF4` + `0x01..0xFE`) Russian phrases (never crossing `0xFC`/`0xFD`/`0xF8`/`0xF9`/`0xF5`/`0xF6`/`0xFA..0xFF` boundaries).
- Extend `ExtHeader` in `quetzal_ext.c` and `build_quetzal_ru_rom.py` with `dte_offsets_addr` and `dte_blob_addr` (compact 0xFF-terminated uncompressed PCS3 entries).
- Update `hook_render_fetch`, `hook_width_loop`, and `hook_width_fd` in `stubs.s` + `quetzal_ext.c` to expand 1-byte bigram and `0xF2`/`0xF3`/`0xF4` tokens seamlessly with `sDte[32]` (`orig_next` validation for automatic reset).
- Update `link.ld` / `CODE_BASE` if compiled hook binary approaches `0x0D00` (giving safe headroom in trailing `0xFF`).

- [ ] **Step 5: Run tests and rebuild ROM to verify DTE engine compiles cleanly and passes all tests**

Run: `pytest tests/test_dte_codec.py -v && python3 build_quetzal_ru_rom.py`
Expected: All DTE tests PASS; ROM builds cleanly within 32 MB with zero warnings.

---

### Task 4: Build Complete ROM Text & Fixed-Table Extractor

**Files:**
- Create: `tools/extract_rom_strings.py`
- Create: `tests/test_extractor.py`
- Output directory: `translations/extracted/` (generated catalog JSON shards)

**Interfaces:**
- Consumes: untouched English ROM inside `/home/felgyle/Рабочий стол/Quetzal English Alpha 9v1.zip`.
- Produces:
  - `translations/extracted/tables.json`: exact ROM offsets, stride, max byte lengths, and English entries for `gSpeciesNames`, `gMoveNames`, `gAbilityNames`, `gItems` (names + description ptrs), `gTypeNames`, `gNatureNames`, `gRegionMapEntries` (map names), and trainer class/name tables.
  - `translations/extracted/strings_ui_battle.json`, `strings_descriptions.json`, `strings_pokedex.json`, `strings_scripts_01.json`..`strings_scripts_NN.json`: every 4-byte-aligned AND unaligned event-script (`msgbox`/`loadpointer`/`trainerbattle`/`braillemessage`/etc.) English PCS3 string with `{addr, orig_len, refs, raw_hex, text, ctrl_sig, category, max_line_px}`.
  - `tools/extract_rom_strings.py` exports `extract_ctrl_sig(raw_bytes: bytes) -> list[tuple]` used by build-time validator.

- [ ] **Step 1: Write failing tests in `tests/test_extractor.py`**

Test:
- `extract_ctrl_sig` accurately extracts ordered sequences of `0xFC` (with exact arg counts), `0xFD` (with var ID), `0xF8`/`0xF9` icons from raw PCS3 bytes.
- Running extractor against the English ROM finds all core tables (`Bulbasaur`, `Pikachu`, `Pound`, `Flamethrower`, `Stench`, `Overgrow`, `Master Ball`, `Hardy`, `NORMAL`, `FIRE`, `LITTLEROOT`) with verified uniform strides and non-overlapping ROM byte ranges.
- Extracted pointer/script strings include Mom's dialog (`0x043DCA0`), Start menu (`NEW GAME`, `CONTINUE`, `OPTION`), Battle menu (`FIGHT`, `BAG`, `RUN`), Region select (`CHOOSE REGION`), and > 20,000 total English strings with zero duplicate/overlapping addresses.

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_extractor.py -v`
Expected: FAIL (`ModuleNotFoundError: tools.extract_rom_strings`).

- [ ] **Step 3: Implement `tools/extract_rom_strings.py` and run extraction**

Implement:
- Fixed-stride table locators with exact start/count/stride verification (checking every entry is valid 0xFF-terminated PCS3 within stride).
- Full ROM pointer scanner (both 4-byte aligned pointers across the whole ROM AND unaligned pointers from event script opcodes / `loadpointer` / `trainerbattle` / `msgbox` / pointer tables) with strict PCS3 text validator (eliminating false positives in code/graphics/audio).
- Deduplication, address-range overlap resolution, category classification (`ui_battle`, `descriptions`, `pokedex`, `scripts`), and sharded JSON export under `translations/extracted/`.

- [ ] **Step 4: Run extraction and verify all extractor tests pass**

Run: `python3 tools/extract_rom_strings.py && pytest tests/test_extractor.py -v`
Expected: Prints exact counts for every table and string category; all extractor tests PASS.

---

### Task 5: Canonical Russian Poképedia Glossary & All Core Fixed-Stride Tables

**Files:**
- Create: `translations/glossary_ru.json` (canonical Russian Poképedia mapping for types, stats, statuses, regions, key terms)
- Create: `translations/tables_ru.json` (all Pokémon species, moves, abilities, items, types, natures, trainer classes, map/location names)
- Create: `tools/validate_translations.py`
- Create: `tests/test_translations_tables.py`

**Interfaces:**
- Consumes: `translations/extracted/tables.json`, `CHAR_TO_U16` (1-byte PCS3 Russian).
- Produces: Complete validated `translations/tables_ru.json` + reusable `validate_entry(orig, ru_text, max_bytes, allow_dte, max_line_px)` in `tools/validate_translations.py`.

- [ ] **Step 1: Write failing validator & coverage tests in `tests/test_translations_tables.py`**

Test:
- Every entry in `translations/extracted/tables.json` has a non-empty Russian translation in `translations/tables_ru.json`.
- Canonical spot checks match user's Poképedia examples: `Pikachu -> Пикачу`, `Meowth -> Мяут`, `Gengar -> Генгар`, `Poké Ball -> Покебол`, evolution stones (`Камень огня` / `Камень воды` / `Камень грома` / `Камень листа` / `Лунный камень` / `Солнечный камень` etc.).
- Every fixed-stride table entry encodes as **uncompressed 1-byte Russian PCS3** (no DTE tokens, no 2-byte glyphs unless explicitly needed) with `len(encoded) <= stride` (including `0xFF` terminator).
- Zero remaining Latin A-Z/a-z words in translated table entries (except deliberate symbols like `TM01` -> `ТМ01`, `HM01` -> `СМ01`, `HP` -> `ОЗ` / `PP` -> `ОП`).

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_translations_tables.py -v`
Expected: FAIL (`FileNotFoundError: translations/tables_ru.json`).

- [ ] **Step 3: Build `tools/validate_translations.py`, verify uncertain Pokémon/move/item/ability names against Russian Poképedia, and generate `translations/glossary_ru.json` + `translations/tables_ru.json`**

- Use `search_web` against Russian Poképedia (`pokemon.fandom.com/ru`, `pokepedia.ru`, `bulbapedia`/official Russian Pokémon localization lists) for canonical Gen 1–9 Russian Pokémon names, abilities, moves, items, natures, types, and Hoenn/Kanto/Johto/Sinnoh/etc. locations.
- Apply careful Russian abbreviations only where a fixed byte stride requires it (e.g., 12-byte species limit or 12–16-byte move/ability/item limit), keeping every name clear and idiomatic.

- [ ] **Step 4: Wire `tables_ru.json` into [build_quetzal_ru_rom.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/build_quetzal_ru_rom.py), rebuild ROM, and verify all tests pass**

Run: `pytest tests/test_translations_tables.py -v && python3 build_quetzal_ru_rom.py`
Expected: 100% table coverage, 0 stride overflows, 0 encoding errors, ROM builds cleanly.

---

### Task 6: Translate All UI, Menus, Options, Party/Bag/PC/Summary & Battle System Messages

**Files:**
- Create: `translations/strings_ui_battle_ru.json`
- Modify: [build_quetzal_ru_rom.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/build_quetzal_ru_rom.py)
- Create: `tests/test_translations_ui_battle.py`

**Interfaces:**
- Consumes: `translations/extracted/strings_ui_battle.json`, `translations/glossary_ru.json`, `tools/dte_codec.py`, `tools/validate_translations.py`.
- Produces: Complete validated `translations/strings_ui_battle_ru.json` integrated into `build_quetzal_ru_rom.py` (replacing the ad-hoc hardcoded list at the bottom of `build_quetzal_ru_rom.py`).

- [ ] **Step 1: Write failing tests in `tests/test_translations_ui_battle.py`**

Test:
- 100% coverage of all extracted `ui_battle` string addresses.
- Exact `ctrl_sig` match (`0xFC`/`0xFD`/`0xF8`/`0xF9`) for every string.
- Every line pixel width (`F4` / `F1` width table) fits its window budget (`max_line_px`).
- All strings fit in-place via DTE compression or within the verified repoint pool (`FREE_END` never exceeded).

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_translations_ui_battle.py -v`
Expected: FAIL (`FileNotFoundError`).

- [ ] **Step 3: Translate all `strings_ui_battle.json` entries into `translations/strings_ui_battle_ru.json` using `glossary_ru.json`**

Ensure consistent terminology across Start menu, Quetzal custom options (difficulty, shiny rate, randomizer, follower, multiplayer, region select), Battle messages, Bag, Party, PC Storage, Pokédex UI, Summary screen, Moves/TM screens, Contests, PokéNav, and Naming Screen labels.

- [ ] **Step 4: Integrate into [build_quetzal_ru_rom.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/build_quetzal_ru_rom.py), rebuild ROM, and verify tests pass**

Run: `pytest tests/test_translations_ui_battle.py -v && python3 build_quetzal_ru_rom.py`
Expected: 100% pass, zero overflows, zero control-code mismatches.

---

### Task 7: Translate All Move, Ability, Item Descriptions & All Pokédex Entries

**Files:**
- Create: `translations/strings_descriptions_ru.json`
- Create: `translations/strings_pokedex_ru.json`
- Modify: [build_quetzal_ru_rom.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/build_quetzal_ru_rom.py)
- Create: `tests/test_translations_dex_desc.py`

**Interfaces:**
- Consumes: `translations/extracted/strings_descriptions.json`, `translations/extracted/strings_pokedex.json`, `translations/glossary_ru.json`, `tools/dte_codec.py`, `tools/validate_translations.py`.
- Produces: Validated `translations/strings_descriptions_ru.json` and `translations/strings_pokedex_ru.json`, cleanly line-wrapped to exact GBA description box widths (e.g., 2–3 lines for move/item/ability descriptions, 4 lines for Pokédex entries).

- [ ] **Step 1: Write failing tests in `tests/test_translations_dex_desc.py`**

Test:
- 100% coverage of all extracted descriptions and Pokédex entries.
- Exact `ctrl_sig` preservation, line-count limits (e.g. `<= 4` lines for Pokédex, `<= 3` lines for item/move descriptions), and exact pixel-width check per line.
- DTE-compressed sizes fit in-place or within free pool.

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_translations_dex_desc.py -v`
Expected: FAIL.

- [ ] **Step 3: Translate all descriptions and Pokédex entries with automated pixel-aware line wrapping**

Translate in parallel shards (matching `glossary_ru.json` terms), auto-wrapping each Russian description to the exact pixel width & line count of its original English box using the ROM's `F4`/`F1` width tables.

- [ ] **Step 4: Integrate into [build_quetzal_ru_rom.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/build_quetzal_ru_rom.py), rebuild ROM, and verify tests pass**

Run: `pytest tests/test_translations_dex_desc.py -v && python3 build_quetzal_ru_rom.py`
Expected: 100% pass, zero overflows, zero line-wrap violations.

---

### Task 8: Translate All Story, NPC Dialogs, Trainer Battle Texts & Quetzal Event Scripts

**Files:**
- Create: `translations/strings_scripts_01_ru.json` .. `translations/strings_scripts_NN_ru.json`
- Modify: [build_quetzal_ru_rom.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/build_quetzal_ru_rom.py)
- Create: `tests/test_translations_scripts.py`

**Interfaces:**
- Consumes: `translations/extracted/strings_scripts_*.json`, `translations/glossary_ru.json`, `tools/dte_codec.py`, `tools/validate_translations.py`.
- Produces: Complete Russian translation of every event script dialog, sign, trainer intro/defeat/rematch text, Gym Leader/Elite Four/Champion/Rival/Professor dialog, and Quetzal custom NPC/feature dialog.

- [ ] **Step 1: Write failing tests in `tests/test_translations_scripts.py`**

Test:
- 100% coverage of all extracted script shards.
- Exact `ctrl_sig` preservation (`0xFC`/`0xFD`/`0xF8`/`0xF9`).
- Every dialog line fits within 208px (`F4` width table) and uses proper `\n` / `\l` / `\p` pagination (max 2 visible lines per dialog page before `\l`/`\p`).
- DTE-compressed output fits in-place or within the remaining repoint pool (`cur <= FREE_END`).

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_translations_scripts.py -v`
Expected: FAIL.

- [ ] **Step 3: Translate all script shards in parallel using `glossary_ru.json` + automated 208px dialog line-wrapper**

Translate all extracted script shards cleanly in natural Russian (consistent character voices, proper gender/case agreement around `{PLAYER}` / `{RIVAL}` where possible, exact pagination `\n`/`\l`/`\p`).

- [ ] **Step 4: Integrate all script shards into [build_quetzal_ru_rom.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/build_quetzal_ru_rom.py), rebuild ROM, and verify tests pass**

Run: `pytest tests/test_translations_scripts.py -v && python3 build_quetzal_ru_rom.py`
Expected: 100% pass, ROM builds cleanly within 32 MB with verified free space remaining.

---

### Task 9: Localize Naming Screen & Key UI Tile Graphics + Full End-to-End Verification

**Files:**
- Create: `tools/patch_ui_graphics.py`
- Modify: [build_quetzal_ru_rom.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/build_quetzal_ru_rom.py)
- Create: `tests/test_e2e_rom_audit.py`

**Interfaces:**
- Consumes: LZ77-compressed / uncompressed 4bpp GBA tile sheets in ROM (Naming Screen right-side button sprites `UPPER`/`lower`/`OTHERS`/`BACK`/`OK`/`SELECT`/`START` and any other verified English UI button/type graphic tiles).
- Produces: Russian 4bpp pixel-art tile patches (recompressed LZ77 `<= orig_lz_len` in-place or cleanly repointed) + full ROM integrity & residual-English audit suite.

- [ ] **Step 1: Locate exact ROM offsets & compression formats of Naming Screen buttons (`UPPER`/`lower`/`BACK`/`OK`/`SELECT`/`START`) and Type badge sprites**

Run read-only ROM inspection script to dump the exact LZ77/raw offsets, palettes, and tile sizes of the Naming Screen right-side buttons and Battle/Summary Type icons.

- [ ] **Step 2: Write failing tests in `tests/test_e2e_rom_audit.py`**

Test:
- Output `Pokemon_Quetzal_RU.gba` is exactly `33,554,432` bytes and passes GBA header checksum (`0xBD`).
- All Naming Screen button graphics patch cleanly without exceeding their LZ77/raw slot bounds.
- Full-ROM residual-English audit reports 0 untranslated strings across all extracted tables and pointer/script catalogs.
- All Phase 1 + Phase 2 test suites (`tests/test_*.py`) pass together.

- [ ] **Step 3: Implement `tools/patch_ui_graphics.py` and integrate into [build_quetzal_ru_rom.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/build_quetzal_ru_rom.py)**

Draw crisp Russian pixel-art labels on the exact original button sprites (e.g., `АБВГ`/`абвг`/`123+`, `СТЕР`/`НАЗАД`, `ОК`, `ВЫБОР`, `СТАРТ` and localized Type badges if cleanly fitting), LZ77-compress and patch in-place.

- [ ] **Step 4: Run complete test suite + ROM build + mGBA visual check**

Run: `python3 build_quetzal_ru_rom.py && pytest tests/ -v`
Verify:
- Exit code 0, all tests PASS.
- Report exact free-space budget, total strings translated, total glyphs (587), and visual verification instructions/screenshots for mGBA (Naming Screen input alignment, white background, `ß`/`ẞ` on `LAT3`, Russian buttons, Start menu, Region select, Mom's dialog, Battle, Pokédex, Bag/Summary).
