# Pokémon Quetzal RU — Multi-Case Nickname Declension, Pokédex Metric/Scroll/Categories, Dialogue Cleanup & Type Badges

**Date:** 2026-12-30  
**Status:** Approved by user  
**Target:** `Pokemon_Quetzal_RU.gba` (rebuilt cleanly from `Quetzal English Alpha 9v1.zip`, zero external overlays)

## Intent & Goals
Polish all remaining visual, grammatical, and localization issues discovered in live playtesting while keeping execution lean and preserving all existing Russian fonts (587 glyphs), 21-page Naming Screen, 98+ regression tests, and untouched source files.

1. **Full 5-case Russian declension for nicknames & names (`GEN`, `DAT`, `ACC`, `INS`, `PRE`)**:
   - Extend the Thumb C decliner (`quetzal_declension.c`) and runtime placeholder hooks (`quetzal_ext.c`) beyond Genitive (`{CASE:gen}`) to support Dative (`{CASE:dat}`), Accusative (`{CASE:acc}`), Instrumental (`{CASE:ins}`), and Prepositional (`{CASE:pre}`).
   - Automatically declines **Pokémon nicknames** (`Что же делать Чмошнику?` from `0x12643A9`), **player nicknames** (`{FD:01}`, `{FD:23}`), **species names**, and **trainer names** at runtime.
   - Wire case tags into battle prompt (`0x12643A9`/`0x12643BA`) and key battle/script templates where player/Pokémon nicknames appear in oblique cases.

2. **Interactive scrolling / pagination for overflowing descriptions (Option B)**:
   - **Dialogues:** Use GBA's native `\l` / `\p` pagination so long lines never use ugly abbreviations.
   - **Pokédex STATS move/ability descriptions:** Fix clipped descriptions (`Защить` -> full `Защиты.`) AND add clean interactive scrolling/paging in the Pokédex STATS description box (vertical/page scroll or clean smooth marquee when text exceeds 2 lines or box width), while also wrapping normal move descriptions cleanly to the box width so short ones read instantly and long ones scroll smoothly.

3. **Full audit & cleanup of mangled/truncated Russian strings**:
   - Scan all `translations/strings_*.json` and `translations/tables_ru.json` for garbled words, dumb abbreviations, and broken grammar (including `Ильтимные`, `говы`, `принять всех вызовов`, `растборбор`, `бизум`, `Покемона, вставай`, `напарника по Покемону`, etc.) and replace with clean, natural, full Russian.

4. **Pokédex native metric units (decimal dot) & clean Russian categories**:
   - Hook Pokédex height/weight rendering (both Quetzal's custom Pokédex INFO screen and vanilla Emerald Pokédex paths) to format native ROM `u16 height` (decimeters) and `u16 weight` (hectograms) directly as metric with decimal dot: e.g. `0.7 м` and `20.2 кг` (unknown: `??.? м`, `???.? кг`).
   - Remove the hardcoded separate `ПОКЕМОН` suffix printed beside the category on the Pokédex INFO screen (`0x1981CD7` / `0x28b840`), and ensure Pokédex categories render cleanly in natural Russian (e.g., `Покемон-Эманация` for Riolu, `Царапающийся Кот` for Meowth, fitting the widened single category line).

5. **Refined 25 Type Badges (`32×16` 4bpp LZ77)**:
   - Shift icons 1 px left where left padding allows (`min_x >= 3`, e.g., `СТАЛЬ`, `ОГОНЬ`, `ПОЛЕТ`, `ЭЛЕКТ`), shift text left so every badge has at least `1 px` right inner padding (`x <= 29`, never touching border at `x=31`), and remove trailing periods (`ЯДОВ`, `БОЕВ`, `ЗЕМЛ`, `КАМН`, `ПРИЗ`, `ПСИХ`, `ДРАК`, `ТАЙН`, `ЗВЕЗ`, `КРУТ`, `КРАС`, `МИЛ`, `УМН`).

## Approaches Considered
- **Description overflow handling:**
  - *Option A (Refit only):* Reword/shorten all move & ability descriptions to fit strictly inside 2 static lines. Simpler, but forces awkward compression on genuinely long move descriptions.
  - *Option B (Picked by user):* Refit/re-wrap descriptions cleanly AND add clean runtime scrolling/paging in the Pokédex STATS description box so any long move/ability description can be read in full without truncation or clipping.
- **Metric conversion:**
  - *Runtime hook reading native ROM `dm`/`hg` (Picked):* Zero rounding error (reads exact `7 -> 0.7 м`, `202 -> 20.2 кг` directly from `gPokedexEntries`), formats with decimal dot `.` per user preference.
- **Multi-case declension:**
  - *Single unified `0xFC 0x19` (GEN) + `0xFC 0x1B <case>` or extended `0xFC 0x19` tag (Picked):* Backward-compatible with all existing `{CASE:gen}` tags while adding `DAT`/`ACC`/`INS`/`PRE` in compact Thumb C by shifting `DATA_BASE` into our 18 KB tail free space.

## Constraints
- Never modify `Quetzal English Alpha 9v1.zip`, `Pokemon_Quetzal_RU.sav`, or `2026-12-30 00-50-45.mp4`.
- Keep exact 32 MB ROM size, valid header checksum (`0xBD`), 0 DTE/overflows, all 587 glyphs, and all 21 Naming Screen keyboard pages intact.
- Execute directly inline (avoid heavy multi-subagent fan-out) to minimize token/quota consumption while maintaining full unit + ROM audit + mGBA visual verification.
