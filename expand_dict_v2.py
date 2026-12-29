import os
import re
import json
import glob
import time
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DICT_PATH = os.path.join(BASE_DIR, "dict.json")
HSK_RAW_PATH = os.path.join(BASE_DIR, "hsk_raw.json")
CACHE_PATH = os.path.join(BASE_DIR, "dict_expand_v2_cache.json")

MODELS = [
    os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite-preview"),
    "gemini-3.1-flash-lite",
    "gemini-flash-lite-latest",
]

BATCH_SIZE = 200
MAX_WORKERS = 3


def call_gemini(prompt, api_key):
    last_err = None
    for model in MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": 0.1,
                "maxOutputTokens": 32768,
            },
        }
        for attempt in range(4):
            try:
                r = requests.post(url, json=payload, timeout=180)
                if r.status_code == 429 or r.status_code >= 500:
                    last_err = f"{model} {r.status_code}"
                    time.sleep(4 * (attempt + 1))
                    continue
                if r.status_code != 200:
                    last_err = f"{model} {r.status_code}: {r.text[:200]}"
                    break
                text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                return json.loads(text), model
            except Exception as exc:
                last_err = f"{model}: {exc}"
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"All models failed: {last_err}")


def main():
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not set")

    with open(DICT_PATH, encoding="utf-8") as f:
        existing = json.load(f)
    with open(HSK_RAW_PATH, encoding="utf-8") as f:
        hsk_data = json.load(f)

    seen = set(existing.keys())
    to_fetch = []

    # 1. All remaining HSK 5-9 words
    for item in hsk_data:
        w = item.get("s", "").strip()
        if not w or w in seen:
            continue
        forms = item.get("f") or []
        f0 = forms[0] if forms else {}
        py = re.sub(r"\s+", "", f0.get("i", {}).get("y", "").strip())
        eng = "; ".join((f0.get("m") or [])[:2])
        seen.add(w)
        to_fetch.append({"w": w, "p": py, "e": eng[:80]})

    # 2. All remaining single CJK characters occurring in the 30 episodes
    char_set = set()
    for fp in sorted(glob.glob(os.path.join(DATA_DIR, "ep*.json"))):
        with open(fp, encoding="utf-8") as f:
            for it in json.load(f)["items"]:
                for ch in it.get("zh", ""):
                    if "\u4e00" <= ch <= "\u9fff":
                        char_set.add(ch)
    for ch in sorted(char_set):
        if ch not in seen:
            seen.add(ch)
            to_fetch.append({"w": ch, "p": "", "e": ""})

    cache = {}
    if os.path.exists(CACHE_PATH):
        with open(CACHE_PATH, encoding="utf-8") as f:
            cache = json.load(f)

    remaining = [x for x in to_fetch if x["w"] not in cache]
    print(f"Existing: {len(existing)} | Total missing (HSK 5-9 + drama chars): {len(to_fetch)} | Remaining: {len(remaining)}", flush=True)

    batches = [remaining[i:i + BATCH_SIZE] for i in range(0, len(remaining), BATCH_SIZE)]

    def run_batch(bi, batch):
        prompt = f"""Provide concise Korean dictionary entries `[pinyin, korean_meaning]` for each Simplified Chinese word or single character below.
Rules:
- Use natural spoken Mandarin pinyin with tone marks (apply `不`/`一` sandhi: `bú`/`yí`/`yì`, and common neutral tones where applicable).
- Keep Korean meaning very concise (1–4 Korean words, e.g., `준비하다`, `연락하다`, `물방울`, `결심하다`).
- If `p`/`e` are empty (single character), give its most common pinyin and primary Korean meaning(s).

Input:
{json.dumps(batch, ensure_ascii=False)}

Return ONLY a valid JSON object: {{"word": ["pinyin", "뜻"]}}
"""
        res, model = call_gemini(prompt, api_key)
        return bi, res, model

    if batches:
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
            futs = [ex.submit(run_batch, bi, b) for bi, b in enumerate(batches)]
            for fut in as_completed(futs):
                bi, res, model = fut.result()
                added = 0
                if isinstance(res, dict):
                    for k, v in res.items():
                        if isinstance(v, list) and len(v) == 2 and v[0] and v[1]:
                            cache[k] = [str(v[0]).strip(), str(v[1]).strip()]
                            added += 1
                print(f"  [Batch {bi + 1}/{len(batches)}] {model}: +{added}", flush=True)
                with open(CACHE_PATH, "w", encoding="utf-8") as f:
                    json.dump(cache, f, ensure_ascii=False)

    merged = dict(existing)
    added_total = 0
    for k, v in cache.items():
        if k not in merged:
            merged[k] = v
            added_total += 1

    with open(DICT_PATH, "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, separators=(",", ":"))
    size_kb = os.path.getsize(DICT_PATH) / 1024
    print(f"\nMerged +{added_total} new entries -> dict.json now has {len(merged)} entries ({size_kb:.1f} KB)")

    # Verify 100% single-char coverage across all 30 episodes
    still_missing = [ch for ch in char_set if ch not in merged]
    print(f"30-episode single-char coverage: {len(char_set) - len(still_missing)} / {len(char_set)} ({len(still_missing)} missing)")


if __name__ == "__main__":
    main()
