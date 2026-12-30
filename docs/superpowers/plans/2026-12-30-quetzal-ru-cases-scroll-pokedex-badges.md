# Pokémon Quetzal RU — Multi-Case Nicknames, Pokédex Metric/Scroll/Categories, Dialogue Cleanup & Type Badges Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extend Russian runtime declension to all 5 oblique cases for Pokémon nicknames & player names, add clean runtime paging/scrolling to Pokédex STATS move & ability descriptions, switch Pokédex height/weight to native metric units (decimal dot) and natural Russian categories without trailing `ПОКЕМОН`, purge all mangled/abbreviated strings across dialogues and descriptions, and refine all 25 type badges.

**Architecture:** Shift `DATA_BASE` in [link.ld](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/link.ld) and [build_quetzal_ru_rom.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/build_quetzal_ru_rom.py) from `0x1FF7A00` to `0x1FF8C00` (+4,608 B code budget from our 18 KB tail free space) so the expanded multi-case Thumb C decliner (`quetzal_declension.c`), Pokédex metric formatter, and Pokédex STATS word-wrap/paging hooks (`quetzal_ext.c`) fit with generous margin. Build-time Python scripts patch the 25 type badges (`tools/patch_ui_graphics.py`), clean all translation JSONs (`translations/`), and wire new `{CASE:dat|acc|ins|pre}` tags (`tools/dte_codec.py`, `tools/validate_translations.py`, `tools/apply_translations.py`), gated by full unit, ROM E2E, and mGBA visual screenshot verification.

**Architecture Diagram:**

```mermaid
graph TD
    subgraph "Build Pipeline (Python)"
        A[tools/rom_anchors.py<br/>Pokédex & STATS Hooks] --> B[build_quetzal_ru_rom.py<br/>CODE_BUDGET +4.6 KB]
        C[tools/dte_codec.py &<br/>validate_translations.py<br/>5 Case Tags] --> B
        D[translations/*.json<br/>Clean Russian + Categories + Case Tags] --> B
        E[tools/patch_ui_graphics.py<br/>25 Refined Type Badges] --> B
    end
    subgraph "Runtime Thumb C Engine (q_hook.bin)"
        F[quetzal_declension.c<br/>GEN/DAT/ACC/INS/PRE] --> G[quetzal_ext.c<br/>Battle/Script Expand +<br/>Pokédex Metric + STATS Scroll]
        H[stubs.s<br/>Trampolines] --> G
    end
    G --> B
    B --> I[Pokemon_Quetzal_RU.gba<br/>32 MB Verified ROM]
    I --> J[tests/* + mGBA Visual Audit]
```

**Tech Stack:** Python 3, freestanding ARM Thumb-1 C (`arm-none-eabi-gcc`/`clang` + `lld`), GBA PCS3/DTE codec, 4bpp GBA LZ77 graphics, `unittest`, mGBA 0.11.0 Lua headless verification.

**Spec:** [2026-12-30-quetzal-ru-cases-scroll-pokedex-badges-design.md](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/docs/superpowers/specs/2026-12-30-quetzal-ru-cases-scroll-pokedex-badges-design.md)

## Global Constraints

- Never modify `Quetzal English Alpha 9v1.zip`, `Pokemon_Quetzal_RU.sav`, or `2026-12-30 00-50-45.mp4`.
- Output ROM `Pokemon_Quetzal_RU.gba` must remain exactly `33,554,432` bytes with valid header checksum (`0xBD`), 0 DTE/string overflows, all 587 glyphs, and all 21 Naming Screen keyboard pages intact.
- Preserve existing casing rules: ALL-CAPS in menus/HUD/badges; normal Russian sentence casing in NPC dialogue, Pokédex descriptions, and categories.
- Pokédex metric units must use a decimal dot (`.`), reading native ROM decimeters/hectograms directly (e.g., Riolu `0.7 м`, `20.2 кг`; unknown `??.? м`, `???.? кг`).
- Pokédex categories must not display a separate hardcoded `ПОКЕМОН` suffix (`Покемон-Эманация`, `Царапающийся Кот`, etc.).
- Type badges (`32×16`) must leave `>= 1 px` inner padding on the right (`text_x_end <= 29`) and drop trailing abbreviation dots (`ЯДОВ`, `БОЕВ`, etc.).
- Execute inline (Native) to minimize quota/token spend while keeping full TDD and mGBA verification.

