# Pokémon Quetzal Alpha 9v1 — Russian Declension, Layout, Graphics & Translation Audit Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild `Pokemon_Quetzal_RU.gba` with a freestanding Thumb C multi-word Russian `GEN` declension and biological-sex battle gender engine (replacing `'s`), fix all menu/button overlaps and dialog clippings, fix Naming Screen prompt & page-flip bugs, localize baked-in UI graphics (`UPPER`/`lower`/`others`, DexNav, Starter Select type badges), translate Quetzal's second trainer table (`0x199xxxx`), clean all Pokédex/script/UI translation defects with unified casing (`Оук`, `Назлок`, `Блю`, `Мэй`, `Бой`, `Опыт`/`ОД`, `Сияющий`), and keep all 587 glyphs / 21 keyboard pages inside the 32 MB ROM ceiling.

**Architecture:** A compact freestanding C module (`quetzal_declension.c`, compiled for both host unit testing and Thumb v4T) performs Russian `GEN` multi-word inflection and gender-branch selection on expanded plain PCS3 bytes inside `StringExpandPlaceholders` / battle placeholder expansion hooks wired in `quetzal_ext.c` and `stubs.s`. Verified ROM offsets and layout anchors live in one tested Python module (`tools/rom_anchors.py`), consumed by `tools/patch_ui_graphics.py`, `tools/apply_translations.py`, `build_quetzal_ru_rom.py`, and `tests/test_e2e_rom_audit.py` so every byte patch, pixel width limit, and DTE/space-reclamation check is reproducible and enforced.

**Architecture Diagram:**

```mermaid
graph TD
    A["tools/rom_anchors.py (Task 1)"] --> B["quetzal_ext.c + stubs.s (Task 3)"]
    A --> E["tools/patch_ui_graphics.py (Task 5)"]
    A --> F["tools/apply_translations.py + shards (Task 6)"]
    C["quetzal_declension.h/.c (Task 2)"] --> B
    C --> T2["tests/test_declension_c.py (Host Clang)"]
    D["tables_ru.json + 2nd trainer table (Task 4)"] --> F
    F --> G["build_quetzal_ru_rom.py (DTE + Slack + 587 Glyphs)"]
    B --> G
    E --> G
    G --> H["Pokemon_Quetzal_RU.gba"]
    H --> I["tests/test_e2e_rom_audit.py + mGBA check (Task 7)"]
```

**Tech Stack:** Python 3, Clang (`thumbv4t-none-eabi` + host), `ld.lld`, `llvm-objcopy`, `llvm-mc`, Lua, `unittest`, mGBA 0.11.0.

