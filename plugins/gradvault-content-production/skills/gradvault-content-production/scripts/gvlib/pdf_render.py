"""Document model -> branded PDF (reportlab), fonts embedded.

Fonts: the brand font, or a metric-compatible substitute (Helvetica ->
Arial, Liberation Sans or DejaVu Sans), is found among the installed
TrueType fonts (.ttf, and .otf files with TrueType outlines) and embedded,
so the PDF looks the same everywhere and print shops accept it. With no
usable font installed, reportlab's built-in Helvetica is used; it is not
embedded, so the automated check fails the file (`unembedded_fonts`).

reportlab lays text out left to right without shaping, so it is used only
for scripts that need neither (Latin, Greek, Cyrillic). `pdf_engine()` in
gvlib/documents.py sends anything else (Arabic, Hebrew, Indic, CJK...) to
LibreOffice, which shapes text and handles right-to-left. Nothing is ever
drawn as missing-glyph boxes.
"""
from __future__ import annotations

import os
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import (Flowable, Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer,
                                Table, TableStyle)

from . import watermark

BUILTIN = {
    "sans": ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique"),
    "serif": ("Times-Roman", "Times-Bold", "Times-Italic"),
    "mono": ("Courier", "Courier-Bold", "Courier-Oblique"),
}
# TrueType files for (regular, bold, italic), by family; macOS/Linux and Windows names.
TTF_FILES = {
    "arial": [("Arial.ttf", "Arial Bold.ttf", "Arial Italic.ttf"), ("arial.ttf", "arialbd.ttf", "ariali.ttf")],
    "liberation sans": [("LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf", "LiberationSans-Italic.ttf")],
    "dejavu sans": [("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans-Oblique.ttf")],
    "times new roman": [("Times New Roman.ttf", "Times New Roman Bold.ttf", "Times New Roman Italic.ttf"),
                        ("times.ttf", "timesbd.ttf", "timesi.ttf")],
    "liberation serif": [("LiberationSerif-Regular.ttf", "LiberationSerif-Bold.ttf", "LiberationSerif-Italic.ttf")],
    "dejavu serif": [("DejaVuSerif.ttf", "DejaVuSerif-Bold.ttf", "DejaVuSerif-Italic.ttf")],
    "georgia": [("Georgia.ttf", "Georgia Bold.ttf", "Georgia Italic.ttf"), ("georgia.ttf", "georgiab.ttf", "georgiai.ttf")],
    "verdana": [("Verdana.ttf", "Verdana Bold.ttf", "Verdana Italic.ttf"), ("verdana.ttf", "verdanab.ttf", "verdanai.ttf")],
}
SUBSTITUTES = {
    "helvetica": ["arial", "liberation sans", "dejavu sans"],
    "arial": ["arial", "liberation sans", "dejavu sans"],
    "times": ["times new roman", "liberation serif", "dejavu serif"],
    "times new roman": ["times new roman", "liberation serif", "dejavu serif"],
}
SERIF = {"times", "times new roman", "georgia", "garamond", "cambria", "liberation serif", "dejavu serif"}
RED = colors.HexColor("#B42318")


def font_dirs() -> List[Path]:
    home = Path.home()
    out = [home / "Library/Fonts", Path("/Library/Fonts"), Path("/System/Library/Fonts/Supplemental"),
           Path("/System/Library/Fonts"), home / ".fonts", home / ".local/share/fonts",
           Path("/usr/share/fonts"), Path("/usr/local/share/fonts")]
    windir = os.environ.get("WINDIR")
    if windir:
        out.append(Path(windir) / "Fonts")
    return [d for d in out if d.is_dir()]


FONT_EXT = (".ttf", ".otf")


@lru_cache(maxsize=1)
def _installed() -> Dict[str, str]:
    """lower-case file name -> path, for .ttf and .otf files. reportlab embeds
    TrueType outlines only; an .otf with CFF outlines is skipped when it
    fails to load (resolve_font)."""
    found: Dict[str, str] = {}
    for d in font_dirs():
        for root, _dirs, files in os.walk(d):
            if root.count(os.sep) - str(d).count(os.sep) > 3:
                continue
            for f in files:
                if f.lower().endswith(FONT_EXT):
                    found.setdefault(f.lower(), os.path.join(root, f))
    return found


