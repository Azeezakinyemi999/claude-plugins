"""Pictures to swipe through and the picture for a question, drawn on this
computer from a few words. Nothing is uploaded, no picture service is called.

  slide     1080 x 1350   Instagram, Threads, Facebook; as one PDF for LinkedIn
  tall      1080 x 1920   TikTok: clear of its buttons and of the caption
  question  1080 x 1920   a Story: free space below the question for a sticker

The first slide makes the promise, each one after it holds one idea, the last
one asks something back. The presenter is on none of them: a picture of an AI
avatar needs a label, a drawing doesn't. A slide with too many words is an
error, never small letters.

In a text, *stars* mark what is highlighted and [square brackets] what the
reader fills in.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw

from . import visual
from .visual import CORAL, GREEN, GREY, K, PAPER, font, icon, mix


@dataclass(frozen=True)
class Page:
    """One size of picture, and what an app leaves free of it."""
    w: int
    h: int
    left: int
    right: int
    head: int                   # the middle of the line with the logo
    low: int

    @property
    def room(self) -> int:
        return self.right - self.left


PAGES = {"slide": Page(1080, 1350, 72, 1008, 92, 1282), "tall": Page(1080, 1920, 64, 944, 172, 1510),
         "question": Page(1080, 1920, 72, 1008, 300, 1570)}
SCALES = (1.5, 1.4, 1.32, 1.24, 1.16, 1.08, 1.0, .94, .88, .82, .76, .7)     # few words get large letters; the smallest are 12 points on a phone
SLIDES_LEAST, SLIDES_MOST = 4, 10
OBJECTS = ("rows", "compare", "letter", "search", "struck", "big", "table", "still", "picture")
Run = Tuple[str, bool, bool]    # letters, highlighted, to be filled in


class SwipeError(ValueError):
    pass


# ---------------------------------------------------------------- texts with marks

def runs(text: str) -> List[List[Run]]:
    """The words of a line, each as pieces of one kind."""
    words: List[List[Run]] = []
    cur: List[Run] = []
    buf, mark, gap = "", False, False

    def flush() -> None:
        nonlocal buf
        if buf:
            cur.append((buf, mark, gap))
            buf = ""

    for ch in text:
        if ch == "*":
            flush()
            mark = not mark
        elif ch == "[":
            flush()
            gap, buf = True, "["
        elif ch == "]":
            buf += "]"
            flush()
            gap = False
        elif ch.isspace() and ch != "\u00a0":
            flush()
            if cur:
                words.append(cur)
                cur = []
        else:
            buf += ch
    flush()
    if cur:
        words.append(cur)
    return words


def plain(text: str) -> str:
    return text.replace("*", "")


def _wide(f, word: Sequence[Run]) -> float:
    return sum(f.getlength(t) for t, _, _ in word)


def _names(f, words: Sequence[List[Run]], room: float) -> List[List[Run]]:
    """The words, with a name such as "School B" as one of them."""
    out: List[List[Run]] = []
    for word in words:
        if out and visual.one_name(out[-1][-1][0], word[0][0]):
            (_, mark, gap), (_, mark2, gap2) = out[-1][-1], word[0]
            whole = [*out[-1], (" ", mark and mark2, gap and gap2), *word]
            if _wide(f, whole) <= room:
                out[-1] = whole
                continue
        out.append(word)
    return out


def _count(line: Sequence[Sequence[Run]]) -> int:
    return sum(1 + sum(t == " " for t, _, _ in word) for word in line)


def flow(f, text: str, room: float) -> List[List[List[Run]]]:
    """Lines of at most `room`; no single word alone on the last one when
    the line before can spare one, and no name on two of them."""
    out: List[List[List[Run]]] = []
    space = f.getlength(" ")
    for part in text.split("\n"):
        ls: List[List[List[Run]]] = [[]]
        w = 0.0
        for word in _names(f, runs(part), room):
            n = _wide(f, word)
            if ls[-1] and w + space + n > room:
                ls.append([])
                w = 0.0
            w += n + (space if ls[-1] else 0)
            ls[-1].append(word)
        if len(ls) > 1 and _count(ls[-1]) == 1 and _count(ls[-2][:-1]) > 1:
            moved = [ls[-2][-1], *ls[-1]]
            if sum(_wide(f, x) for x in moved) + space <= room:
                ls[-2:] = [ls[-2][:-1], moved]
        out += ls
    return out


@dataclass
class Ink:
    """The colours of a text."""
    text: str
    mark: str                   # behind what is highlighted, or its colour when `box` is false
    gap: str                    # what is to be filled in
    box: bool = True


def _cap(f) -> float:
    return -f.getbbox("H", anchor="ls")[1]


def block(kind: str, size: float, text: str, room: float, ink: Ink, step: float = 1.3, middle: bool = False, strike: bool = False) -> Image.Image:
    """A text as a transparent picture that begins exactly at the top of its
    capitals. Sizes are in final pixels."""
    f = font(kind, size * K, plain(text) or "A")
    ls, cap, pitch, space = flow(f, text, room * K), _cap(f), size * step * K, f.getlength(" ")
    wides = [sum(_wide(f, w) for w in l) + space * max(0, len(l) - 1) for l in ls]
    edge = round(size * .3 * K)                                     # a highlight reaches over the letters
    im = Image.new("RGBA", (round(max([*wides, 1]) + 2 * edge), round(cap + pitch * (len(ls) - 1) + size * .3 * K + edge)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, l in enumerate(ls):
        base = edge + cap + i * pitch
        x = edge + ((max(wides) - wides[i]) / 2 if middle else 0)
        spots: List[Tuple[float, float]] = []
        at, was = x, False
        for j, word in enumerate(l):
            at += space if j else 0
            for t, marked, _ in word:
                n = f.getlength(t)
                if marked:
                    if was:
                        spots[-1] = (spots[-1][0], at + n)
                    else:
                        spots.append((at, at + n))
                was = marked
                at += n
        if ink.box:
            for a, z in spots:
                d.rounded_rectangle([a - size * .12 * K, base - cap - size * .17 * K, z + size * .12 * K, base + size * .2 * K], size * .12 * K, fill=ink.mark)
        at = x
        for j, word in enumerate(l):
            at += space if j else 0
            for t, marked, gap in word:
                d.text((at, base), t, font=f, fill=ink.gap if gap else ink.mark if marked and not ink.box else ink.text, anchor="ls")
                at += f.getlength(t)
        if strike and l:
            mid = base - cap * .44
            visual._stroke(d, [(x - size * .1 * K, mid + size * .06 * K), (x + wides[i] + size * .1 * K, mid - size * .06 * K)], size * .13 * K, CORAL)
    im.info["edge"], im.info["lines"] = edge, len(ls)
    return im


def _tall(im: Image.Image) -> float:
    """How much of the page a text needs (final pixels)."""
    return (im.height - im.info.get("edge", 0)) / K


def _lay(base: Image.Image, im: Image.Image, x: float, y: float) -> None:
    e = im.info.get("edge", 0)
    visual._over(base, im, round(x * K - e), round(y * K - e))


# ---------------------------------------------------------------- the one object of a slide

CARD_PAD = 44


def _sign(name: str, size: float, blue: str) -> Image.Image:
    """What stands before a row: a sign, or a number or letter in a circle."""
    if len(name) <= 2:
        s = round(size * K)
        im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.ellipse([0, 0, s - 1, s - 1], fill=blue)
        d.text((s / 2, s * .51), name, font=font("bold", size * .58 * K, name), fill=PAPER, anchor="mm")
        return im
    if name == "dot":
        s = round(size * K)
        im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        ImageDraw.Draw(im).ellipse([s * .34, s * .34, s * .66, s * .66], fill=blue)
        return im
    return visual._mark(name, size, blue)


def _rows(o: Dict[str, Any], room: float, k: float, c: Dict[str, str]) -> Image.Image:
    size, pad, gap = 45 * k, CARD_PAD * k, 26 * k
    ink, quiet = Ink(c["ink"], c["soft"], CORAL), Ink(mix(c["ink"], PAPER, .34), c["soft"], CORAL)
    parts, tall = [], 0.0
    for r in o["rows"]:
        name, left, right = [*r, ""][:3]
        sign = None if name == "none" else _sign(name, size * 1.16, c["blue"])
        x = pad + (size * 1.16 + gap if sign else 0)
        space = room - x - pad
        f, g = font("bold" if right else "text", size * K, plain(left)), font("text", size * .84 * K, plain(right) or "A")
        one = bool(right) and (f.getlength(plain(left)) + g.getlength(plain(right))) / K + 40 * k <= space
        a = block("bold" if right else "text", size, left, space, ink)
        b = block("text", size * .84, right, space, quiet) if right else None
        high = _tall(a) + (_tall(b) + size * .32 if b and not one else 0)
        parts.append((sign, x, a, b, one, max(high, size * 1.16)))
        tall += max(high, size * 1.16)
    between = size * .82
    head = block("bold", 34 * k, o["title"].upper(), room - 2 * pad, Ink(c["blue"], c["soft"], CORAL)) if o.get("title") else None
    top = pad + (_tall(head) + size * .62 if head else 0)
    im = visual._card(room * K, (top + tall + between * (len(parts) - 1) + pad) * K, 26)
    d = ImageDraw.Draw(im)
    if head:
        _lay(im, head, pad, pad)
    y = top
    for i, (sign, x, a, b, one, high) in enumerate(parts):
        if i:
            d.line([(pad * K, (y - between / 2) * K), ((room - pad) * K, (y - between / 2) * K)], fill="#e4e8ee", width=2 * K)
        cap = _cap(font("text", size * K)) / K
        single = _tall(a) < size * 1.6
        if sign:
            visual._over(im, sign, round(pad * K), round((y + (high / 2 if single and not (b and not one) else size * .58) - size * .58) * K))
        at = y + (high - cap) / 2 if single and not (b and not one) else y + size * .14
        _lay(im, a, x, at)
        if b and one:
            _lay(im, b, room - pad - (b.width / K - 2 * b.info["edge"] / K), at + size * .06)
        elif b:
            _lay(im, b, x, at + _tall(a) + size * .3)
        y += high + between
    return im


def _compare(o: Dict[str, Any], room: float, k: float, c: Dict[str, str]) -> Image.Image:
    """Two versions, one below the other: the weak one first."""
    o = o["compare"]
    pad, size, cards = 40 * k, 47 * k, []
    for key, default, col, sign in (("no", "Before", CORAL, "cross"), ("yes", "After", GREEN, "check")):
        name = block("bold", 32 * k, (o.get(f"{key}_label") or default).upper(), room - 2 * pad - 60, Ink(mix(col, "#000000", .18), c["soft"], CORAL))
        text = block("text", size, o[key], room - 2 * pad - 16, Ink(c["ink"], c["soft"], CORAL), 1.32)
        card = visual._card(room * K, (pad * 1.7 + 44 * k + 24 * k + _tall(text)) * K, 24)
        m = Image.new("L", card.size, 0)
        ImageDraw.Draw(m).rectangle([0, 0, 16 * K, card.height], fill=255)
        card.paste(Image.new("RGBA", card.size, col), (0, 0), Image.composite(card.getchannel("A"), Image.new("L", card.size, 0), m))
        visual._over(card, visual._mark(sign, 44 * k, c["ink"]), round((pad + 12) * K), round(pad * .85 * K))
        _lay(card, name, pad + 12 + 44 * k + 16, pad * .85 + (44 * k - _cap(font("bold", 32 * k * K)) / K) / 2)
        _lay(card, text, pad + 12, pad * .85 + 44 * k + 26 * k)
        cards.append(card)
    gap = round(26 * k * K)
    im = Image.new("RGBA", (round(room * K), sum(x.height for x in cards) + gap), (0, 0, 0, 0))
    im.alpha_composite(cards[0])
    im.alpha_composite(cards[1], (0, cards[0].height + gap))
    return im


def _letter(o: Dict[str, Any], room: float, k: float, c: Dict[str, str]) -> Image.Image:
    """Words somebody writes: a line of a CV, an email, a paragraph."""
    size, pad = 45 * k, 48 * k
    ink = Ink(c["ink"], c["soft"], "#c4442f")
    head = block("bold", 38 * k, o["title"], room - 2 * pad, ink) if o.get("title") else None
    paras = [block("letter", size, p, room - 2 * pad, ink, 1.4) for p in ([o["letter"]] if isinstance(o["letter"], str) else o["letter"])]
    between = size * .62
    top = pad + (_tall(head) + 40 * k if head else 0)
    im = visual._card(room * K, (top + sum(map(_tall, paras)) + between * (len(paras) - 1) + pad * .9) * K, 22)
    if head:
        _lay(im, head, pad, pad)
        y = (pad + _tall(head) + 14 * k) * K
        ImageDraw.Draw(im).line([(pad * K, y), ((room - pad) * K, y)], fill="#dfe4ea", width=2 * K)
    y = top
    for p in paras:
        _lay(im, p, pad, y)
        y += _tall(p) + between
    return im


def _search(o: Dict[str, Any], room: float, k: float, c: Dict[str, str]) -> Image.Image:
    size, pad = 50 * k, 40 * k
    lens = icon("search", size * 1.25, c["blue"], .13)
    x = pad + size * 1.25 + 26 * k
    text = block("text", size, o["search"], room - x - pad, Ink(c["ink"], c["soft"], CORAL), 1.32)
    high = max(size * 1.25, _tall(text)) + 2 * pad
    im = visual._card(room * K, high * K, min(high / 2, 58))
    visual._over(im, lens, round(pad * K), round((pad - size * .1) * K))
    _lay(im, text, x, (high - _tall(text)) / 2 + size * .06)
    return im


def _struck(o: Dict[str, Any], room: float, k: float, c: Dict[str, str]) -> Image.Image:
    size, pad = 54 * k, 48 * k
    texts = [block("bold", size, t, room - 2 * pad, Ink(mix(c["ink"], PAPER, .18), c["soft"], CORAL), strike=True) for t in o["struck"]]
    head = block("bold", 34 * k, o["title"].upper(), room - 2 * pad, Ink(c["blue"], c["soft"], CORAL)) if o.get("title") else None
    top, between = pad + (_tall(head) + 26 * k if head else 0), size * .56
    im = visual._card(room * K, (top + sum(map(_tall, texts)) + between * (len(texts) - 1) + pad * .8) * K, 26)
    if head:
        _lay(im, head, pad, pad)
    y = top
    for t in texts:
        _lay(im, t, pad, y)
        y += _tall(t) + between
    return im


def _big(o: Dict[str, Any], room: float, k: float, c: Dict[str, str]) -> Image.Image:
    """One number, or two or three words, as large as they fit."""
    size, pad = 250 * k, 46 * k
    while font("fat", size * K, o["big"]).getlength(o["big"]) > (room - 2 * pad) * K:
        size -= 6
    f = font("fat", size * K)
    a = block("fat", size, o["big"], room * 2, Ink(c["blue"], c["soft"], CORAL))
    b = block("text", 46 * k, o["under"], room - 2 * pad, Ink(c["ink"], c["soft"], CORAL), middle=True) if o.get("under") else None
    line = pad * 1.25 + _cap(f) / K                                 # what the letters stand on, and how far a "y" goes below it
    tail = f.getbbox(o["big"], anchor="ls")[3] / K + 26 * k
    below = max(42 * k, tail)
    im = visual._card(room * K, (line + (below + _tall(b) + pad if b else max(pad, tail))) * K, 26)
    _lay(im, a, (room - (a.width - 2 * a.info["edge"]) / K) / 2, pad * 1.25)
    if b:
        _lay(im, b, (room - (b.width - 2 * b.info["edge"]) / K) / 2, line + below)
    return im


def _table(o: Dict[str, Any], room: float, k: float, c: Dict[str, str]) -> Image.Image:
    """The first row is the heading."""
    size, px, py = 38 * k, 22 * k, 22 * k
    rows = o["table"]
    n = len(rows[0])
    if any(len(r) != n for r in rows):
        raise SwipeError("table: every row needs the same number of cells")
    need = [max(font("bold" if i == 0 else "text", size * K, plain(r[j]) or "A").getlength(plain(r[j])) / K for i, r in enumerate(rows)) + 2 * px for j in range(n)]
    if sum(need) <= room:
        wide = [w + (room - sum(need)) / n for w in need]
    else:                                                           # narrow columns keep what they need, the others share the rest
        wide, left, open_ = [0.0] * n, room, sorted(range(n), key=lambda j: need[j])
        for i, j in enumerate(open_):
            wide[j] = min(need[j], left / (n - i))
            left -= wide[j]
    cells = [[block("bold" if i == 0 else "text", size, r[j], wide[j] - 2 * px, Ink(PAPER if i == 0 else c["ink"], c["soft"], CORAL), 1.25)
              for j in range(n)] for i, r in enumerate(rows)]
    highs = [max(_tall(x) for x in r) + 2 * py for r in cells]
    im = visual._card(room * K, sum(highs) * K, 22)
    shape, d = im.getchannel("A"), ImageDraw.Draw(im)
    d.rectangle([0, 0, im.width, highs[0] * K], fill=c["blue"])
    y = 0.0
    for i, (r, h) in enumerate(zip(cells, highs)):
        if i > 1:
            d.line([(0, y * K), (im.width, y * K)], fill="#dfe4ea", width=2 * K)
        x = 0.0
        for j, cell in enumerate(r):
            _lay(im, cell, x + px, y + py)
            x += wide[j]
        y += h
    im.putalpha(shape)
    return im


def _shown(o: Dict[str, Any], room: float, high: float, stills: Dict[str, Path], root: Path, blue: str) -> Image.Image:
    """Part of a picture of the finished video, or of a picture in the workspace."""
    src = stills[still_key(o)] if o.get("still") is not None else visual._inside(root, o["picture"])
    im = visual.framed(src, room, high - (24 if o.get("label") else 0), border=8, box=tuple(o["box"]) if o.get("box") else None, radius=20)
    return visual.tagged(im, o["label"], blue) if o.get("label") else im


def still_key(o: Dict[str, Any]) -> str:
    return f"{float(o['still']):.2f}"


def thing(o: Dict[str, Any], room: float, k: float, c: Dict[str, str], stills: Dict[str, Path], root: Path, high: float = 620) -> Image.Image:
    kind = next((x for x in OBJECTS if o.get(x) is not None), None)
    if kind is None:
        raise SwipeError(f"object: choose one of {', '.join(OBJECTS)}")
    if kind in ("still", "picture"):
        return _shown(o, room, high, stills, root, c["blue"])
    return {"rows": _rows, "compare": _compare, "letter": _letter, "search": _search, "struck": _struck, "big": _big, "table": _table}[kind](o, room, k, c)


# ---------------------------------------------------------------- the pictures

def tones(cfg: Dict[str, Any], style: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """The colours of the first and last slide, and those of the slides in
    between: dark ones around light ones, or the other way round."""
    out = []
    for s in (style, "light" if style == "dark" else "dark"):
        look = visual._look(cfg, s)
        dark = s == "dark"
        out.append({**look, "dark": dark, "ink": look["ink"], "blue": look["blue"], "soft": mix(look["strong_box"], PAPER, .42),
                    "words": Ink(look["plain"], look["strong_box"], look["strong_box"] if dark else CORAL, box=not dark),
                    "head": PAPER if dark else look["blue"], "quiet": mix(look["plain"], look["ground"], .24)})
    return out[0], out[1]


def _begin(page: Page, tone: Dict[str, Any], cfg: Dict[str, Any], at: str = "") -> Image.Image:
    im = visual._canvas((page.w * K, page.h * K), *tone["slope"])
    visual.header(im, cfg, page.left, page.head, tone["quiet"])
    if at:
        ImageDraw.Draw(im).text((page.right * K, page.head * K), at, font=font("bold", 31 * K, at), fill=tone["quiet"], anchor="rm")
    return im


def _pill(text: str, tone: Dict[str, Any], arrow: bool = False) -> Image.Image:
    f = font("bold", 36 * K, text)
    w = f.getlength(text) + 64 * K + (54 * K if arrow else 0)
    im = visual._card(w, 72 * K, 36, tone["strong_box"])
    d = ImageDraw.Draw(im)
    d.text((32 * K, 37 * K), text, font=f, fill=tone["ink"], anchor="lm")
    if arrow:
        x, y, r = w - 34 * K, 36 * K, 12 * K
        visual._stroke(d, [(x - 40 * K, y), (x, y)], 6 * K, tone["ink"])
        visual._stroke(d, [(x - r, y - r), (x, y)], 6 * K, tone["ink"])
        visual._stroke(d, [(x - r, y + r), (x, y)], 6 * K, tone["ink"])
    return im


def _fit(o: Dict[str, Any], page: Page, space: float, tone: Dict[str, Any], stills: Dict[str, Path], root: Path, most: float = 1.5) -> Optional[Image.Image]:
    """The object as large as it goes in `space`; None when it doesn't."""
    for k in (s for s in SCALES if s <= most):
        im = thing(o, page.room, k, tone, stills, root, max(120.0, space))
        if im.height / K <= space:
            return im
    return None


