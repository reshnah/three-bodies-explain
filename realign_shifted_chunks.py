import os
import json
import time
import requests

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
BATCH_DIR = os.path.join(BASE_DIR, "batches_v2")
CACHE_DIR = os.path.join(BASE_DIR, "cues_cache")

MODELS = [
    os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite-preview"),
    "gemini-3.1-flash-lite",
    "gemini-flash-lite-latest",
]

# Only the 14 chunks that failed the bounds check
TARGETS = [
    (5, 2), (5, 3),
    (9, 4),
    (13, 0),
    (14, 1), (14, 2),
    (17, 2), (17, 3),
    (21, 3), (21, 4),
    (22, 0),
    (23, 0),
    (27, 2),
    (30, 1),
]


def call_gemini(prompt, api_key):
    last_err = None
    for model in MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": 0.1,
                "maxOutputTokens": 16384,
            },
        }
        for attempt in range(3):
            try:
                r = requests.post(url, json=payload, timeout=180)
                if r.status_code == 429 or r.status_code >= 500:
                    last_err = f"{model} {r.status_code}"
                    time.sleep(3 * (attempt + 1))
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

    # Group target chunks by episode
    by_ep = {}
    for ep, ci in TARGETS:
        by_ep.setdefault(ep, []).append(ci)

    for ep, chunk_indices in sorted(by_ep.items()):
        data_path = os.path.join(DATA_DIR, f"ep{ep:02d}.json")
        cues_path = os.path.join(CACHE_DIR, f"ep{ep:02d}.json")
        with open(data_path, encoding="utf-8") as f:
            ep_data = json.load(f)
        with open(cues_path, encoding="utf-8") as f:
            cues = json.load(f)

        items = ep_data["items"]
        # Index items by zh text (list of indices to handle rare dup text)
        zh_to_indices = {}
        for idx, it in enumerate(items):
            zh_to_indices.setdefault(it["zh"], []).append(idx)

        chunk_len = (len(cues) + 4) // 5
        updated_total = 0

        for ci in chunk_indices:
            c_cues = cues[ci * chunk_len:(ci + 1) * chunk_len]
            cs = round(c_cues[0]["start"], 2)
            ce = round(c_cues[-1]["start"] + c_cues[-1].get("duration", 2.0), 2)
            cf = os.path.join(BATCH_DIR, f"ep{ep:02d}", f"chunk_{ci:02d}.json")
            with open(cf, encoding="utf-8") as f:
                c_items = json.load(f)

            # Match each chunk item back to its index in data/epXX.json
            matched = []
            used_idxs = set()
            for k, cit in enumerate(c_items):
                cands = zh_to_indices.get(cit["zh"], [])
                pick = next((x for x in cands if x not in used_idxs), None)
                if pick is not None:
                    used_idxs.add(pick)
                    matched.append((k, pick, cit["zh"], cit["ko"]))

            if not matched:
                print(f"[EP{ep:02d} chunk_{ci:02d}] No matched items, skipping.")
                continue

            slim_lines = [{"id": k, "zh": zh, "ko": ko} for k, _, zh, ko in matched]
            slim_cues = [
                {"start": round(c["start"], 2), "end": round(c["start"] + c.get("duration", 2.0), 2), "en": c["text"]}
                for c in c_cues
            ]
            prompt = f"""Match each Chinese/Korean dialogue line to its EXACT official English subtitle cue timestamp(s) below.
CRITICAL: Copy the exact float seconds from the "start" and "end" fields of the matching cue(s). NEVER invent numbers, NEVER remove colons, NEVER go outside [{cs}, {ce}].

Official English subtitle cues (float seconds):
{json.dumps(slim_cues, ensure_ascii=False)}

Dialogue lines to align:
{json.dumps(slim_lines, ensure_ascii=False)}

Return ONLY a valid JSON array: [{{"id": int, "start": float, "end": float}}].
"""
            res, model = call_gemini(prompt, api_key)
            res_map = {int(x["id"]): (float(x["start"]), float(x["end"])) for x in res if isinstance(x, dict) and "id" in x}

            ok = 0
            for k, data_idx, _, _ in matched:
                if k not in res_map:
                    continue
                s, e = res_map[k]
                # Safety clamp to chunk bounds
                if s < cs - 5.0 or s > ce + 5.0:
                    continue
                if e <= s:
                    e = s + 2.0
                items[data_idx]["start"] = round(s, 2)
                items[data_idx]["end"] = round(min(ce + 5.0, e), 2)
                ok += 1
            updated_total += ok
            print(f"[EP{ep:02d} chunk_{ci:02d}] realigned {ok}/{len(matched)} lines inside [{cs:.1f}-{ce:.1f}] via {model}", flush=True)
            time.sleep(1.0)

        # Sort chronologically and resolve any minor end overlaps
        items.sort(key=lambda x: (x["start"], x["end"]))
        for i in range(len(items) - 1):
            if items[i]["end"] >= items[i + 1]["start"]:
                items[i]["end"] = round(max(items[i]["start"] + 0.3, items[i + 1]["start"] - 0.05), 2)

        ep_data["items"] = items
        ep_data["meta"]["total_lines"] = len(items)
        with open(data_path, "w", encoding="utf-8") as f:
            json.dump(ep_data, f, ensure_ascii=False, indent=2)
        print(f"  -> Saved data/ep{ep:02d}.json (realigned {updated_total} lines)", flush=True)


if __name__ == "__main__":
    main()
