import os
import json
import time
import math
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RAW_PATH = os.path.join(BASE_DIR, "raw_zh.json")
FILE_META_PATH = os.path.join(BASE_DIR, "gemini_file.json")
BATCH_DIR = os.path.join(BASE_DIR, "batches")
OUT_PATH = os.path.join(BASE_DIR, "notes.json")

MODEL = os.environ.get("GEMINI_MODEL", "gemini-3-flash-preview")
VIDEO_ID = "CzHJK4Qsrow"
VIDEO_TITLE = "《三体 Three-body》 제1화"
MAX_WORKERS = 1
CHUNK_SIZE = 38  # anchor cues per batch


def fmt_mmss(sec):
    sec = max(0, int(sec))
    return f"{sec // 60:02d}:{sec % 60:02d}"


def build_batches(raw_cues):
    batches = []
    n = len(raw_cues)
    for i in range(0, n, CHUNK_SIZE):
        cues = raw_cues[i:i + CHUNK_SIZE]
        start_t = max(0.0, cues[0]["start"] - 1.5)
        end_t = cues[-1]["start"] + cues[-1].get("duration", 2.0) + 1.5
        batches.append({
            "idx": len(batches),
            "start": round(start_t, 2),
            "end": round(end_t, 2),
            "cues": cues,
        })
    return batches


def process_batch(batch, file_uri, api_key):
    idx = batch["idx"]
    out_file = os.path.join(BATCH_DIR, f"batch_{idx:03d}.json")
    if os.path.exists(out_file):
        with open(out_file, encoding="utf-8") as f:
            cached = json.load(f)
        if isinstance(cached, list) and len(cached) > 0:
            return idx, cached, "cached"

    cues_json = json.dumps(batch["cues"], ensure_ascii=False)
    prompt = f"""Listen carefully to the Chinese drama audio ("Three-Body" / 三体 Episode 1) ONLY between {fmt_mmss(batch['start'])} ({batch['start']}s) and {fmt_mmss(batch['end'])} ({batch['end']}s).
Below are the official English subtitle cues with exact timestamps as reference anchors for this window:
{cues_json}

Rules:
1. Merge split sentence fragments into natural, readable complete Chinese dialogue lines (keep timestamps tightly accurate to when each sentence is spoken).
2. Output ONLY spoken Chinese dialogue (or sung lyrics if meaningful, prefixed with ♪). Skip pure sound/title-card-only cues like "=Three-Body=" or empty silences.
3. For key recurring character names use exact drama names: 汪淼 (Wāng Miǎo), 史强/史队 (Shǐ Qiáng / Shǐ duì), 丁仪 (Dīng Yí), 杨冬 (Yáng Dōng), 叶文洁 (Yè Wénjié), 申玉菲 (Shēn Yùfēi), 常伟思 (Cháng Wěisī), 科学边界 (Kēxué Biānjiè), 三体 (Sāntǐ).
4. For EVERY item return a JSON object with exact keys:
   - "start": float (seconds)
   - "end": float (seconds, must be > start)
   - "zh": string (exact Simplified Chinese heard in the audio)
   - "pinyin": string (accurate Hanyu Pinyin with tone marks)
   - "ko": string (natural Korean translation matching speaker politeness/tone)
   - "note": string (concise, genuinely useful Korean study note explaining key vocab, idioms, colloquial grammar, or sci-fi terminology; use "" for trivial 1-word replies like "是", "喂", "好")
5. Output a valid JSON array only. Do NOT duplicate lines outside {batch['start']}s–{batch['end']}s.
"""

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent?key={api_key}"
    payload = {
        "contents": [{
            "parts": [
                {"file_data": {"mime_type": "audio/mp4", "file_uri": file_uri}},
                {"text": prompt},
            ]
        }],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.2,
        },
    }

    last_err = None
    for attempt in range(5):
        try:
            r = requests.post(url, json=payload, timeout=180)
            if r.status_code == 429 or r.status_code >= 500:
                last_err = f"HTTP {r.status_code}: {r.text[:200]}"
                time.sleep(8 * (attempt + 1))
                continue
            if r.status_code != 200:
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
            text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            items = json.loads(text)
            if not isinstance(items, list):
                raise ValueError("Response is not a JSON array")
            clean = []
            for it in items:
                if not isinstance(it, dict) or not it.get("zh"):
                    continue
                s = float(it.get("start", batch["start"]))
                e = float(it.get("end", s + 2.0))
                if e <= s:
                    e = s + 1.5
                clean.append({
                    "start": round(s, 2),
                    "end": round(e, 2),
                    "zh": str(it.get("zh", "")).strip(),
                    "pinyin": str(it.get("pinyin", "")).strip(),
                    "ko": str(it.get("ko", "")).strip(),
                    "note": str(it.get("note", "")).strip(),
                })
            with open(out_file, "w", encoding="utf-8") as f:
                json.dump(clean, f, ensure_ascii=False, indent=2)
            return idx, clean, "ok"
        except Exception as exc:
            last_err = str(exc)
            time.sleep(2 * (attempt + 1))

    raise RuntimeError(f"Batch {idx} failed after retries: {last_err}")


def merge_and_dedup(all_items):
    all_items.sort(key=lambda x: (x["start"], x["end"]))
    merged = []
    for item in all_items:
        if merged:
            prev = merged[-1]
            # Deduplicate near-identical overlapping boundary lines
            if abs(item["start"] - prev["start"]) < 0.8 and item["zh"] == prev["zh"]:
                continue
            if item["start"] < prev["end"] - 0.1 and prev["end"] > prev["start"]:
                prev["end"] = round(max(prev["start"] + 0.5, item["start"] - 0.05), 2)
        merged.append(item)
    return merged


def main():
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set.")

    os.makedirs(BATCH_DIR, exist_ok=True)
    with open(RAW_PATH, encoding="utf-8") as f:
        raw_cues = json.load(f)
    with open(FILE_META_PATH, encoding="utf-8") as f:
        file_meta = json.load(f)
    file_uri = file_meta["uri"]

    batches = build_batches(raw_cues)
    print(f"Total cues: {len(raw_cues)}, Batches: {len(batches)}, Model: {MODEL}")

    results = {}
    errors = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        futs = {ex.submit(process_batch, b, file_uri, api_key): b for b in batches}
        for fut in as_completed(futs):
            b = futs[fut]
            try:
                idx, items, status = fut.result()
                results[idx] = items
                print(f"  [Batch {idx:02d}/{len(batches)-1:02d}] {fmt_mmss(b['start'])}-{fmt_mmss(b['end'])} -> {len(items)} lines ({status})", flush=True)
            except Exception as exc:
                errors.append((b["idx"], str(exc)))
                print(f"  [Batch {b['idx']:02d}] ERROR: {exc}", flush=True)

    if errors:
        print(f"WARNING: {len(errors)} batches failed:", errors)

    all_items = []
    for i in sorted(results.keys()):
        all_items.extend(results[i])

    merged = merge_and_dedup(all_items)
    payload = {
        "meta": {
            "video_id": VIDEO_ID,
            "title": VIDEO_TITLE,
            "model": MODEL,
            "total_lines": len(merged),
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        },
        "items": merged,
    }
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"Saved {len(merged)} lines to {OUT_PATH}")


if __name__ == "__main__":
    main()
