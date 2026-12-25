import os
import re
import json
import glob

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
NOTES_PATH = os.path.join(BASE_DIR, "notes.json")

# (chinese_word, regex_matching_toned_form, replacement_preserving_first_char_case_handled_in_code, exclude_zh_substrings)
NEUTRAL_WORDS = [
    ("时候", r"([Ss]hí\s*)hòu", r"\1hou", ()),
    ("知道", r"([Zz]hī\s*)dào", r"\1dao", ()),
    ("告诉", r"([Gg]ào\s*)sù", r"\1su", ()),
    ("明白", r"([Mm]íng\s*)bái", r"\1bai", ()),
    ("东西", r"([Dd]ōng\s*)xī", r"\1xi", ("东西方", "东西南北", "东西部", "东西向", "东西两")),
    ("地方", r"([Dd]ì\s*)fāng", r"\1fang", ()),
    ("朋友", r"([Pp]éng\s*)yǒu", r"\1you", ()),
    ("喜欢", r"([Xx]ǐ\s*)huān", r"\1huan", ()),
    ("认识", r"([Rr]èn\s*)shí", r"\1shi", ()),
    ("关系", r"([Gg]uān\s*)xì", r"\1xi", ()),
    ("事情", r"([Ss]hì\s*)qíng", r"\1qing", ()),
    ("意思", r"([Yy]ì\s*)sī", r"\1si", ()),
    ("先生", r"([Xx]iān\s*)shēng", r"\1sheng", ()),
    ("姑娘", r"([Gg]ū\s*)niáng", r"\1niang", ()),
    ("麻烦", r"([Mm]á\s*)fán", r"\1fan", ()),
    ("漂亮", r"([Pp]iào\s*)liàng", r"\1liang", ()),
    ("聪明", r"([Cc]ōng\s*)míng", r"\1ming", ()),
    ("消息", r"([Xx]iāo\s*)xī", r"\1xi", ()),
    ("便宜", r"([Pp]ián\s*)yí", r"\1yi", ()),
    ("舒服", r"([Ss]hū\s*)fú", r"\1fu", ()),
    ("客气", r"([Kk]è\s*)qì", r"\1qi", ()),
    ("眼睛", r"([Yy]ǎn\s*)jīng", r"\1jing", ()),
    ("耳朵", r"([Ěě]r\s*)duǒ", r"\1duo", ()),
    ("头发", r"([Tt]óu\s*)fà", r"\1fa", ()),
    ("衣服", r"([Yy]ī\s*)fú", r"\1fu", ()),
    ("孩子", r"([Hh]ái\s*)zǐ", r"\1zi", ()),
    ("儿子", r"([Éé]r\s*)zǐ", r"\1zi", ()),
    ("名字", r"([Mm]íng\s*)zì", r"\1zi", ()),
    ("椅子", r"([Yy]ǐ\s*)zǐ", r"\1zi", ()),
    ("桌子", r"([Zz]huō\s*)zǐ", r"\1zi", ()),
    ("杯子", r"([Bb]ēi\s*)zǐ", r"\1zi", ()),
    ("脑子", r"([Nn]ǎo\s*)zǐ", r"\1zi", ()),
    ("镜子", r"([Jj]ìng\s*)zǐ", r"\1zi", ()),
    ("屋子", r"([Ww]ū\s*)zǐ", r"\1zi", ()),
    ("院子", r"([Yy]uàn\s*)zǐ", r"\1zi", ()),
    ("例子", r"([Ll]ì\s*)zǐ", r"\1zi", ()),
    ("晚上", r"([Ww]ǎn\s*)shàng", r"\1shang", ()),
    ("早上", r"([Zz]ǎo\s*)shàng", r"\1shang", ()),
    ("窗户", r"([Cc]huāng\s*)hù", r"\1hu", ()),
    ("清楚", r"([Qq]īng\s*)chǔ", r"\1chu", ()),
    ("收拾", r"([Ss]hōu\s*)shí", r"\1shi", ()),
    ("打听", r"([Dd]ǎ\s*)tīng", r"\1ting", ()),
    ("照顾", r"([Zz]hào\s*)gù", r"\1gu", ()),
    ("答应", r"([Dd]ā\s*)yìng", r"\1ying", ()),
    ("商量", r"([Ss]hāng\s*)liáng", r"\1liang", ()),
    ("折腾", r"([Zz]hē\s*)téng", r"\1teng", ()),
    ("热闹", r"([Rr]è\s*)nào", r"\1nao", ()),
    ("厉害", r"([Ll]ì\s*)hài", r"\1hai", ()),
    ("咱们", r"([Zz]án\s*)mén", r"\1men", ()),
    ("觉得", r"([Jj]ué\s*)dé", r"\1de", ()),
    ("记得", r"([Jj]ì\s*)dé", r"\1de", ()),
    ("懂得", r"([Dd]ǒng\s*)dé", r"\1de", ()),
    ("值得", r"([Zz]hí\s*)dé", r"\1de", ()),
    ("这么", r"([Zz]hè\s*)m[ēéěèōóǒò]", r"\1me", ()),
    ("那么", r"([Nn]à\s*)m[ēéěèōóǒò]", r"\1me", ()),
    ("怎么", r"([Zz]ěn\s*)m[ēéěèōóǒò]", r"\1me", ()),
    ("什么", r"([Ss]hén\s*)m[ēéěèōóǒò]", r"\1me", ()),
]

