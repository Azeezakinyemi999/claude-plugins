"""The pictures of a visibility pack: a thumbnail, a picture for posts, a pin
and a cover, drawn on this computer from the pack's few words, one object
and the presenter. No picture service is called and nothing is uploaded.

  thumbnail  1920 x 1080   words at the left, the presenter at the right
  post       1080 x 1350   words at the top, the presenter or the object below
  pin        1000 x 1500   the same, taller
  cover      1080 x 1920   the same, clear of a phone's buttons and caption

The presenter is cut out of a still from their own clip where the computer
can do that (macOS 14 or later with Apple's command line tools); elsewhere
the still is shown in a frame. Everything is drawn at double size and made
smaller at the end, so edges stay clean.
"""
from __future__ import annotations

import atexit
import functools
import hashlib
import json
import platform
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from .env import SCRIPTS_DIR, data_dir

SIZES = {"thumbnail": (1920, 1080), "post": (1080, 1350), "pin": (1000, 1500), "cover": (1080, 1920)}
K = 2                                               # drawn this much larger
GREEN, CORAL, GREY, PAPER = "#1fa568", "#f0604d", "#c9d0da", "#ffffff"
MOST_BYTES = 2_000_000                              # YouTube takes 2 MB from a phone, more from a computer
SMALLEST = 9                                        # pixels: letters lower than this in a list of videos can't be read
LARGER = 1.8                                        # an object may be drawn this much larger where nobody stands beside it
RGB = Tuple[int, int, int]


class VisualError(ValueError):
    pass


# ---------------------------------------------------------------- colours and letters