## Review Focus

1. **Multi-case declension on arbitrary player/Pokémon nicknames** (consonant masculine `Чмошник -> Чмошнику/Чмошника/Чмошником/Чмошнике`, soft/vowel endings `Бурмалд`, `Аня -> Ане/Аню/Аней`, `Илья -> Илье`, indeclinable `-у/-и/-о/-е` `Риолу`, `Пикачу`, `Иви`, Latin/digit nicknames `Ash`, `Pikachu2`): must never corrupt, overflow `dst_cap`, or mutate indeclinable names.
2. **DTE & tag backward compatibility** (`{CASE:gen}` = `0xFC 0x19` preserved; new `{CASE:dat|acc|ins|pre}` = `0xFC 0x1B <1..4>`): `fc_token_len`, `fc_arg_count`, DTE compression atomic spans, and `extract_ctrl_sig` must agree across Python and Thumb C.
3. **Pokédex STATS scroll state reset & key isolation**: switching moves (`UP`/`DOWN`), toggling Battle/Contest (`A`), exiting (`B`), or switching tabs (`LEFT`/`RIGHT`) must always reset `desc_page = 0` cleanly without leaking stale text or crashing when a move has 1 page vs 2+ pages or when Ability 2 is empty (`0`) or identical to Ability 1.
4. **Pokédex metric boundary values**: `height = 0` (`??.? м`), `weight = 0` (`???.? кг`), small values (`height = 1 -> 0.1 м`, `weight = 1 -> 0.1 кг`), large values (`height = 145 -> 14.5 м`, `weight = 9999 -> 999.9 кг`), and both Quetzal custom Pokédex (`0x281EEC`/`0x28203C`) and vanilla Emerald Pokédex (`0x11CD0C`/`0x11CE14`).
5. **Type badge LZ77 VRAM safety & pixel bounds**: shifting icons left must never clip border pixels (`x=0..1`) or overlap text, right margin must be `>= 1 px` (`x <= 29`), and compressed sheet must fit `min(starter_type_badges_0..3)` with `disp >= 2`.

---

### Task 1: Pin New ROM Anchors, Expand Code Budget & Build 5-Case Russian Declension Engine

**Files:**
- Modify: [tools/rom_anchors.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/tools/rom_anchors.py)
- Modify: [quetzal_declension.h](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/quetzal_declension.h)
- Modify: [quetzal_declension.c](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/quetzal_declension.c)
- Modify: [tools/dte_codec.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/tools/dte_codec.py)
- Modify: [tools/validate_translations.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/tools/validate_translations.py)
- Modify: [tools/extract_rom_strings.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/tools/extract_rom_strings.py)
- Test: [tests/test_rom_anchors.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/tests/test_rom_anchors.py), [tests/test_declension_c.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/tests/test_declension_c.py), [tests/test_dte_codec.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/tests/test_dte_codec.py)

