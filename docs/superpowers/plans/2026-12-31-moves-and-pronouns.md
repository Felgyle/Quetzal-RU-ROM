# Poképedia Moves Overhaul & 4-Pronoun System Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Align all 901 move names and 1,656 move descriptions with Russian Poképedia standards, and add a 4-pronoun player system (`♂ / ♀ / ⚥ / 🜬`) with colored glyphs, character-creation picker, 4-mode Russian declension, and Pokédex `РАЗМ` integration.

**Architecture:** The work splits into two clean tracks: (1) a deterministic Python audit & update pass over `gMoveNames` and `strings_descriptions_ru.json` move clusters with automated validation tests, and (2) an extension to the native font/keyboard (`extra_glyphs.py`, `build_quetzal_ru_rom.py`), Birch/dialog palettes (`0x04E3A9C`, `0x12C21BC`), Thumb C declension/Birch/Pokédex hooks (`quetzal_declension.c`, `quetzal_ext.c`, `stubs.s`), backed by `SaveBlock2 + 0x0E` for full `.sav` compatibility.

**Architecture Diagram:**

```mermaid
graph TD
    subgraph "Track 1: Poképedia Moves"
        M1[translations/tables_ru.json<br/>901 gMoveNames] --> B[build_quetzal_ru_rom.py]
        M2[translations/strings_descriptions_ru.json<br/>1,656 move descriptions] --> B
    end
    subgraph "Track 2: 4-Pronoun System"
        G[extra_glyphs.py<br/>⚥ U+26A5, 🜬 U+1F72C] --> B
        P[Birch & Dialog Palettes<br/>slots 8..15: blue/pink/purple/gray] --> B
        BR[Birch Intro Hook 0x02E1E0<br/>ext_birch_pronoun_task] --> SB2[(SaveBlock2 + 0x0E<br/>0=def,1=♂,2=♀,3=⚥,4=🜬)]
        SB2 --> DECL[quetzal_declension.c<br/>ru_decline_case_with_mode]
        DECL --> EXP[ext_str_expand & Battle]
        DECL --> DEX[Pokédex РАЗМ Hook<br/>0x0287A80 & 0x011C296]
    end
    B --> ROM[Pokemon_Quetzal_RU.gba]
```

**Tech Stack:** Python 3, Clang (`thumbv4t-none-eabi`), LLD, `unittest`, GBA PCS3/DTE codec.

**Spec:** [2026-12-31-moves-and-pronouns-design.md](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/docs/superpowers/specs/2026-12-31-moves-and-pronouns-design.md)

## Global Constraints
- `gMoveNames` entries must fit in `<= 16` 1-byte PCS3 characters (`+ 0xFF <= 17 B`).
- `SaveBlock2 + 0x0E` must remain `0` on legacy saves and gracefully fall back to `SaveBlock2->playerGender` (`0 -> ♂`, `1 -> ♀`).
- `SaveBlock2->playerGender` (`+0x08`) stays strictly `0` or `1` so overworld sprites, rival, and scripts remain intact.
- Hook binary @ `0x1FF5300` must fit inside `CODE_BUDGET = 0x3D00` (`15,616 B`); ROM build must finish with `overflow = 0`.
- Never modify `Quetzal English Alpha 9v1.zip`, `Pokemon_Quetzal_RU.sav`, or `2026-12-30 00-50-45.mp4`.

## Review Focus
- Legacy `.sav` files where `SaveBlock2[0x0E] == 0` must resolve `♂` when `playerGender == 0` and `♀` when `playerGender == 1` (pinned in Task 3).
- Consonant-ending names under `♀` (`Бурмалд`, `Лиф`, `Дон`) must stay indeclinable while `-а/-я` names (`Анна`, `Саша`) and `-ь` names (`Адель`) decline cleanly (pinned in Task 3).
- Any name under `🜬` (`Бурмалд`, `Анна`, `Саша`, `Адель`) must stay strictly unchanged in all 5 cases (pinned in Task 3).
- Long Pokédex `РАЗМ` banners (long species + 7-char player name) must stay within `240 px` without clipping (pinned in Task 4).
- Move descriptions must have zero leftover English terms (`Substitute`), zero broken agreement (`применять одного и того же приёма`), and zero orphan 1-word line wraps (pinned in Task 1).

---

### Task 1: Audit & Align All 901 Move Names and 1,656 Move Descriptions with Poképedia

**Files:**
- Modify: `translations/tables_ru.json` (`gMoveNames`)
- Modify: `translations/strings_descriptions_ru.json` (move description cluster `0x12CF021..0x12EBEEC`)
- Modify: `tools/apply_translations.py` (canonical move & description cleanup rules)
- Create: `tests/test_moves_pokepedia.py`

