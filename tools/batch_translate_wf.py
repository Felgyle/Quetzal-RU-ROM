"""Reusable resilient single-shot flash_lite batch translation workflow.

Improvements:
- Saves each completed chunk directly into cache_path immediately (zero wasted work on partial failure).
- Catches per-chunk errors (never cancels sibling chunks in parallel wave) while letting BudgetExceeded propagate.
- Uses asyncio.Lock-free sequential merge on the event loop after each chunk returns.
- Keeps chunks sized (~6.5KB EN / <=150 items) so flash_lite calls `finish` reliably on turn 1.
"""
import json
import os
import re

CTRL_RE = re.compile(r"\{(?:FC|FD|F7|F8|F9):[0-9A-F:]+\}")

def make_chunks(items, max_chars=6500, max_count=150):
    chunks = []
    cur = []
    cur_len = 0
    for idx, s in items:
        cost = len(s) + 12
        if cur and (cur_len + cost > max_chars or len(cur) >= max_count):
            chunks.append(cur)
            cur = []
            cur_len = 0
        cur.append((idx, s))
        cur_len += cost
    if cur:
        chunks.append(cur)
    return chunks

def parse_tsv(raw_text, expected_pairs):
    expected_map = {idx: src for idx, src in expected_pairs}
    parsed = {}
    for line in raw_text.splitlines():
        line = line.strip("\r")
        if "\t" not in line:
            continue
        k, v = line.split("\t", 1)
        k = k.strip()
        if k.startswith("```") or not k.isdigit():
            continue
        idx = int(k)
        if idx not in expected_map:
            continue
        v = v.strip()
        src = expected_map[idx]
        if CTRL_RE.findall(src) != CTRL_RE.findall(v):
            continue
        if v:
            parsed[idx] = v
    return parsed

def save_cache(cache_path, cache):
    tmp = cache_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=1)
    os.replace(tmp, cache_path)

domain_hint = args["domain_hint"]
pending_path = args["pending_path"]
cache_path = args["cache_path"]
max_chars = args.get("max_chars", 6500)
max_count = args.get("max_count", 150)
wave_size = args.get("wave_size", 6)
model_tier = args.get("model", "flash_lite")
type_name = args.get("type_name", "translator")
max_tokens = args.get("max_tokens", 2_500_000)
max_seconds = args.get("max_seconds", 900)
start_wave = args.get("start_wave", 0)
end_wave = args.get("end_wave", None)

cache = json.load(open(cache_path, encoding="utf-8")) if os.path.exists(cache_path) else {}
pending_all = json.load(open(pending_path, encoding="utf-8"))
todo = [(i, s) for i, s in enumerate(pending_all) if s not in cache]
chunks = make_chunks(todo, max_chars=max_chars, max_count=max_count)
waves = [chunks[i : i + wave_size] for i in range(0, len(chunks), wave_size)]
if end_wave is not None:
    waves = waves[start_wave:end_wave]
else:
    waves = waves[start_wave:]

log(f"Loaded pending={len(pending_all)}, already_cached={len(cache)}, todo={len(todo)}, chunks={len(chunks)}, waves={len(waves)} on {model_tier}")

SYSTEM_RULES = (
    "Translate each English Pokémon Quetzal GBA line into natural, canonical Russian "
    "(Poképedia style: Покебол, Пикачу, Мяут, Генгар, Камень эволюции, Покемон, Покедекс, Покемаркет, "
    "Лига Покемонов, Лидер Зала, Элитная Четвёрка, Тренер, Способность, Характер, Приём, Ягода, "
    "ОЗ, ОП, Ур., ТМ, СМ, Команда Аква, Команда Магма, Команда Ракета, Мега-Эволюция, Терасталлизация).\n"
    f"CONTEXT: {domain_hint}\n"
    "FORMAT (STRICT):\n"
    "- Input lines are `ID<TAB>ENGLISH_TEXT`.\n"
    "- Output EXACTLY one line per input item as `ID<TAB>RUSSIAN_TEXT`.\n"
    "- Keep ALL `{FC:...}`, `{FD:...}`, `{F7:...}`, `{F8:...}`, `{F9:...}` tokens and literal `\\n`, `\\l`, `\\p` VERBATIM, exact same spelling and order.\n"
    "- Translate Spanish/Portuguese leftovers (e.g. BAYA, Carrera Arrolladora) to Russian too.\n"
    "- Keep ALL-CAPS English labels in ALL-CAPS Russian. Keep labels concise for GBA boxes.\n"
    "- Immediately call `finish` with the plain TSV string. No commentary, no markdown fences, no other tools."
)

def build_prompt(chunk):
    body = "\n".join(f"{idx}\t{src}" for idx, src in chunk)
    return f"{SYSTEM_RULES}\n\nINPUT ({len(chunk)} lines):\n{body}"

total_saved = 0
total_missed = 0
total_errors = 0

async def run_all(scope):
    global total_saved, total_missed, total_errors
    for wi, wave in enumerate(waves):
        phase(f"Wave {wi + 1}/{len(waves)} ({sum(len(c) for c in wave)} strs)")
        async def do_chunk(pair):
            ci, chunk = pair
            prompt = build_prompt(chunk)
            try:
                raw = await agent(
                    prompt,
                    schema={"type": "string"},
                    role=f"TR w{wi}c{ci} ({len(chunk)})",
                    type_name=type_name,
                    model=model_tier,
                )
                parsed = parse_tsv(raw, chunk)
                saved = 0
                for idx, src in chunk:
                    if idx in parsed:
                        cache[src] = parsed[idx]
                        saved += 1
                save_cache(cache_path, cache)
                return saved, len(chunk) - saved, 0
            except BudgetExceeded:
                raise
            except Exception as exc:
                log(f"Chunk w{wi}c{ci} failed (continuing): {exc}")
                return 0, len(chunk), 1

        res_list = await parallel(list(enumerate(wave)), do_chunk)
        ws = sum(x[0] for x in res_list)
        wm = sum(x[1] for x in res_list)
        we = sum(x[2] for x in res_list)
        total_saved += ws
        total_missed += wm
        total_errors += we
        tok = tokens_used(scope)
        log(f"Wave {wi + 1} saved={ws}, missed={wm}, errors={we}, total_tokens={tok['total_tokens']} (in={tok['input_tokens']}, out={tok['output_tokens']})")

try:
    await with_budget(run_all, max_tokens=max_tokens, max_agents=len(chunks) + 2, max_seconds=max_seconds)
except BudgetExceeded as e:
    log(f"Stopped cleanly at budget cap (progress saved on disk!): {e}")

print(json.dumps({
    "cache_size": len(cache),
    "saved_this_run": total_saved,
    "missed_this_run": total_missed,
    "chunk_errors": total_errors,
    "remaining_todo": sum(1 for s in pending_all if s not in cache),
    "tokens": tokens_used(),
}, ensure_ascii=False))