**Interfaces:**
- Produces:
  - `TAG_CASE_EXT = (0xFC, 0x1B)` (3-byte wire token `0xFC 0x1B <case_id>`, where `RU_CASE_GEN=0, RU_CASE_DAT=1, RU_CASE_ACC=2, RU_CASE_INS=3, RU_CASE_PRE=4`; legacy `TAG_CASE_GEN = (0xFC, 0x19)` remains valid 2-byte shorthand for `RU_CASE_GEN`).
  - `u32 ru_decline_case(const u8 *src, u32 src_len, u8 case_id, u8 *dst, u32 dst_cap)` in `quetzal_declension.h` (`ru_decline_gen` delegates to `ru_decline_case(..., RU_CASE_GEN, ...)`).
  - Verified ROM anchors in `HOOK_ADDRS` / `HOOK_OPCODES`: `pokedex_copy_category` (`0x25F8C8`), `pokedex_print_height` (`0x281EEC`), `pokedex_print_weight` (`0x28203C`), `pokedex_vanilla_height` (`0x11CD0C`), `pokedex_vanilla_weight` (`0x11CE14`), `pokedex_stats_task` (`0x282FA8`), `pokedex_stats_move_desc` (`0x283668`), `pokedex_stats_abilities` (`0x2847F8`), plus RAM symbols `gWindows` (`0x02020004`), `gMain` (`0x03002660`), `gTasks` (`0x03005640`).
  - Python codec tags `{CASE:gen}`, `{CASE:dat}`, `{CASE:acc}`, `{CASE:ins}`, `{CASE:pre}` round-tripping atomically through `encode_pcs3_with_ctrl`, `fc_token_len`, `compress_pcs3`, and `extract_ctrl_sig`.

- [ ] **Step 1: Add failing tests for new ROM anchors, 5-case C declension (`Чмошник`, `Бурмалд`, `Аня`, `Риолу`, `Пикачу`, `Кот`, `Оук`, `Мэй`, Latin/digits, `dst_cap`), and `{CASE:dat|acc|ins|pre}` codec roundtrip**
- [ ] **Step 2: Run targeted tests to confirm failure**
  Run: `python3 -m unittest tests.test_rom_anchors tests.test_declension_c tests.test_dte_codec -v`
  Expected: FAIL (missing anchors / `ru_decline_case` / `{CASE:dat}`).
- [ ] **Step 3: Pin Pokédex & STATS anchors in `tools/rom_anchors.py`, implement `ru_decline_case` (all 5 oblique cases + masculine animate ACC = GEN for names/Pokémon + hyphen/multi-word + indeclinable guard) in `quetzal_declension.{h,c}`, and wire `TAG_CASE_EXT` (`0xFC 0x1B <case>`) across `tools/dte_codec.py`, `tools/validate_translations.py`, and `tools/extract_rom_strings.py`**
- [ ] **Step 4: Run tests to verify green**
  Run: `python3 -m unittest tests.test_rom_anchors tests.test_declension_c tests.test_dte_codec tests.test_extractor tests.test_translations_tables -v`
  Expected: PASS.
- [ ] **Step 5: Commit**
  `git commit -m "feat(declension): add 5-case Russian declension engine, codec tags & Pokédex anchors"`

---

### Task 2: Runtime Hooks — Multi-Case Expansion, Pokédex Metric Units, Category Suffix Removal & STATS Interactive Description Scroll

**Files:**
- Modify: [link.ld](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/link.ld)
- Modify: [stubs.s](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/stubs.s)
- Modify: [quetzal_ext.c](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/quetzal_ext.c)
- Modify: [build_quetzal_ru_rom.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/build_quetzal_ru_rom.py)
- Test: [tests/test_phase2_hooks.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/tests/test_phase2_hooks.py), [tests/test_phase1_naming_and_eszett.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/tests/test_phase1_naming_and_eszett.py)