def cover(sw: Dict[str, Any], page: Page, tone: Dict[str, Any], count: int, cfg: Dict[str, Any], stills: Dict[str, Path], root: Path) -> Image.Image:
    im = _begin(page, tone, cfg)
    y, low = page.head + 74, page.low - 72
    words, _ = visual._words(sw["words"], page.room, (.33 if sw.get("object") else .46) * page.h, tone, 330)
    visual._over(im, words, page.left * K, round(y * K))
    y += words.height / K + 26
    if sw.get("line"):
        line = block("bold", 50, sw["line"], page.room, tone["words"], 1.28)
        _lay(im, line, page.left, y)
        y += _tall(line)
    if sw.get("object"):
        space = low - 34 - y - 40
        o = _fit(sw["object"], page, space, tone, stills, root)
        if o is None:
            raise SwipeError("the first slide has too much on it; shorten its words, its line or its object")
        visual._put(im, o, (page.left + (page.room - o.width / K) / 2) * K, (y + 40 + (space - o.height / K) * .5) * K)
    pill = _pill("Swipe", tone, True)
    visual._over(im, pill, round(page.right * K - pill.width), round(low * K))
    return im


def point(s: Dict[str, Any], page: Page, tone: Dict[str, Any], at: str, cfg: Dict[str, Any], stills: Dict[str, Path], root: Path, number: str = "") -> Image.Image:
    """One idea: a heading, one object, a few words."""
    im = _begin(page, tone, cfg, at)
    top = page.head + 82
    space = page.low - top
    seen = s.get("object") and (s["object"].get("still") is not None or s["object"].get("picture"))
    ink = Ink(tone["head"], tone["strong_box"], tone["strong_box"], box=not tone["dark"])
    heads = {h: block("fat", 100 * h, s["head"], page.room, ink, 1.08) for h in (1.3, 1.2, 1.1, 1.0, .9, .8)}
    lines = max(2, -(-len(s["head"]) // 20))
    large = next((h for h in heads if heads[h].info["lines"] <= lines), .8)
    for k in (x for x in SCALES if x <= 1.0 or not seen):           # a picture needs the room more than its words do
        head = heads[min(large, (1.1 if seen else 1.3) if k >= 1 else 1.0 if k > .85 else .9 if k > .75 else .8)]
        text = block("text", 48 * k, s["text"], page.room, tone["words"], 1.36) if s.get("text") else None
        tag = _tag(number, tone) if number else None
        used = (tag.height / K + 34 if tag else 0) + _tall(head) + 38 + (_tall(text) + 44 if text else 0)
        left = space - used
        o = None
        if s.get("object"):
            if left < 150:
                continue
            o = thing(s["object"], page.room, k, tone, stills, root, min(left - 10, .62 * page.h))
            if o.height / K > left or (seen and o.height / K < min(300, .5 * left)):
                continue
        elif left < 0:
            continue
        if k > 1.1 and text and text.info["lines"] > max(3, -(-len(s["text"]) // 26)):
            continue                                                # letters so large that a short text takes many lines
        break
    else:
        raise SwipeError(f"the slide \"{plain(s['head'])}\" has too many words; make two of it")
    y = top
    if tag:
        visual._over(im, tag, page.left * K, round(y * K))
        y += tag.height / K + 34
    _lay(im, head, page.left, y)
    y += _tall(head) + 38
    spare = left - (o.height / K if o else 0)                       # what is over goes above, between and below
    y += .38 * spare if o else .3 * spare
    if o:
        visual._put(im, o, (page.left + (page.room - o.width / K) / 2) * K, y * K)
        y += o.height / K + 44 + .12 * spare
    if text:
        _lay(im, text, page.left, y)
    return im


def _tag(text: str, tone: Dict[str, Any]) -> Image.Image:
    im = visual._card(96 * K, 96 * K, 24, tone["strong_box"])
    ImageDraw.Draw(im).text((48 * K, 50 * K), text, font=font("fat", 72 * K, text), fill=tone["ink"], anchor="mm")
    return im


def last(sw: Dict[str, Any], page: Page, tone: Dict[str, Any], cfg: Dict[str, Any], count: int) -> Image.Image:
    """Keep it, answer it, see the whole of it."""
    e, im = sw["end"], _begin(page, tone, cfg, f"{count}/{count}")
    y = page.head + 90
    head, _ = visual._words(e["words"], page.room, .27 * page.h, tone, 230)
    visual._over(im, head, page.left * K, round(y * K))
    y += head.height / K + 44
    more, inner = [], page.room - (40 + 76 + 32) - 40               # beside the round sign, with the same edge on both sides
    if e.get("more"):
        more = [block("bold", 34, e["more"][0].upper(), inner, Ink(tone["blue"], tone["soft"], CORAL)),
                *(block("bold" if i == 0 else "text", 44 if i == 0 else 38, t, inner, Ink(tone["ink"] if i == 0 else mix(tone["ink"], PAPER, .28), tone["soft"], CORAL), 1.25)
                  for i, t in enumerate(e["more"][1:]))]
    high = sum(map(_tall, more)) + 20 * max(0, len(more) - 1) + 80 if more else 0
    floor = page.low - high
    if e.get("ask"):
        for size in (66, 60, 54, 48):
            ask = block("bold", size, e["ask"], page.room, tone["words"], 1.26)
            if y + 72 + 30 + _tall(ask) + 50 <= floor:
                break
        else:
            raise SwipeError("the last slide has too many words; shorten the question")
        space = floor - y - 72 - 34 - _tall(ask)
        y += min(90, space * .34)
        pill = _pill(e.get("label") or "Your turn", tone)
        visual._over(im, pill, page.left * K, round(y * K))
        _lay(im, ask, page.left, y + 72 + 34)
    if more:
        card = visual._card(page.room * K, high * K, 26)
        d, r = ImageDraw.Draw(card), 38 * K
        cx, cy = (40 + 38) * K, high * K / 2
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=CORAL)
        d.polygon([(cx - 11 * K, cy - 18 * K), (cx - 11 * K, cy + 18 * K), (cx + 19 * K, cy)], fill=PAPER)
        z = 40.0
        for t in more:
            _lay(card, t, 40 + 76 + 32, z)
            z += _tall(t) + 20
        visual._put(im, card, page.left * K, floor * K)
    return im


def question(q: Dict[str, Any], tone: Dict[str, Any], cfg: Dict[str, Any], more: Sequence[str] = ()) -> Image.Image:
    """For a Story: the question stands above, the middle stays free for the
    app's own sticker, the lesson it belongs to stands below."""
    page = PAGES["question"]
    im = _begin(page, tone, cfg)
    y = page.head + 74
    big = font("fat", 900 * K, "?")
    ghost = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(ghost).text((page.w * K / 2, 1180 * K), "?", font=big, fill=(*visual.rgb(tone["plain"]), 15), anchor="mm")
    im.alpha_composite(ghost)
    pill = _pill(q.get("label") or "Question", tone)
    visual._over(im, pill, page.left * K, round(y * K))
    y += 72 + 44
    for size in (118, 108, 98, 88, 80, 72):
        text = block("fat", size, q["text"], page.room, Ink(tone["plain"], tone["strong_box"], tone["strong_box"], box=not tone["dark"]), 1.14)
        if y + _tall(text) <= 880:
            break
    else:
        raise SwipeError("the question is too long for a Story; one short sentence is enough")
    _lay(im, text, page.left, y)
    if more:
        z = page.low - 92
        a = block("bold", 34, more[0], page.room, Ink(tone["quiet"], tone["strong_box"], CORAL))
        b = block("bold", 42, more[1], page.room, Ink(tone["plain"], tone["strong_box"], CORAL)) if len(more) > 1 else None
        _lay(im, a, page.left, z)
        if b:
            _lay(im, b, page.left, z + 54)
    return im


# ---------------------------------------------------------------- all of them

def draw(sw: Dict[str, Any], cfg: Dict[str, Any], out: Path, kind: str, stills: Dict[str, Path], root: Path) -> List[Path]:
    """Every slide of one size, as JPG, numbered."""
    page = PAGES[kind]
    outer, inner = tones(cfg, sw.get("style", "dark"))
    n = len(sw["slides"]) + 2
    out.mkdir(parents=True, exist_ok=True)
    pics = [lambda: cover(sw, page, outer, n, cfg, stills, root)]
    steps = 0
    for i, s in enumerate(sw["slides"], 2):
        number = ""
        if s.get("step"):
            steps += 1
            number = str(steps)
        pics.append(lambda s=s, i=i, number=number: point(s, page, inner, f"{i}/{n}", cfg, stills, root, number))
    pics.append(lambda: last(sw, page, outer, cfg, n))
    files = []
    for i, make in enumerate(pics, 1):
        files.append(visual._jpg(make(), (page.w, page.h), out / f"{i:02d}.jpg"))
    return files


SIGNS = {"check": " (tick)", "cross": " (cross)", "box": " (empty box)", "question": " (question mark)"}


def _said(rows: Sequence[Sequence[str]], aloud: bool) -> List[str]:
    """The texts of the rows. A number that only counts them (1, 2, 3) is no
    claim, but "12 people" is one. Aloud, every number and sign is named."""
    count = [r[0] for r in rows if r[0].isdigit()]
    steps = not count or count == [str(int(count[0]) + i) for i in range(len(count))]
    out: List[str] = []
    for r in rows:
        sign, left, right = [*r, ""][:3]
        if sign.isdigit() and not steps:
            left = f"{sign} {left}"
        if not aloud:
            out += [x for x in (left, right) if x]
            continue
        lead = f"{sign}. " if len(sign) <= 2 and (steps or not sign.isdigit()) else ""
        text = left + right if right == "?" else f"{left}: {right}" if right else left
        out.append(lead + text + ("" if sign == "question" and text.endswith("?") else SIGNS.get(sign, "")))
    return out


def words_of(o: Optional[Dict[str, Any]], aloud: bool = False) -> List[str]:
    """Every text on an object: for the checks, or (aloud) for the alt text."""
    if not o:
        return []
    out = [o[k] for k in ("title", "search") if o.get(k)]
    big = [o[k] for k in ("big", "under") if o.get(k)]
    if aloud and len(big) == 2 and (re.search(r"\d", big[0]) or not big[1][:1].isupper()):
        big = [" ".join(big)]                # "15 letters" is one text, "Funding date" and "This one counts" are two
    out += big
    out += _said(o.get("rows", []), aloud)
    if o.get("compare"):
        c = o["compare"]
        out += [f"{c.get('no_label') or 'Before'}: {c['no']}", f"{c.get('yes_label') or 'After'}: {c['yes']}"]
    if o.get("letter"):
        out += [o["letter"]] if isinstance(o["letter"], str) else o["letter"]
    if o.get("struck"):
        out.append("Crossed out: " + ", ".join(o["struck"]))
    if o.get("table"):
        head, *rest = o["table"]
        out += [] if aloud else [" | ".join(r) for r in o["table"]]
        for r in rest if aloud else []:      # row by row, each cell with the name of its column
            name = f"{head[0]} {r[0]}" if r[0].isdigit() and head[0] else r[0]
            out += [x for x in (name, *(f"{h}: {x}" if h else x for h, x in zip(head[1:], r[1:]) if x)) if x] or ["An empty row"]
    return out + [o[k] for k in ("shows", "label") if o.get(k)]


def alts(sw: Dict[str, Any]) -> List[str]:
    """What stands on each slide, for people who can't see it."""
    def join(*xs: str) -> str:
        """The pieces as sentences: each one ends, and the next one begins
        with a capital letter. An address or a name such as iPhone stays."""
        t = ""
        for x in (re.sub(r"\s+", " ", plain(x)).strip() for x in xs if x):
            first = re.match(r"(['\"“‘(]*)(\w+)(?=[\s,;:?!'’\"”)]|\.?$|\.\s)", x)
            if first and first[2].islower() and not re.search(r"[,;:]$", t):
                x = first[1] + x[first.start(2)].upper() + x[first.start(2) + 1:]
            t += (" " if t else "") + x + ("" if re.search(r"[.?!:,;…]['\"”’)]*$", x) else ".")
        return t[:495].rsplit(" ", 1)[0] + " …" if len(t) > 500 else t

    e = sw["end"]
    return [join(" ".join(sw["words"]), sw.get("line", ""), *words_of(sw.get("object"), True)),
            *(join(s["head"], *words_of(s.get("object"), True), s.get("text", "")) for s in sw["slides"]),
            join(" ".join(e["words"]), e.get("ask", ""), *e.get("more", []))]


def pdf(pictures: Sequence[Path], texts: Sequence[str], title: str, author: str, out: Path) -> Path:
    """The slides as one document. What stands on each of them lies behind
    the picture as text, so it can be searched and read aloud."""
    from reportlab.pdfgen.canvas import Canvas

    with Image.open(pictures[0]) as im:
        w, h = im.size
    c = Canvas(str(out), pagesize=(w * .5, h * .5), invariant=1)
    c.setTitle(title)
    c.setAuthor(author)
    for p, t in zip(pictures, texts):
        line = c.beginText(20, h * .5 - 30)
        line.setFont("Helvetica", 9)
        line.setTextRenderMode(3)
        for part in re.findall(r".{1,95}(?:\s|$)", t.replace("•", "-").encode("cp1252", "replace").decode("cp1252")):
            line.textLine(part.strip())
        c.drawText(line)
        c.drawImage(str(p), 0, 0, w * .5, h * .5)
        c.showPage()
    c.save()
    return out
