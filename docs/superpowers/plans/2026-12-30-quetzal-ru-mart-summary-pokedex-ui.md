# Poké Mart UI/Scroll, Summary Ribbon & Pokédex UI Localization Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan inline task-by-task.

**Goal:** Add `[R]1/2` page hints, Poké Mart `Кошелёк` sprite & item description word-wrap/paging, Summary Screen `ДЕКС`/`ЭВО` ribbon spacing, and full Russian Pokédex main UI & top tab graphics.

**Architecture:** Shift `DATA_BASE` from `0x1FF8C00` to `0x1FF9000` (`CODE_BUDGET = 0x3D00 = 15,616 B`), extend `quetzal_ext.c` + `stubs.s` to reuse `ext_wrap_and_slice_page` for Poké Mart (`0x153136`/`0x153D7C`) and draw the native GBA `[R]` glyph (`0xF8 0x03`) in page indicators, and extend `tools/patch_ui_graphics.py` + `build_quetzal_ru_rom.py` to patch `Кошелёк`, the Summary ribbon (`0x1989028`/`0x29741E`), and all Pokédex UI tilesets/bitmaps (repointing LZ77 assets into trailing ROM free space when larger than original slot).

**Architecture Diagram:**
```mermaid
graph TD
    A[tools/rom_anchors.py<br/>Mart, Summary & Dex Anchors] --> B[build_quetzal_ru_rom.py<br/>DATA_BASE=0x1FF9000 + GFX Repoint]
    C[quetzal_ext.c & stubs.s<br/>BuyMenu Wrap/Scroll + R-Icon Indicator] --> B
    D[tools/patch_ui_graphics.py<br/>Кошелёк, Ribbon, Dex UI & 6 Tabs] --> B
    B --> E[Pokemon_Quetzal_RU.gba]
    E --> F[unittest + mGBA Visual Verification]
```

**Tech Stack:** Python 3, ARM Thumb-1 C (`clang`/`ld.lld`), 4bpp GBA tile/LZ77 graphics, `unittest`, mGBA 0.11.0 Lua headless verification.