COMPILED = [(hz, re.compile(r"\b" + pat + r"\b"), repl, excl) for hz, pat, repl, excl in NEUTRAL_WORDS]


def apply_rules(py, zh, stats):
    if not py or not zh:
        return py, 0
    total = 0
    for hz, pat, repl, excl in COMPILED:
        if hz not in zh:
            continue
        if excl and any(ex in zh for ex in excl):
            continue
        py, n = pat.subn(repl, py)
        if n:
            total += n
            stats[hz] = stats.get(hz, 0) + n
    return py, total


def apply_in_note(note, stats):
    if not note:
        return note, 0
    total = 0

    def repl_paren(m):
        nonlocal total
        hz = m.group(1)
        inside = m.group(2)
        parts = inside.split(",", 1)
        new_py, n = apply_rules(parts[0], hz, stats)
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
    word_stats_py = {}
    word_stats_note = {}

    for fp in files:
        with open(fp, encoding="utf-8") as f:
            data = json.load(f)
        ep_py = 0
        ep_note = 0
        for it in data["items"]:
            zh = it.get("zh", "")
            new_py, n1 = apply_rules(it.get("pinyin", ""), zh, word_stats_py)
            if n1:
                it["pinyin"] = new_py
                ep_py += n1
            new_nt, n2 = apply_in_note(it.get("note", ""), word_stats_note)
            if n2:
                it["note"] = new_nt
                ep_note += n2
        grand_py += ep_py
        grand_note += ep_note
        if ep_py or ep_note:
            with open(fp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

    # Sync root notes.json with ep01.json
    with open(os.path.join(DATA_DIR, "ep01.json"), encoding="utf-8") as f:
        ep01 = json.load(f)
    with open(NOTES_PATH, "w", encoding="utf-8") as f:
        json.dump(ep01, f, ensure_ascii=False, indent=2)

    print(f"TOTAL APPLIED: pinyin={grand_py}, note={grand_note}")
    print("\n--- Breakdown (pinyin) ---")
    for w, c in sorted(word_stats_py.items(), key=lambda x: -x[1]):
        print(f"  {w}: {c}")
    if word_stats_note:
        print("\n--- Breakdown (note) ---")
        for w, c in sorted(word_stats_note.items(), key=lambda x: -x[1]):
            print(f"  {w}: {c}")


if __name__ == "__main__":
    main()
