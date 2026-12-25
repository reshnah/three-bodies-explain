import os
import re
import json
import glob
import time
import unicodedata
import requests

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
NOTES_PATH = os.path.join(BASE_DIR, "notes.json")
EPISODES_META_PATH = os.path.join(BASE_DIR, "episodes.json")

MODELS = [
    os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite-preview"),
    "gemini-3.1-flash-lite",
    "gemini-flash-lite-latest",
]


def norm_zh(s):
    return re.sub(r"[^\u4e00-\u9fff]", "", s or "")


def strip_for_compare(s):
    s = s.replace("ü", "v").replace("Ü", "v")
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z]", "", s.lower())


def normalize_punct(py):
    if not py:
        return py
    repls = [
        ("，", ", "),
        ("。", ". "),
        ("？", "? "),
        ("！", "! "),
        ("；", "; "),
        ("：", ": "),
        ("“", '"'),
        ("”", '"'),
        ("‘", "'"),
        ("’", "'"),
        ("（", " ("),
        ("）", ") "),
        ("、", ", "),
    ]
    for a, b in repls:
        py = py.replace(a, b)
    # Clean spacing around ASCII punctuation
    py = re.sub(r"\s+([,.?!;:])", r"\1", py)
    py = re.sub(r"([,.?!;:])(?=[^\s\"')\]♪])", r"\1 ", py)
    py = re.sub(r"[ \t]{2,}", " ", py).strip()
    return py


def is_syllable_spaced(zh, py):
    n_zh = len(norm_zh(zh))
    if n_zh < 6:
        return False
    toks = re.findall(r"[a-zA-ZüÜāáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜĀÁǍÀĒÉĚÈĪÍǏÌŌÓǑÒŪÚǓÙǕǗǙǛ]+", py)
    if not toks:
        return False
    return (len(toks) / n_zh) >= 0.85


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


