"""The brand's logo on everything the skill makes (`brand.logo`, `[watermark]`).

  documents   pale, behind the text of every Word and PDF page
  slides      pale, behind the content of every slide; it sits on the slide
              master, so nobody moves or deletes it by accident
  videos      small, in full colour, on a light plate in a top corner

The logo is never stretched, turned or recoloured: the pale copy has the
same colours, only more see-through, and only the empty border around the
drawing is cut off. A kind named in `watermark.not_on` gets no logo: a
template is a file the student sends on under their own name, to a school
for example.

`config.load` adds two things gradvault.toml cannot hold itself: `_base`
(the folder `brand.logo` is relative to) and `watermark.logo_sha256`, so a
new picture under the same name makes everything that carries it outdated.

`stamp` puts the small logo on a video that is already finished. The sound
is copied untouched and the source file is never changed.
"""
from __future__ import annotations

import io
import re
import struct
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

DOCUMENT_WIDTH, DOCUMENT_AT = 0.62, (0.5, 0.53)     # share of the page's width; the middle, as shares of the page
SLIDE_WIDTH, SLIDE_AT = 0.40, (0.735, 0.755)        # lower right, where a slide's points seldom reach
WORD_BOOST = 1.3        # Word shows everything in a page's header paler on the screen than on paper
CORNERS = ("top-right", "top-left")                 # the captions and the presenter's window are at the bottom
EDGE_X, EDGE_Y = 8 / 1920, 12 / 1080                # from the frame's side and top, as shares of its long and short side
MIN_WIDTH = 600         # pixels: a smaller logo looks soft across a page
SPAN = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*$")


class LogoError(ValueError):
    pass


# ---------------------------------------------------------------- the file

def png_info(path: Path) -> Tuple[int, int, bool]:
    """(width, height, whether parts of it can be see-through), read from the
    file's own header, so a setting can be checked without Pillow."""
    with open(path, "rb") as f:
        head = f.read(33)
        if len(head) < 33 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
            raise LogoError("it is not a PNG picture")
        w, h = struct.unpack(">II", head[16:24])
        if head[25] in (4, 6):                       # grey or colour with an alpha channel
            return w, h, True
        while True:                                  # other kinds can have a tRNS part before the picture itself
            part = f.read(8)
            if len(part) < 8 or part[4:] == b"IDAT":
                return w, h, False
            if part[4:] == b"tRNS":
                return w, h, True
            f.seek(struct.unpack(">I", part[:4])[0] + 4, 1)


def logo_file(cfg: Dict[str, Any]) -> Optional[Path]:
    name = (cfg["brand"].get("logo") or "").strip()
    return Path(cfg.get("_base") or ".") / Path(name).expanduser() if name else None


def file_problems(cfg: Dict[str, Any], base: Path) -> List[str]:
    """What is wrong with the logo gradvault.toml names. A missing or unfit
    file is reported at once: files must never quietly go out without it."""
    p = logo_file({**cfg, "_base": str(base)})
    if p is None:
        return []
    if not p.is_file():
        return [f"brand.logo: {cfg['brand']['logo']} is not there (a path is relative to gradvault.toml)"]
    try:
        w, _, clear = png_info(p)
    except LogoError as e:
        return [f"brand.logo: {cfg['brand']['logo']}: {e}"]
    out = []
    if not clear:
        out.append(f"brand.logo: {cfg['brand']['logo']} has no clear background; use the PNG with a transparent one, "
                   "or the logo becomes a pale box behind the text")
    if w < MIN_WIDTH:
        out.append(f"brand.logo: {cfg['brand']['logo']} is only {w} pixels wide; use one of {MIN_WIDTH} or more")
    return out


def attach(cfg: Dict[str, Any], base: Path) -> Dict[str, Any]:
    """Add what only the folder of gradvault.toml can tell (see the top)."""
    from .jsonio import sha256_file

    cfg["_base"] = str(Path(base).resolve())
    p = logo_file(cfg)
    if p is not None:
        cfg["watermark"]["logo_sha256"] = sha256_file(p)
    return cfg


