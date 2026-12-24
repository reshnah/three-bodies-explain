import os
import re
import sys
import json
import glob

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
NOTES_PATH = os.path.join(BASE_DIR, "notes.json")

TONE_1 = set("āēīōūǖĀĒĪŌŪǕ")
TONE_2 = set("áéíóúǘÁÉÍÓÚǗ")
TONE_3 = set("ǎěǐǒǔǚǍĚǏǑǓǙ")
TONE_4 = set("àèìòùǜÀÈÌÒÙǛ")
ALL_TONED = TONE_1 | TONE_2 | TONE_3 | TONE_4

PINYIN_LETTERS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZüÜāáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜĀÁǍÀĒÉĚÈĪÍǏÌŌÓǑÒŪÚǓÙǕǗǙǛ")
VOWELS = set("aeiouüAEIOUÜ") | ALL_TONED

# Regex for finding a standalone syllable `bù`/`bú` or `yī`/`yí`/`yì`
# (even inside joined words like `bùshì`, `yīdìng`, `wǒbùyào`, `zuìhòu yīgè`)
# We match right-to-left so `bù yī dìng` -> `bù yí dìng` -> `bù yídìng`.

INITIALS_AFTER_BU = (
    r"zh|ch|sh|[bpmfdtnlgkhjqxrzcsyw]"
)
# Find next syllable's tone starting at index pos in text
def find_next_tone(text, pos):
    """
    Scan immediately after `bù`/`bú`/`yī`/`yí`/`yì` (allowing optional whitespace/hyphen/apostrophe,
    but stopping at punctuation/newlines/digits/non-pinyin symbols).
    Returns tone int (1,2,3,4) or None if no toned following syllable in the same clause.
    """
    n = len(text)
    i = pos
    # Skip spaces / hyphen / apostrophe within same clause
    while i < n and text[i] in " \t'-":
        i += 1
    if i >= n:
        return None
    # Stop at punctuation or non-pinyin letter
    if text[i] not in PINYIN_LETTERS:
        return None

    # Read letters of the next syllable until space/punct/second vowel group?
    # Actually we only need the FIRST toned vowel of the immediate next syllable!
    # Stop after reading that syllable's vowel nucleus (as soon as we see a toned vowel).
    # If we encounter an untoned vowel + consonant + another vowel without seeing a tone,
    # the immediate next syllable is neutral-tone (return None).
    seen_vowel = False
    in_vowel = False
    while i < n and text[i] in PINYIN_LETTERS:
        ch = text[i]
        if ch in ALL_TONED:
            if ch in TONE_1: return 1
            if ch in TONE_2: return 2
            if ch in TONE_3: return 3
            if ch in TONE_4: return 4
        if ch in VOWELS:
            seen_vowel = True
            in_vowel = True
        else:
            if seen_vowel and in_vowel:
                # We left the first syllable's vowel nucleus without finding a tone mark.
                # Could be `n`/`ng`/`r` coda, or start of next syllable; either way first syllable is neutral.
                # Peek ahead: if it's coda `ng` or `n` or `r` followed by non-vowel, still neutral.
                return None
        i += 1
    return None


def is_yi_syllable(text, start, end):
    """Verify text[start:end] (yī/yí/yì) is the standalone syllable `yi`, not `yin`/`ying`."""
    # Check before: must not be preceded by letter that forms another syllable like `...yī`?
    # Note: in joined pinyin, `shìyī`, `dàiyī`, `fùyī` ARE valid prefixes before `yī`!
    # Only reject if preceded by a consonant that pairs with `y`? Mandarin has NO consonant before `y` (never `myi`, `byi`, etc.).
    # So preceded by ANY letter is fine (except maybe `n`? no, `wènyī` is valid!).
    # Check after: if immediately followed by `n`, it's `yīn` unless `n` is followed by a vowel (`yīnián`, `yīnèi`, `yīnǚ`).
    n = len(text)
    if end < n:
        nxt = text[end]
        if nxt in "nN":
            if end + 1 >= n or text[end + 1] not in VOWELS:
                return False
        # Not followed by another vowel directly forming diphthong? Mandarin has NO `yia`, `yie`, `yio`, `yiu`.
        if nxt in "aeouAEOU" or (nxt in TONE_1 | TONE_2 | TONE_3 | TONE_4 and nxt.lower() in "āáǎàēéěèōóǒòūúǔù"):
            return False
    return True


