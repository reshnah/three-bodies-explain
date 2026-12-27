import os
import re
import json
import time
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DICT_PATH = os.path.join(BASE_DIR, "dict.json")
HSK_RAW_PATH = os.path.join(BASE_DIR, "hsk_raw.json")
CACHE_PATH = os.path.join(BASE_DIR, "dict_expand_cache.json")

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


def clean_pinyin(raw_py):
    """Remove spaces between syllables inside a single word from complete-hsk-vocabulary."""
    py = (raw_py or "").strip()
    # Keep tone marks, lowercase except proper nouns if any
    py = re.sub(r"\s+", "", py)
    return py


def main():
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not set")

    with open(DICT_PATH, encoding="utf-8") as f:
        existing = json.load(f)
    with open(HSK_RAW_PATH, encoding="utf-8") as f:
        hsk_data = json.load(f)

    # Select all missing words in HSK 2.0 (1-6) + HSK 3.0 (1-4)
    target_levels = {"o1", "o2", "o3", "o4", "o5", "o6", "n1", "n2", "n3", "n4"}
    seen = set(existing.keys())
    to_fetch = []
    for item in hsk_data:
        w = item.get("s", "").strip()
        if not w or w in seen:
            continue
        if not any(l in target_levels for l in item.get("l", [])):
            continue
        forms = item.get("f") or []
        f0 = forms[0] if forms else {}
        py = clean_pinyin(f0.get("i", {}).get("y", ""))
        eng = "; ".join((f0.get("m") or [])[:2])
        seen.add(w)
        to_fetch.append({"w": w, "p": py, "e": eng[:80]})

    # Load cache if resuming
    cache = {}
    if os.path.exists(CACHE_PATH):
        with open(CACHE_PATH, encoding="utf-8") as f:
            cache = json.load(f)

    remaining = [x for x in to_fetch if x["w"] not in cache]
    print(f"Existing dict: {len(existing)} | Target HSK 1-6 + 3.0(1-4) missing: {len(to_fetch)} | Remaining: {len(remaining)}", flush=True)

    batches = [remaining[i:i + BATCH_SIZE] for i in range(0, len(remaining), BATCH_SIZE)]

    def run_batch(bi, batch):
        prompt = f"""Translate each Chinese word below into a VERY CONCISE Korean dictionary meaning (1–4 Korean words, e.g. `연구하다`, `매우, 아주`, `문제`, `기쁨`).
Also check the pinyin `p` and output natural spoken Mandarin pinyin with:
- `不` sandhi (`bú` before 4th tone), `一` sandhi (`yí` before 4th tone, `yì` before 1/2/3rd tone)
- neutral tone for common words/suffixes (`ge`, `de`, `le`, `zi`, `men`, `shíhou`, `zhīdao`, `gàosu`, `míngbai`, `dìfang`, `péngyou`, `xǐhuan`, `rènshi`, `dōngxi`, `guānxi`, `shìqing`, `yìsi`)

Input (w=word, p=pinyin, e=english gloss):
{json.dumps(batch, ensure_ascii=False)}

Return ONLY a valid JSON object mapping each word `w` to `[pinyin, korean_meaning]`:
{{"word": ["pinyin", "뜻"]}}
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

    # Merge (existing curated Three-Body entries take top priority)
    merged = dict(existing)
    added_total = 0
    for k, v in cache.items():
        if k not in merged:
            merged[k] = v
            added_total += 1

    # Save minified dict.json
    with open(DICT_PATH, "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, separators=(",", ":"))
    size_kb = os.path.getsize(DICT_PATH) / 1024
    print(f"\nMerged +{added_total} new HSK entries -> dict.json now has {len(merged)} entries ({size_kb:.1f} KB)")

    # Quick sanity check on key HSK 4 words
    for w in ["安全", "按时", "按照", "保护", "保证", "抱歉", "笨", "比较", "毕业", "变化", "标准", "表达", "表格", "表扬", "宾馆", "并且", "博士", "不但", "不过", "不得不", "不管", "不仅", "部分", "擦", "猜", "材料", "参观", "餐厅", "厕所", "差不多", "长城", "长江", "尝", "场", "超过", "成功", "成为", "诚实", "乘坐", "吃惊", "重新", "抽烟", "出差", "出发", "出生", "出现", "厨房", "传真", "窗户", "词语", "从来", "粗心", "存", "错误"]:
        if w in merged:
            print(f"  HSK4 check {w}: {merged[w]}")


if __name__ == "__main__":
    main()
