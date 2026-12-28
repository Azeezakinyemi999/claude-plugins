"""Lesson diagrams as PNG images, in the brand colours.

A lesson diagram is data (`diagrams[]` in the master lesson): a process,
cycle or hierarchy of labelled nodes, or a comparison table. Documents use
the PNG made here; slides and videos draw the same data as native, editable
shapes (gvlib/pptx_render.py).

Graphviz (`dot`) draws it when installed; otherwise Pillow draws a plain
stacked version. No more than three boxes stand side by side, because a page
would shrink a longer row to tiny text: a longer process is drawn in rows,
and a tree with more boxes on one level grows sideways instead of down. A
circle of more than six steps still gets small text.

Pillow's own font has only basic Latin letters, so the fallback looks for a
system font (fontconfig) that has every character, and refuses (naming
Graphviz) rather than draw boxes when none does. Long labels wrap; nothing
is cut off. Comparison diagrams are tables, not pictures: `as_table()`.

Images are cached by a hash of the diagram and colours, so rebuilding a
document reuses them.
"""
from __future__ import annotations

import html
import shutil
import subprocess
import textwrap
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import jsonio

ENGINE_VERSION = 3
DPI = 200
PER_ROW = 3      # boxes side by side at most: the small text is then 9 pt or more on a page


class DiagramError(ValueError):
    pass


def is_table(d: Dict[str, Any]) -> bool:
    return d["type"] == "comparison"


def as_table(d: Dict[str, Any]) -> Tuple[List[str], List[List[str]]]:
    """Columns and rows for a comparison diagram (or any diagram, as a fallback)."""
    if d.get("columns") and d.get("rows"):
        return list(d["columns"]), [list(r) for r in d["rows"]]
    return ["", ""], [[n["label"], n.get("detail", "")] for n in d["nodes"]]


def png(d: Dict[str, Any], brand: Dict[str, Any], out_dir: Path, rtl: bool = False) -> Optional[Path]:
    """Render diagram `d` to a PNG in out_dir (cached). None for tables.
    `rtl` runs a left-to-right flow from right to left instead."""
    if is_table(d):
        return None
    key = jsonio.sha256_json({"d": d, "c": [brand["primary"], brand["accent"], brand["text"], brand["muted"]],
                              "v": ENGINE_VERSION, "dot": bool(shutil.which("dot")),
                              **({"rtl": True} if rtl else {})})[:12]
    out = Path(out_dir) / f"{d['id']}-{key}.png"
    if out.exists() and out.stat().st_size > 0:
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    if shutil.which("dot"):
        _graphviz(d, brand, out, rtl)
    else:
        _pillow(d, brand, out)
    return out


# ---------------------------------------------------------------- graphviz

