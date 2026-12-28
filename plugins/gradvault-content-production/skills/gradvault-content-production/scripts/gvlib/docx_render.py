"""Document model -> editable, branded DOCX (python-docx)."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Emu, Mm, Inches, Pt, RGBColor

from . import watermark

SYMBOL_FONT = "Segoe UI Symbol"   # has the ballot box; Word and LibreOffice fall back if absent
BOX = "\u2610"


# Successor tags, so inserted elements keep the schema order Word insists on.
_AFTER_BIDI = ("w:adjustRightInd", "w:snapToGrid", "w:spacing", "w:ind", "w:contextualSpacing", "w:mirrorIndents",
               "w:suppressOverlap", "w:jc", "w:textDirection", "w:textAlignment", "w:textboxTightWrap",
               "w:outlineLvl", "w:divId", "w:cnfStyle", "w:rPr", "w:sectPr", "w:pPrChange")
_AFTER_BCS = ("w:i", "w:iCs", "w:caps", "w:smallCaps", "w:strike", "w:dstrike", "w:outline", "w:shadow", "w:emboss",
              "w:imprint", "w:noProof", "w:snapToGrid", "w:vanish", "w:webHidden", "w:color", "w:spacing", "w:w",
              "w:kern", "w:position", "w:sz", "w:szCs", "w:highlight", "w:u", "w:effect", "w:bdr", "w:shd",
              "w:fitText", "w:vertAlign", "w:rtl", "w:cs", "w:em", "w:lang", "w:eastAsianLayout", "w:specVanish",
              "w:oMath")
_AFTER_SZCS = _AFTER_BCS[_AFTER_BCS.index("w:highlight"):]
_AFTER_RTL = _AFTER_BCS[_AFTER_BCS.index("w:cs"):]
_AFTER_BIDIVISUAL = ("w:tblStyleRowBandSize", "w:tblStyleColBandSize", "w:tblW", "w:jc", "w:tblCellSpacing",
                     "w:tblInd", "w:tblBorders", "w:shd", "w:tblLayout", "w:tblCellMar", "w:tblLook", "w:tblCaption",
                     "w:tblDescription")
_AFTER_SECT_BIDI = ("w:rtlGutter", "w:docGrid", "w:printerSettings", "w:sectPrChange")


def _ensure(parent, tag: str, successors, **attrs):
    el = parent.find(qn(tag))
    if el is None:
        el = OxmlElement(tag)
        parent.insert_element_before(el, *successors)
    for k, v in attrs.items():
        el.set(qn(k), v)
    return el


def _cs_props(rPr) -> None:
    """Complex-script size and bold follow the Latin ones (Word sizes Arabic
    and Hebrew text from szCs and bolds it from bCs)."""
    sz, b = rPr.find(qn("w:sz")), rPr.find(qn("w:b"))
    if sz is not None:
        _ensure(rPr, "w:szCs", _AFTER_SZCS, **{"w:val": sz.get(qn("w:val"))})
    if b is not None:
        el = _ensure(rPr, "w:bCs", _AFTER_BCS)
        if b.get(qn("w:val")) is not None:
            el.set(qn("w:val"), b.get(qn("w:val")))


def make_rtl(doc) -> None:
    """Right-to-left layout for Arabic, Hebrew, Persian, Urdu and the like:
    every paragraph, run, table and section, plus complex-script sizes and
    bold in the styles. Alignment stays logical (start = right)."""
    roots = [doc.element.body]
    for s in doc.sections:
        roots += [s.header._element, s.footer._element]
    for root in roots:
        for p in root.iter(qn("w:p")):
            _ensure(p.get_or_add_pPr(), "w:bidi", _AFTER_BIDI)
        for r in root.iter(qn("w:r")):
            rPr = r.get_or_add_rPr()
            _cs_props(rPr)
            _ensure(rPr, "w:rtl", _AFTER_RTL)
        for tblPr in root.iter(qn("w:tblPr")):
            _ensure(tblPr, "w:bidiVisual", _AFTER_BIDIVISUAL)
    for sp in doc.element.body.iter(qn("w:sectPr")):
        _ensure(sp, "w:bidi", _AFTER_SECT_BIDI)
    for rPr in doc.styles.element.iter(qn("w:rPr")):
        _cs_props(rPr)


def _rgb(hexstr: str) -> RGBColor:
    return RGBColor.from_string(hexstr.lstrip("#").upper())


def _fonts(rpr_owner, name: str) -> None:
    """Set every script slot of rFonts to `name` and drop theme fonts, which
    would otherwise win over it."""
    rPr = rpr_owner.get_or_add_rPr()
    rf = rPr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rPr.insert(0, rf)
    for a in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        if rf.get(qn(a)) is not None:
            del rf.attrib[qn(a)]
    for a in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rf.set(qn(a), name)


def _shade(cell, hexfill: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hexfill.lstrip("#").upper())
    tcPr.append(shd)


def _cell_borders(cell, color: str, left_sz: int = 4, sz: int = 4) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    b = OxmlElement("w:tcBorders")
    for edge in ("top", "left", "bottom", "right"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), str(left_sz if edge == "left" else sz))
        e.set(qn("w:color"), color.lstrip("#").upper())
        b.append(e)
    tcPr.append(b)


def _para_border(p, edge: str, color: str, sz: int = 6, space: int = 1) -> None:
    pPr = p._p.get_or_add_pPr()
    bdr = pPr.find(qn("w:pBdr"))
    if bdr is None:
        bdr = OxmlElement("w:pBdr")
        pPr.append(bdr)
    e = OxmlElement(f"w:{edge}")
    e.set(qn("w:val"), "single")
    e.set(qn("w:sz"), str(sz))
    e.set(qn("w:space"), str(space))
    e.set(qn("w:color"), color.lstrip("#").upper())
    bdr.append(e)


def _field(paragraph, instr: str, style_run) -> None:
    """A PAGE/NUMPAGES field as begin/instr/separate/result/end runs, each
    styled like `style_run` (one run per part, as Word writes them)."""
    import copy

    def run_with(child):
        r = OxmlElement("w:r")
        if style_run._r.rPr is not None:
            r.append(copy.deepcopy(style_run._r.rPr))
        r.append(child)
        paragraph._p.append(r)

    for kind in ("begin", "instr", "separate", "result", "end"):
        if kind == "instr":
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = f" {instr} "
        elif kind == "result":
            el = OxmlElement("w:t")
            el.text = "1"
        else:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
        run_with(el)


def _cell_margins(table, top=50, bottom=50, left=90, right=90) -> None:
    tblPr = table._tbl.tblPr
    mar = OxmlElement("w:tblCellMar")
    for edge, val in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:w"), str(val))
        e.set(qn("w:type"), "dxa")
        mar.append(e)
    tblPr.append(mar)


def _repeat_header(row) -> None:
    trPr = row._tr.get_or_add_trPr()
    h = OxmlElement("w:tblHeader")
    h.set(qn("w:val"), "true")
    trPr.append(h)


class DocxRenderer:
    def __init__(self, meta: Dict[str, Any], cfg: Dict[str, Any], L: Dict[str, str]):
        self.meta, self.cfg, self.L = meta, cfg, L
        self.b = cfg["brand"]
        self.doc = Document()
        self._page()
        self._styles()
        self._header_footer()
        if watermark.wanted(cfg, meta, "documents"):
            watermark.on_docx(self.doc, cfg)

    # ---- setup
    def _page(self) -> None:
        s = self.doc.sections[0]
        s.orientation = WD_ORIENT.PORTRAIT
        if self.cfg["documents"]["page_size"] == "Letter":
            s.page_width, s.page_height = Inches(8.5), Inches(11)
        else:
            s.page_width, s.page_height = Mm(210), Mm(297)
        s.left_margin = s.right_margin = Mm(20)
        s.top_margin, s.bottom_margin = Mm(22), Mm(20)
        s.header_distance = s.footer_distance = Mm(10)
        self.text_width = Emu(s.page_width - s.left_margin - s.right_margin)

    def _styles(self) -> None:
        st = self.doc.styles
        body, head = self.b["body_font"], self.b["heading_font"]
        n = st["Normal"]
        _fonts(n.element, body)
        n.font.size = Pt(10.5)
        n.font.color.rgb = _rgb(self.b["text"])
        n.paragraph_format.space_after = Pt(6)
        n.paragraph_format.line_spacing = 1.15
        for name, size, before in (("Title", 24, 0), ("Heading 1", 18, 16), ("Heading 2", 14, 14),
                                   ("Heading 3", 11.5, 10)):
            s = st[name]
            _fonts(s.element, head)
            s.font.size = Pt(size)
            s.font.bold = True
            s.font.color.rgb = _rgb(self.b["primary"])
            s.paragraph_format.space_before = Pt(before)
            s.paragraph_format.space_after = Pt(4 if name != "Title" else 2)
            s.paragraph_format.keep_with_next = True
        title = st["Title"]
        pPr = title.element.get_or_add_pPr()
        for old in pPr.findall(qn("w:pBdr")):  # the default Title has a blue rule
            pPr.remove(old)
        for name in ("List Bullet", "List Number"):
            _fonts(st[name].element, body)
            st[name].paragraph_format.space_after = Pt(3)
        for name in ("Header", "Footer"):
            # the template's centre tab would catch the first tab character
            pPr = st[name].element.get_or_add_pPr()
            for old in pPr.findall(qn("w:tabs")):
                pPr.remove(old)
            st[name].paragraph_format.tab_stops.add_tab_stop(self.text_width, WD_TAB_ALIGNMENT.RIGHT)

    def _header_footer(self) -> None:
        s = self.doc.sections[0]
        hp = s.header.paragraphs[0]
        if self.meta["synthetic"]:
            r = hp.add_run("SYNTHETIC TEST MATERIAL - NOT REAL GUIDANCE")
            r.bold = True
            r.font.size = Pt(8)
            r.font.color.rgb = _rgb("#B42318")
        hp.add_run("\t")
        r = hp.add_run(f"{self.meta['brand']} \u00b7 {self.meta['kind_label']}")
        r.font.size = Pt(8)
        r.font.color.rgb = _rgb(self.b["muted"])
        fp = s.footer.paragraphs[0]
        left = self.meta["built_from"]
        if self.meta.get("footer"):
            left += f" \u00b7 {self.meta['footer']}"
        r = fp.add_run(left + "\t")
        r.font.size = Pt(8)
        r.font.color.rgb = _rgb(self.b["muted"])
        page_tpl = self.L["page"]
        pre, _, rest = page_tpl.partition("{n}")
        mid, _, post = rest.partition("{total}")
        style_run = None
        for text, fld in ((pre, None), (None, "PAGE"), (mid, None), (None, "NUMPAGES"), (post, None)):
            if fld:
                _field(fp, fld, style_run)
                continue
            run = fp.add_run(text or "")
            run.font.size = Pt(8)
            run.font.color.rgb = _rgb(self.b["muted"])
            style_run = style_run or run

    # ---- title
    def title_block(self) -> None:
        m = self.meta
        if m["synthetic"]:
            p = self.doc.add_paragraph()
            r = p.add_run("SYNTHETIC TEST MATERIAL - invented for software testing. Not real guidance; do not publish.")
            r.bold = True
            r.font.size = Pt(9)
            r.font.color.rgb = _rgb("#B42318")
            for edge in ("top", "bottom", "left", "right"):
                _para_border(p, edge, "#B42318", 8, 4)
        p = self.doc.add_paragraph()
        ident = m.get("lesson_id") or m.get("module") or ""
        r = p.add_run(f"{m['kind_label'].upper()}  \u00b7  {ident}".strip(" \u00b7"))
        r.bold = True
        r.font.size = Pt(9)
        r.font.color.rgb = _rgb(self.b["primary"])
        p.paragraph_format.space_after = Pt(2)
        self.doc.add_paragraph(m["title"], style="Title")
        p = self.doc.add_paragraph()
        r = p.add_run(f"{self.L['for']}: {m['audience']}")
        r.font.color.rgb = _rgb(self.b["muted"])
        r.font.size = Pt(9.5)
        _para_border(p, "bottom", self.b["primary"], 12, 6)
        p.paragraph_format.space_after = Pt(12)

    # ---- blocks
    def para(self, b: Dict[str, Any]) -> None:
        p = self.doc.add_paragraph()
        if b.get("lead"):
            r = p.add_run(b["lead"] + " ")
            r.bold = True
            if b.get("lead", "").endswith("?"):
                p.add_run().add_break(WD_BREAK.LINE)
        r = p.add_run(b["text"])
        style = b.get("style")
        if style == "lead":
            r.font.size = Pt(11.5)
        elif style in ("muted", "small"):
            r.font.size = Pt(8.5)
            r.font.color.rgb = _rgb(self.b["muted"])
        if b.get("cites"):
            c = p.add_run(" " + ",".join(map(str, b["cites"])))
            c.font.superscript = True
            c.font.color.rgb = _rgb(self.b["muted"])

    def bullets(self, b: Dict[str, Any]) -> None:
        style = "List Number" if b.get("numbered") else "List Bullet"
        for it in b["items"]:
            p = self.doc.add_paragraph(style=style)
            r = p.add_run(it)
            if b.get("style") == "muted":
                r.font.color.rgb = _rgb(self.b["muted"])

    def checklist(self, b: Dict[str, Any]) -> None:
        for it in b["items"]:
            p = self.doc.add_paragraph()
            p.paragraph_format.left_indent = Mm(7)
            p.paragraph_format.first_line_indent = Mm(-7)
            p.paragraph_format.space_after = Pt(5)
            box = p.add_run(BOX + "  ")
            _fonts(box._r, SYMBOL_FONT)
            box.font.size = Pt(13)
            box.font.color.rgb = _rgb(self.b["primary"])
            p.add_run(it)

    def table(self, b: Dict[str, Any]) -> None:
        cols = b["columns"]
        t = self.doc.add_table(rows=1, cols=len(cols))
        t.style = self.doc.styles["Table Grid"]
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        _cell_margins(t)
        widths = b.get("widths") or [1 / len(cols)] * len(cols)
        emus = [Emu(int(self.text_width * w)) for w in widths]
        has_header = any(c.strip() for c in cols)
        hdr = t.rows[0]
        for i, c in enumerate(cols):
            cell = hdr.cells[i]
            cell.width = emus[i]
            cell.text = ""
            cell.paragraphs[0].paragraph_format.space_after = Pt(0)
            r = cell.paragraphs[0].add_run(c)
            r.bold = True
            r.font.color.rgb = _rgb(self.b["primary"])
            _shade(cell, self.b["accent"])
        if has_header:
            _repeat_header(hdr)
        else:
            t._tbl.remove(hdr._tr)
        for row in b["rows"]:
            cells = t.add_row().cells
            for i, val in enumerate(row):
                cells[i].width = emus[i]
                cells[i].text = val
                cells[i].paragraphs[0].paragraph_format.space_after = Pt(36 if b.get("tall") else 0)
        for i, col in enumerate(t.columns):
            col.width = emus[i]
        if b.get("cites"):  # keep the last row with the sources line under it
            for c in t.rows[-1].cells:
                for cp in c.paragraphs:
                    cp.paragraph_format.keep_with_next = True
        spacer = self.doc.add_paragraph()
        spacer.paragraph_format.space_after = Pt(2)
        spacer.paragraph_format.keep_with_next = bool(b.get("cites"))
        if b.get("cites"):
            self.para({"text": f"{self.L['sources']}: " + ", ".join(map(str, b["cites"])), "style": "muted"})

    def callout(self, b: Dict[str, Any]) -> None:
        t = self.doc.add_table(rows=1, cols=1)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        _cell_margins(t, 90, 60, 160, 120)
        cell = t.rows[0].cells[0]
        cell.width = self.text_width
        _shade(cell, self.b["accent"])
        _cell_borders(cell, self.b["primary"], left_sz=24, sz=2)
        p = cell.paragraphs[0]
        r = p.add_run(b["title"])
        r.bold = True
        r.font.color.rgb = _rgb(self.b["primary"])
        for line in b["body"]:
            cell.add_paragraph(line)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)

    def image(self, b: Dict[str, Any]) -> None:
        from . import diagrams

        w, h = diagrams.size(Path(b["path"]))
        width = self.text_width * b.get("width", 0.9)
        width = min(width, self.doc.sections[-1].page_height * 0.45 * w / h)   # as in the PDF: never taller than the page
        picture = self.doc.add_picture(b["path"], width=Emu(int(width)))
        for side in ("distT", "distB", "distL", "distR"):
            picture._inline.set(side, "0")                 # else LibreOffice adds a margin, and a wide picture leaves the text's edge
        self.doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        if b.get("caption"):
            p = self.doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run(b["caption"])
            r.italic = True
            r.font.size = Pt(8.5)
            r.font.color.rgb = _rgb(self.b["muted"])

    def lines(self, b: Dict[str, Any]) -> None:
        # a tab with an underscore leader per line: bottom borders on
        # consecutive paragraphs would merge into one
        for _ in range(int(b["count"])):
            p = self.doc.add_paragraph()
            p.paragraph_format.space_before = Pt(9)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.tab_stops.add_tab_stop(self.text_width, WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.LINES)
            r = p.add_run("\t")
            r.font.color.rgb = _rgb(self.b["muted"])
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)

    def fields(self, b: Dict[str, Any]) -> None:
        p = self.doc.add_paragraph()
        p.add_run("     ".join(f"{name}: ______________________" for name in b["items"]))

    def sources(self, b: Dict[str, Any]) -> None:
        for it in b["items"]:
            p = self.doc.add_paragraph()
            p.paragraph_format.space_after = Pt(3)
            p.paragraph_format.left_indent = Mm(6)
            p.paragraph_format.first_line_indent = Mm(-6)
            r = p.add_run(f"{it['n']}.  {it['text']} ")
            r.font.size = Pt(8.5)
            for ref in it["refs"]:
                r = p.add_run(f"\u2014 {ref['label']}: \u201c{ref['quote']}\u201d ")
                r.font.size = Pt(8)
                r.font.color.rgb = _rgb(self.b["muted"])

    def heading(self, b: Dict[str, Any]) -> None:
        self.doc.add_paragraph(b["text"], style=f"Heading {min(3, max(1, int(b['level'])))}")

    def pagebreak(self, b: Dict[str, Any]) -> None:
        self.doc.add_page_break()

    def group(self, b: Dict[str, Any]) -> None:
        """Keep a run of blocks together: keep-with-next on each paragraph but the last."""
        from docx.text.paragraph import Paragraph

        body = self.doc.element.body
        before = set(body)  # holding the elements keeps their lxml proxies, so membership is by identity
        for x in b["blocks"]:
            getattr(self, x["t"])(x)
        paras = []
        for e in body:
            if e in before or e.tag == qn("w:sectPr"):
                continue
            paras += [e] if e.tag == qn("w:p") else list(e.iter(qn("w:p")))
        for p in paras[:-1]:
            Paragraph(p, self.doc._body).paragraph_format.keep_with_next = True

    def render(self, blocks: List[Dict[str, Any]], out: Path) -> Path:
        self.title_block()
        for b in blocks:
            getattr(self, b["t"])(b)
        cp = self.doc.core_properties
        cp.title = self.meta["title"]
        cp.subject = self.meta["kind_label"]
        cp.author = self.b.get("creator") or self.meta["brand"]
        cp.keywords = "; ".join(x for x in (self.meta["brand"], self.meta.get("lesson_id") or self.meta.get("module"),
                                            "SYNTHETIC" if self.meta["synthetic"] else "") if x)
        cp.comments = f"Built by gradvault-content-production from {self.meta['built_from']}"
        cp.language = self.meta["language"]
        from .langsupport import RTL, base

        if base(self.meta["language"]) in RTL:
            make_rtl(self.doc)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(f".{out.name}.tmp")
        self.doc.save(str(tmp))
        tmp.replace(out)
        return out


def render(meta, blocks, cfg, L, out: Path) -> Path:
    return DocxRenderer(meta, cfg, L).render(blocks, Path(out))


def text_of(path: Path) -> str:
    """All visible text: body, tables, headers and footers."""
    d = Document(str(path))
    parts = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            for c in row.cells:
                parts.append(c.text)
    for s in d.sections:
        parts += [p.text for p in s.header.paragraphs] + [p.text for p in s.footer.paragraphs]
    return "\n".join(parts)
