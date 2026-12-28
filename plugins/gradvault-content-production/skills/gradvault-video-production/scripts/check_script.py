#!/usr/bin/env python3
"""Check a spoken script before it is frozen and sent to the avatar.

Part of the gradvault-video-production skill. Reads script.txt (the exact
words the avatar will say) and reports:
  - words and estimated seconds at --wpm (characters of scripts written
    without spaces, such as Chinese, Japanese, Korean or Thai, are timed at
    their own rate instead)
  - FAIL: over --max-seconds; stage directions or markup the voice would read
    aloud ([...], (pause), *stars*, #, URLs, emoji); a --forbid phrase
  - WARN: sentences over --long words; symbols and abbreviations that a voice
    may misread (%, &, e.g., GPA...); repeated words ("the the"); bare web
    addresses (example.com); far off --target-seconds

Exit 0 when there is no FAIL, 1 otherwise. Read-only. Standard library only.

Example:
  python3 check_script.py RUN/videos/01-what-is-a-sop/script.txt \\
      --wpm 150 --target-seconds 45 --max-seconds 60 --forbid TheGradVault
"""
import argparse
import json
import re
import sys
import unicodedata

MARKUP = [
    (re.compile(r"\[[^\]]*\]"), "bracketed text (stage direction or [GAP] marker)"),
    (re.compile(r"\((?:pause|beat|laughs?|smiles?|b-?roll|cut|music|sfx)[^)]*\)", re.I), "stage direction in parentheses"),
    (re.compile(r"\*[^*\n]+\*|_[^_\n]+_"), "markdown emphasis"),
    (re.compile(r"(?m)^\s*(#|[-*]\s|\d+\.\s)"), "markdown heading or list"),
    (re.compile(r"https?://|www\.", re.I), "URL"),
    (re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]"), "emoji"),
    (re.compile(r"\{\{|\}\}|<[a-z/][^>]*>", re.I), "template or tag"),
]
SAY_CHECK = [
    (re.compile(r"%"), "'%': write 'percent'"),
    (re.compile(r"&"), "'&': write 'and'"),
    (re.compile(r"\b(e\.g\.|i\.e\.|etc\.|vs\.?)(?=\s|$)", re.I), "Latin abbreviation: write it as spoken"),
    (re.compile(r"\$\d"), "currency: write the amount as spoken"),
    (re.compile(r"\b\d{1,2}/\d{1,2}(/\d{2,4})?\b"), "numeric date: write it as spoken"),
    (re.compile(r"\b[A-Z]{2,}s?\b"), "acronym: confirm it is said letter by letter or as a word"),
    (re.compile(r"\b(\w+)\s+\1\b", re.I), "repeated word: a typo, or meant?"),
    (re.compile(r"(?<![@\w.])[a-z0-9][\w-]*\.(?:com|org|net|edu|io|ai|co|app|dev|gov|ng|uk|ca)\b", re.I),
     "web address: the voice may say it oddly; write it as spoken (e.g. 'the grad vault dot com')"),
]


# characters per second at 150 words a minute, scaled with --wpm; the same
# table is in the content skill's gvlib/storyboard.py: keep them equal
CHAR_RATES = (
    (re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]"), 4.5),      # Chinese characters (kanji)
    (re.compile(r"[\u3040-\u30ff\u31f0-\u31ff]"), 6.0),                    # kana
    (re.compile(r"[\uac00-\ud7af]"), 5.0),                                 # Hangul syllables
    (re.compile(r"[\u0e00-\u0e7f\u0e80-\u0eff\u1780-\u17ff\u1000-\u109f]"), 12.0),  # Thai, Lao, Khmer, Myanmar
)
WIDE_PUNCT = re.compile(r"[\u3000-\u303f\uff00-\uffef]")


def speech_seconds(text, wpm):
    """(seconds, characters timed by their own rate)"""
    scale = float(wpm) / 150.0
    secs, chars = 0.0, 0
    rest = WIDE_PUNCT.sub(" ", text)
    for rx, per_second in CHAR_RATES:
        n = sum(1 for ch in rx.findall(rest) if not unicodedata.category(ch).startswith("M"))
        secs += n / (per_second * scale)
        chars += n
        rest = rx.sub(" ", rest)
    return secs + len(rest.split()) / float(wpm) * 60.0, chars


def sentences(text):
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p for p in parts if p]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("script", help="script.txt: the exact spoken words")
    ap.add_argument("--wpm", type=float, default=150, help="speaking rate (default 150; the profile keeps a measured value)")
    ap.add_argument("--target-seconds", type=float, help="planned length; warns when 25%% off")
    ap.add_argument("--max-seconds", type=float, help="hard ceiling (plan limit or the user's cap)")
    ap.add_argument("--long", type=int, default=28, help="warn on sentences longer than this (default 28 words)")
    ap.add_argument("--forbid", action="append", default=[], help="phrase that must not appear (repeatable)")
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    a = ap.parse_args()

    text = open(a.script, encoding="utf-8").read()
    words = len(text.split())
    raw, chars = speech_seconds(text, a.wpm)
    secs = round(raw, 1)
    fails, warns = [], []

    if not text.strip():
        fails.append("script is empty")
    if a.max_seconds and secs > a.max_seconds:
        over = secs - a.max_seconds
        cut = (f"about {int(over / secs * chars) + 1} characters" if chars and chars * 2 > words
               else f"about {int(over * a.wpm / 60) + 1} words")
        fails.append(f"estimated {secs}s is over the {a.max_seconds:g}s ceiling: cut {cut}")
    for rx, label in MARKUP:
        for m in rx.finditer(text):
            fails.append(f"{label}: {m.group(0)[:40]!r}")
    for phrase in a.forbid:
        if phrase.lower() in text.lower():
            fails.append(f"forbidden phrase {phrase!r} (use the spoken form from the profile)")
    if a.target_seconds and abs(secs - a.target_seconds) > 0.25 * a.target_seconds:
        warns.append(f"estimated {secs}s vs target {a.target_seconds:g}s")
    for s in sentences(text):
        n = len(s.split())
        if n > a.long:
            warns.append(f"long sentence ({n} words): {s[:60]!r}...")
    seen = set()
    for rx, label in SAY_CHECK:
        for m in rx.finditer(text):
            k = (label, m.group(0))
            if k not in seen:
                seen.add(k)
                warns.append(f"{label}: {m.group(0)!r}")

    result = {"file": a.script, "words": words, "characters_timed": chars, "est_seconds": secs, "wpm": a.wpm,
              "fail": fails, "warn": warns, "ok": not fails}
    if a.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"{a.script}: {words} words{f' and {chars} characters timed by script' if chars else ''}, "
              f"about {secs}s at {a.wpm:g} wpm")
        for f in fails:
            print("FAIL", f)
        for w in warns:
            print("WARN", w)
        print("OK" if not fails else "NOT READY")
    sys.exit(0 if not fails else 1)


if __name__ == "__main__":
    main()
