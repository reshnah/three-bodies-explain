import os
import re
import json
import glob

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
NOTES_PATH = os.path.join(BASE_DIR, "notes.json")

# (zh pattern, pinyin regex matching prefix + gè, replacement keeping prefix + ge)
RULES = [
    ("这个", re.compile(r"\b([Zz]hè\s*)gè\b"), r"\1ge"),
    ("那个", re.compile(r"\b([Nn]à\s*)gè\b"), r"\1ge"),
    ("哪个", re.compile(r"\b([Nn][ěǎ]i?\s*)gè\b"), r"\1ge"),
    ("一个", re.compile(r"\b([Yy][íìī]\s*)gè\b"), r"\1ge"),
    ("每个", re.compile(r"\b([Mm]ěi\s*)gè\b"), r"\1ge"),
    ("几个", re.compile(r"\b([Jj]ǐ\s*)gè\b"), r"\1ge"),
    # Also handle `个` in compound pronouns like `这一个`, `哪一个`, `那个` without word boundary before prefix
    ("一个", re.compile(r"([Yy][íìī]\s*)gè\b"), r"\1ge"),
    ("这个", re.compile(r"([Zz]hè\s*)gè\b"), r"\1ge"),
    ("那个", re.compile(r"([Nn]à\s*)gè\b"), r"\1ge"),
    ("哪个", re.compile(r"([Nn][ěǎ]i?\s*)gè\b"), r"\1ge"),
    ("每个", re.compile(r"([Mm]ěi\s*)gè\b"), r"\1ge"),
    ("几个", re.compile(r"([Jj]ǐ\s*)gè\b"), r"\1ge"),
]


def fix_ge_in_text(py, zh):
    if not py or "个" not in zh:
        return py, 0
    total = 0
    for hz, pat, repl in RULES:
        if hz not in zh:
            continue
        py, n = pat.subn(repl, py)
        total += n
    return py, total


def fix_ge_in_note(note):
    if not note or "个" not in note:
        return note, 0
    total = 0

    def repl_paren(m):
        nonlocal total
        hz = m.group(1)
        inside = m.group(2)
        if "个" not in hz:
            return m.group(0)
        parts = inside.split(",", 1)
        new_py, n = fix_ge_in_text(parts[0], hz)
        total += n
        if len(parts) == 2:
            return f"{hz}({new_py},{parts[1]})"
        return f"{hz}({new_py})"

    new_note = re.sub(r"([\u4e00-\u9fff]+)\(([^)]+)\)", repl_paren, note)
    return new_note, total


def main():
    files = sorted(glob.glob(os.path.join(DATA_DIR, "ep*.json")))
    grand_py = 0
    grand_note = 0
    for fp in files:
        fn = os.path.basename(fp)
        with open(fp, encoding="utf-8") as f:
            data = json.load(f)
        ep_py = 0
        ep_note = 0
        for it in data["items"]:
            zh = it.get("zh", "")
            new_py, n1 = fix_ge_in_text(it.get("pinyin", ""), zh)
            if n1:
                it["pinyin"] = new_py
                ep_py += n1
            new_nt, n2 = fix_ge_in_note(it.get("note", ""))
            if n2:
                it["note"] = new_nt
                ep_note += n2
        grand_py += ep_py
        grand_note += ep_note
        if ep_py or ep_note:
            with open(fp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            print(f"  {fn}: pinyin={ep_py:3d}, note={ep_note:3d}")

    # Sync root notes.json with ep01.json
    with open(os.path.join(DATA_DIR, "ep01.json"), encoding="utf-8") as f:
        ep01 = json.load(f)
    with open(NOTES_PATH, "w", encoding="utf-8") as f:
        json.dump(ep01, f, ensure_ascii=False, indent=2)

    print(f"\nTOTAL: pinyin={grand_py}, note={grand_note}")


if __name__ == "__main__":
    main()