def rgb(c: str) -> RGB:
    c = c.lstrip("#")
    return int(c[:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def mix(a: str, b: str, t: float) -> str:
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(rgb(a), rgb(b)))


def contrast(a: str, b: str) -> float:
    """1 to 21, as in the web's accessibility rules."""
    def light(c):
        v = [x / 255 for x in rgb(c)]
        v = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
        return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]
    x, y = sorted((light(a), light(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


@functools.lru_cache(maxsize=None)
def _face(kind: str) -> Tuple[Optional[str], int]:
    """The font file (and the face in it) for: fat, bold, text, letter."""
    from .pdf_render import font_dirs, ttf_path

    wanted = {"fat": [("HelveticaNeue.ttc", "Condensed Black"), ("Impact.ttf", ""), ("impact.ttf", ""), ("Arial Black.ttf", ""),
                      ("ariblk.ttf", ""), ("LiberationSansNarrow-Bold.ttf", ""), ("DejaVuSansCondensed-Bold.ttf", "")],
              "bold": [("HelveticaNeue.ttc", "Bold")], "text": [("HelveticaNeue.ttc", "Medium")], "letter": []}[kind]
    for name, style in wanted:
        for d in font_dirs():
            p = next(iter(d.rglob(name)), None)
            if p is None:
                continue
            if not style:
                return str(p), 0
            for i in range(24):
                try:
                    if ImageFont.truetype(str(p), 20, index=i).getname()[1] == style:
                        return str(p), i
                except OSError:
                    break
    return ttf_path("Georgia" if kind == "letter" else "Arial", kind in ("fat", "bold")), 0


@functools.lru_cache(maxsize=256)
def _sized(path: Optional[str], index: int, size: int):
    return ImageFont.truetype(path, size, index=index) if path else ImageFont.load_default(size=size)


def font(kind: str, size: float, text: str = "A"):
    from .diagrams import _can_draw, _system_font

    f = _sized(*_face(kind), max(6, round(size)))
    if not _can_draw(f, text):
        other = _system_font(text)
        if not other:
            raise VisualError(f"no font on this computer has all the letters of {text!r}")
        f = _sized(other, 0, max(6, round(size)))
    return f


def width(f, text: str) -> float:
    return f.getlength(text)


def one_name(a: str, b: str) -> bool:
    """"School A" and "Version 2" are one name: never half of it on the next
    line or in the next caption."""
    return a[:1].isupper() and a[-1:].isalpha() and bool(re.match(r"(?:[A-HJ-Z]|\d+)(?!\w)", b))


# ---------------------------------------------------------------- shapes

def _canvas(size: Tuple[int, int], a: str, b: str, c: str) -> Image.Image:
    """A quiet slope of colour from the upper left to the lower right."""
    small = (96, max(2, round(96 * size[1] / size[0])))
    im = Image.new("RGB", small)
    px, (w, h) = im.load(), small
    for y in range(h):
        for x in range(w):
            t = (x / (w - 1) * 0.72 + y / (h - 1) * 0.28)
            px[x, y] = rgb(mix(a, b, t / 0.7) if t < 0.7 else mix(b, c, (t - 0.7) / 0.3))
    return im.resize(size, Image.BICUBIC).convert("RGBA")


def _put(base: Image.Image, im: Image.Image, x: float, y: float, shadow: bool = True) -> None:
    x, y = round(x), round(y)
    if shadow:                                      # drawn small: nobody sees the difference in something so soft
        pad, dy = 57, 12
        a = Image.new("L", (im.width // K + 2 * pad, im.height // K + 2 * pad), 0)
        a.paste(im.getchannel("A").resize((max(1, im.width // K), max(1, im.height // K))), (pad, pad + dy))
        a = a.filter(ImageFilter.GaussianBlur(15)).point(lambda v: round(v * .32)).resize((a.width * K, a.height * K), Image.BILINEAR)
        soft = Image.new("RGBA", a.size, (5, 14, 30, 0))
        soft.putalpha(a)
        _over(base, soft, x - pad * K, y - pad * K)
    _over(base, im, x, y)


def _over(base: Image.Image, im: Image.Image, x: int, y: int) -> None:
    """alpha_composite that lets a picture reach over the edge."""
    box = (max(0, -x), max(0, -y), min(im.width, base.width - x), min(im.height, base.height - y))
    if box[2] > box[0] and box[3] > box[1]:
        base.alpha_composite(im.crop(box), (max(0, x), max(0, y)))


def _card(w: float, h: float, radius: float = 30, fill: str = PAPER) -> Image.Image:
    im = Image.new("RGBA", (round(w), round(h)), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle([0, 0, im.width - 1, im.height - 1], radius * K, fill=fill)
    return im


def _stroke(d: ImageDraw.ImageDraw, pts: Sequence[Tuple[float, float]], w: float, col: str) -> None:
    d.line(pts, fill=col, width=round(w), joint="curve")
    for x, y in (pts[0], pts[-1]):
        d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=col)


def icon(name: str, size: float, col: str, weight: float = 0.12) -> Image.Image:
    """A small drawing in a square of `size` (in final pixels)."""
    s = size * K
    im = Image.new("RGBA", (round(s), round(s)), (0, 0, 0, 0))
    d, w = ImageDraw.Draw(im), s * weight
    at = lambda *xy: [(xy[i] * s, xy[i + 1] * s) for i in range(0, len(xy), 2)]
    if name == "check":
        _stroke(d, at(.19, .54, .41, .76, .82, .28), w, col)
    elif name == "cross":
        _stroke(d, at(.25, .25, .75, .75), w, col)
        _stroke(d, at(.75, .25, .25, .75), w, col)
    elif name == "search":
        d.ellipse([.14 * s, .14 * s, .72 * s, .72 * s], outline=col, width=round(w))
        _stroke(d, at(.66, .66, .87, .87), w, col)
    elif name == "mail":
        d.rounded_rectangle([.09 * s, .2 * s, .91 * s, .8 * s], .07 * s, outline=col, width=round(w * .85))
        _stroke(d, at(.15, .28, .5, .56, .85, .28), w * .85, col)
    elif name == "file":
        d.line(at(.22, .1, .6, .1, .8, .3, .8, .9, .22, .9, .22, .1), fill=col, width=round(w * .85), joint="curve")
        for y in (.46, .6, .74):
            _stroke(d, at(.36, y, .66, y), w * .7, col)
    elif name == "question":
        f = font("fat", s * .95, "?")
        d.text((s / 2, s * .5), "?", font=f, fill=col, anchor="mm")
    return im


def _mark(name: str, size: float, ink: str) -> Image.Image:
    """The sign at the beginning of a row."""
    s = round(size * K)
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if name in ("check", "cross"):
        d.rounded_rectangle([0, 0, s - 1, s - 1], .23 * s, fill=GREEN if name == "check" else CORAL)
        im.alpha_composite(icon(name, size, PAPER, 0.15))
    elif name == "box":
        d.rounded_rectangle([0, 0, s - 1, s - 1], .23 * s, outline=CORAL, width=round(s * .105))
    elif name == "dot":
        d.ellipse([.34 * s, .34 * s, .66 * s, .66 * s], fill=ink)
    elif name != "none":
        im.alpha_composite(icon(name, size, CORAL if name == "question" else ink))
    return im


# ---------------------------------------------------------------- the one object

def _rows(o: Dict[str, Any], ink: str, blue: str, room: float) -> Image.Image:
    rows = [[*r, ""][:3] for r in o["list"]]
    lead = any(r[0] != "none" for r in rows)            # a row without a sign begins where the others' words begin
    size, pad, gap = 84, 50, 34
    while True:
        f, g = font("bold", size * K, "".join(r[1] + r[2] for r in rows) + "A"), font("fat", size * 1.24 * K, o.get("title") or "A")
        mark = size * 1.04
        w = max(width(f, r[1]) + ((mark + gap) * K if lead else 0) + (width(f, r[2]) + 60 * K if r[2] else 0) for r in rows)
        w = max(w, width(g, o.get("title") or "")) + 2 * pad * K
        if w <= room * K or size < 40:
            break
        size -= 4
    pitch, head = size * 1.46 * K, (size * 1.3 * K if o.get("title") else 0)
    im = _card(max(w, 460 * K), head + pitch * len(rows) + 2 * 32 * K)
    d, y = ImageDraw.Draw(im), 32 * K
    if o.get("title"):
        d.text((pad * K, y + head / 2), o["title"], font=g, fill=blue, anchor="lm")
        y += head
    for m, left, right in rows:
        x, mid = pad * K, y + pitch / 2
        if m != "none":
            p = _mark(m, mark, blue)
            im.alpha_composite(p, (round(x), round(mid - p.height / 2)))
        x += (mark + gap) * K if lead else 0
        d.text((x, mid), left, font=f, fill=ink, anchor="lm")
        if right:
            d.text((im.width - pad * K, mid), right, font=f, fill=CORAL if m in ("box", "cross", "question") else mix(ink, PAPER, .4), anchor="rm")
        y += pitch
    return im


def _lines(o: Dict[str, Any], key: str, ink: str, blue: str, room: float) -> Image.Image:
    """struck: words crossed out. note: a letter somebody is writing."""
    texts, struck, size, pad = o[key], key == "struck", 86, 54
    kind = "bold" if struck else "letter"
    while True:
        f, g = font(kind, size * K, "".join(texts) + "A"), font("fat", size * 1.24 * K, o.get("title") or "A")
        w = max(*(width(f, t) for t in texts), width(g, o.get("title") or "")) + 2 * pad * K + (0 if struck else 30 * K)
        if w <= room * K or size < 40:
            break
        size -= 4
    pitch, head = size * 1.4 * K, (size * 1.3 * K if o.get("title") else 0)
    im = _card(max(w, 420 * K), head + pitch * len(texts) + 2 * 36 * K)
    d, y = ImageDraw.Draw(im), 36 * K
    if o.get("title"):
        d.text((pad * K, y + head / 2), o["title"], font=g, fill=blue, anchor="lm")
        y += head
    for i, t in enumerate(texts):
        mid = y + pitch / 2
        d.text((pad * K, mid), t, font=f, fill=mix(ink, PAPER, .22) if struck else ink, anchor="lm")
        end = pad * K + width(f, t)
        if struck:
            _stroke(d, [(pad * K - 14 * K, mid + 8 * K), (end + 14 * K, mid - 6 * K)], 12 * K, CORAL)
        elif i == len(texts) - 1:
            d.rounded_rectangle([end + 12 * K, mid - size * .5 * K, end + 21 * K, mid + size * .5 * K], 4 * K, fill=CORAL)
        y += pitch
    return im


def _search(text: str, ink: str, blue: str, room: float) -> Image.Image:
    size = 88
    while True:
        f = font("text", size * K, text)
        w = (44 + size * 1.1 + 28) * K + width(f, text) + (18 + 10 + 48) * K
        if w <= room * K or size < 40:
            break
        size -= 4
    h = size * 1.95 * K
    im = _card(w, h, h / K / 2)
    lens = icon("search", size * 1.1, blue, .13)
    im.alpha_composite(lens, (44 * K, round((h - lens.height) / 2)))
    d, x = ImageDraw.Draw(im), (44 + size * 1.1 + 28) * K
    d.text((x, h / 2), text, font=f, fill=ink, anchor="lm")
    x += width(f, text) + 16 * K
    d.rounded_rectangle([x, h / 2 - size * .57 * K, x + 10 * K, h / 2 + size * .57 * K], 4 * K, fill=CORAL)
    return im


def _yes_no() -> Image.Image:
    s, gap = 250 * K, 56 * K
    im = Image.new("RGBA", (2 * s + gap, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for x, name, col in ((0, "check", GREEN), (s + gap, "cross", CORAL)):
        d.ellipse([x, 0, x + s - 1, s - 1], fill=col)
        i = icon(name, 176, PAPER, .135)
        im.alpha_composite(i, (round(x + (s - i.width) / 2), round((s - i.height) / 2)))
    return im


def _stamped(o: Dict[str, Any], ink: str, blue: str, room: float) -> Image.Image:
    w, h = min(800, room - 60) * K, 330 * K
    im = _card(w, h)
    d = ImageDraw.Draw(im)
    if o.get("title"):
        size = 78
        while width(font("bold", size * K, o["title"]), o["title"]) > w - 104 * K and size > 30:
            size -= 4
        d.text((52 * K, 74 * K), o["title"], font=font("bold", size * K, o["title"]), fill=ink, anchor="lm")
    for y, share in ((150, .68), (198, .58), (246, .62)):
        d.rounded_rectangle([52 * K, y * K, w * share, (y + 20) * K], 10 * K, fill=GREY)
    text = o["stamp"].upper()
    size = 112
    while width(font("fat", size * K, text), text) > w * .72 and size > 50:
        size -= 6
    f = font("fat", size * K, text)
    tw, th = width(f, text) + 56 * K, size * 1.22 * K
    st = Image.new("RGBA", (round(tw), round(th)), (0, 0, 0, 0))
    sd = ImageDraw.Draw(st)
    sd.rounded_rectangle([6 * K, 6 * K, tw - 6 * K, th - 6 * K], 20 * K, fill=PAPER, outline=CORAL, width=12 * K)
    sd.text((tw / 2, th / 2), text, font=f, fill=CORAL, anchor="mm")
    st = st.rotate(8, Image.BICUBIC, expand=True)
    out = Image.new("RGBA", (round(w + 46 * K), round(h + 20 * K)), (0, 0, 0, 0))
    out.alpha_composite(im)
    out.alpha_composite(st, (round(out.width - st.width), round(out.height - st.height)))
    return out


def framed(path: Path, w: float, h: float, turn: float = 0.0, border: float = 12, box: Optional[Tuple[int, int, int, int]] = None,
           radius: float = 22) -> Image.Image:
    """A picture in a white frame, never stretched, at most w x h."""
    with Image.open(path) as src:
        im = ImageOps.exif_transpose(src).convert("RGBA")
    im = im.crop(box) if box else im
    s = min((w - 2 * border) * K / im.width, (h - 2 * border) * K / im.height)
    im = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.LANCZOS)
    under = Image.new("RGBA", im.size, PAPER)
    under.alpha_composite(im)
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, im.width - 1, im.height - 1], max(1, radius - border) * K, fill=255)
    card = _card(im.width + 2 * border * K, im.height + 2 * border * K, radius)
    card.paste(under.convert("RGB"), (round(border * K), round(border * K)), mask)
    return card.rotate(turn, Image.BICUBIC, expand=True) if turn else card


def tag(text: str, ground: str, size: float = 25) -> Image.Image:
    """A small label, such as "Example data"."""
    f = font("bold", size * K, text)
    im = Image.new("RGBA", (round(f.getlength(text) + 40 * K), round((size + 21) * K)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, im.width - 1, im.height - 1], 11 * K, fill=ground)
    d.text((im.width / 2, im.height / 2), text, font=f, fill=PAPER, anchor="mm")
    return im


def tagged(im: Image.Image, text: str, ground: str) -> Image.Image:
    """The picture with a small label across its lower edge, at the right."""
    t = tag(text, ground)
    out = Image.new("RGBA", (im.width, im.height + t.height // 2), (0, 0, 0, 0))
    out.paste(im, (0, 0))
    out.alpha_composite(t, (max(0, im.width - t.width - 26 * K), out.height - t.height))
    return out


def thing(o: Dict[str, Any], root: Path, ink: str, blue: str, room: float, high: float = 700) -> Image.Image:
    if o.get("search"):
        return _search(o["search"], ink, blue, room)
    if o.get("list"):
        return _rows(o, ink, blue, room)
    for key in ("struck", "note"):
        if o.get(key):
            return _lines(o, key, ink, blue, room)
    if o.get("yes_no"):
        return _yes_no()
    if o.get("stamp"):
        return _stamped(o, ink, blue, room)
    if o.get("picture"):
        return framed(_inside(root, o["picture"]), room, high)
    raise VisualError("picture.object: choose search, list, struck, yes_no, stamp, note or picture")


def _inside(root: Path, name: str) -> Path:
    p = (Path(root) / Path(name).expanduser()).resolve()
    if not p.is_file():
        raise VisualError(f"{name} is not there")
    if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
        return p
    return _first_page(p)


@functools.lru_cache(maxsize=16)
def _first_page(p: Path) -> Path:
    """The first page of a PDF, Word file or deck, as a picture."""
    from .preview import PreviewError, pages_png, to_pdf

    out = Path(tempfile.mkdtemp(prefix="gv-page-"))
    atexit.register(shutil.rmtree, out, True)       # the page is read more than once
    try:
        return pages_png(to_pdf(p, out), out, dpi=150, first=1, last=1)[0]
    except (PreviewError, IndexError) as e:
        raise VisualError(f"{p.name}: {e}") from None


# ---------------------------------------------------------------- the presenter

def person_tool() -> Optional[Path]:
    """The small helper for faces and outlines, compiled once; None where
    this computer cannot have it."""
    src = SCRIPTS_DIR / "tools" / "person.swift"
    if platform.system() != "Darwin" or not shutil.which("swiftc"):
        return None
    if subprocess.run(["xcode-select", "-p"], capture_output=True).returncode != 0:
        return None                                 # without the tools, asking for swiftc opens a window
    out = data_dir() / "tools" / f"person-{hashlib.sha256(src.read_bytes()).hexdigest()[:12]}"
    if not out.is_file():
        out.parent.mkdir(parents=True, exist_ok=True)
        part = out.with_suffix(".new")
        r = subprocess.run(["swiftc", "-O", str(src), "-o", str(part)], capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            return None
        part.replace(out)
    return out


def faces(paths: Sequence[Path]) -> Dict[str, Dict[str, Any]]:
    tool = person_tool()
    if not tool or not paths:
        return {}
    r = subprocess.run([str(tool), "faces", *map(str, paths)], capture_output=True, text=True, timeout=300)
    rows = [json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]
    return {x["file"]: x for x in rows if x.get("w")}


def still(clip: Path, at: float, out: Path) -> Path:
    from .compose import ComposeError, _run

    try:
        _run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, at):.3f}", "-i", str(clip), "-frames:v", "1", str(out)], timeout=120)
    except ComposeError as e:
        raise VisualError(str(e)) from None
    if not out.is_file():
        raise VisualError(f"{clip.name} has no picture at {at:g} s")
    return out


def _presenter(p: Dict[str, Any], it: Any, root: Path, tmp: Path, notes: List[str]) -> Optional[Dict[str, Any]]:
    """The presenter as {image, face, cut}: the still, where the face is,
    and whether the background is gone."""
    if p.get("file"):
        src = _inside(root, p["file"])
    else:
        clip = _clip(p, it, root)
        if clip is None:
            return None
        src = still(clip, float(p.get("at", 0)), tmp / "still.png")
    with Image.open(src) as im:
        clear = im.mode in ("RGBA", "LA") and im.getchannel("A").getextrema()[0] < 128
    face = faces([src]).get(str(src))
    cut, tool = src if clear else None, person_tool()
    if not clear and tool:
        r = subprocess.run([str(tool), "cut", str(src), str(tmp / "cut.png")], capture_output=True, text=True, timeout=120)
        cut = tmp / "cut.png" if r.returncode == 0 and (tmp / "cut.png").is_file() else None
    if cut is None:
        notes.append("the presenter could not be cut out on this computer, so the still is shown in a frame")
    if face is None:
        notes.append("no face was found in the still; look whether the presenter is placed well")
    elif face["eyes"] < 0.16:
        notes.append("the eyes look closed in this still; choose another second with `gv.py visibility stills`")
    return {"image": cut or src, "face": face, "cut": cut is not None, "set": p}


def _clip(p: Dict[str, Any], it: Any, root: Path) -> Optional[Path]:
    if p.get("from"):
        c = (Path(root) / Path(p["from"]).expanduser()).resolve()
        if not c.is_file():
            raise VisualError(f"picture.person.from: {p['from']} is not there")
        return c
    return it.clip


def _figure(who: Dict[str, Any], size: Tuple[int, int], x: float, top: float, face_w: float, chin: float = 2.0) -> Image.Image:
    """The cut-out presenter with a white edge and a soft shadow, standing on
    the picture's lower rim. x, top and chin (the lowest it may be) are
    shares of the canvas."""
    W, H = size
    p, f = who["set"], who["face"]
    with Image.open(who["image"]) as src:
        im = src.convert("RGBA")
    if p.get("without"):
        m = im.getchannel("A")
        ImageDraw.Draw(m).polygon([tuple(q) for q in p["without"]], fill=0)
        im.putalpha(m)
    box = im.getchannel("A").point(lambda v: 255 if v > 60 else 0).getbbox()
    if not box:
        raise VisualError("nothing is left of the presenter; check picture.person.without")
    fw = f["w"] if f else (box[2] - box[0]) * 0.36
    cx = f["x"] + fw / 2 if f else (box[0] + box[2]) / 2
    low = f["y"] + f["h"] if f else box[1] + fw * 1.6
    y = top * H
    s = min(face_w * W * p.get("size", 1) / fw, max(.1, chin * H - y) / max(1, low - box[1]))
    s = max(s, (H - y + 14) / (box[3] - box[1]))
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    light = float(p.get("light", 1))
    col = im.convert("RGB").point([round(255 * (v / 255) ** (1 / light)) for v in range(256)] * 3)
    col = ImageEnhance.Contrast(ImageEnhance.Brightness(col).enhance(1.04)).enhance(1.02)
    if s > 1.05:
        col = col.filter(ImageFilter.UnsharpMask(radius=1.4 * s, percent=38, threshold=2))
    im = Image.merge("RGBA", (*col.split(), im.getchannel("A")))
    px, py = round(x * W - cx * s), round(y - box[1] * s)
    # The edge and the shadow are made at the final size, on a larger sheet: the edge must not close along the rim.
    w, h, pad = W // K, H // K, 100
    big = Image.new("L", (w + 2 * pad, h + 2 * pad), 0)
    big.paste(im.getchannel("A").resize((max(1, im.width // K), max(1, im.height // K)), Image.BILINEAR), (px // K + pad, py // K + pad))
    unit = min(w, h) / 1080
    solid = big.point(lambda v: 255 if v > 120 else 0).filter(ImageFilter.MedianFilter(3))
    ring = solid.filter(ImageFilter.GaussianBlur(7.2 * unit)).point(lambda v: max(0, min(255, round((v - 9) * 16))))
    shade = big.filter(ImageFilter.GaussianBlur(26 * unit)).point(lambda v: round(v * .42))
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for mask, colour in ((shade, (6, 14, 28)), (ring, (255, 255, 255))):
        c = Image.new("RGBA", (W, H), (*colour, 255))
        c.putalpha(mask.crop((pad, pad, pad + w, pad + h)).resize((W, H), Image.BILINEAR))
        layer.alpha_composite(c)
    _over(layer, im, px, py)
    return layer


def _portrait(who: Dict[str, Any], w: float, h: float) -> Image.Image:
    """Where nothing can be cut out: the still around the face, in a frame."""
    with Image.open(who["image"]) as im:
        iw, ih = im.size
    f = who["face"] or {"x": iw * .4, "y": ih * .2, "w": iw * .2, "h": iw * .2}
    ch = min(ih, f["h"] * 3.2)
    cw = min(iw, ch * w / h)
    x = min(max(0, f["x"] + f["w"] / 2 - cw / 2), iw - cw)
    y = min(max(0, f["y"] - f["h"] * .75), ih - ch)
    return framed(who["image"], w, h, turn=2.5, border=14, box=(round(x), round(y), round(x + cw), round(y + ch)), radius=30)


# ---------------------------------------------------------------- the words

def pieces(line: str) -> List[Tuple[str, bool]]:
    """'Type *this*' -> [('TYPE ', False), ('THIS', True)]"""
    return [(t.upper(), bool(i % 2)) for i, t in enumerate(line.split("*")) if t]


def _words(lines: Sequence[str], room: float, high: float, look: Dict[str, str], most: float) -> Tuple[Image.Image, float]:
    """The few words as large as they fit, and how high a capital is (final pixels)."""
    text = "".join(t for l in lines for t, _ in pieces(l))
    f = font("fat", 400, text)
    cap = -f.getbbox("H", anchor="ls")[1]
    boxed, step = look["style"] == "light", (1.36 if look["style"] == "light" else 1.25)
    wide = max(sum(width(f, t) for t, _ in pieces(l)) for l in lines) + (cap * .28 if boxed else 0)
    tall = cap * (1 + step * (len(lines) - 1)) + (cap * .3 if boxed else 0)
    s = min(room * K / wide, high * K / tall, most * K / 400)
    f = font("fat", 400 * s, text)
    cap = -f.getbbox("H", anchor="ls")[1]
    lead = cap * .15 if boxed else 0
    im = Image.new("RGBA", (round(wide * s + 8), round(cap * (1 + step * (len(lines) - 1)) + 2 * lead + cap * .3)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, l in enumerate(lines):
        x, y = 0.0, lead + cap + i * step * cap
        for t, strong in pieces(l):
            w = width(f, t)
            if strong and boxed:
                bare = t.strip()
                x0 = x + width(f, t[:len(t) - len(t.lstrip())])
                bw = width(f, bare)
                d.rectangle([x0, y - cap * 1.14, x0 + bw + cap * .22, y + cap * .14], fill=look["strong_box"])
                d.text((x0 + cap * .11, y), bare, font=f, fill=look["strong"], anchor="ls")
                x += w + cap * .22
            else:
                d.text((x, y), t, font=f, fill=look["strong"] if strong else look["plain"], anchor="ls")
                x += w
    return im, cap / K


def _look(cfg: Dict[str, Any], style: str) -> Dict[str, str]:
    b, hi = cfg["brand"], cfg["visibility"]["highlight"]
    blue, ink = b["primary"], mix(b["primary"], "#0a0f18", .5)
    if style == "light":
        return {"style": style, "slope": [mix(b["accent"], PAPER, .82), mix(b["accent"], PAPER, .35), b["accent"]], "panel": [mix(blue, PAPER, .12), blue],
                "plain": ink, "strong": ink, "strong_box": hi, "ground": b["accent"], "ink": ink, "blue": blue, "site": PAPER}
    return {"style": style, "slope": [mix(blue, "#050a14", .5), blue, mix(blue, PAPER, .1)], "panel": [mix(hi, PAPER, .16), hi], "plain": PAPER,
            "strong": hi, "strong_box": hi, "ground": mix(blue, PAPER, .1), "ink": ink, "blue": blue, "site": ink}


def _panel(base: Image.Image, corners: Sequence[Tuple[float, float]], cols: Sequence[str]) -> None:
    W, H = base.size
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).polygon([(x * W, y * H) for x, y in corners], fill=255)
    fill = Image.new("RGB", (1, 2))
    fill.putpixel((0, 0), rgb(cols[0]))
    fill.putpixel((0, 1), rgb(cols[1]))
    base.paste(fill.resize((W, H), Image.BILINEAR), (0, 0), m)


# ---------------------------------------------------------------- the pictures

def _stack(base: Image.Image, parts: Sequence[Tuple[Image.Image, bool]], x: float, mid: float, gap: float) -> None:
    """One below the other, the whole of it centred on `mid`."""
    y = mid - (sum(p.height for p, _ in parts) + gap * (len(parts) - 1)) / 2
    for im, shadow in parts:
        _put(base, im, x, y, shadow)
        y += im.height + gap


def _scaled(im: Image.Image, s: float) -> Image.Image:
    return im if abs(s - 1) < .01 else im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.LANCZOS)


def _room(im: Image.Image, w: float, h: float) -> float:
    """How much larger or smaller an object may get in w x h (final pixels)."""
    return min(w * K / im.width, h * K / im.height, LARGER)


def wide(p: Dict[str, Any], look: Dict[str, str], who: Optional[Dict[str, Any]], root: Path, notes: List[str]) -> Image.Image:
    W, H = (v * K for v in SIZES["thumbnail"])
    base = _canvas((W, H), *look["slope"])
    _panel(base, [(.7073, -.01), (1.1, -.01), (1.1, 1.01), (.6052, 1.01)], look["panel"])
    o, left, high = p.get("object"), 78, SIZES["thumbnail"][1] - 2 * 66
    under = thing(o, root, look["ink"], look["blue"], 1010, 460) if o and who else None
    beside = None                                               # nobody at the right: the object goes there, or below when it is flat
    if o and not who:
        if o.get("picture"):
            beside = framed(_inside(root, o["picture"]), 800, 900, turn=2.5)
        else:
            im = thing(o, root, look["ink"], look["blue"], 1760)
            right, below = _room(im, 800, 900), _room(im, 1500, 400)     # 1500: YouTube writes the length into the lower right corner
            beside, under = (None, _scaled(im, below)) if below > 1.25 * right else (_scaled(im, right), None)
            high -= 60 if under else 0
    room, most = (1010, 340) if who else ((900, 380) if beside else (1080, 380))
    words, cap = _words(p["words"], room, high - (under.height / K + 56 if under else 0), look, most)
    _stack(base, [(words, False)] + ([(under, True)] if under else []), left * K, H / 2, 56 * K)
    if who and who["cut"]:
        q = who["set"]
        base.alpha_composite(_figure(who, (W, H), q.get("x", .7813), q.get("top", .0426), .1719))
    elif who:
        im = _portrait(who, 640, 880)
        _put(base, im, 1500 * K - im.width / 2, (H - im.height) / 2)
    elif beside:
        _put(base, beside, min(1450 * K - beside.width / 2, W - beside.width - 40 * K), (H - beside.height) / 2)
    _readable(cap * 168 / SIZES["thumbnail"][0], "thumbnail", notes)
    return base


def tall(kind: str, p: Dict[str, Any], look: Dict[str, str], who: Optional[Dict[str, Any]], root: Path, site: str,
         notes: List[str]) -> Image.Image:
    w, h = SIZES[kind]
    W, H = w * K, h * K
    top, low = (.135, .80) if kind == "cover" else (.06, .955)      # what a phone does not cover with its own buttons
    base = _canvas((W, H), *look["slope"])
    _panel(base, [(-.01, .68), (1.01, .56), (1.01, 1.01), (-.01, 1.01)], look["panel"])
    m, o, gap = .072 * w, p.get("object"), .024 * h
    room = w - 2 * m
    page = bool(o and o.get("picture") and not who)                 # the page or screen is the main thing
    floor = h * (low if kind == "cover" else low - .07)             # above the web address
    im, beside, high, most = None, False, h * (.27 if o or who else .5), w * .27
    if o and not who and not page:                                  # the words and the object share the whole height
        im = thing(o, root, look["ink"], look["blue"], 1760)
        im = _scaled(im, _room(im, room, h * .42))
        high, most = min(h * .4, floor - h * top - im.height / K - 2 * gap), w * .36
    words, cap = _words(p["words"], room, high, look, most)
    y = h * top
    _put(base, words, m * K, y * K, False)
    y += words.height / K + gap
    figure = None
    if o and who:
        def sized(side: bool) -> Image.Image:
            im = thing(o, root, look["ink"], look["blue"], w * .47 if side else room, h * (.3 if side else .24))
            return _scaled(im, min(1, _room(im, w * .47 if side else room, h * (.36 if side else .2))))

        im = thing(o, root, look["ink"], look["blue"], room, h * .24)
        beside = im.width <= .62 * W                                # a wide object goes over the presenter, any other beside
        im = sized(beside)
        if beside and who["cut"]:
            figure = _figure(who, (W, H), .71, y / h, .31, low - .08)
            x0, y0 = round(m * K), round((y + .035 * h) * K)
            under = figure.getchannel("A").crop((x0, y0, x0 + im.width, y0 + im.height)).histogram()
            if sum(under[128:]) > .015 * im.width * im.height:      # it would lie on the presenter's hat or shoulder
                beside, figure, im = False, None, sized(False)
        if not beside:
            _put(base, im, m * K, y * K)
            y += im.height / K + gap
    if page:
        space = h * (low if kind == "cover" else 1.0) - y
        _put(base, framed(_inside(root, o["picture"]), w * .74, max(space * 1.35, h * .3), turn=3, border=10), w * .13 * K, y * K)
    elif who and who["cut"]:
        base.alpha_composite(figure or _figure(who, (W, H), .71 if beside else .62, y / h, .31, low - .08))
    elif who:
        box = _portrait(who, w * (.44 if beside else .6), h * low - y - (gap if kind == "cover" else .08 * h))
        _put(base, box, W - box.width - m * K, y * K)
    if im and beside:
        _put(base, im, m * K, (y + .035 * h) * K)
    elif im and not who:
        _put(base, im, (W - im.width) / 2, (y + floor) / 2 * K - im.height / 2)
    if site and kind != "cover":
        _site(base, site, m, h, look)
    _readable(cap * 360 / w, kind, notes, 14)
    return base


def _site(base: Image.Image, site: str, m: float, h: float, look: Dict[str, str]) -> None:
    f = font("bold", 34 * K, site)
    w, ht = width(f, site) + 44 * K, 66 * K
    pill = _card(w, ht, 33)
    ImageDraw.Draw(pill).text((w / 2, ht / 2), site, font=f, fill=look["ink"], anchor="mm")
    _put(base, pill, m * K, (h - 40) * K - ht)


def header(base: Image.Image, cfg: Dict[str, Any], x: float, mid: float, ink: str) -> None:
    """The logo on its plate and the web address beside it, on one line."""
    from . import watermark

    if watermark.wanted(cfg, None, "videos"):
        logo, h = watermark.drawing(cfg), 46
        logo = logo.resize((round(logo.width * h * K / logo.height), h * K), Image.LANCZOS)
        plate = _card(logo.width + 28 * K, (h + 22) * K, 14, cfg["watermark"]["video_plate"] or PAPER)
        plate.alpha_composite(logo, (14 * K, 11 * K))
        _over(base, plate, round(x * K), round((mid - (h + 22) / 2) * K))
        x += plate.width / K + 22
    site = re.sub(r"^https?://(www\.)?|/+$", "", cfg["visibility"]["website"])
    if site:
        ImageDraw.Draw(base).text((x * K, mid * K), site, font=font("bold", 31 * K, site), fill=ink, anchor="lm")


def _readable(pixels: float, what: str, notes: List[str], least: float = SMALLEST) -> None:
    if pixels < least:
        notes.append(f"{what}: the words are only {pixels:.0f} pixels high on a phone; use fewer or shorter ones")


def _jpg(im: Image.Image, size: Tuple[int, int], out: Path) -> Path:
    small = im.convert("RGB").resize(size, Image.LANCZOS)
    for q in (93, 90, 86, 80, 72):
        small.save(out, "JPEG", quality=q, subsampling=0 if q > 86 else 2, optimize=True)
        if out.stat().st_size < MOST_BYTES:
            break
    return out


def draw(ws: Any, cfg: Dict[str, Any], pack: Dict[str, Any], it: Any, need: Sequence[str], out: Path) -> Dict[str, Any]:
    """The pictures in `need`, as JPG in `out`, and a sheet to look at."""
    p, notes = pack["picture"], []
    look = _look(cfg, p.get("style", "dark"))
    who = _presenter(p["person"], it, ws.root, out, notes) if p.get("person") else None
    if p.get("person") and who is None:
        notes.append("there is no clip of the presenter alone; name one in picture.person.from, or set person to false")
    if contrast(look["strong"], look["strong_box"] if look["style"] == "light" else look["ground"]) < 3:
        notes.append("the strong words hardly stand out from what is behind them; change visibility.highlight")
    site = re.sub(r"^https?://(www\.)?|/+$", "", cfg["visibility"]["website"])

    def make(kind: str) -> Path:
        im = wide(p, look, who, ws.root, notes) if kind == "thumbnail" else tall(kind, p, look, who, ws.root, site, notes)
        return _jpg(im, SIZES[kind], out / f"{kind}.jpg")

    with ThreadPoolExecutor(4) as pool:
        files = dict(zip(need, pool.map(make, need)))
    return {"files": files, "notes": list(dict.fromkeys(notes)), "sheet": sheet(files, out / "look.jpg", it.seconds)}


# ---------------------------------------------------------------- looking at them

def sheet(files: Dict[str, Path], out: Path, seconds: float = 0) -> Path:
    """All pictures on one page, the thumbnail also as small as in a list of
    videos: on white and black, in colour and grey, with the length YouTube
    writes over its corner."""
    from .visibility_rules import clock

    tallest, x, row = 640, 24, []
    for kind, p in files.items():
        with Image.open(p) as src:
            im = src.convert("RGB")
        im = im.resize((round(im.width * tallest / im.height), tallest), Image.LANCZOS)
        row.append((x, im))
        x += im.width + 24
    small = "thumbnail" in files
    page = Image.new("RGB", (max(x, 860), tallest + 48 + (150 if small else 0)), "#8a8f96")
    for px, im in row:
        page.paste(im, (px, 24))
    if small:
        with Image.open(files["thumbnail"]) as src:
            t = src.convert("RGB").resize((168, 94), Image.LANCZOS)
        d, f = ImageDraw.Draw(page), font("bold", 11)
        for i, (ground, im) in enumerate((("#ffffff", t), ("#0f0f0f", t), ("#ffffff", ImageOps.grayscale(t).convert("RGB")))):
            px, py = 24 + i * 210, tallest + 48
            d.rectangle([px, py, px + 192, py + 118], fill=ground)
            page.paste(im, (px + 12, py + 12))
            mark = clock(seconds)
            d.rounded_rectangle([px + 176 - 8 - 7 * len(mark), py + 88, px + 176, py + 103], 3, fill="#000000")
            d.text((px + 172 - 3.5 * len(mark), py + 95), mark, font=f, fill="#ffffff", anchor="mm")
    page.save(out, quality=90)
    return out


def stills(clip: Path, out: Path, seconds: float, count: int = 24) -> Dict[str, Any]:
    """Stills of a clip with the seconds they were taken at, the best first,
    on one numbered sheet."""
    from .compose import _run

    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("still-*.jpg"):
        old.unlink()
    step = max(0.4, (seconds - 0.4) / count)
    _run(["ffmpeg", "-v", "error", "-y", "-ss", "0.2", "-i", str(clip), "-an", "-vf", f"fps=1/{step:.4f}", "-frames:v", str(count), "-q:v", "2",
          str(out / "still-%03d.jpg")], timeout=300)
    # fps writes the picture nearest to the middle of each step
    rows = [{"path": p, "at": round(0.2 + step * (i + 0.5), 2)} for i, p in enumerate(sorted(out.glob("still-*.jpg")))]
    if not rows:
        raise VisualError(f"{clip.name} has no pictures")
    found = faces([r["path"] for r in rows])
    for r in rows:
        r["face"] = found.get(str(r["path"]))
    seen = [r["face"] for r in rows if r["face"]]

    def share(f: Dict[str, Any], key: str) -> float:
        lo, hi = min(x[key] for x in seen), max(x[key] for x in seen)
        return (f[key] - lo) / (hi - lo) if hi > lo else 0.0

    for r in rows:
        f = r["face"]
        r["score"] = round(1.2 * share(f, "eyes") + share(f, "quality") - .35 * share(f, "mouth"), 3) if f else -1.0
    rows.sort(key=lambda r: (-r["score"], r["at"]))
    cols, cw, ch = 6, 320, 320
    page = Image.new("RGB", (cols * cw, -(-len(rows) // cols) * ch), "#ffffff")
    d, f = ImageDraw.Draw(page), font("bold", 24)
    for i, r in enumerate(rows):
        with Image.open(r["path"]) as src:
            im = src.convert("RGB")
        if r["face"]:
            x, s = r["face"], r["face"]["w"] * 1.5
            cx, cy = x["x"] + x["w"] / 2, x["y"] + x["h"] / 2
            im = im.crop((round(cx - s), round(cy - s * .85), round(cx + s), round(cy + s * 1.15)))
        im = ImageOps.fit(im, (cw - 6, ch - 6), Image.LANCZOS)
        px, py = (i % cols) * cw, (i // cols) * ch
        page.paste(im, (px, py))
        d.rectangle([px, py, px + 92, py + 30], fill="#ffffff")
        d.text((px + 6, py + 15), f"{r['at']:.2f}", font=f, fill="#000000", anchor="lm")
    page.save(out / "sheet.jpg", quality=88)
    return {"sheet": out / "sheet.jpg", "rows": rows, "faces": bool(seen)}
