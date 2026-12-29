# Pokémon Quetzal Alpha 9v1 — Naming Screen Fix, Eszett Glyphs & Full Russian Localization Design

## Intent & Why

Produce a single native 32 MB Russian GBA ROM (`Pokemon_Quetzal_RU.gba`, zero external Lua overlays) built reproducibly from the untouched English ROM (`Quetzal English Alpha 9v1.zip`), fixing the Naming Screen input regression, expanding the extended font from 585 to 587 glyphs with German Eszett (`ß`, `ẞ`), and translating the entire game into natural, canonical Russian.

## Goals

1. **Naming Screen Bug Fix:** Typed characters appear strictly inside the name input row aligned above the underscores `_ _ _ _ _ _ _` (after the `▶` arrow), on the original white input box background (`0x11`) with dark-gray text and light-gray shadow (`{1, 2, 3}`), with clean cursor/underscore alignment for both 1-byte and 2-byte characters.
2. **Eszett Addition (585 -> 587 Glyphs):** Add lowercase `ß` (`U+00DF`) and uppercase `ẞ` (`U+1E9E`) in both 9px (`F9`) and 7px (`F1`) font styles, encoded via the existing `0xF5`/`0xF6` 2-byte system (`434/508` slots used), placed directly on the existing Latin Extended keyboard page (`LAT3`, which has 11 free slots — keeping 21 pages total).
3. **Complete Russian Localization ("Всё на русском"):**
   - 100% Russian translation of all game text: UI/menus, battle system, options, party/bag/PC/Pokédex/summary, Pokémon species names, moves, abilities, items, types, natures, locations, descriptions, Pokédex entries, trainer/NPC dialogs, and Quetzal-specific additions.
   - **Canonical Russian Pokémon terminology** following Russian Poképedia/wiki conventions (e.g., *Покебол, Пикачу, Мяут, Генгар, Камень эволюции*). Verify uncertain names via Russian Poképedia web sources.
   - Localize key baked-in UI graphics (especially Naming Screen right-side buttons `UPPER/lower/OTHERS/BACK/OK/SELECT/START` and key battle/type/UI labels where cleanly patchable).
   - Fit the entire translation inside the 32 MB GBA ROM ceiling without corrupting save data (`.sav`) or breaking ROM pointers.

## Non-Goals & Anti-Goals

- **Never modify** `/home/felgyle/Рабочий стол/Quetzal English Alpha 9v1.zip`.
- **Never break `.sav` compatibility** for trainer names, Pokémon nicknames, or box names (fixed-length byte fields keep native 1-byte Russian PCS3 + optional 2-byte `0xF5`/`0xF6`).
- **No external runtime overlays** (Lua scripts, external patch files at runtime) — everything runs natively inside `Pokemon_Quetzal_RU.gba`.
- **No text truncation, overflow past text boxes, or unexpanded control codes** (`0xFC`, `0xFD`, `0xF8`, `0xF9`, `\n`, `\l`, `\p`).
- **No blind overwriting** of referenced `0x00` ROM regions.

## Constraints

- **ROM Size Ceiling:** 32 MB (`0x02000000` bytes). Current free trailing `0xFF` space after existing hooks/fonts is **32,328 bytes (31.6 KB)** (`0x1FF81B8..0x2000000`), plus ~300 bytes before `CODE_BASE` (`0x1FF5300`).
- **Text Volume:** ~18,229+ 4-byte-aligned pointer strings (~853 KB) plus unaligned event-script strings and fixed-stride tables (~25,000–35,000+ strings total, ~1.5–2 MB).
- **Russian Expansion:** Uncompressed Russian 1-byte PCS3 averages ~15–25% more bytes than English.
- **Compiler & Toolchain:** `clang --target=thumbv4t-none-eabi -mcpu=arm7tdmi -mthumb -Os`, `ld.lld`, `llvm-objcopy`, `python3`, `lua`.
- **External Source Inputs:** Original ROM zip (`/home/felgyle/Рабочий стол/Quetzal English Alpha 9v1.zip`) and base Lua glyph tables (`/home/felgyle/Рабочий стол/Quetzal-RU-Overlay/fonts_quetzal_extended.lua`, `fonts_quetzal_hp_f1.lua`).

## Approaches Considered