**Spec:** [2026-12-30-quetzal-ru-declension-and-bugfix-design.md](file:///home/felgyle/Рабочий стол/Quetzal-RU-ROM/docs/superpowers/specs/2026-12-30-quetzal-ru-declension-and-bugfix-design.md)

## Global Constraints

- Never modify `/home/felgyle/Рабочий стол/Quetzal English Alpha 9v1.zip`.
- Strictly preserve all **587 glyphs** (`433` extended `0xF5`/`0xF6` glyphs) and all **21 Naming Screen keyboard pages** — never trim Hiragana, Katakana, Hangul, Greek, Roman numerals, or Latin Extended.
- ROM size must stay exactly `33,554,432` bytes (`0x02000000`) with positive headroom inside 32 MB and valid GBA header checksum at `0xBD`.
- Preserve `.sav` compatibility for trainer names, Pokémon nicknames, and box names (no mutation of stored fixed-stride name bytes; declension runs at render/expansion time only).
- No external runtime overlays (everything runs natively inside `Pokemon_Quetzal_RU.gba`).
- Inline case tags are scoped strictly to the **originally possessive `'s`/`’s` templates** (~355–391 occurrences) plus disabling `0x126454D` (`’s`) and replacing the `141` `(а)`/`(о)`/`(ы)` gender-hedge strings; do **not** speculatively rewrite non-possessive `{FD:xx}` strings into 5 cases.
- Biological sex agreement for Pokémon in battle (`gBattleMons`/party structs) + player/trainer gender; fallback = **masculine** when genderless or unknown.
- Canonical copy rules: `Оук`/`Оука` (never `ОАК`/`ОАКА`/`OAK`), **`Назлок`** (never `Нузлок`), `Блю`, `Мэй` (never `БУРУН`), `Бой`/`БОЙ`, `Сияющий`, `Опыт` (`EXP`) vs `ОД` (`PP`, never both `ОП`). **Casing rule:** keep **consistent ALL-CAPS in menus, tabs, buttons, HUD, and player card** (`ПОКЕДЕКС`, `ДЕКСНАВ`, `ПОКЕМОН`, `СУМКА`, `КВЕСТЫ`, `СОХР.`/`СОХРАНИТЬ`, `ОПЦИИ`, `МПЛЕЕР`, `ПРОЧЕЕ`, `БОЙ`, `ПОБЕГ`, `НАЗЛОК`, `ПОКЕМОН` tab header, `ВКЛ`/`ВЫКЛ`), and use **normal Russian sentence casing in NPC dialogue, signs, prose, Pokédex, and descriptions** (never jarring ALL-CAPS like `ПРОФЕССОР Оук`, `ПОКЕМОНЫ`, `ПОКЕБОЛ`, `ОАКА`).
- Never translate internal engine IDs (`MUS-*`, `SE-*`, 478 entries), **never overwrite binary/sprite `AnimCmd` false positives** (such as `0x198D2DC` Fire type badge frame, `0x198D344` badge #23, and all other non-text binary entries falsely extracted into `strings_ui_battle.json`), and never overwrite referenced base-ROM `0x00` blocks blindly.

## Review Focus

1. **Buffer overflow / truncation in `StringExpandPlaceholders` when `GEN` adds 1–3 bytes** (e.g., `Мяут` → `Мяута`, `Вражеский Сквиртл` → `Вражеского Сквиртла` inside `gStringVar4`): the decliner must enforce `dst_cap` strictly and leave a valid `0xFF` terminator without clobbering adjacent RAM (tested in Task 2 & Task 3).
2. **DTE token inside a string passed to `StringExpandPlaceholders` or mixed with `{CASE:gen}`/`{G:m|f}` tags**: `dte_codec` must treat declension/gender tags as atomic non-compressible control tokens, and declension must operate strictly on **expanded plain PCS3 bytes**, never raw DTE codes (tested in Task 3 & Task 4).
3. **Genderless Pokémon, multi-target moves, or player-less dialogue encountering `{G:m|f}`**: must resolve cleanly to the **masculine** branch with zero leaked control bytes, never reading out-of-bounds `gBattlerAttacker` / party indices (tested in Task 2 & Task 3).
4. **Multi-word names containing prepositions, hyphens, Latin tokens, or numbers** (e.g., `Удар-пуля`, `Камень огня`, `Зелье +`, `BLUE`/`HP`, `Покебол с сетью`): decliner must decline only valid head/modifier Cyrillic words, stop before prepositions/postposed genitives, and leave hyphenated/Latin/punctuation tokens uncorrupted (tested in Task 2).
5. **Prefix/suffix strings losing leading or trailing spaces (`'Foe '` → `'Вражеский '`) or `ui_battle` button labels overflowing narrow boxes after case/word edits**: automated build/audit tests must verify space parity at string edges, zero glued `{FD:..}` placeholders, and strict pixel-width budgets across every button, setup menu row, Start Menu item, DexNav banner, and dialog box (tested in Task 6 & Task 7).

---

### Task 1: ROM Reverse-Engineering & Checked-In Anchor Manifest

**Files:**
- Create: `tools/rom_anchors.py`
- Test: `tests/test_rom_anchors.py`

**Interfaces:**
- Produces: `tools/rom_anchors.py` exporting verified ROM/RAM constants and dicts:
  - `TAG_CASE_GEN: tuple[int, int]` (collision-free 2-byte inline tag verified absent from base ROM)
  - `TAG_GENDER_MF: tuple[int, int]` (collision-free inline gender-branch prefix verified absent from base ROM)
  - `HOOK_ADDRS: dict[str, int]` (`str_expand`, `battle_str_expand`, `legacy_apos_fn`, `legacy_apos_str`, `ns_title_fn`, `ns_page_swap`, `start_menu_win_tmpl`, `setup_menu_cols`)
  - `BATTLE_RAM: dict[str, int]` (`gBattleMons`, `gBattlerAttacker`, `gBattlerTarget`, `gBattleScripting`, `gPlayerParty`, `gEnemyParty`, `gSaveBlock2Ptr`, `gSpeciesInfo_genderRatio`)
  - `SECOND_TRAINER_TABLES: list[dict[str, int]]` (`start`, `end`, `stride`, `name_off`, `count`)
  - `GFX_ANCHORS: dict[str, dict]` (Naming Screen `UPPER`/`lower`/`others`, DexNav `WATER`/`LAND`/`BEACH`/`HIDDEN`/`SEARCH`/`SEARCH LEVEL`/`HIDDEN ABILITY`/`ITEMS`/`?? MYST`, Starter Select type badges — each with `off`, `size`, `compressed`, `width`, `height`, `tbl_ptr`)
  - `DIALOG_MAX_PX: dict[str, int]` (measured true runtime pixel widths for Start Menu, New Game Setup label/value/desc, DexNav banner, Battle menu, and `SELECT` tip dialog box)
  - `FREE_SPACE_CANDIDATES: list[dict[str, int]]` (proven zero-reference base-ROM ranges if DTE tuning alone falls short)

- [ ] **Step 1: Inspect the exact base ROM regions via Python/llvm-mc**

Verify from `Quetzal English Alpha 9v1.zip`:
- Exact `0xFC`/`0xF7` jump-table bounds to prove `TAG_CASE_GEN` and `TAG_GENDER_MF` are genuinely unused (no collision with `DTE_1BYTE_CODES`, `DTE_PREFIXES`, `0xF5`/`0xF6`, or native `0xFC`/`0xF7` subcommands).
- Exact `StringExpandPlaceholders`, `BattleStringExpandPlaceholdersToDisplayedString`, and `0x1D6FB0..0x1D701C` (`'s` appender) signatures.
- Exact `gBattleMons` struct layout (stride, `personality`, `species`), `gBattlerAttacker`/`gBattlerTarget`, `gPlayerParty`/`gEnemyParty`, `gSpeciesInfo` gender ratio offset, and `gSaveBlock2Ptr->playerGender`.
- Exact cause of `РиолуКличка ?` (`0x1585cc` / `0x120CD90` / `0x1288F9F`) and vertical double-draw on Naming Screen page swap (`0x158CFE` / `step_page` / `NS_STATE=4`).
- Exact Start Menu window template (`0x156954` / `0x1208A00`), New Game Setup menu column X coordinates (callers of `0x197F0E4`/`0x197F194`/`0x197F440`), DexNav banner layout (`0x2747a4` / `0x1978B74`), and true dialog box pixel width (why 195 px clipped at `быстрого использов`).
- Exact ROM offsets & compression (raw 4bpp vs LZ77 `0x10`) for Naming Screen `sprite[3..7]` (`0x1FE50E4..0x1FE55A4`), DexNav labels, and Starter Select type badges (all 18 types).
- Exact bounds/stride/pointers for the second trainer table around `0x199C957..0x199FED7` (and check for any 3rd trainer table).
- Measure exact DTE re-tuning headroom + list any provably unreferenced base-ROM regions (0 pointers in aligned/unaligned ROM scan).

- [ ] **Step 2: Write `tests/test_rom_anchors.py`**

Assert every anchor against untouched `Quetzal English Alpha 9v1.zip`:
- `test_tags_do_not_collide_with_native_codes`: asserts `TAG_CASE_GEN` and `TAG_GENDER_MF` are absent from all `extracted/strings_*.json` `ctrl_sig` and disjoint from DTE/font prefixes.
- `test_trainer_table_bounds_valid`: asserts every entry in `SECOND_TRAINER_TABLES` decodes cleanly to valid PCS3 + `0xFF` + `0x00` padding and includes `BLUE`.
- `test_gfx_anchors_match_sprite_or_lz77_headers`: asserts every entry in `GFX_ANCHORS` has valid bounds, matching table pointer (if applicable), and valid LZ77 header (`0x10`) when `compressed=True`.
- `test_free_space_candidates_zero_refs`: asserts every candidate in `FREE_SPACE_CANDIDATES` has zero 32-bit ROM pointer references in the original ROM.
- `test_hook_addrs_match_expected_opcodes`: pins 2–4 byte original opcode fingerprints at each hook site so hooks can never drift silently.

- [ ] **Step 3: Run test to verify it fails**

Run: `python3 -m unittest tests/test_rom_anchors.py -v`
Expected: FAIL (`ModuleNotFoundError: tools.rom_anchors`).

- [ ] **Step 4: Implement `tools/rom_anchors.py` with all verified constants**

- [ ] **Step 5: Run test to verify it passes**

Run: `python3 -m unittest tests/test_rom_anchors.py -v`
Expected: OK (all assertions green).

- [ ] **Step 6: Commit**

```bash
git add tools/rom_anchors.py tests/test_rom_anchors.py
git commit -m "feat(anchors): verify and pin Quetzal ROM offsets, battle structs, GFX & trainer table"
```

---

### Task 2: Freestanding Russian Multi-Word `GEN` Declension & Gender Engine (Host + Thumb C)

**Files:**
- Create: `quetzal_declension.h`
- Create: `quetzal_declension.c`
- Test: `tests/test_declension_c.py`

**Interfaces:**
- Produces (C API, zero libc dependencies, compiles cleanly under both host `clang -shared -fPIC` and `clang --target=thumbv4t-none-eabi -mcpu=arm7tdmi -mthumb -Os -ffreestanding`):
  - `u32 ru_decline_gen(const u8 *src, u32 src_len, u8 *dst, u32 dst_cap);` — declines a plain PCS3 Cyrillic/mixed phrase into Genitive (`GEN`), writing `<= dst_cap - 1` bytes + `0xFF` terminator, returning written byte length (excluding `0xFF`).
  - `u32 ru_select_gender_branch(const u8 *male, u32 male_len, const u8 *female, u32 female_len, u8 is_female, u8 *dst, u32 dst_cap);` — copies female branch iff `is_female == 1`, else masculine fallback.
  - `const DeclException *kDeclExceptions` (compact sorted/linear table of indeclinables & irregular stems in PCS3 bytes, generated/verified from canonical names in `translations/tables_ru.json`: *Пикачу, Риолу, Иви, Тогепи, Кваксли, Мэи, Блю, Мим, Мяут*, etc.).

- [ ] **Step 1: Write `tests/test_declension_c.py`**

Compile `quetzal_declension.c` to `/tmp/libru_decl.so` with host `clang` in `setUpClass` and test via `ctypes` using `encode_pcs3_1byte`:
- Single-word masculine/feminine/neuter/soft-sign/fleeting-vowel cases: `Сквиртл → Сквиртла`, `Бульбазавр → Бульбазавра`, `Чармандер → Чармандера`, `Мяут → Мяута`, `Псайдак → Псайдака`, `Оникс → Оникса`, `Оук → Оука`, `Бурмалд → Бурмалда`, `Гардевуар → Гардевуара`, `Джоли → Джоли`, `Синтия → Синтии`, `Лапрас → Лапраса`, `Фенек → Фенека`, `Кроль → Кроля`, `Мышь → Мыши` (or species/item `-ь` nouns).
- Indeclinables: `Пикачу → Пикачу`, `Риолу → Риолу`, `Иви → Иви`, `Тогепи → Тогепи`, `Кваксли → Кваксли`, `Мэй → Мэй`, `Блю → Блю`, `Миью → Миью`.
- Multi-word phrases (items, moves, trainer classes, battle prefixes): `Вражеский Сквиртл → Вражеского Сквиртла`, `Дикий Пикачу → Дикого Пикачу`, `Вражеская Вульпикс → Вражеской Вульпикс`, `Камень огня → Камня огня`, `Чёрный пояс → Чёрного пояса`, `Юный Джоуи → Юного Джоуи`, `Огненный удар → Огненного удара`, `Быстрая атака → Быстрой атаки`.
- Preposition stop & mixed/hyphen/Latin/number safety (**Review Focus #4**): `Покебол с сетью → Покебола с сетью`, `Удар-пуля → Удара-пули` (or preserves hyphen cleanly without corruption), `Зелье + → Зелья +`, `BLUE → BLUE`, `A → A`, empty string `"" → ""`.
- Tight buffer cap (**Review Focus #1**): `dst_cap = 4` truncates safely at `<= 3` bytes + `0xFF` terminator, never writing past `dst[dst_cap - 1]`.
- Gender selection (**Review Focus #3**): `is_female=0` → `использовал`, `is_female=1` → `использовала`, `is_female=2` (genderless/unknown) → `использовал` (masculine fallback).

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m unittest tests/test_declension_c.py -v`
Expected: FAIL (`quetzal_declension.c` not found).

- [ ] **Step 3: Implement `quetzal_declension.h` and `quetzal_declension.c`**

Implement compact rule-driven suffix declension in plain PCS3 byte space (reusing exact `SLOTS`/`HOMO` byte constants via `#define`s matching `tools/validate_translations.py`), handling word tokenization on spaces, leading-adjective + head-noun agreement, stop-words (`с/для/из/от/на/в/по/к/у/о/об/при`), already-genitive complement guard, Latin/digit pass-through, exception lookup, and strict `dst_cap` bounds checking.

- [ ] **Step 4: Run host unit tests AND Thumb v4T freestanding compile check**

Run: `python3 -m unittest tests/test_declension_c.py -v && clang --target=thumbv4t-none-eabi -mcpu=arm7tdmi -mthumb -Os -ffreestanding -fno-builtin -fno-stack-protector -Wall -Wextra -c quetzal_declension.c -o /tmp/q_decl.o && llvm-size /tmp/q_decl.o`
Expected: all unit tests OK, zero compiler warnings, compact `.text`+`.rodata` size printed.

- [ ] **Step 5: Commit**

```bash
git add quetzal_declension.h quetzal_declension.c tests/test_declension_c.py
git commit -m "feat(declension): add freestanding Russian multi-word GEN & gender C engine"
```

---

### Task 3: Integrate Declension, Battle Sex Hooks, Naming Screen Fixes & Menu Width Patches

**Files:**
- Modify: `quetzal_ext.c`
- Modify: `stubs.s`
- Modify: `link.ld`
- Modify: `build_quetzal_ru_rom.py` (hook installation & compile step for `quetzal_declension.c`)
- Test: `tests/test_phase2_hooks.py`

**Interfaces:**
- Consumes: `HOOK_ADDRS`, `BATTLE_RAM`, `TAG_CASE_GEN`, `TAG_GENDER_MF` from `tools/rom_anchors.py` (Task 1); `ru_decline_gen`, `ru_select_gender_branch` from `quetzal_declension.h` (Task 2).
- Produces:
  - Compiled `q_hook.bin` exporting `hook_str_expand`, `hook_battle_str_expand`, `ext_get_context_gender`, `ext_ns_print_title` (if needed), fixed `ext_ns_draw_kb_page` / `step_page`.
  - Patched ROM hooks disabling legacy `'s` appender (`HOOK_ADDRS["legacy_apos_fn"]`) and widening Start Menu / shifting Setup menu columns per `DIALOG_MAX_PX` / Task 1 findings.

- [ ] **Step 1: Write `tests/test_phase2_hooks.py`**

Test hook invariants on compiled `q_hook.bin` and built ROM (via `build_quetzal_ru_rom.py` or helper check):
- `test_hook_code_fits_code_budget`: asserts `q_hook.bin` fits cleanly inside `CODE_BASE..DATA_BASE` (rebalanced if Task 1 proved new split) with positive headroom.
- `test_legacy_apos_disabled`: asserts `HOOK_ADDRS["legacy_apos_fn"]` returns/no-ops without appending `0x126454D` (`’s`).
- `test_naming_screen_page_swap_clean`: asserts `step_page` / `NS_PageSwap_mod` does not leave dual `BG0`/`BG1` tilemaps scrolled/overlapping simultaneously (exact byte check against Task 1 fix).
- `test_naming_screen_title_fix`: asserts Naming Screen title hook/template no longer outputs species name glued before `Кличка ?`.
- `test_gender_lookup_bounds_safe`: compiles/tests `ext_get_context_gender` fallback logic on host with mock `gBattleMons` (male, female, genderless `0xFF`, out-of-range battler `>= 4` → masculine `0`).
- `test_dte_plus_tag_safety`: verifies the `StringExpandPlaceholders` hook skips/expands DTE tokens before invoking `ru_decline_gen` (**Review Focus #2**).

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m unittest tests/test_phase2_hooks.py -v`
Expected: FAIL (new symbols/patches not yet present).

- [ ] **Step 3: Implement C & Thumb hooks in `quetzal_ext.c`, `stubs.s`, `link.ld`, and hook wiring in `build_quetzal_ru_rom.py`**

- Add `ext_get_context_gender(u8 context)` reading `gBattleMons`/`gPlayerParty`/`gEnemyParty` + `gSpeciesInfo_genderRatio` (matching `GetGenderFromSpeciesAndPersonality` formula: `ratio == 0xFF` → masculine fallback, `ratio == 0xFE` → female, `ratio == 0x00` → male, else `(personality & 0xFF) < ratio ? 1 : 0`) and `gSaveBlock2Ptr->playerGender` for player/rival contexts; always bounds-checked with masculine fallback.
- Add `TAG_CASE_GEN` and `TAG_GENDER_MF` handling in `StringExpandPlaceholders` / battle placeholder expander, operating strictly on **expanded plain PCS3 bytes** with strict destination buffer limits (`dst_cap`).
- Disable legacy `’s` appender at `HOOK_ADDRS["legacy_apos_fn"]`.
- Fix Naming Screen title prompt order (`РиолуКличка ?` root cause from Task 1) and page-flip vertical double-draw glitch (`step_page` / `NS_PageSwap_mod` / BG scroll reset).
- Apply Start Menu window width expansion and/or Setup Menu column X adjustments discovered in Task 1.
- Link `q_decl.o` into `q_hook.elf` inside `build_quetzal_ru_rom.py`.

- [ ] **Step 4: Run test to verify it passes**

Run: `python3 -m unittest tests/test_phase2_hooks.py -v`
Expected: OK (zero Clang warnings, all hook checks pass).

- [ ] **Step 5: Commit**

```bash
git add quetzal_ext.c stubs.s link.ld build_quetzal_ru_rom.py tests/test_phase2_hooks.py
git commit -m "feat(hooks): integrate declension/gender hooks, fix NS bugs & menu layout coords"
```

---

### Task 4: Second Trainer Table, Inline Tag Support & Canonical Glossary/Casing Rules

**Files:**
- Modify: `tools/dte_codec.py`
- Modify: `tools/validate_translations.py`
- Modify: `tools/extract_rom_strings.py`
- Modify: `tools/translate_helpers.py`
- Modify: `translations/glossary_ru.json`
- Modify: `translations/tables_ru.json`
- Test: `tests/test_translations_tables.py`

**Interfaces:**
- Consumes: `TAG_CASE_GEN`, `TAG_GENDER_MF`, `SECOND_TRAINER_TABLES` from `tools/rom_anchors.py` (Task 1).
- Produces:
  - Token syntax `{CASE:gen}` and `{G:male|female}` supported by `encode_pcs3_with_ctrl`, `extract_ctrl_sig`, `validate_entry`, and treated as atomic non-compressible spans by `dte_codec.py`.
  - Localized `second_trainer_tables` section in `translations/tables_ru.json` (zero untranslated `BLUE` or English trainer names!).
  - Updated `translations/glossary_ru.json` and `tables_ru.json` with `Оук`/`Оука`, `Назлок`, `Блю`, `Мэй`, `Бой`, `Сияющий`, `Опыт` vs `ОД`, and normalized natural Russian casing (no random GBA ALL-CAPS).

- [ ] **Step 1: Write failing tests in `tests/test_translations_tables.py`**

Add tests asserting:
- `test_case_and_gender_tag_roundtrip_and_dte_atomic`: `{CASE:gen}{FD:0F}` and `{G:использовал|использовала}` encode using exact `TAG_CASE_GEN`/`TAG_GENDER_MF` bytes, survive `compress_pcs3` → `decompress_pcs3` byte-identically without DTE splitting inside tags (**Review Focus #2**), and reject malformed tags.
- `test_second_trainer_table_present_and_translated`: asserts `tables_ru.json` contains all entries from `SECOND_TRAINER_TABLES`, every entry fits its fixed stride in 1-byte Russian PCS3, and zero `BLUE`/`RED`/`GREEN`/`OAK`/`MAY`/`BRENDAN` remain untranslated.
- `test_canonical_glossary_terms`: asserts `Оук` (no `ОАК`/`ОАКА`), `Назлок` (no `Нузлок`), `Блю`, `Мэй`, `Бой`, `Сияющий`, `Опыт` != `ОД`, and normalized casing on trainer/species/item/move tables.

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m unittest tests/test_translations_tables.py -v`
Expected: FAIL.

- [ ] **Step 3: Implement tag codecs, extract & translate second trainer table, update glossary & `tables_ru.json` casing**

- Extend `tools/dte_codec.py` and `tools/validate_translations.py` to recognize `{CASE:gen}` and `{G:male|female}` as atomic non-compressible spans (and measure `{G:male|female}` using `max(width(male), width(female))`!).
- Extend `tools/extract_rom_strings.py` to extract `SECOND_TRAINER_TABLES` and merge canonical Russian translations into `translations/tables_ru.json` (plus apply in `build_quetzal_ru_rom.py`).
- Update `translations/glossary_ru.json`, `tools/translate_helpers.py` (`pp -> ОД`, `exp -> Опыт`, `nuzlocke -> Назлок`, `oak -> Оук`, `radiant -> Сияющий`, `fight -> Бой`), and normalize `translations/tables_ru.json` to natural casing for prose/names (preserving proper capitalization and short abbreviations like `ТМ`/`СМ`/`ОЗ`/`ОД`; menus that render table strings in UI caps stay consistent).

- [ ] **Step 4: Run test to verify it passes**

Run: `python3 -m unittest tests/test_translations_tables.py tests/test_dte_codec.py -v`
Expected: OK.

- [ ] **Step 5: Commit**

```bash
git add tools/dte_codec.py tools/validate_translations.py tools/extract_rom_strings.py tools/translate_helpers.py translations/glossary_ru.json translations/tables_ru.json tests/test_translations_tables.py
git commit -m "feat(i18n): add declension/gender tags, 2nd trainer table & normalize Oak/Назлок/casing"
```

---

### Task 5: Baked-In UI Graphics Localization (Naming Screen, DexNav & Starter Type Badges)

**Files:**
- Modify: `tools/patch_ui_graphics.py`
- Test: `tests/test_ui_graphics.py`

**Interfaces:**
- Consumes: `GFX_ANCHORS` from `tools/rom_anchors.py` (Task 1).
- Produces: `patch_ui_graphics(rom: bytearray, orig_rom: bytes | bytearray | None = None) -> dict[str, tuple[int, int]]` patching in-place (or LZ77-recompressed within original byte budget / repointed to free pool):
  - Naming Screen: `BACK` (`СТЕР`/`КН. B`), `OK` (`ОК`/`СТАРТ ▶`), `SELECT` (`ВЫБОР ▶`), and `UPPER`/`lower`/`others` mode buttons (`АБВ`/`абв`/`123+Ё` or `СИМ`)
  - DexNav: `WATER`, `LAND`, `BEACH`, `HIDDEN`, `SEARCH`, `SEARCH LEVEL`, `HIDDEN ABILITY`, `ITEMS`, `?? MYST` (`ВОДА`, `СУША`, `БЕРЕГ`, `СКРЫТ.`, `ПОИСК`, `УР. ПОИСКА`, `СКР. СПОС.`, `ПРЕДМ.`, `?? ТАЙН.`)
  - Starter Select type badges: all 18 types (`NORM`, `FIGHT`, `FLYIN`, `POISO`, `GROUN`, `ROCK`, `BUG`, `GHOST`, `STEEL`, `FIRE`, `WATER`, `GRAS`, `ELECT`, `PSYCH`, `ICE`, `DRAGO`, `DARK`, `FAIRY`) in crisp abbreviated Russian matching exact palette indices and icon frames.

- [ ] **Step 1: Write `tests/test_ui_graphics.py`**

Assert for every graphic anchor in `GFX_ANCHORS`:
- Output bytes match exact slot size (or valid LZ77 `0x10` header with `decompressed_size == orig_decompressed_size` and `compressed_len <= orig_compressed_len` when in-place).
- Output bytes differ from untouched English ROM bytes.
- Every pixel index stays inside the original sprite's palette index set (zero corrupted colors/transparency).
- Existing `ns_back_button`, `ns_ok_button`, `ns_select_button` remain clean and unchanged.

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m unittest tests/test_ui_graphics.py -v`
Expected: FAIL (new graphics builders not implemented).

- [ ] **Step 3: Implement LZ77 helper (if needed by Task 1) + pixel-art builders for Naming Screen mode buttons, DexNav labels, and all 18 Starter Select type badges in `tools/patch_ui_graphics.py`**

Print ASCII previews during manual check to ensure every Cyrillic glyph is crisp and legible inside its tile bounds.

- [ ] **Step 4: Run test to verify it passes**

Run: `python3 -m unittest tests/test_ui_graphics.py -v`
Expected: OK.

- [ ] **Step 5: Commit**

```bash
git add tools/patch_ui_graphics.py tests/test_ui_graphics.py
git commit -m "feat(gfx): localize Naming Screen mode buttons, DexNav UI & all 18 type badges"
```

---

### Task 6: Full Translation Cleanup, `'s` → `{CASE:gen}`, `(а)/(о)/(ы)` → `{G:m|f}`, Menu Fit & ROM Space Reclamation

**Files:**
- Modify: `tools/apply_translations.py`
- Modify: `translations/strings_pokedex_ru.json`
- Modify: `translations/strings_descriptions_ru.json`
- Modify: `translations/strings_ui_battle_ru.json`
- Modify: `translations/strings_scripts_01_ru.json` .. `translations/strings_scripts_08_ru.json`
- Modify: `build_quetzal_ru_rom.py`
- Test: `tests/test_translation_cleanup.py`

**Interfaces:**
- Consumes: `DIALOG_MAX_PX`, `FREE_SPACE_CANDIDATES`, `SECOND_TRAINER_TABLES` from `tools/rom_anchors.py` (Task 1); `{CASE:gen}` and `{G:m|f}` encoders from Task 4.
- Produces: Clean validated `translations/strings_*_ru.json` and rebuilt `Pokemon_Quetzal_RU.gba` with all 587 glyphs / 21 pages intact and positive free headroom inside 32 MB.

- [ ] **Step 1: Write `tests/test_translation_cleanup.py`**

Assert across all 26,300 shard entries:
- Zero mixed English+Russian Pokédex leaks (no `... tЕго ...` or English sentences `>= 4` words inside `ru`).
- Zero LLM commentary leaks (`Wait,`, `fixed:`, `This верно?`, `let's check`, `sic /`).
- Zero leftover `ОАК`/`ОАКА`/`OAK`, `Нузлок`/`НУЗЛОК`, `БУРУН`/`Бурун`, or literal `’s`/`'s` templates (outside intentional English IDs/exceptions).
- Zero `(а)`/`(о)`/`(ы)` gender-hedge strings (all `141` converted to `{G:male|female}`).
- All originally possessive `{FD:xx}’s` templates (`355` in JSON + `0x125F7BB..0x125F7F6` + `0x1288F9F`) rewritten with `{CASE:gen}` in natural Russian word order.
- Leading/trailing space parity on prefix/suffix strings (`Foe ` `0x1260226` has trailing space, `The opposing ` `0x1264CEE`, etc.) and zero dropped spaces adjacent to `{FD:..}` (**Review Focus #5**).
- Distinct `EXP` (`Опыт`/`ОПЫТ`) vs `PP` (`ОД`) labels and consistent **ALL-CAPS** Start Menu (`ПОКЕДЕКС`, `ДЕКСНАВ`, `ПОКЕМОН`, `СУМКА`, `КВЕСТЫ`, `СОХР.` or widened `СОХРАНИТЬ`, `ОПЦИИ`, `МПЛЕЕР`, `ПРОЧЕЕ`) and Setup tab headers (`РАНДОМИЗАТОР`, `НАЗЛОК`, `ПОКЕМОН`, `РАЗНОЕ`).
- Every `ui_battle` menu/button/description line and dialog line (`SELECT` tip) passes true `DIALOG_MAX_PX` width limits (**Review Focus #5**).
- Zero genuine untranslated player-visible English UI strings in `strings_ui_battle_ru.json` (excluding `MUS-*`/`SE-*` IDs and verified extractor binary/AnimCmd false positives).
- Zero overwritten binary/`AnimCmd` false positives: specifically assert `0x198D280..0x198D3B8` (all 25 type-badge `AnimCmd` frames including Fire @ `0x198D2DC` and #23 @ `0x198D344`) and every other non-text binary entry in `strings_ui_battle.json` remain **byte-identical** to untouched `Quetzal English Alpha 9v1.zip` in `Pokemon_Quetzal_RU.gba`!

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m unittest tests/test_translation_cleanup.py -v`
Expected: FAIL (listing every defect currently present in `translations/strings_*_ru.json`).

- [ ] **Step 3: Clean translations, enable `ui_battle` wrapping/limits, apply second trainer table & optimize ROM space in `build_quetzal_ru_rom.py`**

- Fix all **26** broken Pokédex entries, all LLM thought leaks, typos (`нужнобираться`, `ПАЛАЩИХ`, `Дугаю`, `пожаловаться`, `Бцж!`), move name (`В панцирь!` → crisp natural Russian), and genuine untranslated UI strings in `strings_ui_battle_ru.json`. **Audit and skip/restore every non-text binary/`AnimCmd` false positive** in `strings_ui_battle.json` (such as `0x198D2DC` Fire badge frame, `0x198D344`, `0x04E2934`, `0x05DC17C`, `0x05DD1B0`, `0x05DD1B8`, `0x112AC9C`, `0x1219F80`, and any entry whose original bytes are binary `AnimCmd` / `u16 imageValue, u16 flags, 0xFFFF` or tile noise) so `build_quetzal_ru_rom.py` NEVER modifies them, leaving `MUS-*`/`SE-*` and all binary structs byte-identical to original ROM.
- Replace all `ОАК`/`ОАКА`/`OAK` → `Оук`/`Оука`, `Нузлок`/`НУЗЛОК` → `Назлок` (or `НАЗЛОК` inside ALL-CAPS menus), `БУРУН` → `Мэй`, `ОП` collision (`EXP` → `Опыт`/`ОПЫТ`, `PP` → `ОД`), `БИТВА` → `БОЙ` (menu) / `бой` (prose), `ЛУЧЕЗАРНЫХ` → `Сияющий`/`СИЯЮЩИЙ`. Keep **consistent ALL-CAPS in menus, tabs, buttons, HUD & player card** (fixing mixed-case `Покедекс`/`Покемон` in Start/Setup menus!), and normalize random ALL-CAPS to **normal Russian casing in NPC dialogue, signs, Pokédex, and descriptions** (no `ПРОФЕССОР Оук`, `ПОКЕМОНЫ`, `ПОКЕБОЛ`, `СУМКИ`).
- Restore trailing/leading spaces on `Foe ` (`0x1260226` → `{G:Вражеский|Вражеская} `), `The opposing ` (`0x1264CEE`), and every other prefix/suffix string where `en` has boundary whitespace and `ru` lost it; restore dropped spaces adjacent to `{FD:..}`.
- Rewrite all `355+` originally possessive `'s`/`’s` templates (`0x125F7BB..0x125F7F6`, `0x1288F9F`, etc.) using `{CASE:gen}` and natural Russian word order.
- Rewrite all `141` `(а)`/`(о)`/`(ы)` gender-hedge strings using `{G:male|female}`.
- Enable pixel-width wrapping/enforcement for `ui_battle` in `tools/apply_translations.py` using true `DIALOG_MAX_PX` (shortening verbose Setup menu labels/values, Start Menu `Сохранить`/`Покедекс`, DexNav `R ДЛЯ РЕГИСТРАЦИИ!`, and re-wrapping `SELECT` tip and Setup descriptions).
- Wire `SECOND_TRAINER_TABLES` patching into `build_quetzal_ru_rom.py`, fix `BAG` (`0x121F72F`) / `FIGHT` (`0x12202D3`) / `SAVE` (`0x12854BE`) override mismatch so hardcoded patches don't write to dead repointed addresses.
- Re-tune DTE dictionary scoring / entry count, reclaim verified slack gaps (and `FREE_SPACE_CANDIDATES` from Task 1 if still needed), preserving **100% of all 587 glyphs / 21 pages**, and verify positive remaining free space inside `0x02000000`.

- [ ] **Step 4: Rebuild ROM and run tests**

Run: `python3 build_quetzal_ru_rom.py && python3 -m unittest tests/test_translation_cleanup.py -v`
Expected: build succeeds within 32 MB with positive headroom printed; all cleanup tests OK.

- [ ] **Step 5: Commit**

```bash
git add tools/apply_translations.py build_quetzal_ru_rom.py translations/strings_*_ru.json tests/test_translation_cleanup.py
git commit -m "fix(i18n): apply GEN/gender tags, fix leaks/casing/spaces/widths & reclaim ROM space"
```

---

### Task 7: Hardened E2E Audit Suite, Full Regression & mGBA Visual Verification

**Files:**
- Modify: `tests/test_e2e_rom_audit.py`
- Output: `Pokemon_Quetzal_RU.gba`

**Interfaces:**
- Consumes: built `Pokemon_Quetzal_RU.gba`, `tools/rom_anchors.py`, `tools/patch_ui_graphics.py`, `tools/validate_translations.py`.
- Produces: Hardened end-to-end audit + verified screenshots across every bug shown in the user's video & uploaded screenshot.

- [ ] **Step 1: Expand `tests/test_e2e_rom_audit.py` with strict release gates**

Add tests verifying straight from `Pokemon_Quetzal_RU.gba`:
- `test_all_587_glyphs_and_21_pages_preserved`: asserts `num_f9 == 433` (total 587) and `num_pages == 21` in `ExtHeader`.
- `test_positive_rom_headroom_and_valid_checksum`: asserts `len(rom) == 33_554_432`, valid `0xBD` checksum, and positive free space reported (zero overflowed/skipped shard strings!).
- `test_second_trainer_table_roundtrips_russian`: reads every `SECOND_TRAINER_TABLES` entry straight from `Pokemon_Quetzal_RU.gba` and asserts zero `BLUE` / English leftovers.
- `test_all_patched_graphics_present`: asserts all Naming Screen, DexNav, and 18 type badge graphics match `patch_ui_graphics` output byte-for-byte.
- `test_zero_mixed_en_ru_leaks_and_zero_apos_s`: tightens the old weak `re.search(r"[А-Яа-яЁё]", ...)` check to reject any multi-word English sentence leak (`>= 4` consecutive English words not in allowlist), `ОАК`/`ОАКА`, `Нузлок`, `БУРУН`, `(а)/(о)/(ы)`, or leftover `{FD:..}’s`/`’s` templates.
- `test_prefix_spaces_and_button_widths_in_rom`: decompresses `0x1260226` (`Foe `), Setup menus, Start Menu, DexNav banner, and `SELECT` tip straight from `Pokemon_Quetzal_RU.gba` and asserts trailing space and pixel width compliance.

- [ ] **Step 2: Run full automated test suite**

Run: `python3 -m unittest discover -s tests -v`
Expected: ALL tests across `test_rom_anchors`, `test_declension_c`, `test_phase1_naming_and_eszett`, `test_phase2_hooks`, `test_dte_codec`, `test_extractor`, `test_translations_tables`, `test_ui_graphics`, `test_translation_cleanup`, and `test_e2e_rom_audit` PASS.

- [ ] **Step 3: Visual verification in mGBA across every reported screen**

Capture and inspect screenshots in mGBA (using existing `Pokemon_Quetzal_RU.sav` copy in scratch + fresh new-game flow — never destroying the user's save file!):
1. New Game setup menus: `РАНДОМИЗАТОР`, `НАЗЛОК`, `ПОКЕМОН`, `РАЗНОЕ` (consistent ALL-CAPS, zero overlapping options, zero clipped bottom descriptions).
2. Naming Screen: `Кличка` prompt spacing/declension, `АБВ`/`абв`/`123+Ё` buttons replacing `UPPER`/`lower`/`others`, switching pages cleanly with zero vertical double-draw glitch, `21` pages still present.
3. Starter Select: Russian type badges (`ОГОНЬ`, `ЭЛ.`, `НОРМ.`, `ВОДА`, `ЯД`, `ТРАВ.`, `ЛЁД`, `БОЕВ.`, `ФЕЯ`, etc.) — verify Charmander's Fire badge and every other colored type card render cleanly with zero corrupted tiles!
4. Start Menu: consistent ALL-CAPS (`ПОКЕДЕКС`, `ДЕКСНАВ`, `ПОКЕМОН`, `СУМКА`, `КВЕСТЫ`, `СОХР.`/`СОХРАНИТЬ`, `ОПЦИИ`, `МПЛЕЕР`, `ПРОЧЕЕ`), zero `СОХРАНИТ|` clipping, comfortable margin on `ПОКЕДЕКС` and dash/cursor.
5. DexNav: Russian labels (`ВОДА`, `СУША`, `БЕРЕГ`, `СКРЫТ.`, `ПОИСК`, `УР. ПОИСКА`, `СКР. СПОС.`, `ПРЕДМ.`, `?? ТАЙН.`) and non-overlapping `R` registration banner.
6. First Rival battle (`Блю`): `СОПЕРНИК Блю` or `СОПЕРНИК БЛЮ` (consistent menu/intro casing, zero `BLUE`!), `Вражеский Сквиртл` (space preserved, male/female agreement verified!), `ОД` (distinct from `ОПЫТ`/`Опыт`), `БОЙ` menu, natural move name, `GEN` declension in action/stat-change messages (no `’s`!).
7. `SELECT` quick-use tip dialog: full ending visible with zero right-edge clipping.
8. Oak's Lab NPC + sign: consistent `Оук` / `Оука` (zero `ОАК`/`ОАКА`) and natural casing.

- [ ] **Step 4: Commit final audit updates & confirm clean `git status`**

```bash
git add tests/test_e2e_rom_audit.py
git commit -m "test(e2e): enforce strict declension, gender, width, GFX & leak release gates"
git status -s
```
(Confirm `Quetzal English Alpha 9v1.zip` is untouched and `Pokemon_Quetzal_RU.gba` is rebuilt and verified.)