def is_bu_syllable(text, start, end):
    """Verify text[start:end] (bù/bú) is the syllable `bu`, not `bùn` (none in Mandarin) or `abu`."""
    n = len(text)
    # Check before: cannot be preceded by `m`/`z`? No, Mandarin has no `mbu`, `zbu`; `g`, `n`, `r`, vowels are fine.
    if start > 0 and text[start - 1] in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ":
        # Allow if preceded by vowel or `n`/`g`/`r` (valid end of previous syllable in joined pinyin)
        prev = text[start - 1].lower()
        if prev not in "aeiouvngrå":
            # In joined pinyin, `b` can follow `n`/`g`/`r` or any vowel/toned vowel
            if text[start - 1] not in ALL_TONED:
                return False
    if end < n:
        nxt = text[end]
        # `bu` never takes `a/e/i/o` to form `bua/bue/bui/buo` in Mandarin.
        if nxt.lower() in "aeio" or nxt in "āáǎàēéěèīíǐìōóǒò":
            return False
    return True


def fix_pinyin_sandhi(py, zh="", is_note_paren=False):
    """
    Apply standard Mandarin tone sandhi rules to `不` (bù/bú) and `一` (yī/yí/yì)
    processing right-to-left so adjacent `不+一` resolves accurately.
    """
    if not py:
        return py, 0

    # If Chinese text is provided and has neither 不 nor 一, skip entirely (zero false positives!)
    has_bu = (not zh) or ("不" in zh)
    has_yi = (not zh) or ("一" in zh)
    if not has_bu and not has_yi:
        return py, 0

    # Detect ordinal/date/fixed-1st-tone `一` contexts in `zh` to avoid changing when clearly 1st tone
    # Note: we do this per-match when we can, and skip known purely-1st-tone short phrases in notes.
    fixed_yi_exact = {
        "一", "第一", "唯一", "之一", "统一", "单一", "万一", "十一",
        "星期一", "周一", "礼拜一", "一月", "一号", "一日", "大一", "初一",
    }
    if is_note_paren and zh in fixed_yi_exact:
        has_yi = False

    # Build token matches for dictionary-tone `bù` and `yī` ONLY.
    # (Never alter existing `yí`/`yì` so words like 艺术 yìshù, 遗失 yíshī, 意识 yìshí are never corrupted!)
    pattern = re.compile(r"([Bb]ù|[Yy]ī)")
    matches = list(pattern.finditer(py))
    if not matches:
        return py, 0

    # Common `yī` homophone words in zh whose pinyin is genuinely 1st tone `yī` (NOT `一`)
    yi_homophone_words = [
        ("医生", "yīshēng"), ("医院", "yīyuàn"), ("医学", "yīxué"), ("医疗", "yīliáo"),
        ("衣服", "yīfu"), ("衣着", "yīzhuó"), ("衣装", "yīzhuāng"), ("大衣", "dàyī"),
        ("毛衣", "máoyī"), ("内衣", "nèiyī"), ("依然", "yīrán"), ("依旧", "yījiù"),
        ("依赖", "yīlài"), ("依靠", "yīkào"), ("依据", "yījù"), ("依法", "yīfǎ"),
        ("依照", "yīzhào"), ("依次", "yīcì"), ("伊", "yī"),
    ]
    chars = list(py)
    changes = 0

    # Check right-to-left
    for m in reversed(matches):
        s, e = m.start(), m.end()
        cur = "".join(chars[s:e])
        is_cap = cur[0].isupper()
        low = cur.lower()
        current_text = "".join(chars)

        if low == "bù":
            if not has_bu:
                continue
            if not is_bu_syllable(current_text, s, e):
                continue
            next_tone = find_next_tone(current_text, e)
            if next_tone is None:
                continue
            if next_tone != 4:
                continue
            target = "Bú" if is_cap else "bú"
            chars[s:e] = list(target)
            changes += 1

        elif low == "yī":
            if not has_yi:
                continue
            if not is_yi_syllable(current_text, s, e):
                continue
            # Skip known `yī` homophones (医/衣/依)
            after_compact = re.sub(r"[ \t'-]+", "", current_text[s:s + 14].lower())
            skip_homophone = False
            for hz_w, py_w in yi_homophone_words:
                if hz_w in zh and after_compact.startswith(py_w):
                    skip_homophone = True
                    break
            if skip_homophone:
                continue
            # Check `yī yī` / `yīyī` (reduplicated 一 stays 1st tone)
            after_slice = current_text[e:e + 4].lstrip(" \t'-")
            if after_slice.lower().startswith(("yī", "yí", "yì")) and len(zh) <= 4 and "一一" in zh:
                continue
            next_tone = find_next_tone(current_text, e)
            if next_tone is None:
                continue
            # Special skip: dates/ordinals/fixed 1st-tone expressions
            after_word = re.match(r"^[ \t'-]*([a-zA-Zāáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ]+)", current_text[e:])
            nxt_w = after_word.group(1).lower() if after_word else ""
            if zh and (
                ("一月" in zh and nxt_w.startswith("yuè")) or
                ("一号" in zh and nxt_w.startswith("hào")) or
                ("一日" in zh and nxt_w.startswith("rì")) or
                ("一楼" in zh and nxt_w.startswith("lóu") and "第一楼" in zh)
            ):
                continue
            before_txt = current_text[max(0, s - 5):s].lower().rstrip(" \t'-")
            if before_txt.endswith("dì") and "第一" in zh:
                continue
            if before_txt.endswith("zhī") and "之一" in zh:
                continue
            if before_txt.endswith("wéi") and "唯一" in zh:
                continue
            if before_txt.endswith("tǒng") and "统一" in zh:
                continue
            if before_txt.endswith("xīngqī") and "星期一" in zh:
                continue
            if before_txt.endswith("zhōu") and "周一" in zh:
                continue
            # Also skip single-char `一` when followed by `bù`? No! `一步` IS `yíbù` (4th -> 2nd)!
            # Skip `一` followed by `rén`? No, `一人` IS `yìrén` (2nd -> 4th)!
            target_tone = 2 if next_tone == 4 else 4
            target = {2: "yí", 4: "yì"}[target_tone]
            if is_cap:
                target = target[0].upper() + target[1:]
            chars[s:e] = list(target)
            changes += 1

    return "".join(chars), changes