def sections(cfg: Dict[str, Any], *names: str) -> Tuple[str, ...]:
    """The settings a file depends on: with a logo, also where it goes."""
    return (*names, "watermark") if logo_file(cfg) else names


def wanted(cfg: Dict[str, Any], meta: Optional[Dict[str, Any]], where: str) -> bool:
    """Whether this file gets the logo. `where`: documents, slides or videos.
    `meta["watermark"]` (true or false) decides for one file."""
    w = cfg.get("watermark") or {}
    if logo_file(cfg) is None or not w.get(where):
        return False
    if meta and "watermark" in meta:
        return bool(meta["watermark"])
    return str((meta or {}).get("kind") or "").lower() not in {str(k).lower() for k in w.get("not_on") or []}


def label(cfg: Dict[str, Any]) -> str:
    """What a screen reader says about the logo."""
    b = cfg["brand"]
    return (b.get("logo_text") or "").strip() or f"{b.get('organisation') or b['name_written']} logo"


# ---------------------------------------------------------------- pictures (Pillow)

@lru_cache(maxsize=4)
def _drawing(path: str, _sha: str):
    from PIL import Image

    im = Image.open(path).convert("RGBA")
    box = im.getchannel("A").getbbox()
    if box is None:
        raise LogoError(f"{path} is completely see-through")
    return im.crop(box)


def drawing(cfg: Dict[str, Any]):
    """The logo without the empty border around it."""
    from .jsonio import sha256_file

    p = logo_file(cfg)
    if p is None:
        raise LogoError("no logo is set: put its PNG in the workspace and name it in gradvault.toml (brand.logo)")
    return _drawing(str(p), (cfg.get("watermark") or {}).get("logo_sha256") or sha256_file(p))


def pale(cfg: Dict[str, Any], boost: float = 1.0):
    """The logo in its own colours, as see-through as watermark.strength says."""
    im = drawing(cfg).copy()
    k = min(1.0, float(cfg["watermark"]["strength"]) * boost)
    im.putalpha(im.getchannel("A").point(lambda v: round(v * k)))
    return im


def png_stream(im) -> io.BytesIO:
    f = io.BytesIO()
    im.save(f, "PNG", optimize=True)
    f.seek(0)
    return f


def spot(im, page_w: float, page_h: float, share: float, at: Tuple[float, float]) -> Tuple[float, float, float, float]:
    """(left, top, width, height) on the page, in the page's own unit, never
    stretched and never over the page's edge."""
    w = page_w * share
    h = w * im.height / im.width
    if h > page_h * 0.6:                              # a tall logo on a wide page
        w, h = w * page_h * 0.6 / h, page_h * 0.6
    return (min(max(0.0, page_w * at[0] - w / 2), page_w - w), min(max(0.0, page_h * at[1] - h / 2), page_h - h), w, h)


# ---------------------------------------------------------------- Word

_ANCHOR = """\
<wp:anchor xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" \
xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" distT="0" distB="0" distL="0" distR="0" \
simplePos="0" relativeHeight="0" behindDoc="1" locked="1" layoutInCell="0" allowOverlap="1">\
<wp:simplePos x="0" y="0"/>\
<wp:positionH relativeFrom="page"><wp:posOffset>{x}</wp:posOffset></wp:positionH>\
<wp:positionV relativeFrom="page"><wp:posOffset>{y}</wp:posOffset></wp:positionV>\
<wp:extent cx="{w}" cy="{h}"/><wp:effectExtent l="0" t="0" r="0" b="0"/><wp:wrapNone/>\
</wp:anchor>"""


def on_docx(doc, cfg: Dict[str, Any]) -> None:
    """Behind the text of every page: a floating picture in the page header."""
    from docx.oxml import parse_xml
    from docx.oxml.ns import qn

    im = pale(cfg, WORD_BOOST)
    for n, s in enumerate(doc.sections):
        if n and s.header.is_linked_to_previous:
            continue                                   # it shows the header of the section before it
        x, y, w, h = (round(v) for v in spot(im, s.page_width, s.page_height, DOCUMENT_WIDTH, DOCUMENT_AT))
        run = s.header.paragraphs[0].add_run()
        inline = run.add_picture(png_stream(im), width=w, height=h)._inline
        anchor = parse_xml(_ANCHOR.format(x=x, y=y, w=w, h=h))
        about = inline.find(qn("wp:docPr"))
        about.set("name", "Logo behind the text")
        about.set("descr", f"{label(cfg)}, pale, behind the text of the page")
        for child in list(inline):
            if child.tag not in (qn("wp:extent"), qn("wp:effectExtent")):
                anchor.append(child)                   # docPr, the frame's locks and the picture itself
        inline.getparent().replace(inline, anchor)


