"""Slide model -> editable, branded PPTX (python-pptx).

Everything is a native, editable object: titles are real title
placeholders (so outline view and screen readers see them), text is in
text boxes, tables are tables, and diagrams are shapes joined by
connectors, not pictures.

Text size is chosen per box from an estimate of how much fits (average
character width ~0.52 em; a Chinese, Japanese or Korean character, or any
other East Asian wide or full-width one, ~1 em). A table is checked as a
whole: every row at its set minimum height or the height its text needs,
whichever is more. When even the smallest allowed size would not fit, the
slide is reported as overflowing: a check failure, never a cut.

The same renderer draws the pages a video shows (gvlib/pages.py): any page
size, no footer or page number, and the bottom kept clear for captions.
"""
from __future__ import annotations

import math
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Emu, Inches, Pt

from . import watermark

RED = "B42318"
CHAR_W = 0.52      # average glyph width in em, for the fit estimate
WIDE_W = 1.0       # East Asian wide and full-width characters
LINE_H = 1.2
NARROW = 9.0       # a page narrower than this (inches) stacks its cards


def _rgb(h: str) -> RGBColor:
    return RGBColor.from_string(h.lstrip("#").upper())


# a paragraph spec: (text, size_pt or None for the fitted size, bold, colour hex or None, bullet)
Para = Tuple[str, Optional[float], bool, Optional[str], bool]


def units(text: str) -> float:
    """Width of `text` in average Latin characters (a wide character counts
    WIDE_W / CHAR_W of them)."""
    wide = sum(1 for ch in text if unicodedata.east_asian_width(ch) in ("W", "F"))
    return len(text) - wide + wide * WIDE_W / CHAR_W


@lru_cache(maxsize=None)
def _face(family: str, bold: bool):
    from PIL import ImageFont

    from .pdf_render import ttf_path

    path = ttf_path(family, bold) or ttf_path("Arial", bold)
    return ImageFont.truetype(path, 100) if path else None


def _is_wide(text: str) -> bool:
    return any(unicodedata.east_asian_width(ch) in ("W", "F") for ch in text)


def text_width(text: str, size: float, family: str, bold: bool = False) -> float:
    """Inches one line of `text` takes: measured with the font when its file is known, else estimated."""
    face = None if _is_wide(text) else _face(family, bold)
    if face is None:
        return units(text) * (CHAR_W + (0.08 if bold else 0.0)) * size / 72
    return face.getlength(text) / 100 * size / 72


def widest_word(text: str, size: float, family: str, bold: bool = False) -> float:
    """Inches the longest word takes. A box narrower than this splits the
    word. Wide characters and web addresses (over 30 letters) may break
    anywhere, so there one character counts."""
    return max((WIDE_W * size / 72 if _is_wide(w) or len(w) > 30 else text_width(w, size, family, bold)
                for w in text.split()), default=0.0)


def line_count(text: str, width_in: float, size: float, family: str, bold: bool = False) -> int:
    """Lines `text` wraps to in `width_in` inches, breaking between words
    (and inside one that is wider than the line)."""
    room = width_in * 0.98                       # another program may set the letters a little wider
    if _is_wide(text):
        return max(1, math.ceil(text_width(text, size, family, bold) / room))
    lines, cur = 1, ""
    for w in text.split():
        trial = f"{cur} {w}" if cur else w
        if cur and text_width(trial, size, family, bold) > room:
            lines, cur = lines + 1, w
        else:
            cur = trial
        if cur == w:
            lines += max(0, math.ceil(text_width(w, size, family, bold) / room) - 1)
    return lines


def estimate_height(paras: Sequence[Para], width_in: float, size: float, family: Optional[str] = None) -> float:
    """Inches of height the paragraphs need at `size` (bullets indented).
    With a font `family` the lines are measured instead of estimated."""
    total = 0.0
    for i, (text, sz, bold, _c, bullet) in enumerate(paras):
        s = sz or size
        usable = (width_in - (0.35 if bullet else 0.0)) * 72
        per_line = max(1, int(usable / (s * CHAR_W)))
        lines = 0
        for part in (text or " ").split("\n"):
            lines += line_count(part, usable / 72, s, family, bold) if family else max(1, math.ceil(units(part) / per_line))
        total += lines * s * LINE_H + (s * 0.45 if i < len(paras) - 1 else 0)
    return total / 72


