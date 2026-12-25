import os
import json
import time
from collections import Counter
from youtube_transcript_api import YouTubeTranscriptApi

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
CACHE_DIR = os.path.join(BASE_DIR, "cues_cache")
EPISODES_META = os.path.join(BASE_DIR, "episodes.json")


def fetch_or_load_cues(ep_num, vid, api):
    os.makedirs(CACHE_DIR, exist_ok=True)
    cp = os.path.join(CACHE_DIR, f"ep{ep_num:02d}.json")
    if os.path.exists(cp):
        with open(cp, encoding="utf-8") as f:
            return json.load(f)
    tl = api.list(vid)
    t = tl.find_transcript(["en", "zh-CN"])
    raw = t.fetch()
    cues = [{"start": round(s.start, 2), "duration": round(s.duration, 2), "text": s.text} for s in raw]
    with open(cp, "w", encoding="utf-8") as f:
        json.dump(cues, f, ensure_ascii=False)
    time.sleep(0.3)
    return cues


def audit_episode(ep_num, vid, notes_rel, api):
    p = os.path.join(BASE_DIR, notes_rel.replace("/", os.sep))
    with open(p, encoding="utf-8") as f:
        items = json.load(f)["items"]
    cues = fetch_or_load_cues(ep_num, vid, api)
    if not cues:
        return {"ep": ep_num, "err": "no cues"}

    # 1. Exact match rate (within 0.35s of an official cue)
    exact_hits = 0
    far_items = []
    for i, it in enumerate(items):
        s = it["start"]
        nearest = min(cues, key=lambda c: abs(c["start"] - s))
        delta = s - nearest["start"]
        if abs(delta) <= 0.35:
            exact_hits += 1
        elif abs(delta) > 2.5:
            far_items.append((i, s, nearest["start"], round(delta, 2), it["zh"][:24]))

    # 2. Repeated fractional `.XX` runs (len >= 4)
    fracs = [round(it["start"] - int(it["start"]), 2) for it in items]
    frac_runs = []
    i = 0
    while i < len(fracs):
        j = i + 1
        while j < len(fracs) and fracs[j] == fracs[i]:
            j += 1
        if j - i >= 4 and fracs[i] not in (0.0, 0.5):
            frac_runs.append((i, j - 1, fracs[i], round(items[i]["start"], 2), round(items[j - 1]["start"], 2)))
        i = j

    # 3. Constant-offset blocks: for non-exact items, find exact `.XX` match within +-90s
    offsets = []
    offset_items = []
    for i, it in enumerate(items):
        s = it["start"]
        if any(abs(c["start"] - s) <= 0.35 for c in cues):
            continue
        frac = round(s - int(s), 2)
        if frac == 0.0:
            continue
        cands = [c for c in cues if abs(round(c["start"] - int(c["start"]), 2) - frac) < 0.015 and abs(c["start"] - s) <= 90]
        if cands:
            best = min(cands, key=lambda c: abs(c["start"] - s))
            off = round(s - best["start"])
            if abs(off) >= 3:
                offsets.append(off)
                offset_items.append((i, s, best["start"], off))
    common_offsets = [(k, v) for k, v in Counter(offsets).most_common(3) if v >= 3]

    # 4. Out-of-bounds timestamps (past video end or way before first cue)
    last_cue_end = cues[-1]["start"] + cues[-1].get("duration", 2.0)
    oob = [(i, it["start"]) for i, it in enumerate(items) if it["start"] > last_cue_end + 15 or it["start"] < 0]

    return {
        "ep": ep_num,
        "vid": vid,
        "total": len(items),
        "exact_pct": round(100 * exact_hits / len(items), 1),
        "far_count": len(far_items),
        "frac_runs": frac_runs,
        "common_offsets": common_offsets,
        "oob": oob,
        "far_sample": far_items[:5],
    }


def main():
    with open(EPISODES_META, encoding="utf-8") as f:
        eps = json.load(f)["episodes"]
    api = YouTubeTranscriptApi()
    results = []
    for ep in eps:
        if ep["ep"] == 1:
            continue
        try:
            r = audit_episode(ep["ep"], ep["video_id"], ep["notes"], api)
            results.append(r)
            flags = []
            if r["frac_runs"]:
                flags.append(f"FRAC_RUNS={len(r['frac_runs'])}")
            if r["common_offsets"]:
                flags.append(f"OFFSETS={r['common_offsets']}")
            if r["oob"]:
                flags.append(f"OOB={len(r['oob'])}")
            if r["far_count"] >= 5:
                flags.append(f"FAR={r['far_count']}")
            status = " | ".join(flags) if flags else "OK"
            print(f"EP{r['ep']:02d}: {r['total']:3d} lines | exact={r['exact_pct']:5.1f}% | far={r['far_count']:3d} | {status}", flush=True)
        except Exception as e:
            print(f"EP{ep['ep']:02d}: ERR {e}", flush=True)

    with open(os.path.join(BASE_DIR, "sync_audit_report.json"), "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print("\nSaved sync_audit_report.json")


if __name__ == "__main__":
    main()