**Interfaces:**
- Consumes: `ru_decline_case`, `RU_TAG_CASE_EXT`, `HOOK_ADDRS` from Task 1.
- Produces:
  - `DATA_BASE = 0x1FF8C00` (`CODE_BUDGET = 0x3900 = 14,592 B`) across `link.ld`, `build_quetzal_ru_rom.py`, and tests.
  - `ext_str_expand` & `ext_battle_str_expand` handling both `0xFC 0x19` (GEN) and `0xFC 0x1B <case_id>` (GEN/DAT/ACC/INS/PRE) on any `{FD:xx}` placeholder (including Pokémon nicknames `0xFD 0x00`/`0xFD 0x0F`, player name `0xFD 0x01`/`0xFD 0x23`, species, trainers).
  - `ext_pokedex_print_height_q` / `ext_pokedex_print_weight_q` (and vanilla equivalents) formatting native `dm`/`hg` directly into `<int>.<dec> м` / `<int>.<dec> кг` (and `??.? м` / `???.? кг` on 0).
  - `CopyMonCategoryText @ 0x25F8E2` patched (`pop {r0}; bx r0`) so trailing `" ПОКЕМОН"` is never appended.
  - `ext_pokedex_stats_print_move_desc` (hooked at `0x283668`), `ext_pokedex_stats_print_abilities` (hooked at `0x2847F8`), and `ext_pokedex_stats_task` (hooked at `0x282FA8`):
    - Pixel-exact word wrapping of expanded move/ability text against live `gWindows[winId].width * 8 - 10` using patched font widths (0 clipped characters ever).
    - Move box (`winId = 7`, 2 lines/page): if `pages > 1`, displays current page + crisp `L/R` page indicator (`1/2`, `2/2` or `▼`/`▲` in bottom-right corner) and flips pages on `L`, `R`, or `SELECT` with `SE_SELECT` (`0x05`).
    - Ability box (`winId = 9`, 1 line/ability in normal view, 2 lines in hidden-ability view): wraps overflowing ability descriptions into pages and pages them in lockstep on `L`/`R`/`SELECT` with indicator (`▼`/`▲`) so zero text clips!
    - Resets page index cleanly whenever move changes (`UP`/`DOWN`), mode toggles (`A`), or screen initializes.

- [ ] **Step 1: Add failing host-compiled C tests in `tests/test_phase2_hooks.py` covering:**
  - `0xFC 0x1B <DAT>` on `"Чмошник"` (`"Что же делать Чмошнику?"`) and `"Бурмалд"` (`"Бурмалду"`) and `"Риолу"` (`"Риолу"`).
  - Metric height/weight formatter (`0`, `1`, `7 -> "0.7 м"`, `202 -> "20.2 кг"`, `145 -> "14.5 м"`, `9999 -> "999.9 кг"`).
  - Pixel-exact word-wrapper & multi-page slicer (short 1-page move fits untouched; long move splits cleanly into 2+ pages <= box width with no word cut mid-glyph; page wraparound & reset).
- [ ] **Step 2: Run tests to confirm failure**
  Run: `python3 -m unittest tests.test_phase2_hooks -v`
  Expected: FAIL.
- [ ] **Step 3: Implement `DATA_BASE` shift (`0x1FF8C00`), `TAG_CASE_EXT` runtime dispatch, metric height/weight hooks, `CopyMonCategoryText` suffix removal, and Pokédex STATS word-wrap + `L`/`R`/`SELECT` paging hooks in `link.ld`, `stubs.s`, `quetzal_ext.c`, and `build_quetzal_ru_rom.py`**
- [ ] **Step 4: Compile `q_hook.bin` and run hook tests**
  Run: `python3 -m unittest tests.test_phase1_naming_and_eszett tests.test_phase2_hooks -v`
  Expected: PASS, `q_hook.bin` well within `14,592 B` budget.
- [ ] **Step 5: Commit**
  `git commit -m "feat(runtime): wire 5-case hooks, Pokédex metric units, category patch & STATS paging"`

---

### Task 3: Refine All 25 Type Badges (Icon Shift, Right Margin & No Trailing Dots)

**Files:**
- Modify: [tools/patch_ui_graphics.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/tools/patch_ui_graphics.py)
- Test: [tests/test_ui_graphics.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/tests/test_ui_graphics.py)

**Interfaces:**
- Produces: updated `TYPE_BADGE_LABELS_RU` (no trailing dots: `НОРМ`, `БОЕВ`, `ПОЛЕТ`, `ЯДОВ`, `ЗЕМЛ`, `КАМН`, `ЖУК`, `ПРИЗ`, `СТАЛЬ`, `ТАЙН`, `ОГОНЬ`, `ВОДА`, `ТРАВА`, `ЭЛЕКТ`, `ПСИХ`, `ЛЕД`, `ДРАК`, `ТЬМА`, `ФЕЯ`, `ЗВЕЗ`, `КРУТ`, `КРАС`, `МИЛ`, `УМН`, `СИЛА`) and updated `build_starter_type_badges_sheet` shifting icons 1 px left whenever `min_icon_x >= 3` and placing labels in `x <= 29` (`>= 1 px` right inner padding from `x=31` border, `>= 1 px` gap from icon).