**Interfaces:**
- Consumes: `tools/validate_translations.py` (`encode_pcs3_1byte`, `encode_pcs3_with_ctrl`)
- Produces: Poképedia-verified `gMoveNames` (901 entries, all `<= 16` 1-byte PCS3 chars) and cleaned move descriptions (`0x12CF021..0x12EBEEC`) with consistent terminology and clean wrapping.

- [ ] **Step 1: Write failing audit tests in `tests/test_moves_pokepedia.py`**
  - Assert canonical Poképedia move names for audited moves (fixing any mistranslations/inconsistencies found in `gMoveNames`), every move `<= 16` PCS3 1-byte chars, zero raw English words (`Substitute`, `Protect`, etc.) in move descriptions, fixed `0x12DEF3E` (*«Мучает цель, запрещая применять\nодин и тот же приём дважды подряд,\nпока она остаётся в бою.»*), unified terminology (`Приманка`/`Заменитель`, `испуг` instead of `вздрагивание`, no robotic `Пользователь`), and clean line-wrap balance (no trailing orphan preposition/conjunction like `одного и\nтого же` or `не\nможет`).
- [ ] **Step 2: Run test to verify failures**
  - Run: `python3 -m unittest tests/test_moves_pokepedia.py`
  - Expected: FAIL on current inconsistent move names & buggy descriptions.
- [ ] **Step 3: Audit all 901 `gMoveNames` & all 1,656 move descriptions against Poképedia**
  - Cross-check all 901 English move names against Poképedia Russian canon, fix all inaccurate/inconsistent move names in `translations/tables_ru.json` (`<= 16` chars each).
  - Clean all 1,656 move descriptions in `translations/strings_descriptions_ru.json`: fix grammar, unify terminology (`Заменитель`, `испуг`, `покемон/атакующий`), re-wrap lines cleanly for 2-line battle/Pokédex and 3-line Summary boxes (eliminating orphan wraps like `одного и\n`).
- [ ] **Step 4: Run test to verify pass**
  - Run: `python3 -m unittest tests/test_moves_pokepedia.py tests/test_translations_tables.py`
  - Expected: PASS (0 failures).
- [ ] **Step 5: Commit**
  - `git add translations/tables_ru.json translations/strings_descriptions_ru.json tools/apply_translations.py tests/test_moves_pokepedia.py && git commit -m "Align all 901 move names and 1,656 move descriptions with Poképedia"`

---

### Task 2: Add `⚥` & `🜬` Font Glyphs, Keyboard Layout, and Color Palette Slots

**Files:**
- Modify: `extra_glyphs.py` (`0x26A5` `⚥`, `0x1F72C` `🜬` in `EXTRA_F9_GLYPHS` and `EXTRA_F1_GLYPHS`)
- Modify: `build_quetzal_ru_rom.py` (put `♂♀⚥🜬` on keyboard Page 3 `123+Ё`; patch palette slots `10..15` in Birch `0x04E3A9C` and standard dialog `0x12C21BC`)
- Modify: `tools/validate_translations.py` (allow `⚥` and `🜬` in `encode_pcs3_with_ctrl` via extended 2-byte codes or dynamic EXT map)
- Modify: `tests/test_ui_graphics.py` (verify `⚥`/`🜬` glyph bitmaps & Birch/dialog RGB555 palette slots `10..15`)

**Interfaces:**
- Produces:
  - `EXTRA_F9_GLYPHS[0x26A5]`, `EXTRA_F9_GLYPHS[0x1F72C]`, `EXTRA_F1_GLYPHS[0x26A5]`, `EXTRA_F1_GLYPHS[0x1F72C]`
  - Keyboard Page 3 (`123+Ё`) containing `♂♀⚥🜬`
  - Palette slots in `0x04E3A9C` & `0x12C21BC`: `8/9` blue (`♂`), `10/11` pink (`♀`), `12/13` purple (`⚥`), `14/15` gray (`🜬`)
  - `ExtHeader` exposes `u16 glyph_id_intersex` (`⚥`) and `u16 glyph_id_nonbinary` (`🜬`) or fixed known 2-byte codes for C Birch menu strings.

- [ ] **Step 1: Write failing tests in `tests/test_ui_graphics.py`**
  - Assert `0x26A5` (`⚥`) and `0x1F72C` (`🜬`) exist in `EXTRA_F9_GLYPHS` and `EXTRA_F1_GLYPHS` with valid advances (`<= 9`), non-empty foreground pixels, and exact 3-direction shadow.
- [ ] **Step 2: Run test to verify it fails**
  - Run: `python3 -m unittest tests/test_ui_graphics.py`
  - Expected: FAIL (`KeyError: 0x26a5`).
