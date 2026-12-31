# Design: Poképedia Moves Overhaul & 4-Pronoun System (`♂ / ♀ / ⚥ / 🜬`)

**Date:** 2026-12-31
**Status:** Approved (user confirmed direction and handed linguistic consistency rules to the implementer)

## Intent & Goals
1. **Authentic, consistent Poképedia moves localization:** Align all 901 move names (`gMoveNames`) and all 1,656 move descriptions (short battle/Pokédex + long Summary screen) with Russian Poképedia (`pokemon.fandom.com/ru`) terminology, fixing grammatical errors (e.g. *«запрещая применять одного и того же приёма»*), inconsistent terms (*Заменитель/Замена/Защита*, *вздрагивание/испуг*, *пользователь*), and awkward line wraps.
2. **4-way player pronouns with colored glyphs & declension:**
   - `♂` (blue, **Он/его**) — masculine Russian declension & masculine verbs/pronouns.
   - `♀` (pink, **Она/её**) — feminine Russian declension (consonant-ending names indeclinable per Russian norms; `-а/-я` 1st declension; `-ь` 3rd feminine declension) & feminine verbs/pronouns.
   - `⚥` (purple, **Они/их**) — plural verbs/pronouns; name declines naturally by its grammatical stem ending.
   - `🜬` (gray, **Именное**) — player name is strictly indeclinable (always nominative) + neutral/plural verb forms in player-directed dialogs.
3. **Font & keyboard support:** Add pixel-art glyphs for `⚥` (`U+26A5`) and `🜬` (`U+1F72C`) in both 9px (F9) and 7px (F1) fonts, place `♂ ♀ ⚥ 🜬` together on keyboard Page 3 (`123+Ё`), and make all 4 usable in in-game texts and dialogs.
4. **In-game pronoun selection & Pokédex `РАЗМ` integration:** Offer the 4-option pronoun menu during Professor Birch's character creation flow (right after `МАЛЬЧИК / ДЕВОЧКА`, before skin selection) and hook the Pokédex `РАЗМ` banner to render `"Рост <Покемона (род.п.)> по сравнению с <Игроком (тв.п. по местоимению)>"`.

## Non-Goals & Anti-Goals
- Do NOT break `.sav` compatibility with existing saves (legacy saves with zeroed padding byte automatically default `0 -> ♂`, `1 -> ♀`).
- Do NOT break Quetzal's overworld sprite/rival logic tied to `SaveBlock2->playerGender` (`0`/`1`).
- Do NOT hardcode global palette slot overrides inside the glyph renderer (would corrupt colors on dark-background UI windows); use standard `{FC:01:XX}{FC:03:YY}` color codes with slots `10..15` populated in the Birch (`0x04E3A9C`) and standard dialog/menu (`0x12C21BC`) palettes.
- Do NOT produce ungrammatical endings (such as *«с Лифой»* or *«с Бурмалды»*).

## Constraints
- `gMoveNames`: fixed-stride uncompressed 1-byte PCS3, max 16 characters + `0xFF` (`17 B`).
- `SaveBlock2 + 0x0E`: verified 2-byte ARM compiler alignment padding between `playerTrainerId[4]` (`0x0A..0x0D`) and `u32 playTimeHours` (`0x10..0x13`); automatically persisted and checksummed in Sector 0, zeroed on legacy saves.
- Trailing ROM free space (`0x1FF5190..0x2000000`) and Thumb C hook segment (`0x1FF5300..0x1FF9000`, `1,124 B` remaining) must stay within budget with `overflow = 0`.
- Full test suite (`unittest discover -s tests`) must pass with zero warnings.

## Approaches Considered
1. **Selected — In-place ROM hook + dedicated `SaveBlock2 + 0x0E` + Poképedia move audit:**
   - Stores pronoun choice (`0=default, 1=♂, 2=♀, 3=⚥, 4=🜬`) in `SaveBlock2 + 0x0E` without altering `playerGender` or `.sav` size.
   - Injects a compact Birch menu state right after `BOY/GIRL` (`0x0802E1E0`) using Birch's own window/palette (`0x04E3A9C`), with `♂`/`♀` pre-selected so 1 click preserves vanilla flow.
   - Extends `quetzal_declension.c` with `decl_mode` (`DEFAULT`, `FEM`, `INDECL`) and hooks Pokédex `РАЗМ` (`0x0287A80` + `0x011C296`).
   - Audits all 901 `gMoveNames` and 1,656 move descriptions in a reproducible Python audit/patch pipeline (`tools/apply_translations.py` + `translations/tables_ru.json` + `translations/strings_descriptions_ru.json`).
2. **Rejected — Encoding pronoun into `playerGender` (`0..3`):** Would break Quetzal's ~100 checks of `playerGender == 0/1` for overworld sprites, rival identity, and scripts.
3. **Rejected — Hardcoding color overrides inside `DecompressGlyphTile`:** Would miscolor `♀/♂/⚥/🜬` on dark UI screens whose palette indices 10..15 hold unrelated UI colors.