### Approach A — In-ROM DTE + Multi-Prefix Dictionary Compression (Selected)
- Keep all fixed-stride tables (`gSpeciesNames`, `gMoveNames`, `gAbilityNames`, `gItems`, `gNatureNames`, `gTypeNames`) as **uncompressed 1-byte Russian PCS3** in-place (0 extra bytes, full `.sav` & sorting compatibility).
- Compress variable-length text (dialogs, descriptions, menus, battle strings, Pokédex) using **unused single-byte PCS3 bigram tokens** (e.g., 60–74 unused slots avoiding all vanilla Emerald icons/control codes) + **3 two-byte dictionary prefixes** (`0xF2`, `0xF3`, `0xF4` -> 762 high-frequency Russian words/morphemes).
- Expand tokens transparently on-the-fly inside `RenderText` (`hook_render_fetch`) and `GetStringWidth` (`hook_width_loop`, `hook_width_fd`) using a small per-window cursor table in free EWRAM (`orig_next` validation auto-resets on new strings with zero `AddTextPrinter` hook needed).
- **Trade-offs:** 40–50% compression makes ~95–99% of Russian strings *shorter* than the original English strings, allowing safe **in-place** patching over original string addresses without breaking unaligned script pointers, while reserving the 31.6 KB free pool for the dictionary table (~6–8 KB) and the rare 1–5% of very short strings that still need repointing.

### Approach B — Uncompressed Repointing into Reclaimed ROM Space
- Try to hunt for ~400 KB of unused/reclaimable ROM data and repoint every expanded string.
- **Why rejected:** Only 31.6 KB of guaranteed `0xFF` free space exists; all large `0x00` regions have dozens of nearby ROM pointers and reclaiming them risks silent data corruption in Quetzal's custom features. Unaligned script pointers also make mass repointing fragile.

### Approach C — Runtime Lua Overlay Translation
- Keep ROM mostly English and intercept text in mGBA via Lua.
- **Why rejected:** Violates the core goal of a standalone native `.gba` ROM playable on any emulator/hardware.

## Key Decisions

1. **Two-Phase Delivery:**
   - **Phase 1:** Naming Screen fix (`ext_ns_print_buf` X offset `nameLeftOffset - 64`, white fill `0x11`, `{1,2,3}` color, narrow centering, 2-byte caret alignment) + `ß`/`ẞ` (587 glyphs) -> immediate rebuild & verification.
   - **Phase 2:** DTE/Dictionary compression engine -> full ROM string/table extractor -> complete canonical Russian translation (Poképedia-aligned) -> Naming Screen/UI button graphics -> full automated verification & visual check in mGBA.
2. **Terminology Policy:** Full Russian ("Всё на русском") aligned with Russian Poképedia (e.g., *Покебол, Пикачу, Мяут, Генгар, Камень эволюции*).
3. **Font Glyph Storage:** Store `ß` and `ẞ` directly in the builder/font pipeline (updating `fonts_quetzal_extended.lua` & `fonts_quetzal_hp_f1.lua` or overlaying cleanly in `build_quetzal_ru_rom.py` so the workspace is self-contained and reproducible).
4. **Automated Build-Time Safety Gates:** Every build validates:
   - Zero ROM overflows (`CODE_BASE`, `DATA_BASE`, `FREE_END`).
   - Every translated string preserves exact control-code signatures (`0xFC`/`0xFD`/`0xF8`/`0xF9` count and order).
   - Every in-place string `len(encoded) <= orig_len` (or safely repointed only when ALL references are proven).
   - Every line fits within its box pixel width according to `F4_NORM_DLG` / `F1` width tables.

## Left to the Builder

- Exact EWRAM address selection for the 256-byte `sDte[32]` state table (verified unused in Quetzal RAM map).
- Exact greedy/optimal dictionary selection algorithm for DTE bigrams and `0xF2`/`0xF3`/`0xF4` phrases from the actual translated Russian corpus.
- Pixel-art bitmaps for `ß`/`ẞ` matching Quetzal's exact 9px (`F9`) and 7px (`F1`) stroke weights and metrics, plus Russian pixel-art tiles for Naming Screen buttons.
- Batching/parallelizing translation of the extracted string JSON shards by domain (tables, UI, battle, descriptions, Pokédex, scripts) with Russian Poképedia verification.
