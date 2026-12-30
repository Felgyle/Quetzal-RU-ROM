# Pokémon Quetzal RU — Poké Mart UI/Scroll, Summary Ribbon & Pokédex UI Localization Design

## Goal
Finish the remaining English UI & layout polish spotted during live playtesting on `Pokemon_Quetzal_RU.gba`:
1. **Clear page-turn button hint (`[R]1/2`)** on multi-page descriptions using the native GBA `R` button glyph (`0xF8 0x03`) in Pokédex STATS and Poké Mart.
2. **Height metric precision rule:** keep native ROM decimeters cleanly (`0.7 м` when hundredths are `0`, preserving two decimals only if a non-zero hundredth digit exists — since GBA `gPokedexEntries` stores integer decimeters, all entries display cleanly as `0.7 м`, `2.1 м`, etc. without trailing zeros).
3. **Poké Mart `MONEY` → `Кошелёк` (Title Case)** in the original golden-yellow + dark-outline pixel style using a `64×32` sprite (`0x120D040`/`0x120D06C`) aligned identically to `MONEY`.
4. **Poké Mart item description wrapping & paging:** hook `BuyMenuPrintItemDescription` (`0x153136`) and `Task_BuyMenu` (`0x153D7C`) to wrap descriptions cleanly inside the `14×6`-tile (`104 px` inner width, 3-line) box and page longer descriptions via `L`/`R`/`SELECT` with `[R]1/2`.
5. **Summary Screen `START ДЕКС | SELECT ЭВО` ribbon:** extend the red ribbon 2 tiles right in `0x1989028` and shift the blue ribbon + `SELECT ЭВО` (`0x29741E`: `54 -> 70`) right by 16 px so `ДЕКС` never overlaps the seam.
6. **Pokédex baked-in UI localization:** redraw `0x1FCFDA8` (`ПОКЕДЕКС`, `МЕНЮ`, `ПОИСК`, START menu items), `0x1FD0D48` & `0x1FD13D4` (`ВИД.`, `ПОЙМ.`, `НАЦИОН.`, `ХОЭНН`, `МЕНЮ`, `ПОИСК`), `0x197DB9C` (`ОЗ`, `АТ`, `ЗЩ`, `СА`, `СЗ`, `СК`), and the 6 top tabs across `0x1FD1A60`/`0x1FD2184`/`0x1FD2504` (`ИНФО`, `ЗОНЫ`, `СТАТЫ`, `ЭВО`, `КРИК`, `РОСТ`).

## Approaches Considered
- **Selected:** Reuse existing freestanding Thumb-1 `ext_wrap_and_slice_page` + shift `DATA_BASE` to `0x1FF9000` (+1 KB code budget), and patch baked-in Pokédex/Mart/Summary graphics via `tools/patch_ui_graphics.py` (repointing oversized LZ77 blobs into the 12 KB free ROM tail when needed).
- **Rejected:** Rewriting every item description to fit 104 px without runtime paging (would force awkward truncations on long Poké Ball / TM / vitamin descriptions), or trying to widen the Poké Mart box rightwards (blocked by the item list window starting immediately at tile 14).

## Constraints
- Preserve `33,554,432` B ROM size, checksum `0xBD`, `0` string overflows, 587 glyphs, 21 Naming Screen pages, and untouched `Pokemon_Quetzal_RU.sav` / `Quetzal English Alpha 9v1.zip`.
- `Кошелёк` MUST be Title Case (not ALL-CAPS).
- Push completed commits to GitHub PR #1 (`Felgyle/Quetzal-RU-ROM`) and leave rebuilt `Pokemon_Quetzal_RU.gba` in `Quetzal-RU-ROM/`.
