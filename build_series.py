import os
import sys
import json
import time
import subprocess
import requests
from youtube_transcript_api import YouTubeTranscriptApi

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PLAYLIST_PATH = os.path.join(BASE_DIR, "playlist.json")
DATA_DIR = os.path.join(BASE_DIR, "data")
AUDIO_DIR = os.path.join(BASE_DIR, "audio")
BATCH_DIR = os.path.join(BASE_DIR, "batches_v2")
EPISODES_META_PATH = os.path.join(BASE_DIR, "episodes.json")

# Priority order of models (flash-lite has generous free quota & great quality)
MODELS = [
    os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite-preview"),
    "gemini-3.1-flash-lite",
    "gemini-flash-lite-latest",
    "gemini-flash-latest",
    "gemini-3-flash-preview",
]
# Deduplicate while preserving order
MODELS = list(dict.fromkeys([m for m in MODELS if m]))

KO_TITLES = {
    1: "제1화: 자살자 명단에 충격받은 왕먀오",
    2: "제2화: 뒤집힌 왕먀오의 물리학 상식",
    3: "제3화: 왕먀오 눈앞에 나타난 카운트다운",
    4: "제4화: 선위페이에게 선전포고한 왕먀오",
    5: "제5화: 우주의 깜빡임을 목격한 왕먀오",
    6: "제6화: 카운트다운 사진을 본 창웨이스",
    7: "제7화: 삼체 게임에 접속한 왕먀오",
    8: "제8화: 난관에 부딪힌 과학자 보호 계획",
    9: "제9화: 후샤오시를 심문하는 창웨이스",
    10: "제10화: 하방지에서 바이무린을 만난 예원제",
    11: "제11화: 고통스러운 과거를 회상하는 예원제",
    12: "제12화: 왕먀오에게 이중 껍질 모델을 소개한 묵자",
    13: "제13화: 홍안 기지의 과거를 떠올리는 예원제",
    14: "제14화: 레이즈청에게 다시 기용된 예원제",
    15: "제15화: 삼체 세계의 기본 구조를 밝힌 왕먀오",
    16: "제16화: 게임 속 삼연일 기적을 목격한 왕먀오",
    17: "제17화: 폐쇄된 홍안 기지를 찾은 예원제와 왕먀오",
    18: "제18화: 홍안 기지의 진짜 목적을 알게 된 예원제",
    19: "제19화: 에반스와 맞선 예원제",
    20: "제20화: 삼체 게임에 들어간 왕먀오와 웨이청의 연구",
    21: "제21화: 삼체 게임 오프라인 모임에 참석한 왕먀오",
    22: "제22화: 삼체 게임을 강제 중단시킨 창웨이스",
    23: "제23화: ETO 내 강림파를 숙청하는 예원제",
    24: "제24화: 태양을 증폭기로 신호를 보낸 예원제",
    25: "제25화: 체포되어 법정에 선 예원제",
    26: "제26화: 레이즈청 살해를 자백한 예원제",
    27: "제27화: 조직 설립 과정을 털어놓은 예원제",
    28: "제28화: 양둥의 자살 이유를 밝힌 예원제",
    29: "제29화: 심판의 날 해체를 목격한 왕먀오",
    30: "제30화: 홍안 기지로 돌아온 예원제",
}

TSC3_GUIDE = """Target learner: Korean beginner aiming for TSC Level 3 (roughly HSK 2–3).
Write every "note" in friendly, easy-to-read Korean using concise structured lines (omit sections that are genuinely not applicable; keep "" only for ultra-simple 1-word interjections like "喂", "好", "是", "嗯"):
- 단어: 핵심 단어 2~4개를 `한자(병음, 뜻)` 형식으로 쉽게 풀이 (중급 이상 어려운 단어는 꼭 뜻과 발음을 풀어주기)
- 문법: 기초 문법/패턴이 보이면 공식처럼 아주 쉽게 설명 (예: `跟 A 一样: A와 똑같다`, `把 + 목적어 + 동사`, `~完: ~을 다 끝내다`, `没 + 동사: ~하지 않았다`, `越~越~`, `一边~一边~`, `既~又~` 등)
- 회화: TSC 3급 말하기 시험이나 일상 회화에 바로 응용할 수 있는 짧은 팁/비슷한 쉬운 표현 1줄 (해당될 때만)
Keep each note crisp (2–4 short lines separated by \\n), never overly academic."""