# ---------------------------------------------------------------- PDF

class PdfMark:
    """Draws the pale logo on a reportlab canvas; the file holds it once."""

    def __init__(self, cfg: Dict[str, Any], pagesize: Tuple[float, float]):
        from reportlab.lib.utils import ImageReader

        im = pale(cfg)
        x, y, w, h = spot(im, pagesize[0], pagesize[1], DOCUMENT_WIDTH, DOCUMENT_AT)
        self.at = (x, pagesize[1] - y - h, w, h)       # a PDF counts from the bottom
        self.reader = ImageReader(im)

    def draw(self, canv) -> None:
        canv.saveState()
        canv.drawImage(self.reader, *self.at, mask="auto")
        canv.restoreState()


# ---------------------------------------------------------------- slides

def on_deck(prs, cfg: Dict[str, Any]) -> None:
    """Behind every slide: a picture on the slide master."""
    from pptx.oxml.shapes.picture import CT_Picture

    im = pale(cfg)
    x, y, w, h = (round(v) for v in spot(im, prs.slide_width, prs.slide_height, SLIDE_WIDTH, SLIDE_AT))
    for master in prs.slide_masters:
        _, rid = master.part.get_or_add_image_part(png_stream(im))
        tree = master.shapes._spTree
        ids = [int(i) for i in tree.xpath("//@id") if str(i).isdigit()]
        tree.insert(2, CT_Picture.new_pic(max(ids, default=1) + 1, "Logo behind the slide",
                                          f"{label(cfg)}, pale, behind the slide", rid, x, y, w, h))


# ---------------------------------------------------------------- videos

def _even(v: float) -> int:
    return max(2, int(round(v / 2.0)) * 2)


PLATE_PAD = 0.075       # the clear space around the logo on its plate, as a share of the plate's width


def plate_size(cfg: Dict[str, Any], size: Tuple[int, int]) -> Tuple[int, int]:
    logo = drawing(cfg)
    w = _even(max(size) * float(cfg["watermark"]["video_width"]))
    return w, _even(w * ((1 - 2 * PLATE_PAD) * logo.height / logo.width + 2 * PLATE_PAD * 0.95))