- [ ] **Step 3: Implement `⚥` & `🜬` glyphs, keyboard update, and palette patching**
  - Draw crisp 1px-stroke pixel-art bitmaps for `⚥` (`U+26A5`) and `🜬` (`U+1F72C`) in `extra_glyphs.py` (both 9px F9 and 7px F1).
  - Place `♂♀⚥🜬` consecutively on Page 3 (`123+Ё`) in `build_quetzal_ru_rom.py` (moving `‘’` cleanly to `СИМ` so all 588 F9 glyphs remain covered).
  - Patch RGB555 slots `10..15` in `0x04E3A9C` (Birch) and `0x12C21BC` (standard dialog/menu) with pink (`10/11`), purple (`12/13`), and gray (`14/15`).
  - Export the exact 2-byte `0xF5/0xF6` codes for `⚥` and `🜬` into `ExtHeader` (or a generated header/helper) and allow them in `tools/validate_translations.py`.
- [ ] **Step 4: Run test to verify pass**
  - Run: `python3 -m unittest tests/test_ui_graphics.py`
  - Expected: PASS.
- [ ] **Step 5: Commit**
  - `git add extra_glyphs.py build_quetzal_ru_rom.py tools/validate_translations.py tests/test_ui_graphics.py && git commit -m "Add ⚥ and 🜬 glyphs, keyboard keys, and pronoun text palette colors"`

---

### Task 3: 4-Mode Declension Engine & `SaveBlock2 + 0x0E` Pronoun Resolution

**Files:**
- Modify: `quetzal_declension.h` (`RU_PRONOUN_*`, `RU_DECL_MODE_*`, `ru_decline_case_with_mode`, `RU_TAG_GENDER_4`)
- Modify: `quetzal_declension.c` (`ru_decline_case_with_mode` implementing `DEFAULT`, `FEM`, `INDECL`)
- Modify: `quetzal_ext.c` (`ext_get_player_pronoun`, player declension mode in `str_expand_case` & `battle_expand_case`, 4-branch `RU_TAG_GENDER_4` support)
- Modify: `tests/test_declension_c.py` (unit tests compiled with host gcc/clang covering all 4 pronoun modes, legacy `.sav` fallback, and edge-case names)

**Interfaces:**
- Consumes: `SaveBlock2 + 0x0E` (`SAVEBLOCK2_PRONOUN_OFF = 0x0Eu`) and `SaveBlock2 + 0x08` (`SAVEBLOCK2_GENDER_OFF = 0x08u`)
- Produces:
  - `u32 ru_decline_case_with_mode(const u8 *src, u32 src_len, u8 case_id, u8 decl_mode, u8 *dst, u32 dst_cap)`
  - `u8 ext_get_player_pronoun(void)` returning `0=♂, 1=♀, 2=⚥, 3=🜬`
  - `u8 ext_player_decl_mode(void)` returning `RU_DECL_MODE_DEFAULT` (`♂`/`⚥`), `RU_DECL_MODE_FEM` (`♀`), or `RU_DECL_MODE_INDECL` (`🜬`)

- [ ] **Step 1: Write failing host-compiled C tests in `tests/test_declension_c.py`**
  - Test `Бурмалд`, `Анна`, `Саша`, `Адель`, `Лиф`, `Риолу` across `RU_DECL_MODE_DEFAULT`, `RU_DECL_MODE_FEM`, `RU_DECL_MODE_INDECL` in GEN/DAT/ACC/INS/PRE.
  - Test `ext_get_player_pronoun()` for `sb2[0x0E] = 0..4` with `playerGender = 0` and `1` (verifying legacy fallback!).
  - Test `ext_str_expand` with `{CASE:ins}{FD:01}` across all 4 pronoun settings.
- [ ] **Step 2: Run test to verify it fails**
  - Run: `python3 -m unittest tests/test_declension_c.py`
  - Expected: FAIL (missing `ru_decline_case_with_mode` / `ext_get_player_pronoun`).
- [ ] **Step 3: Implement 4-mode declension & `SaveBlock2 + 0x0E` pronoun lookup**
  - Add `ru_decline_case_with_mode` in `quetzal_declension.c` (`ru_decline_case` delegates with `RU_DECL_MODE_DEFAULT`):
    - `RU_DECL_MODE_INDECL`: returns original bytes verbatim in all cases.
    - `RU_DECL_MODE_FEM`: hard consonants & `-й` stay unchanged; `-ь` uses feminine 3rd declension (`-и / -ью`); `-а/-я` uses 1st declension.
  - Wire `ext_get_player_pronoun()` & `ext_player_decl_mode()` into `str_expand_case` (`pid == 0x01`), `battle_expand_case` (`pid == 0x23`), and `emit_gender_tag`.