def _family_files(family: str) -> Optional[Tuple[str, str, str]]:
    inst = _installed()
    key = family.strip().lower()
    candidates = list(TTF_FILES.get(key, []))
    name = family.strip()
    for n in (name, name.replace(" ", "")):
        for ext in FONT_EXT:
            candidates += [(f"{n}{ext}", f"{n} Bold{ext}", f"{n} Italic{ext}"),
                           (f"{n}-Regular{ext}", f"{n}-Bold{ext}", f"{n}-Italic{ext}")]
    for reg, bold, ital in candidates:
        r = inst.get(reg.lower())
        if r:
            b = inst.get(bold.lower()) or r
            i = inst.get(ital.lower()) or r
            return r, b, i
    return None


def ttf_path(family: str, bold: bool = False) -> Optional[str]:
    """A TrueType file for the family or its designated substitute (for
    video cards and burned-in text), or None."""
    key = family.strip().lower()
    for fam in [key] + [x for x in SUBSTITUTES.get(key, []) if x != key]:
        files = _family_files(fam)
        if files:
            return files[1] if bold else files[0]
    return None


@lru_cache(maxsize=8)
def resolve_font(family: str) -> Tuple[Tuple[str, str, str], Optional[str], Optional[str]]:
    """((regular, bold, italic) font names, the TrueType family used or None, a warning or None)."""
    from reportlab.lib.fonts import addMapping
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    from reportlab.pdfbase.ttfonts import TTFError

    key = family.strip().lower()
    for fam in [key] + [s for s in SUBSTITUTES.get(key, []) if s != key]:
        files = _family_files(fam)
        if not files:
            continue
        base = "GV-" + "".join(ch for ch in fam.title() if ch.isalnum())
        names = (base, base + "-Bold", base + "-Italic")
        try:
            loaded = [TTFont(n, path) for n, path in zip(names, files) if n not in pdfmetrics.getRegisteredFontNames()]
        except (TTFError, OSError):
            continue          # e.g. an .otf with PostScript (CFF) outlines, which reportlab cannot embed
        for f in loaded:
            pdfmetrics.registerFont(f)
        addMapping(base, 0, 0, names[0])
        addMapping(base, 1, 0, names[1])
        addMapping(base, 0, 1, names[2])
        addMapping(base, 1, 1, names[1])
        warn = None if fam == key or fam in SUBSTITUTES.get(key, []) else \
            f"PDF: {family!r} is not installed as TrueType; used {fam.title()} (embedded)"
        return names, fam, warn
    kind = "serif" if key in SERIF else "sans"
    return BUILTIN[kind], None, (f"PDF: no TrueType font found for {family!r}; used the built-in "
                                 f"{BUILTIN[kind][0]}, which is not embedded")


def simple_script(text: str) -> bool:
    """True when no character needs shaping, mark positioning or
    right-to-left layout. reportlab places a combining accent as a separate
    glyph, so a mark left after NFC composition (Yoruba ọ́, ẹ̀, Vietnamese
    stacked tones in decomposed form) goes to LibreOffice instead."""
    for ch in unicodedata.normalize("NFC", text):
        if unicodedata.combining(ch):
            return False
        o = ord(ch)
        if o < 0x0590 or 0x1E00 <= o < 0x2C00 or 0xFB00 <= o <= 0xFB06 or o in (0xFEFF,):
            continue
        return False
    return True


def font_covers(text: str, font_name: str) -> bool:
    from reportlab.pdfbase import pdfmetrics

    f = pdfmetrics.getFont(font_name)
    face = getattr(f, "face", None)
    if face is None or not hasattr(face, "charToGlyph"):   # built-in Type 1: Windows-1252 only
        try:
            text.encode("cp1252")
            return True
        except UnicodeEncodeError:
            return False
    cmap = face.charToGlyph
    return all(ord(ch) in cmap or ch in "\n\r\t" for ch in set(text))


def can_draw(text: str, body_font: str, heading_font: str) -> bool:
    if not simple_script(text):
        return False
    return all(font_covers(text, resolve_font(f)[0][i]) for f in (body_font, heading_font) for i in (0, 1))


def _t(s: str) -> str:
    return escape(unicodedata.normalize("NFC", s))