def fmt_mmss(sec):
    sec = max(0, int(sec))
    return f"{sec // 60:02d}:{sec % 60:02d}"


def call_gemini(parts, api_key, max_output_tokens=32768):
    last_err = None
    for model in MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = {
            "contents": [{"parts": parts}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": 0.2,
                "maxOutputTokens": max_output_tokens,
            },
        }
        for attempt in range(3):
            try:
                r = requests.post(url, json=payload, timeout=240)
                if r.status_code == 429:
                    last_err = f"{model} 429"
                    if "limit: 0" in r.text or "quota" in r.text.lower():
                        # Skip immediately to next model on daily quota
                        if attempt >= 1:
                            break
                    time.sleep(4 * (attempt + 1))
                    continue
                if r.status_code == 404:
                    last_err = f"{model} 404"
                    break
                if r.status_code >= 500:
                    last_err = f"{model} {r.status_code}"
                    time.sleep(4 * (attempt + 1))
                    continue
                if r.status_code != 200:
                    raise RuntimeError(f"{model} HTTP {r.status_code}: {r.text[:250]}")
                data = r.json()
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                return json.loads(text), model
            except Exception as exc:
                last_err = f"{model}: {exc}"
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"All models failed. Last error: {last_err}")


def upload_audio_to_gemini(audio_path, api_key):
    size = os.path.getsize(audio_path)
    init_url = f"https://generativelanguage.googleapis.com/upload/v1beta/files?key={api_key}"
    headers = {
        "X-Goog-Upload-Protocol": "resumable",
        "X-Goog-Upload-Command": "start",
        "X-Goog-Upload-Header-Content-Length": str(size),
        "X-Goog-Upload-Header-Content-Type": "audio/mp4",
        "Content-Type": "application/json",
    }
    r = requests.post(init_url, headers=headers, json={"file": {"display_name": os.path.basename(audio_path)}}, timeout=30)
    r.raise_for_status()
    upload_url = r.headers["X-Goog-Upload-URL"]
    with open(audio_path, "rb") as f:
        body = f.read()
    r2 = requests.post(
        upload_url,
        headers={
            "Content-Length": str(size),
            "X-Goog-Upload-Offset": "0",
            "X-Goog-Upload-Command": "upload, finalize",
        },
        data=body,
        timeout=240,
    )
    r2.raise_for_status()
    info = r2.json()["file"]
    name = info["name"]
    for _ in range(40):
        st = requests.get(f"https://generativelanguage.googleapis.com/v1beta/{name}?key={api_key}", timeout=20).json()
        if st.get("state") == "ACTIVE":
            return info
        if st.get("state") == "FAILED":
            raise RuntimeError(f"File processing failed: {st}")
        time.sleep(2)
    return info


def delete_gemini_file(file_name, api_key):
    try:
        requests.delete(f"https://generativelanguage.googleapis.com/v1beta/{file_name}?key={api_key}", timeout=15)
    except Exception:
        pass


def fetch_cues(vid):
    api = YouTubeTranscriptApi()
    tl = api.list(vid)
    t = tl.find_transcript(["en", "zh-CN"])
    data = t.fetch()
    return [{"start": round(s.start, 2), "duration": round(s.duration, 2), "text": s.text} for s in data]


def download_audio(vid, out_path):
    if os.path.exists(out_path) and os.path.getsize(out_path) > 1000000:
        return
    url = f"https://youtu.be/{vid}"
    template = os.path.splitext(out_path)[0] + ".%(ext)s"
    last_err = ""
    for fmt in ["139", "ba[ext=m4a][abr<=96]/ba[ext=m4a]/ba", "139-drc", "249"]:
        cmd = ["yt-dlp", "-q", "--no-warnings", "-f", fmt, "-o", template, url]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 500000:
            return
        last_err = res.stderr[:300]
        # Clean partial file if any
        if os.path.exists(out_path) and os.path.getsize(out_path) < 500000:
            os.remove(out_path)
    raise RuntimeError(f"yt-dlp failed for {vid}: {last_err}")