def _rows(nodes: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    cols = 2 if len(nodes) == PER_ROW + 1 else PER_ROW      # four steps as two and two
    return [nodes[i:i + cols] for i in range(0, len(nodes), cols)]


def _depths(nodes: List[Dict[str, Any]]) -> Dict[str, int]:
    """How far each box of a tree is below the top."""
    parents = {n["id"]: n.get("parent") for n in nodes}
    out = {}
    for n in nodes:
        p, k = n.get("parent"), 0
        while p and k < 10:
            p, k = parents.get(p), k + 1
        out[n["id"]] = k
    return out


def _label(n: Dict[str, Any], brand: Dict[str, Any]) -> str:
    title = html.escape("\n".join(textwrap.wrap(n["label"], 20))).replace("\n", "<BR/>")
    out = f"<<B>{title}</B>"
    if n.get("detail"):
        det = html.escape("\n".join(textwrap.wrap(n["detail"], 24))).replace("\n", "<BR/>")
        out += f'<BR/><FONT POINT-SIZE="11" COLOR="{brand["muted"]}">{det}</FONT>'
    return out + ">"


def dot_source(d: Dict[str, Any], brand: Dict[str, Any], rtl: bool = False) -> str:
    nodes = d["nodes"]
    kind = d["type"]
    rows = _rows(nodes) if kind == "process" else []
    in_rows = len(rows) > 1
    levels = list(_depths(nodes).values()) if kind == "hierarchy" else []
    down = in_rows or (levels and max(levels.count(k) for k in levels) <= PER_ROW)
    rankdir = "TB" if down else ("RL" if rtl else "LR")
    lines = [
        "digraph G {",
        f'  graph [rankdir={rankdir}, bgcolor="white", pad="0.1", nodesep="0.35", ranksep="0.45", '
        f'dpi={DPI}{", layout=circo" if kind == "cycle" else ""}];',
        f'  node [shape=box, style="rounded,filled", fillcolor="{brand["accent"]}", color="{brand["primary"]}", '
        f'penwidth=1.6, fontname="Helvetica", fontsize=14, fontcolor="{brand["text"]}", margin="0.12,0.10", width=2.0];',
        f'  edge [color="{brand["primary"]}", penwidth=1.6, arrowsize=0.8];',
    ]
    for n in nodes:
        lines.append(f'  "{n["id"]}" [label={_label(n, brand)}];')
    if kind == "hierarchy":
        for n in nodes:
            if n.get("parent"):
                lines.append(f'  "{n["parent"]}" -> "{n["id"]}";')
    elif in_rows:
        for r in rows:
            lines.append("  { rank=same; " + " ".join(f'"{n["id"]}";' for n in r) + " }")
            lines += [f'  "{b["id"]}" -> "{a["id"]}" [dir=back];' if rtl else f'  "{a["id"]}" -> "{b["id"]}";'
                      for a, b in zip(r, r[1:])]
        for r, s in zip(rows, rows[1:]):
            lines.append(f'  "{r[-1]["id"]}":s -> "{s[0]["id"]}":n;')
            lines += [f'  "{a["id"]}" -> "{b["id"]}" [style=invis, weight=100];' for a, b in zip(r, s)]   # columns line up
    else:
        for a, b in zip(nodes, nodes[1:]):
            lines.append(f'  "{a["id"]}" -> "{b["id"]}";')
        if kind == "cycle":
            lines.append(f'  "{nodes[-1]["id"]}" -> "{nodes[0]["id"]}";')
    lines.append("}")
    return "\n".join(lines) + "\n"


def _graphviz(d: Dict[str, Any], brand: Dict[str, Any], out: Path, rtl: bool = False) -> None:
    src = dot_source(d, brand, rtl)
    r = subprocess.run(["dot", "-Tpng", "-o", str(out)], input=src, text=True, capture_output=True, timeout=60)
    if r.returncode != 0 or not out.exists():
        # a Graphviz failure should not stop the document
        _pillow(d, brand, out)


# ---------------------------------------------------------------- pillow fallback

def _hex(c: str) -> Tuple[int, int, int]:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _can_draw(font, text: str) -> bool:
    """Does `font` have a glyph for every character? (A missing one draws
    the same box as a private-use character.)"""
    box = font.getmask("\ue000")
    box = (box.size, bytes(box))
    for ch in set(text):
        if ch.isspace() or unicodedata.category(ch).startswith("M"):
            continue
        m = font.getmask(ch)
        if (m.size, bytes(m)) == box:
            return False
    return True


def _system_font(text: str) -> Optional[str]:
    """A font file fontconfig says covers the characters of `text`."""
    if not shutil.which("fc-match"):
        return None
    cps = sorted({f"{ord(ch):x}" for ch in text if not ch.isspace()})
    try:
        r = subprocess.run(["fc-match", "-f", "%{file}", f"sans:charset={' '.join(cps)}"], capture_output=True,
                           text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() or None


def _fonts(text: str):
    from PIL import ImageFont

    try:
        pair = (ImageFont.load_default(size=30), ImageFont.load_default(size=24))
    except TypeError:  # pragma: no cover - very old Pillow
        pair = (ImageFont.load_default(), ImageFont.load_default())
    if _can_draw(pair[0], text):
        return pair
    f = _system_font(text)
    if f:
        try:
            pair = (ImageFont.truetype(f, 30), ImageFont.truetype(f, 24))
            if _can_draw(pair[0], text):
                return pair
        except OSError:
            pass
    raise DiagramError("this diagram has letters the fallback drawing cannot show (it would draw boxes): install "
                       "Graphviz (`brew install graphviz`, or your system's graphviz package) so `dot` draws it, "
                       "or a font that covers the language")


def _wrap(dr, text: str, font, width: int) -> List[str]:
    """Lines of `text` that fit `width` pixels; a word longer than a line is
    broken by characters (scripts without spaces too)."""
    lines: List[str] = []
    cur = ""
    for word in text.split(" "):
        trial = f"{cur} {word}" if cur else word
        if dr.textlength(trial, font=font) <= width:
            cur = trial
            continue
        if cur:
            lines.append(cur)
        cur = ""
        for ch in word:
            if dr.textlength(cur + ch, font=font) > width and cur:
                lines.append(cur)
                cur = ""
            cur += ch
    if cur:
        lines.append(cur)
    return lines or [""]


def _pillow(d: Dict[str, Any], brand: Dict[str, Any], out: Path) -> None:
    from PIL import Image, ImageDraw

    nodes = d["nodes"]
    font_b, font = _fonts(" ".join(n["label"] + " " + n.get("detail", "") for n in nodes))
    depth = _depths(nodes) if d["type"] == "hierarchy" else {n["id"]: 0 for n in nodes}      # children are indented
    box_w, gap, pad, indent, inner = 900, 60, 40, 80, 30
    measure = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    texts = {n["id"]: (_wrap(measure, n["label"], font_b, box_w - 2 * inner),
                       _wrap(measure, n["detail"], font, box_w - 2 * inner) if n.get("detail") else [])
             for n in nodes}
    heights = {k: 44 + 40 * len(a) + 34 * len(b) for k, (a, b) in texts.items()}
    W = box_w + pad * 2 + indent * max(depth.values())
    H = pad * 2 + sum(heights.values()) + (len(nodes) - 1) * gap
    img = Image.new("RGB", (W, H), "white")
    dr = ImageDraw.Draw(img)
    y = pad
    for i, n in enumerate(nodes):
        x = pad + indent * depth[n["id"]]
        box_h = heights[n["id"]]
        dr.rounded_rectangle([x, y, x + box_w, y + box_h], radius=18, fill=_hex(brand["accent"]),
                             outline=_hex(brand["primary"]), width=4)
        ty = y + 22
        for line in texts[n["id"]][0]:
            dr.text((x + inner, ty), line, font=font_b, fill=_hex(brand["text"]))
            ty += 40
        for line in texts[n["id"]][1]:
            dr.text((x + inner, ty), line, font=font, fill=_hex(brand["muted"]))
            ty += 34
        if i < len(nodes) - 1 and d["type"] != "hierarchy":
            cx = x + box_w // 2
            dr.line([cx, y + box_h, cx, y + box_h + gap - 8], fill=_hex(brand["primary"]), width=4)
            dr.polygon([(cx - 12, y + box_h + gap - 18), (cx + 12, y + box_h + gap - 18), (cx, y + box_h + gap)],
                       fill=_hex(brand["primary"]))
        y += box_h + gap
    img.save(out, "PNG", dpi=(DPI, DPI))


def size(path: Path) -> Tuple[int, int]:
    from PIL import Image

    with Image.open(path) as im:
        return im.size
