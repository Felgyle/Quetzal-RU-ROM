"""In-ROM DTE + 3-Prefix Dictionary Compression Engine for Pokémon Quetzal RU.

Uses 65 verified collision-free 1-byte PCS3 slots + 3 two-byte prefixes
(0xF2, 0xF3, 0xF4 with argument bytes 0x01..0xF1 = 723 slots; 788 total).
All dictionary entries are flat uncompressed 1-byte PCS3 byte sequences
(never nested, never containing control codes 0xF5..0xFF or DTE tokens).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import heapq
import struct

from tools.rom_anchors import TAG_CASE_EXT, TAG_CASE_GEN, TAG_GENDER_MF

# 65 verified collision-free 1-byte DTE codes:
# Excludes 0x00 (space), 0x1B ('é'), 0x2A ('°' in Magmortar/etc. Dex),
# 0x2B..0x36 (ª, super_er, &, +, blank, Lv, =, ;), 0x50 (CHAR_BLOCK '▯'),
# 0x51..0x5A (¡¿PKMN, POKéBLOCK), 0x5B..0x5D (%()), 0x5E..0xF0 (PCS3/Russian/arrows/▶/:),
# and 0xF1..0xFF (prefixes, extended glyphs, control codes).
DTE_1BYTE_CODES: tuple[int, ...] = (
    tuple(range(0x01, 0x1B))    # 26 codes -> indices 0..25
    + tuple(range(0x1C, 0x2A))  # 14 codes -> indices 26..39
    + tuple(range(0x37, 0x50))  # 25 codes -> indices 40..64
)

DTE_PREFIXES: tuple[int, ...] = (0xF2, 0xF3, 0xF4)

# Safe 2nd-byte range: 0x01..0xF1 (241 values per prefix -> 723 2-byte slots).
# Never 0x00 and never >= 0xF2 so StringExpandPlaceholders, DynamicPlaceholderTextUtil
# (0xF7), 0xF5/0xF6 extended glyphs, and 0xFF EOS never misinterpret the argument byte.
DTE_2BYTE_ARGS: tuple[int, ...] = tuple(range(0x01, 0xF2))

DTE_1BYTE_COUNT: int = len(DTE_1BYTE_CODES)          # 65
DTE_2BYTE_PER_PREFIX: int = len(DTE_2BYTE_ARGS)      # 241
DTE_2BYTE_COUNT: int = len(DTE_PREFIXES) * DTE_2BYTE_PER_PREFIX  # 723
MAX_DTE_ENTRIES: int = DTE_1BYTE_COUNT + DTE_2BYTE_COUNT         # 788

_DTE_1BYTE_TO_IDX: dict[int, int] = {code: idx for idx, code in enumerate(DTE_1BYTE_CODES)}
_DTE_1BYTE_SET: frozenset[int] = frozenset(DTE_1BYTE_CODES)
_DTE_PREFIX_TO_BANK: dict[int, int] = {pfx: bank for bank, pfx in enumerate(DTE_PREFIXES)}

# Verified exact 0xFC subcommand argument counts from Quetzal ROM GetStringWidth (0x08006250)
FC_ARG_LENGTHS: dict[int, int] = {
    0x01: 1,  # COLOR
    0x02: 1,  # HIGHLIGHT
    0x03: 1,  # SHADOW
    0x04: 3,  # COLOR_HIGHLIGHT_SHADOW
    0x05: 1,  # PALETTE
    0x06: 1,  # FONT
    0x07: 0,  # RESET_FONT
    0x08: 1,  # PAUSE
    0x09: 0,  # PAUSE_UNTIL_PRESS
    0x0A: 0,  # WAIT_SE
    0x0B: 2,  # PLAY_BGM
    0x0C: 1,  # ESCAPE
    0x0D: 1,  # SHIFT_RIGHT
    0x0E: 1,  # SHIFT_DOWN
    0x0F: 0,  # FILL_WINDOW
    0x10: 2,  # PLAY_SE
    0x11: 1,  # CLEAR
    0x12: 1,  # SKIP
    0x13: 1,  # CLEAR_TO
    0x14: 1,  # MIN_LETTER_SPACING
    0x15: 0,  # JPN
    0x16: 0,  # ENG
    0x17: 0,  # PAUSE_MUSIC
    0x18: 0,  # RESUME_MUSIC
}


def fc_token_len(raw: bytes, pos: int) -> int:
    """Return exact byte length of a 0xFC control token starting at raw[pos].

    Treats TAG_CASE_GEN (0xFC 0x19, 2 B) and variable-length TAG_GENDER_MF
    (0xFC 0x1A <ctx> <mlen> <flen> <male...> <female...>, 5 + mlen + flen B)
    as atomic non-compressible control spans.
    """
    n = len(raw)
    if pos + 1 >= n:
        return 1
    sub = raw[pos + 1]
    if sub == TAG_CASE_GEN[1]:
        return 2
    if sub == TAG_CASE_EXT[1]:
        return min(n - pos, 3)
    if sub == TAG_GENDER_MF[1]:
        if pos + 5 <= n:
            mlen = raw[pos + 3]
            flen = raw[pos + 4]
            return min(n - pos, 5 + mlen + flen)
        return n - pos
    return min(n - pos, 2 + FC_ARG_LENGTHS.get(sub, 0))


def _control_token_len(raw: bytes, pos: int) -> int:
    """Return byte length of a non-plain token starting at raw[pos], or 0 if plain compressible byte."""
    b = raw[pos]
    n = len(raw)
    if b == 0xFC:
        return fc_token_len(raw, pos)
    if b in (0xFD, 0xF9, 0xF8, 0xF7, 0xF6, 0xF5):
        return min(n - pos, 2)
    if b in (0xFA, 0xFB, 0xFE, 0xFF):
        return 1
    if b in _DTE_PREFIX_TO_BANK:
        return 1
    if b in _DTE_1BYTE_SET:
        return 1
    return 0


def tokenize_pcs3(raw: bytes) -> list[tuple[bool, bytes]]:
    """Split raw PCS3 bytes into (is_compressible_plain_run, chunk) segments."""
    segments: list[tuple[bool, bytes]] = []
    n = len(raw)
    i = 0
    plain_start = -1
    while i < n:
        clen = _control_token_len(raw, i)
        if clen > 0:
            if plain_start != -1:
                segments.append((True, raw[plain_start:i]))
                plain_start = -1
            segments.append((False, raw[i : i + clen]))
            i += clen
        else:
            if plain_start == -1:
                plain_start = i
            i += 1
    if plain_start != -1:
        segments.append((True, raw[plain_start:n]))
    return segments


@dataclass
class DteTable:
    """Compiled DTE + 3-prefix dictionary table."""

    entries: list[bytes] = field(default_factory=list)
    _by_first: dict[int, list[tuple[bytes, bytes]]] = field(init=False, repr=False, default_factory=dict)

    def __post_init__(self) -> None:
        if len(self.entries) > MAX_DTE_ENTRIES:
            raise ValueError(f"Too many DTE entries: {len(self.entries)} > {MAX_DTE_ENTRIES}")
        for idx, entry in enumerate(self.entries):
            if len(entry) < 2:
                raise ValueError(f"DTE entry {idx} too short ({len(entry)} B); must be >= 2")
            for b in entry:
                if b >= 0xF2 or b in _DTE_1BYTE_SET:
                    raise ValueError(f"DTE entry {idx} contains forbidden byte 0x{b:02X}")
        self._rebuild_index()

    def _rebuild_index(self) -> None:
        by_first: dict[int, list[tuple[bytes, bytes]]] = {}
        for idx, phrase in enumerate(self.entries):
            tok = self.token_for_index(idx)
            by_first.setdefault(phrase[0], []).append((phrase, tok))
        # Longest phrases first for clean traversal
        for lst in by_first.values():
            lst.sort(key=lambda item: (-len(item[0]), len(item[1])))
        self._by_first = by_first

    @staticmethod
    def token_for_index(idx: int) -> bytes:
        if idx < 0 or idx >= MAX_DTE_ENTRIES:
            raise IndexError(f"DTE index out of range: {idx}")
        if idx < DTE_1BYTE_COUNT:
            return bytes((DTE_1BYTE_CODES[idx],))
        rem = idx - DTE_1BYTE_COUNT
        bank = rem // DTE_2BYTE_PER_PREFIX
        arg_idx = rem % DTE_2BYTE_PER_PREFIX
        return bytes((DTE_PREFIXES[bank], DTE_2BYTE_ARGS[arg_idx]))

    @staticmethod
    def index_for_1byte(b: int) -> int | None:
        return _DTE_1BYTE_TO_IDX.get(b)

    @staticmethod
    def index_for_2byte(prefix: int, arg: int) -> int | None:
        bank = _DTE_PREFIX_TO_BANK.get(prefix)
        if bank is None or arg < 0x01 or arg > 0xF1:
            return None
        return DTE_1BYTE_COUNT + bank * DTE_2BYTE_PER_PREFIX + (arg - 0x01)


def _collect_initial_candidates(
    spans: dict[bytes, int], max_len: int
) -> dict[bytes, int]:
    """Compute upper-bound frequencies of all n-grams (2..max_len) with freq >= 2.

    Uses length-by-length Apriori pruning: a k-gram can only have freq >= 2 if both its
    (k-1)-prefix and (k-1)-suffix have freq >= 2. Overlapping raw counts are admissible
    upper bounds; exact non-overlapping counts are verified lazily via `bytes.count`.
    """
    candidates: dict[bytes, int] = {}
    if max_len < 2 or not spans:
        return candidates

    # Length 2 (all bigrams)
    prev_freq: dict[bytes, int] = {}
    get_prev = prev_freq.get
    for sp, mult in spans.items():
        n = len(sp)
        for i in range(n - 1):
            bg = sp[i : i + 2]
            prev_freq[bg] = get_prev(bg, 0) + mult

    prev_valid = {sub: f for sub, f in prev_freq.items() if f >= 2}
    candidates.update(prev_valid)

    # Lengths 3..max_len with Apriori prefix + suffix pruning
    for k in range(3, max_len + 1):
        if not prev_valid:
            break
        cur_freq: dict[bytes, int] = {}
        get_cur = cur_freq.get
        km1 = k - 1
        for sp, mult in spans.items():
            n = len(sp)
            if n < k:
                continue
            for i in range(n - k + 1):
                if sp[i : i + km1] in prev_valid and sp[i + 1 : i + k] in prev_valid:
                    sub = sp[i : i + k]
                    cur_freq[sub] = get_cur(sub, 0) + mult
        prev_valid = {sub: f for sub, f in cur_freq.items() if f >= 2}
        candidates.update(prev_valid)

    return candidates


def build_dictionary(
    strings_bytes: list[bytes],
    max_1byte: int = DTE_1BYTE_COUNT,
    max_2byte: int = DTE_2BYTE_COUNT,
    max_1byte_len: int = 10,
    max_2byte_len: int = 14,
) -> DteTable:
    """Build a flat DTE + 3-prefix phrase dictionary maximizing byte savings.

    Phase 1 fills up to `max_1byte` (65) 1-byte slots using `(len - 1) * freq` gain.
    Phase 2 fills up to `max_2byte` (723) 2-byte slots (`0xF2`/`0xF3`/`0xF4` + `0x01..0xF1`)
    using `(len - 2) * freq` gain on remaining uncompressed spans.

    Uses a bigram inverted index + lazy upper-bound max-heap evaluation so each
    greedy pick is mathematically exact while avoiding O(entries * spans) rescans.
    """
    max_1byte = min(max_1byte, DTE_1BYTE_COUNT)
    max_2byte = min(max_2byte, DTE_2BYTE_COUNT)
    max_n = max(max_1byte_len, max_2byte_len)

    # Extract plain compressible runs with multiplicity
    spans: dict[bytes, int] = {}
    for raw in strings_bytes:
        for is_plain, chunk in tokenize_pcs3(raw):
            if is_plain and len(chunk) >= 2:
                spans[chunk] = spans.get(chunk, 0) + 1

    if not spans:
        return DteTable(entries=[])

    # Inverted index: 2-byte window -> set of unique spans containing that bigram
    bigram_to_spans: dict[bytes, set[bytes]] = {}

    def _index_add_span(sp: bytes) -> None:
        for i in range(len(sp) - 1):
            bg = sp[i : i + 2]
            bucket = bigram_to_spans.get(bg)
            if bucket is None:
                bigram_to_spans[bg] = {sp}
            else:
                bucket.add(sp)

    def _index_remove_span(sp: bytes) -> None:
        for i in range(len(sp) - 1):
            bg = sp[i : i + 2]
            bucket = bigram_to_spans.get(bg)
            if bucket is not None:
                bucket.discard(sp)
                if not bucket:
                    del bigram_to_spans[bg]

    for sp in spans:
        _index_add_span(sp)

    initial_freq = _collect_initial_candidates(spans, max_n)
    if not initial_freq:
        return DteTable(entries=[])

    def _candidate_bucket(phrase: bytes) -> set[bytes] | None:
        b0 = bigram_to_spans.get(phrase[:2])
        if not b0:
            return None
        plen = len(phrase)
        if plen >= 4:
            b1 = bigram_to_spans.get(phrase[-2:])
            if not b1:
                return None
            if len(b1) < len(b0):
                b0 = b1
            if plen >= 6:
                mid = plen // 2 - 1
                bm = bigram_to_spans.get(phrase[mid : mid + 2])
                if not bm:
                    return None
                if len(bm) < len(b0):
                    b0 = bm
        return b0

    def _exact_freq(phrase: bytes) -> int:
        bucket = _candidate_bucket(phrase)
        if not bucket:
            return 0
        total = 0
        get_mult = spans.__getitem__
        for sp in bucket:
            c = sp.count(phrase)
            if c:
                total += c * get_mult(sp)
        return total

    def _split_spans_with_phrase(phrase: bytes) -> None:
        bucket = _candidate_bucket(phrase)
        if not bucket:
            return
        affected = [sp for sp in bucket if phrase in sp]
        if not affected:
            return
        for sp in affected:
            mult = spans.pop(sp)
            _index_remove_span(sp)
            for part in sp.split(phrase):
                if len(part) >= 2:
                    if part not in spans:
                        spans[part] = mult
                        _index_add_span(part)
                    else:
                        spans[part] += mult

    def _select_phase(
        limit: int,
        token_cost: int,
        max_len: int,
        chosen_set: set[bytes],
        upper_freq: dict[bytes, int],
    ) -> list[bytes]:
        heap: list[tuple[int, int, bytes]] = []
        for sub, freq in upper_freq.items():
            k = len(sub)
            if freq >= 2 and token_cost < k <= max_len and sub not in chosen_set:
                gain = (k - token_cost) * freq
                if gain > 0:
                    heap.append((-gain, k, sub))
        heapq.heapify(heap)

        picked: list[bytes] = []
        while len(picked) < limit and heap:
            neg_est, k, sub = heapq.heappop(heap)
            if sub in chosen_set:
                continue
            cur_freq = _exact_freq(sub)
            upper_freq[sub] = cur_freq
            if cur_freq < 2:
                continue
            cur_gain = (k - token_cost) * cur_freq
            if cur_gain <= 0:
                continue
            # If true gain is still >= next best upper bound (respecting tie-breaker),
            # sub is guaranteed to be the exact global optimum!
            if heap:
                next_neg, next_k, next_sub = heap[0]
                if (-cur_gain, k, sub) > (next_neg, next_k, next_sub):
                    heapq.heappush(heap, (-cur_gain, k, sub))
                    continue
            picked.append(sub)
            chosen_set.add(sub)
            _split_spans_with_phrase(sub)
        return picked

    chosen_set: set[bytes] = set()
    entries_1byte = _select_phase(
        max_1byte, token_cost=1, max_len=max_1byte_len, chosen_set=chosen_set, upper_freq=initial_freq
    )

    entries_2byte: list[bytes] = []
    if len(entries_1byte) == DTE_1BYTE_COUNT and max_2byte > 0:
        entries_2byte = _select_phase(
            max_2byte, token_cost=2, max_len=max_2byte_len, chosen_set=chosen_set, upper_freq=initial_freq
        )

    return DteTable(entries=entries_1byte + entries_2byte)


def _compress_plain_run(run: bytes, table: DteTable) -> bytes:
    """Optimal DP shortest-path encoding of a plain compressible PCS3 run."""
    n = len(run)
    if n < 2 or not table._by_first:
        return run

    by_first = table._by_first
    dp = [0] * (n + 1)
    choice: list[tuple[int, bytes] | None] = [None] * n

    for i in range(n - 1, -1, -1):
        best_cost = 1 + dp[i + 1]
        best_choice: tuple[int, bytes] | None = None
        cands = by_first.get(run[i])
        if cands:
            for phrase, tok in cands:
                plen = len(phrase)
                if i + plen <= n and run[i : i + plen] == phrase:
                    cand_cost = len(tok) + dp[i + plen]
                    if cand_cost < best_cost:
                        best_cost = cand_cost
                        best_choice = (plen, tok)
        dp[i] = best_cost
        choice[i] = best_choice

    out = bytearray()
    i = 0
    while i < n:
        ch = choice[i]
        if ch is None:
            out.append(run[i])
            i += 1
        else:
            plen, tok = ch
            out.extend(tok)
            i += plen
    return bytes(out)


def compress_pcs3(raw: bytes, table: DteTable) -> bytes:
    """Losslessly compress raw PCS3 bytes using `table`, preserving all control codes and 0xF5/0xF6."""
    if not raw or not table.entries:
        return raw
    out = bytearray()
    for is_plain, chunk in tokenize_pcs3(raw):
        if is_plain:
            out.extend(_compress_plain_run(chunk, table))
        else:
            out.extend(chunk)
    return bytes(out)


def decompress_pcs3(comp: bytes, table: DteTable) -> bytes:
    """Losslessly decompress PCS3 bytes encoded with `table`."""
    if not comp or not table.entries:
        return comp
    out = bytearray()
    n = len(comp)
    entries = table.entries
    num_entries = len(entries)
    i = 0
    while i < n:
        b = comp[i]
        if b == 0xFC:
            clen = fc_token_len(comp, i)
            out.extend(comp[i : i + clen])
            i += clen
            continue
        if b in (0xFD, 0xF9, 0xF8, 0xF7, 0xF6, 0xF5):
            clen = min(n - i, 2)
            out.extend(comp[i : i + clen])
            i += clen
            continue
        if b in (0xFA, 0xFB, 0xFE, 0xFF):
            out.append(b)
            i += 1
            continue
        if b in _DTE_PREFIX_TO_BANK and i + 1 < n:
            idx = table.index_for_2byte(b, comp[i + 1])
            if idx is not None and idx < num_entries:
                out.extend(entries[idx])
                i += 2
                continue
            out.append(b)
            i += 1
            continue
        idx = table.index_for_1byte(b)
        if idx is not None and idx < num_entries:
            out.extend(entries[idx])
            i += 1
            continue
        out.append(b)
        i += 1
    return bytes(out)


def serialize_dte_table(table: DteTable) -> bytes:
    """Serialize DteTable to compact ROM binary: u16[N] offsets + 0xFF-terminated PCS3 blob."""
    if not table.entries:
        return b""
    offsets: list[int] = []
    blob = bytearray()
    for entry in table.entries:
        if len(blob) > 0xFFFF:
            raise ValueError(f"DTE blob offset overflow: {len(blob)} > 0xFFFF")
        offsets.append(len(blob))
        blob.extend(entry)
        blob.append(0xFF)
    offsets_bytes = struct.pack(f"<{len(offsets)}H", *offsets)
    return offsets_bytes + bytes(blob)