class CheckBox(Flowable):
    def __init__(self, size: float, color):
        super().__init__()
        self.size, self.color = size, color

    def wrap(self, aw, ah):
        return self.size, self.size

    def draw(self):
        self.canv.setStrokeColor(self.color)
        self.canv.setLineWidth(1)
        self.canv.rect(0, -1, self.size, self.size, stroke=1, fill=0)


class WritingLines(Flowable):
    def __init__(self, count: int, color, gap: float = 22):
        super().__init__()
        self.count, self.color, self.gap = count, color, gap

    def wrap(self, aw, ah):
        self.width = aw
        return aw, self.count * self.gap + 4

    def draw(self):
        self.canv.setStrokeColor(self.color)
        self.canv.setLineWidth(0.5)
        for i in range(self.count):
            y = (self.count - i - 1) * self.gap + 2
            self.canv.line(0, y, self.width, y)


class Rule(Flowable):
    def __init__(self, color, thickness: float = 1.5):
        super().__init__()
        self.color, self.thickness = color, thickness

    def wrap(self, aw, ah):
        self.width = aw
        return aw, self.thickness + 6

    def draw(self):
        self.canv.setStrokeColor(self.color)
        self.canv.setLineWidth(self.thickness)
        self.canv.line(0, 3, self.width, 3)


def _canvas_class(meta: Dict[str, Any], b: Dict[str, Any], L: Dict[str, str], fonts, pagesize,
                  mark: Optional[watermark.PdfMark] = None):
    """`mark`: the logo, drawn before anything else on each page, so that it is behind the text."""
    W, H = pagesize
    muted = colors.HexColor(b["muted"])

    class Chrome(canvas.Canvas):
        def __init__(self, *a, **k):
            # start in the embedded body font, or reportlab lists its default
            # Helvetica (never embedded) in every page's resources
            k.setdefault("initialFontName", fonts[0])
            super().__init__(*a, **k)
            self._pages: List[Dict[str, Any]] = []
            self._behind()

        def _behind(self):
            if mark:
                mark.draw(self)

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()
            self._behind()

        def save(self):
            total = len(self._pages)
            for state in self._pages:
                self.__dict__.update(state)
                self._chrome(total)
                canvas.Canvas.showPage(self)
            canvas.Canvas.save(self)

        def _chrome(self, total: int):
            self.saveState()
            y_head, y_foot = H - 12 * mm, 10 * mm
            if meta["synthetic"]:
                self.setFont(fonts[1], 7.5)
                self.setFillColor(RED)
                self.drawString(20 * mm, y_head, "SYNTHETIC TEST MATERIAL - NOT REAL GUIDANCE")
            self.setFont(fonts[0], 7.5)
            self.setFillColor(muted)
            self.drawRightString(W - 20 * mm, y_head, f"{meta['brand']} \u00b7 {meta['kind_label']}")
            left = meta["built_from"] + (f" \u00b7 {meta['footer']}" if meta.get("footer") else "")
            self.drawString(20 * mm, y_foot, left)
            self.drawRightString(W - 20 * mm, y_foot, L["page"].format(n=self._pageNumber, total=total))
            self.restoreState()

    return Chrome