- [ ] **Step 1: Add failing assertions in `tests/test_ui_graphics.py` asserting zero trailing dots in `TYPE_BADGE_LABELS_RU`, `>= 1 px` right inner margin (`col 30 == bg` on text rows `y=5..11`) on every one of all 25 badges, intact icon art (`x >= 2`), and LZ77 VRAM-safety within slot size**
- [ ] **Step 2: Run test to verify failure**
  Run: `python3 -m unittest tests.test_ui_graphics -v`
  Expected: FAIL (5 badges touch `col 30`, 13 labels have trailing `.`).
- [ ] **Step 3: Update `TYPE_BADGE_LABELS_RU` and `build_starter_type_badges_sheet` in `tools/patch_ui_graphics.py`** (shift left-padded icons 1 px left cleanly into `x >= 2`, keep 1 px icon-to-text gap, render text inside `x <= 29` with `>= 1 px` right inner margin).
- [ ] **Step 4: Run test to verify pass**
  Run: `python3 -m unittest tests.test_ui_graphics -v`
  Expected: PASS.
- [ ] **Step 5: Commit**
  `git commit -m "fix(gfx): shift type badge icons left, add right padding & remove trailing dots"`

---

### Task 4: Full Translation Audit — Oblique Case Tags, Clean Categories, Dialogue/Description Typo & Abbreviation Purge

**Files:**
- Modify: `translations/strings_ui_battle_ru.json`
- Modify: `translations/strings_pokedex_ru.json`
- Modify: `translations/strings_descriptions_ru.json`
- Modify: `translations/strings_scripts_01_ru.json` .. `translations/strings_scripts_08_ru.json`
- Modify: `translations/tables_ru.json`
- Test: [tests/test_translation_cleanup.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/tests/test_translation_cleanup.py)

**Interfaces:**
- Consumes: `{CASE:dat|acc|ins|pre}` tags from Task 1, Pokédex metric unknown strings (`0x12822B2` -> `??.? м`, `0x12822BC` -> `???.? кг`), category suffix removal from Task 2.
- Produces:
  - Battle & script nickname/player-name oblique-case tags: `0x12643A9` (`Что же делать\n{CASE:dat}{FD:00}?`), `0x12643BA` (`Что же делать\n{CASE:dat}{FD:23}?`), plus verified oblique-case battle/script templates using `{CASE:dat|acc|ins|pre}` around `{FD:00}/{FD:01}/{FD:0F}/{FD:10}/{FD:23}` etc.
  - Natural Russian Pokédex categories in `strings_pokedex_ru.json` without dangling `ПОКЕМОН` (e.g., `0x1195433` `Emanation` -> `Покемон-Эманация`, `0x1194765` `Scratch Cat` -> `Царапающийся Кот`, and audit all ~600+ category entries for natural Russian phrasing & fit within the Pokédex INFO category box).
  - Clean `strings_descriptions_ru.json` (including `0x12D2F91` Iron Defense full `Защиты.`, fixing `Лечит напарника по Покемону.` -> `Исцеляет союзного покемона.`, etc., no garbled abbreviations).
  - Full automated & manual audit of ALL `strings_scripts_01..08_ru.json` and `strings_ui_battle_ru.json` for mangled/truncated Russian words & dumb abbreviations (`Ильтимные`, `говы`, `принять всех вызовов`, `растборбор`, `бизум`, `Покемона, вставай`, and every anomaly flagged by dictionary/morphology/abbreviation scan), using native `\l`/`\p` page breaks wherever full Russian words need more space.

