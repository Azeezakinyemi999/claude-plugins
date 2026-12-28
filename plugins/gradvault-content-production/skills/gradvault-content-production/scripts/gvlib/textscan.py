"""Mechanical text checks that help a reviewer, never replace one.

- near-duplicates: word 5-gram shingles, Jaccard similarity and containment
- dated lines: years old enough that the statement may be outdated
- time-sensitive lines: deadlines, fees, "currently", "this year" and the like
- titles and line-numbered excerpts for citations (S-id:L12-L18)

Contradictions are judged by Claude and the user, then tracked as issues;
nothing here claims two sources disagree.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Dict, Iterable, List, Optional, Set, Tuple

WORD = re.compile(r"[A-Za-z0-9\u00C0-\u024F\u0400-\u04FF\u0600-\u06FF\u0900-\u097F\u4E00-\u9FFF']+")
YEAR = re.compile(r"\b(19[5-9]\d|20\d\d)\b")
TIME_SENSITIVE = re.compile(
    r"\b(deadlines?|due (?:date|by)|as of|currently|at present|this (?:year|semester|term|cycle)|"
    r"next (?:year|semester|term|cycle)|last (?:year|cycle)|recently|latest|new (?:rule|policy|requirement)s?|"
    r"fees?|tuition|stipends?|salary|salaries|cost(?:s)? (?:is|are)|application (?:window|portal)|"
    r"opens? on|closes? on|expires?|valid until|no longer)\b", re.I)
MARKER = re.compile(r"^\[(Page|Slide|Notes?) \d+\]")


def words(text: str) -> List[str]:
    return [w.lower() for w in WORD.findall(text)]


def shingles(text: str, k: int = 5) -> Set[int]:
    w = words(text)
    if len(w) < k:
        return {int(hashlib.blake2b(" ".join(w).encode(), digest_size=8).hexdigest(), 16)} if w else set()
    return {int(hashlib.blake2b(" ".join(w[i:i + k]).encode(), digest_size=8).hexdigest(), 16)
            for i in range(len(w) - k + 1)}


def similarity(a: Set[int], b: Set[int]) -> Tuple[float, float]:
    """(Jaccard, containment of the smaller set in the larger)."""
    if not a or not b:
        return 0.0, 0.0
    inter = len(a & b)
    return inter / len(a | b), inter / min(len(a), len(b))


def near_duplicates(target: Set[int], others: Dict[str, Set[int]], jaccard_min: float = 0.8,
                    contain_min: float = 0.9) -> List[Dict[str, float]]:
    out = []
    for sid, sh in others.items():
        j, c = similarity(target, sh)
        if j >= jaccard_min or c >= contain_min:
            out.append({"id": sid, "jaccard": round(j, 3), "containment": round(c, 3)})
    return sorted(out, key=lambda r: (-r["jaccard"], -r["containment"]))


def title_of(text: str, fallback: str) -> str:
    for line in text.splitlines():
        s = line.strip().lstrip("#").strip()
        if s and not MARKER.match(s):
            return s[:100]
    return fallback


def scan_flags(text: str, current_year: int, stale_after_years: int = 2,
               limit: int = 50) -> Dict[str, List[Dict[str, object]]]:
    """Lines to review: dated (year <= current_year - stale_after_years) and
    time-sensitive wording. Line numbers are 1-based in the extracted text."""
    dated, timely = [], []
    for n, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if not s:
            continue
        years = [int(y) for y in YEAR.findall(s)]
        old = [y for y in years if y <= current_year - stale_after_years]
        if old and len(dated) < limit:
            dated.append({"line": n, "years": sorted(set(old)), "text": s[:160]})
        cues = sorted({m.group(0).lower() for m in TIME_SENSITIVE.finditer(s)})
        if cues and len(timely) < limit:
            timely.append({"line": n, "cue": ", ".join(cues), "cues": cues, "text": s[:160]})
    return {"dated": dated, "time_sensitive": timely}


def numbered(text: str, start: int = 1, end: Optional[int] = None) -> str:
    lines = text.splitlines()
    end = len(lines) if end is None else min(end, len(lines))
    w = len(str(end))
    return "\n".join(f"L{n:<{w}}  {lines[n - 1]}" for n in range(max(1, start), end + 1))


def parse_ref(ref: str) -> Tuple[str, int, int]:
    """'S-1a2b3c4d:L12-L18' or 'S-1a2b3c4d:L12' -> (id, 12, 18)."""
    m = re.fullmatch(r"(S-[0-9a-f]{8}):L(\d+)(?:-L?(\d+))?", ref.strip())
    if not m:
        raise ValueError(f"bad source reference {ref!r}; use S-xxxxxxxx:L12-L18")
    a = int(m.group(2))
    b = int(m.group(3) or a)
    if b < a:
        raise ValueError(f"bad line range in {ref!r}")
    return m.group(1), a, b


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def contains_claim(body: str, claim: str) -> bool:
    """Find a copied statement, including short ones, without matching inside words."""
    phrase = norm(claim).rstrip(".!?。！？")
    if not phrase:
        return False
    left = "" if _wide(phrase[0]) else r"(?<!\w)"
    right = "" if _wide(phrase[-1]) else r"(?!\w)"
    if phrase[-1].isdigit():
        right += r"(?![.,]\d)"
    return re.search(left + re.escape(phrase) + right, norm(body)) is not None


QUOTE_MIN_WORDS = 4
QUOTE_MIN_CHARS = 20


def _wide(ch: str) -> bool:
    """East Asian wide or full-width: one character is about one word."""
    return unicodedata.east_asian_width(ch) in ("W", "F")


def quote_problem(quote: str) -> Optional[str]:
    """Why a quote is too short to prove a claim, or None. Counted after
    spacing is normalised: at least 4 words (a Chinese or Japanese character
    counts as one) or 20 characters."""
    q = norm(quote)
    wide = sum(1 for ch in q if _wide(ch))
    n = len(re.findall(r"\w+", "".join(" " if _wide(ch) else ch for ch in q))) + wide
    if n < QUOTE_MIN_WORDS and len(q) < QUOTE_MIN_CHARS:
        return (f"the quote \"{quote.strip()[:40]}\" is too short to prove anything: quote at least "
                f"{QUOTE_MIN_WORDS} words or {QUOTE_MIN_CHARS} characters")
    return None


def quote_at(text: str, start: int, end: int, quote: str) -> Optional[Tuple[int, int]]:
    """The first and last line (1-based) of `quote` inside lines start..end,
    case and spacing ignored, or None. Only the cited lines count: a quote
    that runs onto the next line needs a range that covers both."""
    lines = text.splitlines()
    lo, hi = max(1, start), min(len(lines), end)
    q = norm(quote)
    if lo > hi or not q:
        return None
    flat: List[str] = []
    owner: List[int] = []
    for n in range(lo, hi + 1):
        part = norm(lines[n - 1])
        if not part:
            continue
        if flat:
            flat.append(" ")
            owner.append(n)
        flat.append(part)
        owner += [n] * len(part)
    joined = "".join(flat)
    i = joined.find(q)
    if i < 0:
        return None
    return owner[i], owner[i + len(q) - 1]


def find_quote(text: str, quote: str) -> Optional[Tuple[int, int]]:
    """Where `quote` is anywhere in the text (for a helpful error), or None."""
    return quote_at(text, 1, len(text.splitlines()), quote)


def quote_in(text: str, start: int, end: int, quote: str) -> bool:
    """Is `quote` (whitespace and case ignored) inside lines start..end?"""
    return quote_at(text, start, end, quote) is not None


def iter_files(paths: Iterable[str]):
    import os

    for p in paths:
        if os.path.isfile(p):
            yield p
        elif os.path.isdir(p):
            for dirpath, dirnames, files in os.walk(p):
                dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
                for f in sorted(files):
                    if not f.startswith(".") and not f.startswith("~$"):
                        yield os.path.join(dirpath, f)