def merge_and_dedup(all_items):
    all_items.sort(key=lambda x: (x["start"], x["end"]))
    merged = []
    for item in all_items:
        if merged:
            prev = merged[-1]
            if abs(item["start"] - prev["start"]) < 0.8 and item["zh"] == prev["zh"]:
                continue
            if item["start"] < prev["end"] - 0.1 and prev["end"] > prev["start"]:
                prev["end"] = round(max(prev["start"] + 0.5, item["start"] - 0.05), 2)
        merged.append(item)
    return merged


def upgrade_ep1(api_key):
    ep1_out = os.path.join(DATA_DIR, "ep01.json")
    notes_path = os.path.join(BASE_DIR, "notes.json")
    with open(notes_path, encoding="utf-8") as f:
        ep1 = json.load(f)
    items = ep1["items"]
    print(f"[EP01] Upgrading {len(items)} existing lines to TSC3 beginner notes...", flush=True)

    bdir = os.path.join(BATCH_DIR, "ep01")
    os.makedirs(bdir, exist_ok=True)
    chunk_size = 90
    upgraded_map = {}

    for ci in range(0, len(items), chunk_size):
        chunk = items[ci:ci + chunk_size]
        cfile = os.path.join(bdir, f"chunk_{ci // chunk_size:02d}.json")
        if os.path.exists(cfile):
            with open(cfile, encoding="utf-8") as f:
                res = json.load(f)
            print(f"  [EP01 chunk {ci // chunk_size}] cached ({len(res)} notes)", flush=True)
        else:
            slim = [{"id": ci + k, "zh": it["zh"], "pinyin": it["pinyin"], "ko": it["ko"]} for k, it in enumerate(chunk)]
            prompt = f"""You are a friendly Chinese tutor teaching Korean beginners preparing for TSC Level 3 (HSK 2–3).
Upgrade the "note" field for EVERY dialogue line below.
{TSC3_GUIDE}

Input lines:
{json.dumps(slim, ensure_ascii=False)}

Output a JSON array of objects with exact keys:
- "id": integer (same as input id)
- "note": string (beginner-friendly Korean explanation with 단어 / 문법 / 회화 lines as appropriate; "" only for trivial 1-word replies)
"""
            res, used_model = call_gemini([{"text": prompt}], api_key, max_output_tokens=32768)
            with open(cfile, "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False, indent=2)
            print(f"  [EP01 chunk {ci // chunk_size}] done via {used_model} ({len(res)} notes)", flush=True)
            time.sleep(1.5)

        for obj in res:
            if isinstance(obj, dict) and "id" in obj:
                upgraded_map[int(obj["id"])] = str(obj.get("note", "")).strip()

    for idx, it in enumerate(items):
        if idx in upgraded_map:
            it["note"] = upgraded_map[idx]

    ep1["meta"]["ep"] = 1
    ep1["meta"]["title"] = f"《三体》 {KO_TITLES[1]}"
    ep1["meta"]["level"] = "TSC 3급 초급"
    ep1["meta"]["total_lines"] = len(items)
    ep1["meta"]["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")

    with open(ep1_out, "w", encoding="utf-8") as f:
        json.dump(ep1, f, ensure_ascii=False, indent=2)
    with open(notes_path, "w", encoding="utf-8") as f:
        json.dump(ep1, f, ensure_ascii=False, indent=2)
    print(f"[EP01] Saved upgraded {len(items)} lines -> data/ep01.json & notes.json", flush=True)


def process_episode(ep_num, ep_info, api_key):
    vid = ep_info["id"]
    duration = ep_info.get("duration", 0)
    out_path = os.path.join(DATA_DIR, f"ep{ep_num:02d}.json")
    if os.path.exists(out_path):
        with open(out_path, encoding="utf-8") as f:
            existing = json.load(f)
        if existing.get("items") and len(existing["items"]) >= 120:
            print(f"[EP{ep_num:02d}] Already exists ({len(existing['items'])} lines), skipping.", flush=True)
            return existing["meta"]

    print(f"\n[EP{ep_num:02d}] {vid} ({duration}s) - Fetching subtitles & audio...", flush=True)
    cues = fetch_cues(vid)
    audio_path = os.path.join(AUDIO_DIR, f"ep{ep_num:02d}.m4a")
    download_audio(vid, audio_path)

    # Split into 5 chunks (~8-9 min each) -> low API call count, safe output size
    num_chunks = 5
    chunk_len = (len(cues) + num_chunks - 1) // num_chunks
    bdir = os.path.join(BATCH_DIR, f"ep{ep_num:02d}")
    os.makedirs(bdir, exist_ok=True)

    # Check if we even need to upload audio
    missing_chunks = [i for i in range(num_chunks) if not os.path.exists(os.path.join(bdir, f"chunk_{i:02d}.json"))]
    file_info = None
    if missing_chunks:
        print(f"  Uploading {os.path.basename(audio_path)} ({os.path.getsize(audio_path)//1024//1024}MB) to Gemini File API...", flush=True)
        file_info = upload_audio_to_gemini(audio_path, api_key)

    all_items = []
    try:
        for i in range(num_chunks):
            c_cues = cues[i * chunk_len:(i + 1) * chunk_len]
            if not c_cues:
                continue
            cfile = os.path.join(bdir, f"chunk_{i:02d}.json")
            if os.path.exists(cfile):
                with open(cfile, encoding="utf-8") as f:
                    items = json.load(f)
                print(f"  [EP{ep_num:02d} chunk {i+1}/{num_chunks}] cached ({len(items)} lines)", flush=True)
            else:
                start_t = max(0.0, round(c_cues[0]["start"] - 1.5, 2))
                end_t = round(c_cues[-1]["start"] + c_cues[-1].get("duration", 2.0) + 1.5, 2)
                prompt = f"""Listen carefully to the Chinese drama audio ("Three-Body" / 三体 Episode {ep_num}) ONLY between {fmt_mmss(start_t)} ({start_t}s) and {fmt_mmss(end_t)} ({end_t}s).
Below are the official English subtitle cues with exact timestamps as reference anchors for this window:
{json.dumps(c_cues, ensure_ascii=False)}

Rules:
1. Merge split sentence fragments into natural, readable complete Chinese dialogue lines (keep timestamps tightly accurate to when each sentence is spoken).
2. Output ONLY spoken Chinese dialogue (or meaningful sung lyrics prefixed with ♪). Skip title cards like "=Three-Body=".
3. Key character names: 汪淼 (Wāng Miǎo), 史强/史队 (Shǐ Qiáng / Shǐ duì), 丁仪 (Dīng Yí), 杨冬 (Yáng Dōng), 叶文洁 (Yè Wénjié), 申玉菲 (Shēn Yùfēi), 常伟思 (Cháng Wěisī), 魏成 (Wèi Chéng), 潘寒 (Pān Hán), 白沐霖 (Bái Mùlín), 科学边界 (Kēxué Biānjiè), 三体 (Sāntǐ).
4. {TSC3_GUIDE}
5. Output a valid JSON array ONLY. Each object must have exact keys:
   - "start": float (seconds)
   - "end": float (seconds, > start)
   - "zh": string (exact Simplified Chinese heard in the audio)
   - "pinyin": string (accurate Hanyu Pinyin with tone marks)
   - "ko": string (natural Korean translation matching speaker politeness/tone)
   - "note": string (TSC Level 3 beginner-friendly Korean note with 단어/문법/회화 lines)
"""
                parts = [
                    {"file_data": {"mime_type": "audio/mp4", "file_uri": file_info["uri"]}},
                    {"text": prompt},
                ]
                raw_items, used_model = call_gemini(parts, api_key, max_output_tokens=32768)
                items = []
                for it in raw_items:
                    if not isinstance(it, dict) or not it.get("zh"):
                        continue
                    s = float(it.get("start", start_t))
                    e = float(it.get("end", s + 2.0))
                    if e <= s:
                        e = s + 1.5
                    items.append({
                        "start": round(s, 2),
                        "end": round(e, 2),
                        "zh": str(it.get("zh", "")).strip(),
                        "pinyin": str(it.get("pinyin", "")).strip(),
                        "ko": str(it.get("ko", "")).strip(),
                        "note": str(it.get("note", "")).strip(),
                    })
                if len(items) == 0:
                    # Retry once on empty output
                    raw_items, used_model = call_gemini(parts, api_key, max_output_tokens=32768)
                    for it in raw_items:
                        if not isinstance(it, dict) or not it.get("zh"):
                            continue
                        s = float(it.get("start", start_t))
                        e = float(it.get("end", s + 2.0))
                        if e <= s:
                            e = s + 1.5
                        items.append({
                            "start": round(s, 2),
                            "end": round(e, 2),
                            "zh": str(it.get("zh", "")).strip(),
                            "pinyin": str(it.get("pinyin", "")).strip(),
                            "ko": str(it.get("ko", "")).strip(),
                            "note": str(it.get("note", "")).strip(),
                        })
                with open(cfile, "w", encoding="utf-8") as f:
                    json.dump(items, f, ensure_ascii=False, indent=2)
                print(f"  [EP{ep_num:02d} chunk {i+1}/{num_chunks}] {fmt_mmss(start_t)}-{fmt_mmss(end_t)} -> {len(items)} lines ({used_model})", flush=True)
                time.sleep(1.5)
            all_items.extend(items)
    finally:
        if file_info:
            delete_gemini_file(file_info["name"], api_key)

    merged = merge_and_dedup(all_items)
    meta = {
        "ep": ep_num,
        "video_id": vid,
        "title": f"《三体》 {KO_TITLES.get(ep_num, f'제{ep_num}화')}",
        "short_title": KO_TITLES.get(ep_num, f"제{ep_num}화"),
        "duration": duration,
        "level": "TSC 3급 초급",
        "total_lines": len(merged),
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "items": merged}, f, ensure_ascii=False, indent=2)
    print(f"[EP{ep_num:02d}] Saved {len(merged)} lines -> data/ep{ep_num:02d}.json", flush=True)
    # Remove local audio file after successful save to keep OneDrive clean
    if os.path.exists(audio_path) and len(merged) >= 80:
        try:
            os.remove(audio_path)
        except Exception:
            pass
    return meta