def plate(cfg: Dict[str, Any], size: Tuple[int, int]):
    """The logo on its light plate (`watermark.video_plate`, "" for none), as
    large as this frame needs. The space around it is part of the plate."""
    from PIL import Image, ImageDraw

    logo, k = drawing(cfg), 4                          # drawn four times as large, for smooth edges
    w, h = plate_size(cfg, size)
    colour = (cfg["watermark"].get("video_plate") or "").lstrip("#")
    rgb = tuple(int(colour[i:i + 2], 16) for i in (0, 2, 4)) if colour else (255, 255, 255)
    big = Image.new("RGBA", (w * k, h * k), (*rgb, 0))
    if colour:
        ImageDraw.Draw(big).rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=round(h * k * 0.16), fill=(*rgb, 255))
    lw = round(w * k * (1 - 2 * PLATE_PAD))
    lh = round(lw * logo.height / logo.width)
    big.alpha_composite(logo.resize((lw, lh), Image.LANCZOS), ((w * k - lw) // 2, (h * k - lh) // 2))
    return big.resize((w, h), Image.LANCZOS)


def place(size: Tuple[int, int], plate_size: Tuple[int, int], corner: str, down: int = 0) -> Tuple[int, int]:
    """The plate's left and top in the frame (even numbers keep its edges sharp)."""
    x, y = _even(max(size) * EDGE_X), _even(min(size) * EDGE_Y) + 2 * (down // 2)
    return (size[0] - plate_size[0] - x if corner == "top-right" else x), y


def corner_of(cfg: Dict[str, Any], scene: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """Where the logo is in this scene, or None. A scene's own `logo` wins."""
    if not wanted(cfg, None, "videos"):
        return None
    c = (scene or {}).get("logo") or cfg["watermark"]["video_corner"]
    return None if c == "none" else c


def room(cfg: Dict[str, Any], scene: Dict[str, Any], region: Tuple[int, int, int, int], size: Tuple[int, int]
         ) -> Optional[Tuple[str, int, int]]:
    """What the logo takes of `region` (x, y, width, height): (the side it is
    on, pixels from that side, pixels from the top), so a heading can keep
    out of it. None when the logo is over another part of the frame."""
    corner = corner_of(cfg, scene)
    if corner is None:
        return None
    pw, ph = plate_size(cfg, size)
    x, y = place(size, (pw, ph), corner)
    gap = _even(min(size) * 0.012)
    rx, ry, rw, rh = region
    if x + pw + gap <= rx or x - gap >= rx + rw or y + ph + gap <= ry:
        return None
    side = corner.split("-")[1]
    return side, (rx + rw - x if side == "right" else x + pw - rx) + gap, y + ph + gap - ry


def overlays(cfg: Dict[str, Any], scenes: Sequence[Tuple[Dict[str, Any], float, float]], size: Tuple[int, int],
             folder: Path) -> List[Dict[str, Any]]:
    """The logo for a composed video: `scenes` are (scene, start, end) on the
    final timeline. One entry per corner in use: {file, x, y, when}, where
    `when` is an ffmpeg expression, or "" for the whole video."""
    used: Dict[str, List[Tuple[float, float]]] = {}
    for sc, a, z in scenes:
        c = corner_of(cfg, sc)
        if c:
            used.setdefault(c, []).append((a, z))
    if not used:
        return []
    im = plate(cfg, size)
    f = Path(folder) / "logo.png"
    im.save(f)
    whole = len(used) == 1 and sum(len(v) for v in used.values()) == len(scenes)
    out = []
    for c, spans in sorted(used.items()):
        x, y = place(size, im.size, c)
        out.append({"file": f, "x": x, "y": y,
                    "when": "" if whole else "+".join(f"gte(t,{a:.3f})*lt(t,{z:.3f})" for a, z in spans)})
    return out


def overlay_chain(marks: Sequence[Dict[str, Any]], source: str, first_input: int, sink: str) -> List[str]:
    """ffmpeg filters that lay `marks` over the stream `source`. Input
    `first_input` is the first mark's picture, the next one the second's."""
    out, at = [], source
    for i, m in enumerate(marks):
        to = sink if i == len(marks) - 1 else f"wm{i}"
        when = f":enable='{m['when']}'" if m["when"] else ""
        out.append(f"[{at}][{first_input + i}:v]overlay={m['x']}:{m['y']}:format=auto{when}[{to}]")
        at = to
    return out


# ---------------------------------------------------------------- a finished video

def spans(texts: Sequence[str]) -> List[Tuple[float, float]]:
    """["74-82.5"] -> [(74.0, 82.5)]: seconds in which the logo steps aside."""
    out = []
    for t in texts:
        m = SPAN.match(t)
        if not m or float(m.group(2)) <= float(m.group(1)):
            raise LogoError(f"--hide takes seconds from-to, for example 74-82.5, not {t!r}")
        out.append((float(m.group(1)), float(m.group(2))))
    return sorted(out)


def _count(path: Path) -> int:
    from .compose import _run

    return int(_run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                     "stream=nb_read_packets", "-of", "csv=p=0", str(path)]).strip().strip(",") or 0)


def _sound(path: Path) -> str:
    from .compose import _run

    return _run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a?", "-c", "copy", "-f", "md5", "-"]).strip()


def _same_picture(a: Path, b: Path, box: Tuple[int, int, int, int]) -> float:
    """The worst likeness (PSNR in dB, one picture a second) of two videos
    outside `box`. Above about 40 no difference can be seen."""
    import tempfile

    from .compose import _run

    x, y, w, h = box
    hide = f"fps=1,drawbox=x={x}:y={y}:w={w}:h={h}:color=black:t=fill"
    with tempfile.TemporaryDirectory(prefix="gv-logo-") as tmp:
        _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(Path(a).resolve()), "-i", str(Path(b).resolve()),
              "-filter_complex", f"[0:v]{hide}[a];[1:v]{hide}[b];[a][b]psnr=stats_file=psnr.txt", "-an", "-f", "null", "-"],
             cwd=Path(tmp))
        got = re.findall(r"psnr_avg:(\S+)", (Path(tmp) / "psnr.txt").read_text())
    return min((99.0 if v == "inf" else float(v)) for v in got) if got else 0.0