def fix_note_text(note):
    """Fix pinyin inside `한자(병음, 뜻)` patterns in study notes."""
    if not note or ("不" not in note and "一" not in note):
        return note, 0

    total_changes = 0

    def repl(m):
        nonlocal total_changes
        hz = m.group(1)
        inside = m.group(2)
        if "不" not in hz and "一" not in hz:
            return m.group(0)
        # Split on comma to only modify the pinyin part
        parts = inside.split(",", 1)
        py_part = parts[0]
        new_py, ch = fix_pinyin_sandhi(py_part, zh=hz, is_note_paren=True)
        total_changes += ch
        if len(parts) == 2:
            return f"{hz}({new_py},{parts[1]})"
        return f"{hz}({new_py})"

    new_note = re.sub(r"([\u4e00-\u9fff]+)\(([^)]+)\)", repl, note)
    return new_note, total_changes


def main():
    dry_run = "--dry-run" in sys.argv
    files = sorted(glob.glob(os.path.join(DATA_DIR, "ep*.json")))
    grand_py = 0
    grand_note = 0
    samples = []

    for fp in files:
        with open(fp, encoding="utf-8") as f:
            data = json.load(f)
        ep_py = 0
        ep_note = 0
        for it in data.get("items", []):
            zh = it.get("zh", "")
            old_py = it.get("pinyin", "")
            new_py, c_py = fix_pinyin_sandhi(old_py, zh=zh)
            if c_py:
                if len(samples) < 25:
                    samples.append((os.path.basename(fp), zh, old_py, new_py))
                it["pinyin"] = new_py
                ep_py += c_py

            old_nt = it.get("note", "")
            new_nt, c_nt = fix_note_text(old_nt)
            if c_nt:
                it["note"] = new_nt
                ep_note += c_nt

        grand_py += ep_py
        grand_note += ep_note
        print(f"  {os.path.basename(fp)}: pinyin={ep_py:3d}, note={ep_note:3d}")
        if not dry_run and (ep_py or ep_note):
            with open(fp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

    # Also sync root notes.json with ep01.json
    if not dry_run:
        ep01_path = os.path.join(DATA_DIR, "ep01.json")
        with open(ep01_path, encoding="utf-8") as f:
            ep01 = json.load(f)
        with open(NOTES_PATH, "w", encoding="utf-8") as f:
            json.dump(ep01, f, ensure_ascii=False, indent=2)

    print(f"\nTOTAL ({'DRY RUN' if dry_run else 'APPLIED'}): pinyin changes={grand_py}, note changes={grand_note}")
    print("\n--- Sample diffs ---")
    for fn, zh, o, n in samples:
        print(f"[{fn}] {zh[:38]}")
        print(f"  OLD: {o[:80]}")
        print(f"  NEW: {n[:80]}")


if __name__ == "__main__":
    main()