- [ ] **Step 4: Run test to verify pass**
  - Run: `python3 -m unittest tests/test_declension_c.py`
  - Expected: PASS.
- [ ] **Step 5: Commit**
  - `git add quetzal_declension.h quetzal_declension.c quetzal_ext.c tests/test_declension_c.py && git commit -m "Add 4-mode Russian declension and SaveBlock2 pronoun storage"`

---

### Task 4: Birch Character Creation Pronoun Menu & Pokédex `РАЗМ` Hook + ROM Build & Release

**Files:**
- Modify: `quetzal_ext.c` (`ext_birch_open_pronoun_menu`, `ext_birch_pronoun_task`, `ext_pokedex_size_format_q`, `ext_pokedex_size_format_v`)
- Modify: `stubs.s` (Thumb trampolines for Birch gender confirm & Pokédex `РАЗМ` `StringAppend`)
- Modify: `build_quetzal_ru_rom.py` (install Birch & Pokédex `РАЗМ` hooks)
- Modify: `tools/rom_anchors.py` (document verified Birch & Pokédex `РАЗМ` hook addresses)
- Modify: `tests/test_e2e_rom_audit.py` (verify Birch/dialog palettes, `⚥`/`🜬` in built ROM keyboard, hooks installed, `overflow == 0`)

**Interfaces:**
- Consumes: `ext_get_player_pronoun`, `ext_player_decl_mode`, `ru_decline_case_with_mode` from Task 3; `⚥`/`🜬` codes & palette slots `10..15` from Task 2.
- Produces: Built `Pokemon_Quetzal_RU.gba` with interactive Birch 4-pronoun selector and dynamic Pokédex `РАЗМ` banner `"Рост <Покемона> по сравнению с <Игроком>"`.

- [ ] **Step 1: Write failing E2E assertions in `tests/test_e2e_rom_audit.py` & host test for Pokédex `РАЗМ` formatting**
  - Assert `ext_pokedex_size_format_buf(species_name, player_name, pronoun, out, cap)` formats:
    - `♂`: `"Рост Пупса по сравнению с Бурмалдом"`
    - `♀`: `"Рост Пупса по сравнению с Бурмалд"` / `"Рост Пупса по сравнению с Анной"`
    - `⚥`: `"Рост Пупса по сравнению с Бурмалдом"`
    - `🜬`: `"Рост Пупса по сравнению с Бурмалд"` / `"Рост Пупса по сравнению с Анна"`
    - Long species + 7-char player name stays `<= 232 px` using compact fallback if needed.
  - Assert built ROM has patched palette slots `10..15` in `0x04E3A9C` and `0x12C21BC`, and installed Birch + Pokédex `РАЗМ` hooks.
- [ ] **Step 2: Run test to verify failure**
  - Run: `python3 -m unittest tests/test_declension_c.py`
  - Expected: FAIL (`ext_pokedex_size_format_buf` undefined).
- [ ] **Step 3: Implement Birch pronoun picker & Pokédex `РАЗМ` hook, rebuild ROM**
  - Implement `ext_birch_open_pronoun_menu` + `ext_birch_pronoun_task` in `quetzal_ext.c` (using Birch's window 3 / `PrintMenuTable` with colored `♂ Он/его`, `♀ Она/её`, `⚥ Они/их`, `🜬 Именное`; pre-selecting `♂` for boy / `♀` for girl; writing `SaveBlock2[0x0E] = sel + 1`; proceeding to `0x0802E291` / `0x0802E4ED` on `A`, returning to `0x0802E181` on `B`).
  - Implement `ext_pokedex_size_format_buf` + `ext_pokedex_size_format_q` (`0x0287A80`) + `ext_pokedex_size_format_v` (`0x011C296`).
  - Add clean Thumb trampolines in `stubs.s` and wire them in `build_quetzal_ru_rom.py`.
  - Rebuild `Pokemon_Quetzal_RU.gba` and verify `CODE_BUDGET` & `overflow = 0`.
- [ ] **Step 4: Run full test suite & headless mGBA smoke check of Birch pronoun menu**
  - Run: `python3 build_quetzal_ru_rom.py && python3 -W error::ResourceWarning -m unittest discover -s tests`
  - Expected: ALL tests PASS (`OK`), `overflow = 0`, clean Birch menu rendering.
- [ ] **Step 5: Commit, push `main`, and update GitHub Release `Beta 0.1`**
  - Commit all changes, push `origin main`, update tag `v0.1-beta`, upload `Pokemon_Quetzal_RU.gba` (`--clobber`).