def stamp(src: Path, out: Path, cfg: Dict[str, Any], *, corner: Optional[str] = None, down: int = 0,
          hide: Sequence[Tuple[float, float]] = (), crf: int = 15, dry_run: bool = False) -> Dict[str, Any]:
    """Put the small logo on a finished video and check the result.

    `down` moves it down by pixels (a label may sit in the corner); `hide`
    lists seconds in which it steps aside. The sound and every other track
    are copied as they are. `out` must be a new file."""
    from . import compose as cp

    why = cp.ffmpeg_ready()
    if why:
        raise LogoError(why)
    src, out = Path(src), Path(out)
    if not src.is_file():
        raise LogoError(f"{src} is not there")
    if out.exists():
        raise LogoError(f"{out} exists already; name a new file (the source is never changed, and nothing is replaced)")
    corner = corner or cfg["watermark"]["video_corner"]
    if corner not in CORNERS:
        raise LogoError(f"the corner is {' or '.join(CORNERS)}, not {corner!r}")
    info = cp.probe(src)
    size = (info["width"], info["height"])
    if not all(size):
        raise LogoError(f"{src} has no picture")
    im = plate(cfg, size)
    x, y = place(size, im.size, corner, down)
    if y + im.height > size[1] / 2:
        raise LogoError(f"--down {down} puts the logo too low in a frame {size[1]} pixels high")
    res: Dict[str, Any] = {"source": str(src), "path": str(out), "corner": corner, "at": [x, y, *im.size],
                           "hidden": [list(h) for h in hide], "seconds": info["duration"]}
    if dry_run:
        return {**res, "action": "would-stamp"}
    when = f"not({'+'.join(f'gte(t,{a:.3f})*lt(t,{z:.3f})' for a, z in hide)})" if hide else ""
    import tempfile

    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(f".{out.stem}.partial{out.suffix}")
    with tempfile.TemporaryDirectory(prefix="gv-logo-") as tmp:
        png = Path(tmp) / "logo.png"
        im.save(png)
        chain = overlay_chain([{"x": x, "y": y, "when": when}], "0:v", 1, "v")
        try:
            cp._run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src.resolve()), "-i", str(png),
                     "-filter_complex", ";".join(chain), "-map", "[v]", "-map", "0:a?", "-map", "0:s?",
                     "-map_metadata", "0", "-c:a", "copy", "-c:s", "copy", "-c:v", "libx264", "-preset", "medium",
                     "-crf", str(crf), "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(part.resolve())],
                    timeout=3600)
            problems = []
            after = cp.probe(part)
            if (after["width"], after["height"], after["fps"]) != (info["width"], info["height"], info["fps"]):
                problems.append("the frame's size or speed changed")
            if _count(part) != _count(src):
                problems.append(f"{_count(part)} pictures instead of {_count(src)}")
            if _sound(part) != _sound(src):
                problems.append("the sound is not the same")
            likeness = _same_picture(src, part, (x, y, *im.size))
            if likeness < 38:
                problems.append(f"the picture outside the logo changed (likeness {likeness:.1f} dB)")
            if problems:
                raise LogoError(f"{src.name}: " + "; ".join(problems) + ". Nothing was saved")
            part.replace(out)
        finally:
            part.unlink(missing_ok=True)
    return {**res, "action": "stamped", "likeness_db": round(likeness, 1), "bytes": out.stat().st_size}
