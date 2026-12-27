import os
import json
import time
import requests

BASE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE, "data")
CACHE_DIR = os.path.join(BASE, "cues_cache")

MODELS = [
    os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite-preview"),
    "gemini-3.1-flash-lite",
    "gemini-flash-lite-latest",
]


def call_gemini(prompt, api_key):
    for model in MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": 0.0,
                "maxOutputTokens": 16384,
            },
        }
        for attempt in range(3):
            try:
                r = requests.post(url, json=payload, timeout=120)
                if r.status_code == 200:
                    return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"]), model
                time.sleep(2 * (attempt + 1))
            except Exception:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError("All models failed")


def fix_ep01_2551():
    p = os.path.join(DATA_DIR, "ep01.json")
    with open(p, encoding="utf-8") as f:
        ep1 = json.load(f)
    items = ep1["items"]
    new_items = []
    for i, it in enumerate(items):
        if i == 224 and it["zh"].startswith("这样挺好，我压根就不同意"):
            new_items.append({
                "start": 1549.64,
                "end": 1550.48,
                "zh": "这样挺好，",
                "pinyin": "Zhèyàng tǐng hǎo,",
                "ko": "이렇게 된 게 차라리 잘됐어,",
                "note": "단어: 挺(tǐng, 꽤/아주)\n회화: '挺好'는 '아주 좋다'라는 뜻으로 구어에서 정말 자주 써요.",
            })
            new_items.append({
                "start": 1551.92,
                "end": 1553.28,
                "zh": "我压根就不同意这个方案。",
                "pinyin": "Wǒ yāgēn jiù bù tóngyì zhège fāng'àn.",
                "ko": "난 애초에 이 방안에 반대했어.",
                "note": it["note"],
            })
        elif i == 225 and it["zh"].startswith("已经有那么多书呆子"):
            it["start"], it["end"] = 1554.00, 1558.72
            new_items.append(it)
        elif i == 226 and it["zh"].startswith("你说话确实不像"):
            it["start"], it["end"] = 1560.24, 1562.32
            new_items.append(it)
        elif i == 227 and it["zh"].startswith("我本来就不是"):
            it["start"], it["end"] = 1562.48, 1563.48
            new_items.append(it)
        elif i == 228 and it["zh"].startswith("那些学者的死因"):
            it["start"], it["end"] = 1565.48, 1570.52
            new_items.append(it)
        elif i == 229 and it["zh"].startswith("他们有自己的智慧"):
            it["start"], it["end"] = 1570.88, 1575.64
            new_items.append(it)
        else:
            new_items.append(it)

    ep1["items"] = new_items
    ep1["meta"]["total_lines"] = len(new_items)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(ep1, f, ensure_ascii=False, indent=2)
    with open(os.path.join(BASE, "notes.json"), "w", encoding="utf-8") as f:
        json.dump(ep1, f, ensure_ascii=False, indent=2)
    with open(os.path.join(BASE, "episodes.json"), encoding="utf-8") as f:
        meta = json.load(f)
    for ep in meta["episodes"]:
        if ep["ep"] == 1:
            ep["total_lines"] = len(new_items)
    with open(os.path.join(BASE, "episodes.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    print(f"EP01 25:49-26:15 fixed ({len(new_items)} lines).")


def fix_ep02_30_ends(api_key):
    candidates = []
    loaded = {}

    for ep in range(2, 31):
        dp = os.path.join(DATA_DIR, f"ep{ep:02d}.json")
        cp = os.path.join(CACHE_DIR, f"ep{ep:02d}.json")
        with open(dp, encoding="utf-8") as f:
            ep_data = json.load(f)
        with open(cp, encoding="utf-8") as f:
            cues = json.load(f)
        loaded[ep] = ep_data
        items = ep_data["items"]

        for i in range(1, len(items) - 1):
            prev_it, cur, next_it = items[i - 1], items[i], items[i + 1]
            if cur["start"] - prev_it["end"] > 1.2:
                continue
            after_cues = [
                c for c in cues
                if (cur["end"] - 0.1) <= c["start"] <= (next_it["start"] - 0.5)
                and (c["start"] - cur["end"]) <= 6.0
                and not c["text"].strip().startswith(("♪", "(", "="))
            ]
            if after_cues and len(after_cues) <= 2:
                cur_dur = cur["end"] - cur["start"]
                if len(cur["zh"]) >= 10 and cur_dur <= 4.0:
                    candidates.append({
                        "id": f"{ep}:{i}",
                        "ep": ep,
                        "idx": i,
                        "zh": cur["zh"],
                        "ko": cur["ko"],
                        "cur_end": cur["end"],
                        "next_start": next_it["start"],
                        "cues": [
                            {"end": round(c["start"] + c.get("duration", 1.5), 2), "en": c["text"]}
                            for c in after_cues
                        ],
                    })

    print(f"Checking {len(candidates)} clipped-end candidates across EP02-EP30...")
    updated = 0
    batch_size = 50
    for bi in range(0, len(candidates), batch_size):
        batch = candidates[bi:bi + batch_size]
        slim = [
            {"id": x["id"], "zh": x["zh"], "ko": x["ko"], "after_cues": x["cues"]}
            for x in batch
        ]
        prompt = f"""For each card below, decide whether the trailing English subtitle cue(s) in `after_cues` belong to the END of that Chinese dialogue line (`zh`/`ko`).
- If YES, return `"new_end"` equal to the `end` float of the last matching cue.
- If NO (the cue is a separate next sentence like "OK." / "What?" / a different speaker), return `"new_end": null`.

Input:
{json.dumps(slim, ensure_ascii=False)}

Return ONLY a valid JSON array: [{{"id": "...", "new_end": float | null}}].
"""
        res, model = call_gemini(prompt, api_key)
        res_map = {str(r["id"]): r.get("new_end") for r in res if isinstance(r, dict) and "id" in r}
        b_upd = 0
        for x in batch:
            ne = res_map.get(x["id"])
            if ne is None:
                continue
            ne = float(ne)
            if ne > x["cur_end"] and ne <= x["next_start"] - 0.05:
                loaded[x["ep"]]["items"][x["idx"]]["end"] = round(ne, 2)
                b_upd += 1
        updated += b_upd
        print(f"  [Batch {bi // batch_size + 1}/{(len(candidates) + batch_size - 1) // batch_size}] {model}: extended {b_upd}/{len(batch)}", flush=True)
        time.sleep(0.8)

    for ep, data in loaded.items():
        with open(os.path.join(DATA_DIR, f"ep{ep:02d}.json"), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"Extended end timestamps on {updated} cards across EP02-EP30.")


def main():
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not set")
    fix_ep01_2551()
    fix_ep02_30_ends(api_key)


if __name__ == "__main__":
    main()