**Spec:** [2026-12-30-quetzal-ru-mart-summary-pokedex-ui-design.md](file:///home/felgyle/Рабочий%20стол/Quetzal-RU-ROM/docs/superpowers/specs/2026-12-30-quetzal-ru-mart-summary-pokedex-ui-design.md)

## Global Constraints
- ROM remains `33,554,432` B with valid `0xBD` checksum, `overflow=0`, 587 glyphs, 21 KB pages.
- Never modify `Quetzal English Alpha 9v1.zip` or `Pokemon_Quetzal_RU.sav`.
- `Кошелёк` sprite is Title Case (`Кошелёк`, not `КОШЕЛЁК`) in golden-yellow + dark-outline pixel style.
- Pokédex height remains `0.7 м` when hundredths are `0` (native decimeters).
- Push finished work to `origin` branch `2026-12-30-quetzal-ru-cases-scroll-pokedex-badges` (PR #1).

## Review Focus
1. **Poké Mart BuyMenu state isolation:** Moving cursor up/down (including CANCEL `gText_QuitShopping`), opening buy quantity prompt, or exiting Mart must reset page state cleanly without corrupting `gTasks` or crashing when `L`/`R`/`SELECT` is pressed on 1-page vs multi-page items.
2. **Native `[R]` button indicator width reserve:** `draw_page_indicator` (`0xF8 0x03` + `1/2`) must never overlap wrapped text on the bottom line in Pokédex STATS (`136 px`, 2 lines) or Poké Mart (`104 px`, 3 lines).
3. **`Кошелёк` sprite VRAM & positioning:** `64×32` OamData (`shape=1, size=3`), `size=0x0400`, LZ77 `disp >= 2`, and `(x=16, y=11)` alignment so `К` lands at the exact `MONEY` origin without colliding with `₽9982`.
4. **Summary ribbon LZ77 & text fit:** Red ribbon extended 2 tiles right (`cols 0..7`), blue ribbon shifted 2 tiles right (`cols 9..15`), `0x29741E` shifted `54 -> 70`, leaving clean margins before the Pokéball box at `col 19`.
5. **Pokédex UI graphics & palette integrity:** Every patched LZ77 sheet (`0x1FCFDA8`, `0x1FD0D48`, `0x1FD13D4`, `0x1FD1A60`, `0x1FD2184`, `0x1FD2504`) and raw bitmap (`0x197DB9C`) uses only original palette indices, preserves all non-text frame/icon/digit tiles untouched, and compresses VRAM-safely (`disp >= 2`).

---

### Task 1: Runtime Hooks — Code Budget Shift, `[R]1/2` Indicator & Poké Mart Description Wrap/Paging

**Files:** `tools/rom_anchors.py`, `link.ld`, `stubs.s`, `quetzal_ext.c`, `build_quetzal_ru_rom.py`, `tests/test_rom_anchors.py`, `tests/test_phase2_hooks.py`, `tests/test_phase1_naming_and_eszett.py`

**Interfaces:**
- Produces `DATA_BASE = 0x1FF9000`, `HOOK_ADDRS['buy_menu_print_desc'] = 0x153136`, `HOOK_ADDRS['task_buy_menu'] = 0x153D7C`, `ext_buy_menu_print_desc`, `ext_task_buy_menu`, and updated `ext_wrap_and_slice_page` reserve (`34 px`) + `[R]1/2` indicator (`0xF8 0x03`).

- [ ] **Step 1:** Add failing tests in `tests/test_rom_anchors.py` and `tests/test_phase2_hooks.py` (new anchors, `DATA_BASE = 0x1FF9000`, 34 px bottom-line indicator reserve, Poké Mart 104 px 3-line wrap/paging).
- [ ] **Step 2:** Run `python3 -m unittest tests.test_rom_anchors tests.test_phase2_hooks -v` -> confirm FAIL.
- [ ] **Step 3:** Implement `DATA_BASE = 0x1FF9000`, `buy_menu_print_desc`/`task_buy_menu` hooks + `call_orig_buy_menu_task`, `ext_buy_menu_print_desc`, `ext_task_buy_menu`, and `[R]1/2` indicator in `quetzal_ext.c`/`stubs.s`/`build_quetzal_ru_rom.py`.
- [ ] **Step 4:** Run `python3 -m unittest tests.test_rom_anchors tests.test_phase2_hooks tests.test_phase1_naming_and_eszett -v` -> confirm PASS.
- [ ] **Step 5:** Commit `feat(runtime): add Poké Mart description wrap/scroll and [R]1/2 page indicator`.

---

### Task 2: Baked-in UI Graphics — `Кошелёк`, Summary Ribbon & Pokédex Russian Interface

**Files:** `tools/rom_anchors.py`, `tools/patch_ui_graphics.py`, `build_quetzal_ru_rom.py`, `tests/test_ui_graphics.py`

**Interfaces:**
- Produces `build_money_koshelek_sprite`, `build_summary_ribbon_tilemap`, `build_pokedex_main_tileset`, `build_pokedex_list_sprites`, `build_pokedex_stat_labels_raw`, `build_pokedex_top_tab_tilesets`, wired cleanly into `build_quetzal_ru_rom.py` (with automatic tail repointing if any LZ77 blob exceeds its original slot).

- [ ] **Step 1:** Add failing tests in `tests/test_ui_graphics.py` verifying pixel/palette/LZ77 bounds for `Кошелёк`, Summary ribbon tilemap, Pokédex main tileset/sprites/stat labels, and all 6 top tab tilesets.
- [ ] **Step 2:** Run `python3 -m unittest tests.test_ui_graphics -v` -> confirm FAIL.
- [ ] **Step 3:** Implement all 6 builders in `tools/patch_ui_graphics.py` and wire them (plus `0x120D040`/`0x120D06C` OamData/Sheet and `0x29741E` X offset) in `build_quetzal_ru_rom.py`.
- [ ] **Step 4:** Run `python3 -m unittest tests.test_ui_graphics -v` -> confirm PASS.
- [ ] **Step 5:** Commit `feat(gfx): localize Poké Mart Кошелёк, Summary ribbon & Pokédex UI/tabs`.

---

### Task 3: Full ROM Rebuild, E2E Release Gates, mGBA Visual Verification & GitHub Push

**Files:** `tests/test_e2e_rom_audit.py`, `Pokemon_Quetzal_RU.gba` (gitignored)

- [ ] **Step 1:** Add E2E assertions in `tests/test_e2e_rom_audit.py` for `DATA_BASE = 0x1FF9000`, Mart hooks, `Кошелёк` OamData/sheet, Summary `0x29741E == 0x46` & ribbon, and Pokédex UI graphics.
- [ ] **Step 2:** Rebuild `Pokemon_Quetzal_RU.gba` (`python3 build_quetzal_ru_rom.py`) and run full suite (`python3 -W error::ResourceWarning -m unittest discover -s tests`).
- [ ] **Step 3:** Live mGBA 0.11.0 verification & `read_file` screenshot inspection of: (1) Pokédex main list Russian UI, (2) Pokédex INFO/STATS with Russian tabs & `[R]1/2`, (3) Summary `START ДЕКС | SELECT ЭВО`, (4) Poké Mart `Кошелёк` + wrapped/paged item description.
- [ ] **Step 4:** Fix any visual flaw caught in mGBA, commit `test(e2e): verify Mart UI/scroll, Summary ribbon & Pokédex Russian graphics`, run final review, and push to GitHub PR #1.