- [ ] **Step 1: Run a comprehensive read-only audit script across all `translations/*.json` to list:**
  - All `What will {FD:...} do?` and oblique-case nickname/player placeholders
  - All Pokédex category strings (`gPokedexEntries[i].categoryName`)
  - All garbled non-Russian/mangled Cyrillic words, mid-sentence dumb abbreviations, and broken grammar across scripts, UI, and descriptions
- [ ] **Step 2: Add regression assertions in `tests/test_translation_cleanup.py`** pinning `0x12643A9`/`0x12643BA` `{CASE:dat}`, `0x043F4CA` clean text (zero `Ильтимные`/`говы`), `0x02F9FF7`/`0x0308B9D` clean gym names, `0x1195433` `Покемон-Эманация`, `0x1194765` `Царапающийся Кот`, metric unknown strings `0x12822B2`/`0x12822BC`, and zero dumb mid-sentence abbreviations.
- [ ] **Step 3: Apply all translation cleanups, oblique case tags, and Pokédex category improvements cleanly**
- [ ] **Step 4: Run cleanup & table tests**
  Run: `python3 -m unittest tests.test_translation_cleanup tests.test_translations_tables -v`
  Expected: PASS.
- [ ] **Step 5: Commit**
  `git commit -m "fix(i18n): wire oblique case tags, clean Pokédex categories & purge mangled dialogues"`

---

### Task 5: Full ROM Rebuild, Hardened E2E Audit & mGBA Live Visual Verification

**Files:**
- Modify: [tests/test_e2e_rom_audit.py](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/tests/test_e2e_rom_audit.py)
- Build: `Pokemon_Quetzal_RU.gba` (gitignored)

**Interfaces:**
- Consumes: Tasks 1–4.
- Produces: rebuilt `Pokemon_Quetzal_RU.gba`, passing full `unittest` suite (`-W error::ResourceWarning`), and mGBA screenshots visually inspected with `read_file` verifying every single user-reported screen.

- [ ] **Step 1: Add E2E ROM release gates in `tests/test_e2e_rom_audit.py`** asserting `DATA_BASE = 0x1FF8C00`, `0x25F8E2` category patch, Pokédex metric hooks, STATS scroll hooks, `{CASE:dat}` in battle prompt ROM bytes, refined type badges (`right_pad >= 1`, no dots), and clean `0x043F4CA`.
- [ ] **Step 2: Rebuild `Pokemon_Quetzal_RU.gba`**
  Run: `python3 build_quetzal_ru_rom.py`
  Expected: Exit 0, `33,554,432` B, `overflow=0`, `q_hook.bin <= 14,592 B`, valid checksum `0xBD`, trailing free space > 0.
- [ ] **Step 3: Run full test suite**
  Run: `python3 -W error::ResourceWarning -m unittest discover -s tests -v`
  Expected: ALL tests PASS with 0 warnings.
- [ ] **Step 4: Live mGBA 0.11.0 headless verification & screenshot inspection (`read_file`) on scratch copies of ROM + save:**
  1. Battle prompt with nicknamed Pokémon (`Чмошник` -> **`Что же делать Чмошнику?`**) and normal species (`Риолу`).
  2. Prof. Oak's Lab PC e-mail (`0x043F4CA` -> full clean Russian, zero `Ильтимные`/`говы`, clean `\p` pagination).
  3. Pokédex INFO for Riolu (`Покемон-Эманация`, NO `ПОКЕМОН` box, `РОСТ 0.7 м`, `ВЕС 20.2 кг`) and Meowth (`Царапающийся Кот`, `0.4 м`, `4.2 кг`).
  4. Pokédex STATS for Riolu: refined `[СТАЛЬ]` / `[БОЕВ]` / `[ЯДОВ]` type badges (1 px right padding, no dots), Iron Defense full `Защиты.` (zero clipping), AND live `L`/`R`/`SELECT` page scrolling on a multi-page long move/ability description (both Page 1 and Page 2 screenshots!).
- [ ] **Step 5: Fix any visual flaw caught in mGBA, re-run full test suite, and commit final audit updates**
  `git commit -m "test(e2e): verify 5-case nicknames, Pokédex metric/scroll/categories & refined badges"`