def fit_size(paras: Sequence[Para], width_in: float, height_in: float, sizes: Sequence[float],
             family: Optional[str] = None) -> Tuple[float, bool]:
    for s in sizes:
        if estimate_height(paras, width_in, s, family) <= height_in:
            return s, True
    return sizes[-1], False


def _card_paras(cards: Sequence[Dict[str, Any]], color: Optional[str] = None) -> List[List[Para]]:
    return [[(c["title"], None, True, color, False)] + [(t, None, False, None, False) for t in c["body"]]
            for c in cards]


def card_layout(paras: Sequence[Sequence[Para]], page_w: float, avail: float, margin: float = 0.6,
                sizes: Sequence[float] = (24, 22, 20, 18, 16), family: Optional[str] = None
                ) -> Tuple[float, bool, float, List[float]]:
    """(text size, whether everything fits, card width, card heights) for
    cards side by side, or one above the other on a narrow page."""
    n, gap = len(paras), 0.35
    stacked = n > 1 and page_w < NARROW
    w = page_w - 2 * margin if stacked else (page_w - 2 * margin - gap * (n - 1)) / n
    for size in sizes:
        hs = [estimate_height(p, w - 0.55, size, family) + 0.55 for p in paras]
        if (sum(hs) + gap * (n - 1) if stacked else max(hs)) <= avail:
            return size, True, w, hs if stacked else [max(1.6, *hs)] * n
    return sizes[-1], False, w, hs if stacked else [avail] * n