def fix_duplicates():
    # 1. EP01 #109 trim trailing overlapped clause that belongs to #110
    p1 = os.path.join(DATA_DIR, "ep01.json")
    with open(p1, encoding="utf-8") as f:
        ep1 = json.load(f)
    items = ep1["items"]

    # Locate #109 by text (safe against index shifts)
    for it in items:
        if it["zh"].startswith("首先根本不用做成刀。只要用纳米材料"):
            it["zh"] = "首先根本不用做成刀。"
            it["pinyin"] = "Shǒuxiān gēnběn búyòng zuò chéng dāo."
            it["ko"] = "우선 애초에 칼로 만들 필요가 없어요."
            print("[DUP] Trimmed EP01 14:23 (#109) -> 首先根本不用做成刀。")
            break

    # Helper to merge exact/contained duplicate pair in a file
    def merge_pair(fn, pred_a, pred_b, keep="a"):
        fp = os.path.join(DATA_DIR, fn)
        with open(fp, encoding="utf-8") as f:
            data = json.load(f)
        arr = data["items"]
        new_arr = []
        i = 0
        merged_count = 0
        while i < len(arr):
            if i + 1 < len(arr) and pred_a(arr[i]) and pred_b(arr[i + 1]):
                a, b = arr[i], arr[i + 1]
                chosen = dict(a if keep == "a" else b)
                chosen["start"] = min(a["start"], b["start"])
                chosen["end"] = max(a["end"], b["end"])
                new_arr.append(chosen)
                print(f"[DUP] Merged {fn}: {a['start']:.2f}-{a['end']:.2f} & {b['start']:.2f}-{b['end']:.2f} -> {chosen['zh'][:35]}")
                i += 2
                merged_count += 1
            else:
                new_arr.append(arr[i])
                i += 1
        data["items"] = new_arr
        data["meta"]["total_lines"] = len(new_arr)
        with open(fp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return merged_count

    # Save ep01 trim first
    with open(p1, "w", encoding="utf-8") as f:
        json.dump(ep1, f, ensure_ascii=False, indent=2)

    merge_pair(
        "ep01.json",
        lambda x: x["zh"] == "我工作真的很忙。时间也没有那么多。",
        lambda x: x["zh"] == "我工作真的很忙，时间也没有那么多，所以不好意思。",
        keep="b",
    )
    merge_pair(
        "ep01.json",
        lambda x: x["zh"] == "也许有些人就是一辈子也无法理解科学家到底是什么样的人。",
        lambda x: x["zh"] == "也许有些人就是一辈子也无法理解科学家到底是什么样的人。",
        keep="a",
    )
    merge_pair(
        "ep01.json",
        lambda x: x["zh"] == "总之我告诉你，别去科学边界。",
        lambda x: x["zh"] == "总之我告诉你，别去科学边界。",
        keep="a",
    )
    merge_pair(
        "ep10.json",
        lambda x: norm_zh(x["zh"]) == "你为什么那么激动" and 590 <= x["start"] <= 593,
        lambda x: norm_zh(x["zh"]) == "你为什么那么激动" and 593 <= x["start"] <= 596,
        keep="a",
    )
    merge_pair(
        "ep23.json",
        lambda x: x["zh"] == "困扰你什么？" and 285 <= x["start"] <= 288,
        lambda x: x["zh"] == "困扰你什么？" and 287 <= x["start"] <= 290,
        keep="a",
    )


def fix_spacing(api_key):
    files = sorted(glob.glob(os.path.join(DATA_DIR, "ep*.json")))
    loaded = {}
    targets = []
    punct_fixed = 0

    for fp in files:
        fn = os.path.basename(fp)
        with open(fp, encoding="utf-8") as f:
            data = json.load(f)
        loaded[fn] = data
        for idx, it in enumerate(data["items"]):
            old_py = it.get("pinyin", "")
            norm_py = normalize_punct(old_py)
            if norm_py != old_py:
                it["pinyin"] = norm_py
                punct_fixed += 1
            if is_syllable_spaced(it.get("zh", ""), it.get("pinyin", "")):
                targets.append({
                    "id": f"{fn}:{idx}",
                    "fn": fn,
                    "idx": idx,
                    "zh": it["zh"],
                    "pinyin": it["pinyin"],
                })

    print(f"\n[SPACING] Normalized punctuation on {punct_fixed} lines.")
    print(f"[SPACING] Found {len(targets)} syllable-by-syllable spaced lines to regroup into words.")

    batch_size = 80
    regrouped = 0
    rejected = 0

    for bi in range(0, len(targets), batch_size):
        batch = targets[bi:bi + batch_size]
        slim = [{"id": t["id"], "zh": t["zh"], "pinyin": t["pinyin"]} for t in batch]
        prompt = f"""Reformat each "pinyin" string below from syllable-by-syllable spacing into standard natural Mandarin word-grouped Hanyu Pinyin (like textbook/subtitle style).
Rules:
1. Group syllables that form natural Chinese words together (e.g. `zhǐ yào yòng nà mǐ cái liào` -> `Zhǐyào yòng nàmǐ cáiliào`, `yí gè rén` -> `yígè rén`, `shén me bù néng` -> `shénme bù néng`, `kē xué biān jiè` -> `Kēxué Biānjiè`).
2. Capitalize the first letter of each sentence and proper nouns (e.g., Wāng Miǎo, Shǐ Qiáng, Yáng Dōng, Yè Wénjié, Dīng Yí).
3. Keep the EXACT same syllables, exact same spelling, and exact same tone marks (including 不/一 sandhi like bú/yí/yì). Do NOT add, delete, or translate words!
4. Use standard half-width punctuation (`,`, `.`, `?`, `!`).
5. Return ONLY a valid JSON array of objects: `[{{"id": "...", "pinyin": "..."}}]`.

Input:
{json.dumps(slim, ensure_ascii=False)}
"""
        res, model = call_gemini(prompt, api_key)
        res_map = {str(x.get("id")): str(x.get("pinyin", "")).strip() for x in res if isinstance(x, dict)}
        b_ok = 0
        b_rej = 0
        for t in batch:
            new_py = res_map.get(t["id"])
            if not new_py:
                b_rej += 1
                continue
            # Programmatic safety check: base toneless letters MUST match exactly
            if strip_for_compare(new_py) != strip_for_compare(t["pinyin"]):
                b_rej += 1
                continue
            loaded[t["fn"]]["items"][t["idx"]]["pinyin"] = normalize_punct(new_py)
            b_ok += 1
        regrouped += b_ok
        rejected += b_rej
        print(f"  [Batch {bi // batch_size + 1}/{(len(targets) + batch_size - 1) // batch_size}] {model}: ok={b_ok}, skipped={b_rej}", flush=True)
        time.sleep(1.0)

    for fn, data in loaded.items():
        fp = os.path.join(DATA_DIR, fn)
        with open(fp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    print(f"[SPACING] Regrouped={regrouped}, kept-original={rejected}")


def sync_metadata():
    # Sync root notes.json with data/ep01.json
    with open(os.path.join(DATA_DIR, "ep01.json"), encoding="utf-8") as f:
        ep01 = json.load(f)
    with open(NOTES_PATH, "w", encoding="utf-8") as f:
        json.dump(ep01, f, ensure_ascii=False, indent=2)

    # Update episodes.json total_lines
    with open(EPISODES_META_PATH, encoding="utf-8") as f:
        manifest = json.load(f)
    for ep in manifest["episodes"]:
        p = os.path.join(BASE_DIR, ep["notes"].replace("/", os.sep))
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        ep["total_lines"] = len(d["items"])
    with open(EPISODES_META_PATH, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print("Synced notes.json and episodes.json.")


def main():
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not set")
    fix_duplicates()
    fix_spacing(api_key)
    sync_metadata()


if __name__ == "__main__":
    main()
