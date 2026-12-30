# Pokémon Quetzal Alpha 9v1 — Russian Declension Engine, Layout Fixes, Translation Audit & Baked-In UI Graphics Design

## Intent & Why

After playtesting [Pokemon_Quetzal_RU.gba](file:///home/felgyle/Рабочий стол/Quetzal-RU-ROM/Pokemon_Quetzal_RU.gba) in mGBA (recorded in `2026-12-30 00-50-45.mp4`, 11m 08s), the player hit widespread UI overlaps/clipping right from the first setup menus, untranslated names and baked-in English graphics, broken LLM-generated text in Pokédex/scripts, missing spaces around placeholders, Naming Screen page-flip doubling, and English possessive `'s` / `’s` instead of natural Russian grammar.

The goal is a clean, playable, grammatically natural Russian ROM where menus fit without overlaps or truncation, dynamic names decline properly in Russian cases instead of appending `'s`, every player-visible string and key UI graphic is genuinely Russian and consistent, and automated audits catch these defects on every build.

## Goals

1. **Runtime Russian Declension & Gender-Agreement System (replacing `'s`):**
   - Implement an on-the-fly Russian **Genitive (`GEN`) multi-word phrase declension engine** in Thumb C inside `quetzal_ext.c` (with internal inflection primitives kept modular for future cases if needed), covering **single-word AND multi-word phrases**: Pokémon species, custom player-entered nicknames, trainer names, trainer classes (`30/78` multi-word), items (`581/840` multi-word), moves (`553/901` multi-word), and battle prefixes (`Вражеский ` / `Дикий ` → `Вражеского ` / `Дикого ` / `Вражеской ` / `Дикой `).
   - **Scope of inline case tags:** restricted strictly to the **originally possessive `'s` / `’s` templates** (~355–391 occurrences across ROM and JSON shards, including `0x125F7BB..0x125F7F6` and `0x1288F9F`), plus disabling/replacing the legacy `'s` suffix appender (`0x126454D`, called from `0x1D6FB0..0x1D701C`). Do **not** speculatively rewrite all 3,159 non-possessive `{FD:xx}` script strings into 5 cases.
   - **Real biological sex agreement in battle (fallback = masculine):** reverse-engineer Quetzal's runtime battle/party mon structs (`gBattleMons`, `gBattlerAttacker`, `gBattlerTarget`, `gBattleStruct`, etc.) plus player/trainer gender so verbs, short participles, and battle adjectives (`использовал`/`использовала`, `усыпил`/`усыпила`, `повержен`/`повержена`, `Вражеский`/`Вражеская`, `Дикий`/`Дикая`) agree with the **actual biological sex of the Pokémon in battle** (and player/trainer gender where applicable), falling back cleanly to **masculine** when genderless or unknown. Replace the `141` `(а)`/`(о)`/`(ы)` hedge strings with clean inline gender-alternation tags.
   - Backed by a compact exception table for indeclinable names (*Пикачу, Риолу, Иви, Тогепи, Кваксли, Мэи*, etc.) and irregular stems/alternations (*Мяут*, soft signs, fleeting vowels, adjectival endings, prepositional-phrase heads like *Камень огня → Камня огня*).
2. **ROM Space Reclamation (Strictly Preserving All 587 Glyphs & 21 Pages):**
   - **Hard constraint:** Keep **all 587 glyphs (`433` extended `0xF5`/`0xF6` glyphs) and all 21 Naming Screen keyboard pages** completely intact. Do **not** trim Hiragana, Katakana, Hangul, Greek, Roman numerals, or Latin Extended pages.
   - Currently `Pokemon_Quetzal_RU.gba` has **1 byte** of free trailing `0xFF` (`0x1FFFFFE`), `1,120 B` free in `CODE_BASE..DATA_BASE`, and `331 B` free in `SmallStr` (`0x1FF5190..0x1FF5300`), while `ExtData` spends `8,656 B` on the extended font/21-page keyboard and `5,499 B` on the 788-entry DTE table.
   - Reclaim sufficient ROM space strictly via DTE dictionary re-optimization (bigram/phrase scoring tuned over the cleaned corpus), tighter deduplication & verified-unreferenced slack-gap packing, rebalancing `CODE_BASE`/`DATA_BASE`, and—if still needed—identifying and **proving** genuinely unreferenced base-ROM regions (zero pointers/code references) before claiming them, never blind-overwriting `0x00` blocks.
3. **Menu Layout & Wrapping Fixes (No Overlaps / No Clipping):**
   - **New Game Setup Menus** (`РАНДОМИЗАТОР`, `НУЗЛОК`, `Покемон`, `РАЗНОЕ`, strings around `0x197F01E..0x197F400` and descriptions): enforce pixel-width budgets in `apply_translations.py` / `validate_translations.py` (no longer disabling wrapping/limits for `ui_battle`), shorten verbose Russian labels/option values to fit fixed columns cleanly, and shift X column positions in ROM code where shortening alone would hurt readability.
   - **Start Menu (PAUSE)**: eliminate `СОХРАНИТ|` clipping and tight right margin on `ПОКЕДЕКС` (see uploaded screenshot: tighten `СОХРАНИТЬ` to `СОХР.` or widen Start Menu window template in ROM code), unify ALL Start Menu items to **consistent ALL-CAPS** (`ПОКЕДЕКС`, `ДЕКСНАВ`, `ПОКЕМОН`, `СУМКА`, `КВЕСТЫ`, `СОХР.` or widened `СОХРАНИТЬ`, `ОПЦИИ`, `МПЛЕЕР`, `ПРОЧЕЕ` — fixing the mixed-case `Покедекс`/`Покемон` so everything matches the ALL-CAPS player card `ИМЯ`, `ВРЕМЯ`, `ДЕНЬГИ`, `ПРЕДЕЛ УР.`), and fix cursor/dash spacing so the arrow/dash never crowds the text.
   - **All Buttons & Short Labels Audit**: systematically check every button/menu label string in `ui_battle` against its actual window/button pixel width so no word overflows or clips inside buttons (setup menus, battle menu, Start Menu, DexNav `R ДЛЯ РЕГИСТРАЦИИ!`, Naming Screen, etc.).
   - **DexNav Banner**: ensure `R ДЛЯ РЕГИСТРАЦИИ!` (`0x1978B74`) does not overlap the `R` button icon.
   - **Dialog Box Wrapping**: diagnose and fix why the `SELECT` quick-use tip (`10:40`, `0x0361611` / `0x0456C9E`) clipped at `быстрого использов` despite measuring 195 px vs `max_line_px=208` (verify exact runtime window width and font width table used for dialogs), then re-wrap all affected strings against the true limit.
4. **Naming Screen Fixes:**
   - Diagnose and fix `РиолуКличка ?` (why `{FD:02}` appears before `Кличка` without a space despite `0x1288F9F` holding `Кличка {FD:02}?`) and render a clean Russian prompt with proper declension/spacing.
   - Diagnose and fix the vertical double-draw / overlap glitch on page transitions (`08:13–08:20`, `NS_PageSwap_mod` @ `0x158CFE` and dual `BG0`/`BG1` redraw in `step_page`).
5. **Baked-In UI Graphics Localization:**
   - **Naming Screen mode button**: locate and localize `UPPER` / `lower` / `others` (verify whether sprites in `0x120CF90` tags 3–7 or separate tiles/strings render them, while keeping `СТЕР`/`КН. B`, `ОК`/`СТАРТ ▶`, `ВЫБОР ▶`).
   - **DexNav screen**: locate and localize `WATER`, `LAND`, `BEACH`, `HIDDEN`, `SEARCH`, `SEARCH LEVEL`, `HIDDEN ABILITY`, `ITEMS`, `?? MYST` (likely compressed/uncompressed 4bpp tile graphics).
   - **Starter Selection type badges & binary sprite-table corruption fix**:
     - Fix the **broken colored type badges** (e.g. Charmander's corrupted Fire badge): `extract_rom_strings.py` falsely extracted 5-byte `AnimCmd` binary entries (like `0x198D2DC` `50 00 00 00 FF` = Fire badge frame tile 80, `0x198D344` `B8 00 00 00 FF` = badge #23, plus other binary false positives in `strings_ui_battle.json`) as strings and `build_quetzal_ru_rom.py` overwrote them in-place! Restore EVERY binary/AnimCmd false positive in `strings_ui_battle` byte-for-byte to original ROM bytes and exclude non-text binary entries from patching and DTE.
     - Locate and localize all 4 Starter Select / global type badge sheets (`starter_type_badges_0..3`, all 18 types: `ELECT`, `NORM`, `FIRE`, `WATER`, `POISO`, `GRAS`, `ICE`, `FIGHT`, `FAIRY`, etc.).
6. **Deep Translation Audit, Second Trainer Table & Terminology Cleanup:**
   - Locate and translate Quetzal's **second fixed-stride trainer table** around `0x199C957` / `0x199F097` (stride `0x20`, containing untranslated `BLUE`, etc. missed by `extract_rom_strings.py`), plus any sibling tables found in that region.
   - Preserve intentional leading/trailing spaces on prefix/suffix strings (e.g., `Foe ` `0x1260226` -> `'Вражеский '`, `The opposing ` `0x1264CEE`, etc.) and fix dropped spaces around `{FD:..}` placeholders.
   - Re-translate all **26** broken Pokédex entries where English text leaked before Russian (`... tЕго способность...`) and any remaining English leaks in descriptions/scripts.
   - Clean all LLM thought-process leaks and typos in `strings_scripts_*_ru.json` (e.g., `(Wait, near MOSSDEEP...)`, `fixed: Ох…`, `This верно?`, `- Wait, let's look closer...`, `нужнобираться`, `ПАЛАЩИХ`, `Дугаю`, `пожаловаться`, `Бцж!`).
   - Unify terminology, spelling & casing (drop leftover English GBA ALL-CAPS convention!):
     - `OAK` / `ОАК` / `ОАКА` → **`Оук`** / **`Оука`** (never `ОАК`/`ОАКА`/`OAK`).
     - `NUZLOCKE` / `Нузлок` / `НУЗЛОК` → **`Назлок`** (never `Нузлок`).
     - `BLUE` → **`Блю`**, `MAY` → **`Мэй`** (fix `БУРУН`).
     - `EXP` → **`Опыт`** vs `PP` → **`ОД`** or **`ПП`**/**`Оч`** (never both `ОП`).
     - `FIGHT` → **`Бой`** (consistent with `БИТВА` usage), `RADIANT` → **`Сияющий`** (drop `Лучезарные`), natural move names (fix `В панцирь!`).
     - **Keep ALL-CAPS consistently in menus, tabs, buttons, HUD & player card** (classic Pokémon UI style: `ПОКЕДЕКС`, `ДЕКСНАВ`, `ПОКЕМОН`, `СУМКА`, `КВЕСТЫ`, `СОХР.`/`СОХРАНИТЬ`, `ОПЦИИ`, `МПЛЕЕР`, `ПРОЧЕЕ`, `БОЙ`, `ПОБЕГ`, `РАНДОМИЗАТОР`, `НАЗЛОК`, `РАЗНОЕ`, `ВКЛ`/`ВЫКЛ` — fixing mixed-case outliers like `Покедекс`/`Покемон` inside menus).
     - **Use normal natural Russian casing in NPC dialogue, story prose, signs, Pokédex, and descriptions** — remove jarring random ALL-CAPS like `ПРОФЕССОР Оук`, `ПОКЕМОНЫ`, `ПОКЕБОЛ`, `ОАКА`, `ТРЕНЕРА`, `СУМКИ` (write `Профессор Оук`, `проф. Оук`, `покемоны`, `покебол`, `Покедекс`, `сумка`, `Блю`, `Мэй`, `Назлок`).
   - Separate genuine untranslated UI strings from system identifiers (`MUS-*`, `SE-*`, 478 entries) and extractor false positives inside the 699 pure-Latin entries of `strings_ui_battle_ru.json`, translating all genuine player-visible UI strings while leaving IDs untouched.
7. **Automated Quality Gates (`tests/test_e2e_rom_audit.py` & `validate_translations.py`):**
   - Reject entries mixing long English sentences into Russian translations (not just checking "contains >=1 Cyrillic char").
   - Reject LLM commentary leaks (`Wait,`, `fixed:`, `This `, etc.) and leftover possessive `'s`/`’s` templates.
   - Enforce leading/trailing space parity on prefix/suffix strings and check dropped spaces adjacent to `{FD:..}`.
   - Enforce true pixel-width caps on `ui_battle` menu labels/descriptions and dialog boxes.
   - Add automated unit tests for the declension engine (compiling/testing C logic on host with GCC/Clang against a suite of regular, soft-sign, fleeting-vowel, feminine, indeclinable, and custom nickname cases).

## Non-Goals & Anti-Goals

- **Never trim or drop** any of the 587 font glyphs or 21 Naming Screen keyboard pages.
- **Never speculatively rewrite** the non-possessive `{FD:xx}` dialogue/UI strings (outside the original `'s`/`’s` templates and the `141` `(а)`/`(о)`/`(ы)` gender-hedge strings) into oblique cases during this pass.
- **Never modify** `/home/felgyle/Рабочий стол/Quetzal English Alpha 9v1.zip`.
- **Never break `.sav` compatibility** for trainer names, Pokémon nicknames, or box names (fixed-stride name fields keep standard PCS3 encoding; declension happens at render/expansion time, never mutating stored names).
- **No external runtime overlays** (Lua scripts or external patch files); everything runs natively in `Pokemon_Quetzal_RU.gba`.
- **Never translate internal engine identifiers** (`MUS-*`, `SE-*`, debug strings not shown to players).
- **No blind overwriting** of referenced ROM regions or breaking unaligned event-script pointers.

## Constraints

- **ROM Ceiling:** 32 MB (`0x02000000` bytes). Currently only `1 B` free at tail (`0x1FFFFFE`), `1,120 B` free inside `CODE_BASE..DATA_BASE`, and `331 B` free in `SmallStr`. All **587 glyphs / 21 keyboard pages** (`8,656 B` in `ExtData`) must stay intact.
- **Toolchain:** `clang --target=thumbv4t-none-eabi -mcpu=arm7tdmi -mthumb -Os`, `ld.lld`, `llvm-objcopy`, `llvm-mc`, `python3`, `lua`, `mGBA`.
- **Existing Font & Hook Architecture:**
  - `CODE_BASE = 0x1FF5300`, `DATA_BASE = 0x1FF6400`, `FREE_END = 0x2000000`.
  - Free 1-byte PCS3 slots are already allocated across 48 Cyrillic glyphs + DTE 1-byte tokens (`0x01..0x1A`, `0x1C..0x29`, `0x37..0x4F`) + 3 two-byte DTE prefixes (`0xF2`, `0xF3`, `0xF4`) + 2 extended glyph prefixes (`0xF5`, `0xF6`).
  - Control codes `0xFA..0xFF` and `0xF7..0xF9` have native meanings; inline declension tags must pick a **collision-free encoding** (e.g., an unused `0xFC` subcommand or reserved `0xF4` arg range `0xF2..0xFF`, verified unused in native Quetzal ROM!).
- **DTE Interaction:** Declension must operate on **expanded plain PCS3 bytes** (not raw DTE-compressed tokens) so endings match Cyrillic characters reliably.

## Approaches Considered

### Approach A — On-the-Fly Thumb C Multi-Word `GEN` Declension + Battle Gender Engine (Selected)
- Add a compact Russian morphological decliner (`GEN` for single-word and multi-word phrases, plus exception table for indeclinables/irregular stems/head-noun modifiers) and runtime biological-sex gender agreement inside `quetzal_ext.c`.
- Trigger via collision-free inline tags strictly on the **originally possessive `'s`/`’s` templates** (~355–391 strings) and the **`141` `(а)`/`(о)`/`(ы)` gender-hedge strings**, plus disable/replace the legacy `'s` appender (`0x1D6FB0..0x1D701C`, `0x126454D`).
- Keep all **587 glyphs / 21 keyboard pages** and reclaim ROM space via DTE optimization, deduplication, slack packing, and (if needed) proven unreferenced base-ROM regions.
- **Trade-offs:** Delivers full natural grammar on arbitrary player/Pokémon names and multi-word items/moves/trainer classes with real battle sex agreement; higher implementation and reverse-engineering complexity (battle mon structs + multi-word Russian head-noun rules + tight 32 MB ROM budgeting).

### Approach B — Precomputed Declension Tables in ROM
- Store 5 precomputed case forms for every species/item/move in ROM.
- **Why rejected:** Tens of KB of extra data cannot fit inside 32 MB while keeping all 587 glyphs/21 pages, and custom player names/nicknames still would not decline.

### Approach C — Rephrase All Templates into Nominative Only
- Remove `'s` and reword lines so `{FD:xx}` stays nominative (`Атака: {FD:0F}`).
- **Why rejected:** Produces stiff, unnatural Russian and does not fulfill the player's explicit request for a real declension system.

## Agreed Scope (Finalized Decisions)

1. **Declension & Gender System (Approach A):**
   - Real biological sex of each Pokémon in battle (fallback = masculine when genderless/unknown), plus player/trainer gender.
   - Inline case tags scoped **only to originally possessive `'s`/`’s` templates** (~355–391 strings) + disabling `0x126454D` (`’s`) + replacing the `141` `(а)`/`(о)`/`(ы)` hedges.
   - **Full multi-word phrase `GEN` declension** (items, moves, trainer classes, trainers, species, battle prefixes, custom nicknames).
2. **ROM Preservation Policy:** Strictly preserve all **587 glyphs** and all **21 Naming Screen keyboard pages** (no script trimming).
3. **Menu Layout & Wrapping:** Shorten labels and enforce line-width budgets first, and adjust X column offsets / Start Menu width in ROM code where needed.
4. **Baked-In UI Graphics:** Localize Naming Screen `UPPER`/`lower`/`others`, DexNav (`WATER`, `LAND`, `BEACH`, `HIDDEN`, `SEARCH`, `SEARCH LEVEL`, `HIDDEN ABILITY`, `ITEMS`, `?? MYST`), and Starter Select type badges.
5. **Full Translation & Second Trainer Table Audit:** Clean all broken Pokédex/script/UI entries, restore missing spaces, unify terminology & casing (**consistent ALL-CAPS in menus/buttons/HUD**, **normal Russian casing in NPC dialogue/prose/Pokédex/descriptions** — never `ПРОФЕССОР Оук`; `EXP`/`PP`, `Бой`/`БОЙ`, `Блю`, `Мэй`, `Оук`/`Оука` — never `ОАК`/`ОАКА`, `Сияющий`, **`Назлок`** — never `Нузлок`, Start Menu & button fit), and translate Quetzal's second trainer table (`0x199xxxx`).

## Builder Calls (Documented Assumptions You Can Override)

- **Multi-word `GEN` rule scope:** Decline leading adjectives/modifiers + head noun (stopping before prepositions like *с/для/из/от/на/в/по/к/у* or postposed genitive complements like *Камень огня → Камня огня*), passing unknown foreign/uninflected tokens through unchanged.
- **Fallback gender:** Masculine for genderless Pokémon, unknown context, or unresolvable speaker placeholders.
- **Code/data headroom target:** Aim to leave positive trailing/code headroom after placing the declension engine, exception table, and cleaned translations, preserving byte-exact `.sav` compatibility.

## Left to the Builder

- Exact collision-free inline tag byte encoding for declension (verify unused `0xFC` subcommand vs unused `0xF4 0xF2..0xFF` or `0xF7` subcommand in Quetzal ROM).
- Exact hook point for declension: `StringExpandPlaceholders` (ideal if all `{FD:xx}` pass through it, including DTE-safe expansion!) vs `RenderText` buffer staging (`ext_render_fetch_next` into a small EWRAM scratch buffer, verified unused!). Note: `StringExpandPlaceholders` runs *before* rendering, so verify whether DTE strings pass through `StringExpandPlaceholders` or only raw uncompressed strings (and keep declension templates safe under DTE!).
- Exact ROM space reclamation strategy (re-tuning DTE entry count/scoring, reclaiming verified-unreferenced dead strings/slack gaps, checking whether `ext_cps` 1bpp blob has duplicate/reclaimable overhead, rebalancing `CODE_BASE` / `DATA_BASE`).
- Exact root cause diagnosis and fix for `РиолуКличка ?` (`0x1585cc` / Naming Screen title printer) and the Naming Screen vertical page-swap double-draw (`0x158CFE` / `step_page`).
- Exact pixel limits for Start Menu, Setup Menus (`0x197F01E..0x197F400`), DexNav banner (`0x1978B74`), and dialog boxes (`SELECT` tip).
- Exact `PP` vs `EXP` Russian abbreviations (`ОД`/`ПП`/`ОЧ` for PP vs `ОПЫТ`/`ОП` for EXP) and Start Menu casing choice (consistent Title Case vs ALL CAPS matching the player card).
- Exact 4bpp/LZ77 offsets and pixel-art bitmaps for `UPPER`/`lower`/`others`, DexNav labels, and Starter Select type badges (and whether LZ77-compressed graphics shrink or fit cleanly via in-place repointing/recompression).
- Exact list of indeclinable/irregular exceptions in the declension table, validated against canonical Poképedia RU names in `tables_ru.json`.