def write_episodes_manifest(playlist_entries):
    manifest = []
    for i in range(1, len(playlist_entries) + 1):
        p = os.path.join(DATA_DIR, f"ep{i:02d}.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            m = d.get("meta", {})
            manifest.append({
                "ep": i,
                "video_id": playlist_entries[i - 1]["id"],
                "title": KO_TITLES.get(i, f"제{i}화"),
                "duration": playlist_entries[i - 1].get("duration", 0),
                "notes": f"data/ep{i:02d}.json",
                "total_lines": m.get("total_lines", len(d.get("items", []))),
            })
    with open(EPISODES_META_PATH, "w", encoding="utf-8") as f:
        json.dump({"playlist_title": "《三体 Three-body》 TSC 3급 중국어 해설", "episodes": manifest}, f, ensure_ascii=False, indent=2)
    print(f"Updated episodes.json with {len(manifest)} episodes.", flush=True)


def main():
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set.")

    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(AUDIO_DIR, exist_ok=True)
    os.makedirs(BATCH_DIR, exist_ok=True)

    with open(PLAYLIST_PATH, encoding="utf-8") as f:
        playlist_entries = json.load(f)[:30]

    args = sys.argv[1:]
    if "upgrade-ep1" in args:
        upgrade_ep1(api_key)
        write_episodes_manifest(playlist_entries)
        return

    if args:
        targets = [int(x) for x in args]
    else:
        targets = list(range(2, 11))

    for ep_num in targets:
        try:
            process_episode(ep_num, playlist_entries[ep_num - 1], api_key)
            write_episodes_manifest(playlist_entries)
        except Exception as exc:
            print(f"[EP{ep_num:02d}] FAILED: {exc}", flush=True)


if __name__ == "__main__":
    main()