class PdfRenderer:
    def __init__(self, meta: Dict[str, Any], cfg: Dict[str, Any], L: Dict[str, str]):
        self.meta, self.cfg, self.L = meta, cfg, L
        self.b = cfg["brand"]
        self.pagesize = letter if cfg["documents"]["page_size"] == "Letter" else A4
        self.fonts, _, w1 = resolve_font(self.b["body_font"])
        self.hfonts, _, w2 = resolve_font(self.b["heading_font"])
        self.warnings: List[str] = sorted({w for w in (w1, w2) if w})
        self.width = self.pagesize[0] - 40 * mm
        c = lambda k: colors.HexColor(self.b[k])
        self.c = {k: c(k) for k in ("primary", "accent", "text", "muted")}
        f, fb, fi = self.fonts
        hb = self.hfonts[1]
        def S(name, **kw):
            base = dict(fontName=f, bulletFontName=f, fontSize=10.5, leading=14.5, textColor=self.c["text"],
                        spaceAfter=5)
            return ParagraphStyle(name, **{**base, **kw})
        self.st = {
            "body": S("body"),
            "lead": S("lead", fontSize=12, leading=16.5),
            "muted": S("muted", fontSize=8.5, leading=11, textColor=self.c["muted"]),
            "small": S("small", fontSize=8.5, leading=11, textColor=self.c["muted"]),
            "bullet": S("bullet", leftIndent=14, bulletIndent=3, spaceAfter=3),
            "check": S("check", spaceAfter=0),
            "cell": S("cell", fontSize=9.5, leading=12.5, spaceAfter=0),
            "cellh": S("cellh", fontName=fb, fontSize=9.5, leading=12.5, spaceAfter=0, textColor=self.c["primary"]),
            "source": S("source", fontSize=8.5, leading=11, leftIndent=16, firstLineIndent=-16, spaceAfter=3),
            "caption": S("caption", fontName=fi, fontSize=8.5, leading=11, alignment=TA_CENTER,
                         textColor=self.c["muted"]),
            "eyebrow": S("eyebrow", fontName=fb, fontSize=9, textColor=self.c["primary"], spaceAfter=2),
            "title": S("title", fontName=hb, fontSize=24, leading=29, textColor=self.c["primary"], spaceAfter=4),
            "h1": S("h1", fontName=hb, fontSize=18, leading=22, textColor=self.c["primary"], spaceBefore=14,
                    spaceAfter=5, keepWithNext=1),
            "h2": S("h2", fontName=hb, fontSize=14, leading=18, textColor=self.c["primary"], spaceBefore=12,
                    spaceAfter=4, keepWithNext=1),
            "h3": S("h3", fontName=hb, fontSize=11.5, leading=15, textColor=self.c["primary"], spaceBefore=8,
                    spaceAfter=3, keepWithNext=1),
            "banner": S("banner", fontName=fb, fontSize=9, textColor=RED, spaceAfter=0),
        }
        self.story: List[Any] = []
        self.mark = watermark.PdfMark(cfg, self.pagesize) if watermark.wanted(cfg, meta, "documents") else None

    def _ts(self, rules):
        """A table style whose default cell font is the embedded body font
        (reportlab's default, Helvetica, would be listed unembedded)."""
        return TableStyle([("FONT", (0, 0), (-1, -1), self.fonts[0], 10), *rules])

    def P(self, text: str, style: str = "body", **kw) -> Paragraph:
        return Paragraph(text, self.st[style], **kw)

    # ---- title
    def title_block(self) -> None:
        m = self.meta
        if m["synthetic"]:
            t = Table([[self.P(_t("SYNTHETIC TEST MATERIAL - invented for software testing. Not real guidance; "
                                  "do not publish."), "banner")]], colWidths=[self.width])
            t.setStyle(self._ts([("BOX", (0, 0), (-1, -1), 1, RED), ("LEFTPADDING", (0, 0), (-1, -1), 6),
                                   ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
            self.story += [t, Spacer(1, 8)]
        ident = m.get("lesson_id") or m.get("module") or ""
        self.story.append(self.P(_t(f"{m['kind_label'].upper()}  \u00b7  {ident}".strip(" \u00b7")), "eyebrow"))
        self.story.append(self.P(_t(m["title"]), "title"))
        self.story.append(self.P(_t(f"{self.L['for']}: {m['audience']}"), "muted"))
        self.story += [Rule(self.c["primary"]), Spacer(1, 8)]

    # ---- blocks
    def heading(self, b):
        self.story.append(self.P(_t(b["text"]), f"h{min(3, max(1, int(b['level'])))}"))

    def para(self, b):
        text = ""
        if b.get("lead"):
            text = f"<b>{_t(b['lead'])}</b>" + ("<br/>" if b["lead"].endswith("?") else " ")
        text += _t(b["text"])
        if b.get("cites"):
            text += f'<super><font color="{self.b["muted"]}">{",".join(map(str, b["cites"]))}</font></super>'
        style = b.get("style") or "body"
        self.story.append(self.P(text, style if style in self.st else "body"))

    def bullets(self, b):
        for i, it in enumerate(b["items"], 1):
            text = _t(it)
            if b.get("style") == "muted":
                text = f'<font color="{self.b["muted"]}">{text}</font>'
            self.story.append(self.P(text, "bullet", bulletText=f"{i}." if b.get("numbered") else "\u2022"))

    def checklist(self, b):
        rows = [[CheckBox(9, self.c["primary"]), self.P(_t(it), "check")] for it in b["items"]]
        t = Table(rows, colWidths=[16, self.width - 16])
        t.setStyle(self._ts([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        self.story += [t, Spacer(1, 4)]

    def table(self, b):
        cols = b["columns"]
        widths = [self.width * w for w in (b.get("widths") or [1 / len(cols)] * len(cols))]
        has_header = any(c.strip() for c in cols)
        data = ([[self.P(_t(c), "cellh") for c in cols]] if has_header else []) + \
               [[self.P(_t(v), "cell") for v in row] for row in b["rows"]]
        t = Table(data, colWidths=widths, repeatRows=1 if has_header else 0)
        style = [("GRID", (0, 0), (-1, -1), 0.5, self.c["muted"]), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                 ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                 ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5 if not b.get("tall") else 34)]
        if has_header:
            style += [("BACKGROUND", (0, 0), (-1, 0), self.c["accent"]), ("BOTTOMPADDING", (0, 0), (-1, 0), 5)]
        t.setStyle(self._ts(style))
        if b.get("cites"):
            # keep the sources line with its table (KeepTogether still splits a table taller than a page)
            note = self.P(_t(f"{self.L['sources']}: " + ", ".join(map(str, b["cites"]))), "muted")
            self.story += [KeepTogether([t, Spacer(1, 6), note])]
        else:
            self.story += [t, Spacer(1, 6)]

    def callout(self, b):
        inner = [self.P(f"<b>{_t(b['title'])}</b>", "body")] + [self.P(_t(x), "body") for x in b["body"]]
        t = Table([[inner]], colWidths=[self.width])
        t.setStyle(self._ts([("BACKGROUND", (0, 0), (-1, -1), self.c["accent"]),
                               ("LINEBEFORE", (0, 0), (0, -1), 3, self.c["primary"]),
                               ("LEFTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 6),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        self.story += [t, Spacer(1, 8)]

    def image(self, b):
        from . import diagrams

        w, h = diagrams.size(Path(b["path"]))
        width = self.width * b.get("width", 0.9)
        height = width * h / w
        max_h = self.pagesize[1] * 0.45
        if height > max_h:
            width, height = width * max_h / height, max_h
        items = [Image(b["path"], width=width, height=height)]
        if b.get("caption"):
            items.append(self.P(_t(b["caption"]), "caption"))
        self.story += [KeepTogether(items), Spacer(1, 6)]

    def lines(self, b):
        self.story += [WritingLines(int(b["count"]), self.c["muted"]), Spacer(1, 6)]

    def fields(self, b):
        self.story.append(self.P("&nbsp;&nbsp;&nbsp;&nbsp;".join(f"{_t(n)}: ______________________" for n in b["items"])))

    def sources(self, b):
        for it in b["items"]:
            refs = " ".join(f'<font color="{self.b["muted"]}">\u2014 {_t(r["label"])}: \u201c{_t(r["quote"])}\u201d</font>'
                            for r in it["refs"])
            self.story.append(self.P(f"{it['n']}.&nbsp;&nbsp;{_t(it['text'])} {refs}", "source"))

    def pagebreak(self, b):
        self.story.append(PageBreak())

    def group(self, b: Dict[str, Any]) -> None:
        """Keep a question (or any short run of blocks) on one page when it fits."""
        outer, self.story = self.story, []
        for x in b["blocks"]:
            getattr(self, x["t"])(x)
        inner = self._bind_headings(self.story)
        self.story = outer + [KeepTogether(inner)]

    @staticmethod
    def _bind_headings(story: List[Any]) -> List[Any]:
        """keepWithNext does not hold a heading to a KeepTogether group, so
        put the heading inside the group."""
        out: List[Any] = []
        for f in story:
            if isinstance(f, KeepTogether) and out and isinstance(out[-1], Paragraph) and out[-1].getKeepWithNext():
                f = KeepTogether([out.pop(), *f._content])
            out.append(f)
        return out

    def render(self, blocks: List[Dict[str, Any]], out: Path) -> Path:
        self.title_block()
        for b in blocks:
            getattr(self, b["t"])(b)
        self.story = self._bind_headings(self.story)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(f".{out.name}.tmp")
        doc = SimpleDocTemplate(str(tmp), pagesize=self.pagesize, leftMargin=20 * mm, rightMargin=20 * mm,
                                topMargin=20 * mm, bottomMargin=18 * mm, title=self.meta["title"],
                                author=self.b.get("creator") or self.meta["brand"], subject=self.meta["kind_label"],
                                creator="gradvault-content-production", invariant=1,
                                lang=self.meta["language"], initialFontName=self.fonts[0], initialFontSize=10)
        doc.build(self.story, canvasmaker=_canvas_class(self.meta, self.b, self.L, self.fonts, self.pagesize, self.mark))
        tmp.replace(out)
        return out


def render(meta, blocks, cfg, L, out: Path) -> Tuple[Path, List[str]]:
    r = PdfRenderer(meta, cfg, L)
    return r.render(blocks, Path(out)), r.warnings


def text_of(path: Path) -> str:
    from pypdf import PdfReader

    return "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)


def qa_text(path: Path) -> str:
    """The PDF's text as two readers see it, for the automated checks:
    pypdf, and poppler's pdftotext when installed. pypdf garbles some
    shaped scripts (Devanagari conjuncts come out as control characters);
    pdftotext reads them. Content counts as present when either reader
    finds it, and an unverified claim or placeholder counts when either
    does."""
    import shutil
    import subprocess

    parts = [text_of(path)]
    tool = shutil.which("pdftotext")
    if tool:
        try:
            r = subprocess.run([tool, "-enc", "UTF-8", str(path), "-"], capture_output=True, text=True, timeout=120)
            if r.returncode == 0:
                parts.append(r.stdout)
        except (OSError, subprocess.SubprocessError):
            pass
    return "\n\f\n".join(parts)


def unembedded_fonts(path: Path) -> List[str]:
    """Names of the fonts a PDF uses without embedding them (the standard
    Helvetica, Times and Courier included): such a file looks different on
    other machines and print shops refuse it. Every resource dictionary,
    font and form is visited once (LibreOffice nests and shares forms)."""
    from pypdf import PdfReader
    from pypdf.generic import IndirectObject

    def obj(x):
        return x.get_object() if isinstance(x, IndirectObject) else x

    def key(x):
        return ("ref", x.idnum, x.generation) if isinstance(x, IndirectObject) else ("obj", id(x))

    out: set = set()
    seen: set = set()
    keep = []                      # direct objects stay alive, so their id() is not reused
    stack = []
    for page in PdfReader(str(path)).pages:
        stack.append(page.raw_get("/Resources") if "/Resources" in page else None)
    while stack:
        raw = stack.pop()
        if raw is None or key(raw) in seen:
            continue
        seen.add(key(raw))
        keep.append(raw)
        res = obj(raw)
        fonts = obj(res.raw_get("/Font")) if "/Font" in res else {}
        for fraw in (fonts or {}).values():
            if key(fraw) in seen:
                continue
            seen.add(key(fraw))
            keep.append(fraw)
            f = obj(fraw)
            sub = f.get("/Subtype")
            if sub == "/Type3":
                continue              # glyphs drawn inside the file
            desc = obj(f.get("/FontDescriptor"))
            if sub == "/Type0":
                kids = obj(f.get("/DescendantFonts")) or []
                desc = obj(obj(kids[0]).get("/FontDescriptor")) if kids else None
            if not desc or not any(k in desc for k in ("/FontFile", "/FontFile2", "/FontFile3")):
                out.add(str(f.get("/BaseFont", "?")).lstrip("/"))
        xobjects = obj(res.raw_get("/XObject")) if "/XObject" in res else {}
        for xraw in (xobjects or {}).values():
            if key(xraw) in seen:
                continue
            seen.add(key(xraw))
            keep.append(xraw)
            x = obj(xraw)
            if x.get("/Subtype") == "/Form" and "/Resources" in x:
                stack.append(x.raw_get("/Resources"))
    return sorted(out)


def page_count(path: Path) -> int:
    from pypdf import PdfReader

    return len(PdfReader(str(path)).pages)