class DeckRenderer:
    def __init__(self, meta: Dict[str, Any], cfg: Dict[str, Any], L: Dict[str, str],
                 page: Optional[Tuple[float, float]] = None, reserve: Optional[float] = None,
                 logo: Optional[Tuple[str, float]] = None):
        """`page`: a page size in inches instead of the deck's. `reserve`: the
        share of the page's height to leave empty at the bottom for captions;
        giving it makes a video page (larger text, no footer, page number or
        speaker notes). `logo`: the side ("right" or "left") and the inches
        that the video's own small logo takes from the heading's line."""
        self.meta, self.cfg, self.L = meta, cfg, L
        self.b = cfg["brand"]
        self.video = reserve is not None
        self.prs = Presentation()
        if page:
            self.prs.slide_width, self.prs.slide_height = Inches(page[0]), Inches(page[1])
        elif cfg["slides"]["aspect"] == "4:3":
            self.prs.slide_width, self.prs.slide_height = Inches(10), Inches(7.5)
        else:
            self.prs.slide_width, self.prs.slide_height = Inches(13.333), Inches(7.5)
        self.W = self.prs.slide_width / 914400
        self.H = self.prs.slide_height / 914400
        self.M = 0.6
        # content heights are counted from here: the page's bottom edge, or
        # where the captions start (0.8 in is the usual bottom margin)
        self.base = self.H if reserve is None else self.H * (1 - max(reserve, 0.06)) + 0.8
        self.up = 0.25 if self.video else 0.0       # a video page has a shorter heading, so its content starts higher
        # a video needs the largest text that fits, so its lines are measured with the font
        self.measure = self.b["body_font"] if self.video else None
        self.problems: List[str] = []
        self.warnings: List[str] = []
        self.smallest = 0.0                         # the smallest text on the slide being drawn, in points
        self.per_slide: List[Dict[str, Any]] = []   # what each slide reported: problems and its smallest text
        self.max_words = int(cfg["slides"]["max_words_per_bullet"])
        self.logo = logo
        if not self.video and watermark.wanted(cfg, meta, "slides"):
            watermark.on_deck(self.prs, cfg)

    # ---- primitives
    def _font(self, run, size: float, bold: bool = False, color: Optional[str] = None, heading: bool = False):
        self.smallest = min(self.smallest or size, size)
        f = run.font
        f.name = self.b["heading_font"] if heading else self.b["body_font"]
        f.size = Pt(size)
        f.bold = bold
        f.color.rgb = _rgb(color or self.b["text"])

    @staticmethod
    def _bullet(paragraph, color: str) -> None:
        pPr = paragraph._p.get_or_add_pPr()
        pPr.set("marL", str(Inches(0.32)))
        pPr.set("indent", str(-Inches(0.32)))
        clr = OxmlElement("a:buClr")
        srgb = OxmlElement("a:srgbClr")
        srgb.set("val", color.lstrip("#").upper())
        clr.append(srgb)
        font = OxmlElement("a:buFont")
        font.set("typeface", "Arial")
        ch = OxmlElement("a:buChar")
        ch.set("char", "\u2022")
        for el in (clr, font, ch):
            pPr.append(el)

    def text(self, slide, x, y, w, h, paras: Sequence[Para], sizes=(24, 22, 20, 18, 16), where="",
             anchor=MSO_ANCHOR.TOP, align=None, heading=False, check=True):
        size, ok = fit_size(paras, w - 0.2, h - 0.1, sizes, self.measure)
        if check and not ok:
            self.problems.append(f"{where}: text does not fit its box even at {sizes[-1]} pt")
        box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = box.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = anchor
        tf.margin_left = tf.margin_right = Inches(0.1)
        for i, (t, sz, bold, color, bullet) in enumerate(paras):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.space_after = Pt((sz or size) * 0.45)
            if align is not None:
                p.alignment = align
            r = p.add_run()
            r.text = t
            self._font(r, sz or size, bold, color, heading)
            if bullet:
                self._bullet(p, self.b["primary"])
        return box, size

    def _bg(self, slide):
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = _rgb(self.b["background"])

    def _rect(self, slide, x, y, w, h, fill: str, line: Optional[str] = None, shape=MSO_SHAPE.RECTANGLE):
        s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
        s.fill.solid()
        s.fill.fore_color.rgb = _rgb(fill)
        if line:
            s.line.color.rgb = _rgb(line)
            s.line.width = Pt(1.5)
        else:
            s.line.fill.background()
        s.shadow.inherit = False
        return s

    def _title(self, slide, text: str):
        t = slide.shapes.title
        top, high = (0.36, 0.84) if self.video else (0.35, 1.0)
        left, right = self.M, self.W - self.M
        if self.logo:                       # the heading stays out of the corner the video's logo is in
            side, taken = self.logo
            left, right = (left, min(right, self.W - taken)) if side == "right" else (max(left, taken), right)
        t.left, t.top, t.width, t.height = Inches(left), Inches(top), Inches(right - left), Inches(high)
        if self.video:
            t.text_frame.margin_top = t.text_frame.margin_bottom = 0
        tf = t.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        size, ok = fit_size([(text, None, True, None, False)], right - left - 0.2, high if self.video else 0.95,
                            (34, 30, 26, 24), self.b["heading_font"] if self.video else None)
        if not ok:
            self.problems.append(f"slide '{text[:40]}': the title does not fit even at 24 pt")
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.LEFT
        r = p.add_run()
        r.text = text
        self._font(r, size, True, self.b["primary"], heading=True)
        self._rect(slide, self.M, 1.35 - self.up / 2, 1.2, 0.06, self.b["primary"])

    def _chrome(self, slide, n: int, total: int, tag: bool = True):
        y = self.H - 0.5
        left = self.meta["built_from"] + (f" \u00b7 {self.meta['footer']}" if self.meta.get("footer") else "")
        self.text(slide, self.M, y, self.W * 0.6, 0.35, [(left, 10, False, self.b["muted"], False)], sizes=(10,),
                  check=False)
        self.text(slide, self.W - self.M - 1.5, y, 1.5, 0.35, [(f"{n} / {total}", 10, False, self.b["muted"], False)],
                  sizes=(10,), align=PP_ALIGN.RIGHT, check=False)
        if self.meta["synthetic"] and tag:
            self.text(slide, self.W - self.M - 4.6, 0.08, 4.6, 0.3,
                      [("SYNTHETIC TEST MATERIAL - NOT REAL GUIDANCE", 9, True, RED, False)], sizes=(9,),
                      align=PP_ALIGN.RIGHT, check=False)

    def _notes(self, slide, notes: str):
        if notes and self.cfg["slides"]["speaker_notes"]:
            slide.notes_slide.notes_text_frame.text = notes

    def _new(self, layout_idx: int = 5):
        slide = self.prs.slides.add_slide(self.prs.slide_layouts[layout_idx])
        self._bg(slide)
        return slide

    # ---- layouts
    def title(self, s, slide):
        self._rect(slide, 0, 0, self.W, 0.22, self.b["primary"])
        t = slide.shapes.title
        t.left, t.top, t.width, t.height = Inches(self.M), Inches(2.45), Inches(self.W - 2 * self.M), Inches(1.75)
        tf = t.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = MSO_ANCHOR.TOP
        size, ok = fit_size([(s["title"], None, True, None, False)], self.W - 2 * self.M - 0.2, 1.7, (44, 40, 36, 32))
        if not ok:
            self.problems.append("title slide: the title does not fit")
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.LEFT
        r = p.add_run()
        r.text = s["title"]
        self._font(r, size, True, self.b["primary"], heading=True)
        self.text(slide, self.M, 1.95, self.W - 2 * self.M, 0.5, [(s["eyebrow"].upper(), 14, True, self.b["primary"], False)],
                  sizes=(14,), check=False)
        y = 2.45 + estimate_height([(s["title"], size, True, None, False)], self.W - 2 * self.M - 0.2, size) + 0.35
        self._rect(slide, self.M, y, 1.6, 0.07, self.b["primary"])
        self.text(slide, self.M, y + 0.2, self.W - 2 * self.M, 0.8, [(s["subtitle"], 18, False, self.b["muted"], False)],
                  sizes=(18, 16, 14), where="title slide subtitle")
        if self.meta["synthetic"]:
            box = self._rect(slide, self.M, y + 1.2, self.W - 2 * self.M, 0.55, "FFFFFF", RED)
            box.text_frame.text = "SYNTHETIC TEST MATERIAL - invented for software testing. Not real guidance; do not publish."
            for r in box.text_frame.paragraphs[0].runs:
                self._font(r, 14, True, RED)

    def bullets(self, s, slide):
        self._title(slide, s["title"])
        for b in s["bullets"]:
            if len(b.split()) > self.max_words:
                self.warnings.append(f"'{s['title'][:40]}': a point has {len(b.split())} words "
                                     f"(slides.max_words_per_bullet is {self.max_words})"
                                     + ("" if s.get("from_points", True) else
                                        "; add sections[].slide_points to the lesson"))
        self.text(slide, self.M, 1.7 - self.up, self.W - 2 * self.M, self.base - 2.5 + self.up,
                  [(b, None, False, None, True) for b in s["bullets"]],
                  sizes=((30, 28) if self.video else ()) + (26, 24, 22, 20, 18, 16),
                  where=f"slide '{s['title'][:40]}'")

    def cards(self, s, slide):
        self._title(slide, s["title"])
        paras = _card_paras(s["cards"], self.b["primary"])
        size, _, w, heights = card_layout(paras, self.W, self.base - 2.6 + self.up, self.M,
                                          ((28, 26) if self.video else ()) + (24, 22, 20, 18, 16), self.measure)
        x, y = self.M, 1.75 - self.up
        for i, (p, h) in enumerate(zip(paras, heights)):
            card = self._rect(slide, x, y, w, h, self.b["accent"], None, MSO_SHAPE.ROUNDED_RECTANGLE)
            card.adjustments[0] = 0.06
            self._rect(slide, x, y, 0.09, h, self.b["primary"])
            self.text(slide, x + 0.2, y + 0.15, w - 0.35, h - 0.3, p, sizes=(size,),
                      where=f"slide '{s['title'][:40]}' card {i + 1}")
            if len(paras) > 1 and self.W < NARROW:
                y += h + 0.35
            else:
                x += w + 0.35

    def table(self, s, slide):
        self._title(slide, s["title"])
        cols, rows = s["columns"], s["rows"]
        has_header = any(c.strip() for c in cols)
        data = ([cols] if has_header else []) + rows
        w = self.W - 2 * self.M
        widths = s.get("widths") or [1 / len(cols)] * len(cols)
        avail_h = self.base - 2.6 + self.up
        row_h = min(0.75, max(0.42 if self.video else 0.5, avail_h / max(1, len(data)) - (0.1 if self.video else 0)))
        size, split = 20, ""
        for size in ((26, 24, 22) if self.video else ()) + (20, 18, 16, 14):
            # each row is as tall as its tallest cell (plus the cell margins), never less than its set height
            need = sum(max(row_h if not (has_header and i == 0) else min(0.5, row_h),
                           max(estimate_height([(v, size, has_header and i == 0, None, False)], w * widths[j] - 0.24, size,
                                               self.measure) for j, v in enumerate(r)) + 0.12)
                       for i, r in enumerate(data))
            split = next((v for i, r in enumerate(data) for j, v in enumerate(r)
                          if widest_word(v, size, self.b["body_font"], has_header and i == 0) > w * widths[j] - 0.24), "")
            if need <= avail_h and not split:
                break
        else:
            self.problems.append(f"slide '{s['title'][:40]}': the table does not fit "
                                 + (f"(a word of '{split[:30]}' is wider than its column at {size} pt)" if split else
                                    f"(about {need:.1f} in of {avail_h:.1f} in at {size} pt)"))
        shape = slide.shapes.add_table(len(data), len(cols), Inches(self.M), Inches(1.75 - self.up), Inches(w), Inches(0.5))
        tbl = shape.table
        tblPr = tbl._tbl.tblPr
        style = tblPr.find(qn("a:tableStyleId"))
        if style is not None:
            tblPr.remove(style)
        tbl.first_row = has_header
        tbl.horz_banding = False
        for j, f in enumerate(widths):
            tbl.columns[j].width = Inches(w * f)
        for i, r in enumerate(data):
            tbl.rows[i].height = Inches(row_h if not (has_header and i == 0) else min(0.5, row_h))
            for j, v in enumerate(r):
                cell = tbl.cell(i, j)
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                cell.fill.solid()
                header = has_header and i == 0
                cell.fill.fore_color.rgb = _rgb(self.b["accent"] if header else "FFFFFF")
                cell.margin_left = cell.margin_right = Inches(0.12)
                cell.margin_top = cell.margin_bottom = Inches(0.06)
                tf = cell.text_frame
                tf.word_wrap = True
                tf.paragraphs[0].text = ""
                run = tf.paragraphs[0].add_run()
                run.text = v
                self._font(run, size, header, self.b["primary"] if header else None)

    def diagram(self, s, slide):
        self._title(slide, s["title"])
        d = s["diagram"]
        top, bottom = 1.8 - self.up, self.base - 0.75
        if d["type"] == "hierarchy":
            boxes = self._hierarchy(slide, d, top, bottom)
        elif d["type"] == "cycle":
            boxes = self._cycle(slide, d, top, bottom)
        else:
            boxes = self._process(slide, d, top, bottom)
        if d["type"] == "hierarchy":
            for n in d["nodes"]:
                if n.get("parent") in boxes:
                    self._connect(slide, boxes[n["parent"]], boxes[n["id"]])
        else:
            ids = [n["id"] for n in d["nodes"]]
            for a, b in zip(ids, ids[1:]):
                next_row = d["type"] == "process" and boxes[a].top != boxes[b].top and boxes[a].left != boxes[b].left
                (self._elbow if next_row else self._connect)(slide, boxes[a], boxes[b])
            if d["type"] == "cycle":
                self._connect(slide, boxes[ids[-1]], boxes[ids[0]])

    def _detail_size(self, label_size: float) -> float:
        return max(16.0, round(label_size * 0.72)) if self.video else label_size * 0.7

    def _node_height(self, n: Dict[str, Any], w: float, size: float) -> Optional[float]:
        """Inches of box the node's text needs at `size`, or None when a word is wider than the box."""
        fam, inner, total = self.b["body_font"], w - 0.3, 0.0
        for text, sz, bold in ((n["label"], size, True), (n.get("detail") or "", self._detail_size(size), False)):
            if not text:
                continue
            if widest_word(text, sz, fam, bold) > inner:
                return None
            total += line_count(text, inner, sz, fam, bold) * sz * LINE_H / 72
        return total + 0.2

    def _nodes_fit(self, nodes: Sequence[Dict[str, Any]], w: float, h: float, sizes: Sequence[float]
                   ) -> Tuple[Optional[float], float]:
        """(the largest label size at which every node fits a w x h box, the height the tallest then needs)."""
        for size in sizes:
            need = [self._node_height(n, w, size) for n in nodes]
            if all(x is not None and x <= h for x in need):
                return size, max(need)
        return None, h

    def _node(self, slide, n, x, y, w, h, label_size=20):
        shp = self._rect(slide, x, y, w, h, self.b["accent"], self.b["primary"], MSO_SHAPE.ROUNDED_RECTANGLE)
        shp.adjustments[0] = min(0.16667, 0.14 / min(w, h))
        tf = shp.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf.margin_left = tf.margin_right = Inches(0.1)
        tf.margin_top = tf.margin_bottom = Inches(0.05)
        paras = [(n["label"], label_size, True, self.b["primary"], False)]
        if n.get("detail"):
            paras.append((n["detail"], self._detail_size(label_size), False,
                          self.b["text"] if self.video else self.b["muted"], False))
        need = self._node_height(n, w, label_size)
        if need is None:
            self.problems.append(f"diagram node '{n['label'][:30]}': a word is wider than its box")
        elif need > h + 0.02:
            self.problems.append(f"diagram node '{n['label'][:30]}' does not fit its box")
        for i, (t, sz, bold, color, _) in enumerate(paras):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = PP_ALIGN.CENTER
            r = p.add_run()
            r.text = t
            self._font(r, sz, bold, color)
        return shp

    def _process(self, slide, d, top, bottom):
        """Boxes in as few rows as give a comfortable text size, or else the
        rows that give the largest. Every row reads the same way."""
        nodes = d["nodes"]
        sizes, want = ((30, 28, 26, 24, 22, 20, 18, 16), 24) if self.video else ((24, 22, 20, 18, 16, 14), 20)
        gx, gy = 0.6, 0.42 if self.video else 0.5
        best = None
        for rows in range(1, len(nodes) + 1):
            cols = math.ceil(len(nodes) / rows)
            w = (self.W - 2 * self.M - gx * (cols - 1)) / cols
            h = min(2.2, (bottom - top - gy * (rows - 1)) / rows)
            if w < 1.0 or h < 0.5 or (best and cols == best[1]):
                continue
            size, need = self._nodes_fit(nodes, w, h, sizes)
            if best is None or (size or 0) > (best[0] or 0):
                best = (size, cols, rows, w, min(h, max(1.0, need + 0.2)))
            if size and size >= want:
                break
        size, cols, rows, w, h = best or (None, 1, len(nodes), self.W - 2 * self.M, 0.5)
        y0 = top + (bottom - top - rows * h - gy * (rows - 1)) / 2
        out = {}
        from .langsupport import RTL, base

        rtl = base(self.meta["language"]) in RTL
        for i, n in enumerate(nodes):
            r, c = divmod(i, cols)
            if rtl:                       # the flow reads from the right
                c = cols - 1 - c
            out[n["id"]] = self._node(slide, n, self.M + c * (w + gx), y0 + r * (h + gy), w, h,
                                      label_size=size or sizes[-1])
        return out

    def _cycle(self, slide, d, top, bottom):
        nodes = d["nodes"]
        cx, cy = self.W / 2, (top + bottom) / 2
        for k in (1.0, 0.9, 0.8, 0.7, 0.6):       # smaller boxes on a small page, so that none overlap
            w, h = 2.6 * k, 1.15 * k
            rx, ry = min(self.W / 2 - self.M - w / 2, 4.2), (bottom - top) / 2 - h / 2
            at = [(cx + rx * math.cos(a) - w / 2, cy + ry * math.sin(a) - h / 2)
                  for a in (-math.pi / 2 + 2 * math.pi * i / len(nodes) for i in range(len(nodes)))]
            if not any(abs(p[0] - q[0]) < w + 0.1 and abs(p[1] - q[1]) < h + 0.1
                       for i, p in enumerate(at) for q in at[i + 1:]):
                break
        else:
            self.problems.append(f"diagram '{d['title'][:40]}': {len(nodes)} steps are too many for a circle this size")
        size, _ = self._nodes_fit(nodes, w, h, (18, 16, 14))
        return {n["id"]: self._node(slide, n, x, y, w, h, size or 14) for n, (x, y) in zip(nodes, at)}

    def _hierarchy(self, slide, d, top, bottom):
        nodes = d["nodes"]
        depth = {}
        for n in nodes:
            k, p = 0, n.get("parent")
            while p and k < 10:
                k += 1
                p = next((x.get("parent") for x in nodes if x["id"] == p), None)
            depth[n["id"]] = k
        levels: Dict[int, List[Dict[str, Any]]] = {}
        for n in nodes:
            levels.setdefault(depth[n["id"]], []).append(n)
        nlev = len(levels)
        h = min(1.3, (bottom - top - 0.55 * (nlev - 1)) / nlev)
        out = {}
        for lv, items in sorted(levels.items()):
            gap = 0.3
            w = min(3.0, (self.W - 2 * self.M - gap * (len(items) - 1)) / len(items))
            span = len(items) * w + (len(items) - 1) * gap
            x0 = (self.W - span) / 2
            size, _ = self._nodes_fit(items, w, h, (18, 16, 14))
            for i, n in enumerate(items):
                out[n["id"]] = self._node(slide, n, x0 + i * (w + gap), top + lv * (h + 0.55), w, h, size or 14)
        return out

    def _connect(self, slide, a, b):
        ax, ay = a.left + a.width / 2, a.top + a.height / 2
        bx, by = b.left + b.width / 2, b.top + b.height / 2
        dx, dy = bx - ax, by - ay
        if abs(dx) >= abs(dy):
            sa, sb = (3, 1) if dx > 0 else (1, 3)
        else:
            sa, sb = (2, 0) if dy > 0 else (0, 2)
        c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 0, 0, 0, 0)
        c.begin_connect(a, sa)
        c.end_connect(b, sb)
        self._arrow(c)

    def _elbow(self, slide, a, b):
        """From the last box of a row to the first of the next: down, across
        between the rows, down. It never crosses a box."""
        x1, y1 = a.left + a.width // 2, a.top + a.height
        x2, y2 = b.left + b.width // 2, b.top
        c = slide.shapes.add_connector(MSO_CONNECTOR.ELBOW, x1, y1, x2, y2)
        c.begin_connect(a, 2)
        c.end_connect(b, 0)
        # an elbow leaves sideways by default: turn it a quarter so that it leaves downwards
        xfrm = c._element.spPr.find(qn("a:xfrm"))
        for k in ("flipH", "flipV"):
            xfrm.attrib.pop(k, None)
        xfrm.set("rot", "5400000")
        if x2 > x1:
            xfrm.set("flipV", "1")
        dx, dy = abs(x2 - x1), y2 - y1
        xfrm.find(qn("a:off")).set("x", str((x1 + x2 - dy) // 2))
        xfrm.find(qn("a:off")).set("y", str((y1 + y2 - dx) // 2))
        xfrm.find(qn("a:ext")).set("cx", str(dy))
        xfrm.find(qn("a:ext")).set("cy", str(dx))
        self._arrow(c)

    def _arrow(self, c):
        c.line.color.rgb = _rgb(self.b["primary"])
        c.line.width = Pt(2)
        ln = c.line._get_or_add_ln()
        tail = OxmlElement("a:tailEnd")
        tail.set("type", "triangle")
        tail.set("w", "med")
        tail.set("len", "med")
        ln.append(tail)

    def summary(self, s, slide):
        self._title(slide, s["title"])
        paras = [(s["text"], None, False, None, False)]
        if s.get("next"):
            paras.append((s["next"], None, True, self.b["primary"], False))
        self.text(slide, self.M, 1.8 - self.up, self.W - 2 * self.M, self.base - 2.7 + self.up, paras,
                  sizes=(28, 26, 24, 22, 20, 18) + ((16,) if self.video else ()), where="summary slide")

    def sources(self, s, slide):
        self._title(slide, s["title"])
        self.text(slide, self.M, 1.7 - self.up, self.W - 2 * self.M, self.base - 2.4 + self.up,
                  [(i, None, False, None, False) for i in s["items"]], sizes=(16, 14, 13, 12),
                  where=f"slide '{s['title']}'")

    # ---- whole deck
    def render(self, slides: List[Dict[str, Any]], out: Path) -> Path:
        total = len(slides)
        for n, s in enumerate(slides, 1):
            slide = self._new(5)
            before, self.smallest = len(self.problems), 0.0
            getattr(self, s["layout"])(s, slide)
            self.per_slide.append({"problems": self.problems[before:], "smallest": self.smallest})
            if self.video:
                continue
            self._chrome(slide, n, total, tag=s["layout"] != "title")
            self._notes(slide, s.get("notes", ""))
            if self.cfg["slides"]["speaker_notes"] and not s.get("notes"):
                self.problems.append(f"slide {n} has no speaker notes")
        cp = self.prs.core_properties
        cp.title = self.meta["title"]
        cp.subject = self.meta["kind_label"]
        cp.author = self.b.get("creator") or self.meta["brand"]
        cp.keywords = "; ".join(x for x in (self.meta["brand"], self.meta["lesson_id"],
                                            "SYNTHETIC" if self.meta["synthetic"] else "") if x)
        cp.comments = f"Built by gradvault-content-production from {self.meta['built_from']}"
        cp.language = self.meta["language"]
        from .langsupport import RTL, base

        if base(self.meta["language"]) in RTL:
            make_rtl(self.prs, self.meta["language"])
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(f".{out.name}.tmp")
        self.prs.save(str(tmp))
        tmp.replace(out)
        return out


def make_rtl(prs, lang: str) -> None:
    """Right-to-left text in every paragraph (slides and notes) and table:
    paragraphs run right to left and left-aligned ones align right. Shapes
    keep their places; a fully mirrored layout is a human decision."""
    from pptx.oxml.ns import qn

    trees = []
    for slide in prs.slides:
        trees.append(slide.shapes._spTree)
        if slide.has_notes_slide:
            trees.append(slide.notes_slide.shapes._spTree)
    for tree in trees:
        for p in tree.iter(qn("a:p")):
            pPr = p.find(qn("a:pPr"))
            if pPr is None:
                pPr = p.makeelement(qn("a:pPr"), {})
                p.insert(0, pPr)
            pPr.set("rtl", "1")
            if pPr.get("algn") in (None, "l"):
                pPr.set("algn", "r")
        for tag in ("a:rPr", "a:endParaRPr"):
            for rPr in tree.iter(qn(tag)):
                rPr.set("lang", lang)
        for tblPr in tree.iter(qn("a:tblPr")):
            tblPr.set("rtl", "1")


def render(meta, slides, cfg, L, out: Path):
    r = DeckRenderer(meta, cfg, L)
    r.render(slides, Path(out))
    return r.problems, r.warnings


def _shape_text(shape) -> List[str]:
    out = []
    if shape.shape_type is not None and shape.shape_type == 6:  # group
        for s in shape.shapes:
            out += _shape_text(s)
    if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
        out.append(shape.text_frame.text)
    if getattr(shape, "has_table", False) and shape.has_table:
        for row in shape.table.rows:
            for c in row.cells:
                out.append(c.text)
    return out


def text_of(path: Path, notes: bool = True) -> str:
    prs = Presentation(str(path))
    parts = []
    for slide in prs.slides:
        for shape in slide.shapes:
            parts += _shape_text(shape)
        if notes and slide.has_notes_slide:
            parts.append(slide.notes_slide.notes_text_frame.text)
    return "\n".join(parts)


def notes_of(path: Path) -> List[str]:
    """Each slide's speaker notes, in order ("" for a slide without)."""
    prs = Presentation(str(path))
    return [s.notes_slide.notes_text_frame.text if s.has_notes_slide else "" for s in prs.slides]


def slide_count(path: Path) -> int:
    return len(Presentation(str(path)).slides)
