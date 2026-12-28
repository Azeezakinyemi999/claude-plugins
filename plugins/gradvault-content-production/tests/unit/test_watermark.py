"""The brand logo: behind every page and slide, small in a video's corner,
never stretched or recoloured, and never on a file a student sends on.
Everything here is drawn from an invented logo; no workspace is needed."""
from __future__ import annotations

import copy
import io
import zipfile

import pytest
from PIL import Image, ImageDraw

from gvlib import compose as cp
from gvlib import config, docbuild, docx_render, pages, pdf_render, pptx_render
from gvlib import watermark as wm

BLUE = (36, 85, 214)
SIZE = (1920, 1080)
W_NS = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"


def make_logo(path, size=(1000, 420), mode="RGBA", border=60):
    """A ring and a bar on a clear background, with an empty border around them."""
    w, h = size
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((border, border, border + h - 2 * border, h - border), fill=(*BLUE, 255))
    d.rectangle((h, int(h * .35), w - border, int(h * .65)), fill=(16, 27, 63, 255))
    if mode == "RGB":
        flat = Image.new("RGB", size, "white")
        flat.paste(im, (0, 0), im)
        im = flat
    im.save(path)
    return path


@pytest.fixture
def cfg(tmp_path):
    (tmp_path / "assets").mkdir()
    make_logo(tmp_path / "assets" / "logo.png")
    toml = tmp_path / "gradvault.toml"
    toml.write_text('schema_version = 1\n[brand]\nlogo = "assets/logo.png"\nlogo_text = "Example Forum logo"\n')
    return config.load(toml)


def _meta(kind="guide", **kw):
    return {"kind": kind, "kind_label": kind.title(), "title": "How to ask", "language": "en", "audience": "students",
            "synthetic": False, "lesson_id": "L-09-09", "built_from": "Built from L-09-09 v1", "brand": "B",
            "footer": "", **kw}


BLOCKS = [{"t": "heading", "level": 2, "text": f"Part {i}"} if i % 2 else
          {"t": "para", "text": "Write to the department and ask about the fee. " * 12} for i in range(24)]


# ---------------------------------------------------------------- the setting

@pytest.mark.parametrize("make,needle", [
    (None, "is not there"),
    (lambda p: p.write_bytes(b"not a picture"), "is not a PNG picture"),
    (lambda p: make_logo(p, mode="RGB"), "has no clear background"),
    (lambda p: make_logo(p, size=(300, 126), border=10), "only 300 pixels wide"),
])
def test_a_missing_or_unfit_logo_is_reported_before_anything_is_made(tmp_path, make, needle):
    if make:
        make(tmp_path / "logo.png")
    (tmp_path / "gradvault.toml").write_text('schema_version = 1\n[brand]\nlogo = "logo.png"\n')
    with pytest.raises(config.ConfigError) as e:
        config.load(tmp_path / "gradvault.toml")
    assert "brand.logo" in str(e.value) and needle in str(e.value)


def test_a_palette_picture_with_a_clear_background_is_accepted(tmp_path):
    make_logo(tmp_path / "a.png")
    Image.open(tmp_path / "a.png").quantize(16).save(tmp_path / "logo.png")
    assert wm.png_info(tmp_path / "logo.png") == (1000, 420, True)


def test_without_a_logo_nothing_is_marked_and_older_files_stay_current(tmp_path):
    (tmp_path / "gradvault.toml").write_text("schema_version = 1\n")
    c = config.load(tmp_path / "gradvault.toml")
    assert not any(wm.wanted(c, _meta(), w) for w in ("documents", "slides", "videos"))
    assert wm.sections(c, "brand", "documents") == ("brand", "documents")
    assert wm.corner_of(c) is None and wm.overlays(c, [({}, 0, 5)], SIZE, tmp_path) == []


def test_a_new_picture_under_the_same_name_counts_as_a_changed_setting(cfg, tmp_path):
    before = copy.deepcopy(cfg["watermark"])
    make_logo(tmp_path / "assets" / "logo.png", size=(1000, 400))
    assert config.load(tmp_path / "gradvault.toml")["watermark"] != before
    assert wm.sections(cfg, "brand", "slides") == ("brand", "slides", "watermark")


@pytest.mark.parametrize("snippet,needle", [
    ("strength = 0.9", "watermark.strength"), ('video_corner = "bottom-right"', "watermark.video_corner"),
    ('video_plate = "white"', "watermark.video_plate"), ("logo = true", "Additional properties")])
def test_a_bad_logo_setting_is_refused(tmp_path, snippet, needle):
    (tmp_path / "gradvault.toml").write_text(f"schema_version = 1\n[watermark]\n{snippet}\n")
    with pytest.raises(config.ConfigError, match=needle):
        config.load(tmp_path / "gradvault.toml")


def test_a_file_students_send_on_gets_no_logo_unless_the_file_itself_says_so(cfg):
    assert wm.wanted(cfg, _meta("guide"), "documents") and not wm.wanted(cfg, _meta("template"), "documents")
    assert not wm.wanted(cfg, _meta("Template"), "documents"), "however the kind is written"
    assert wm.wanted(cfg, _meta("template", watermark=True), "documents")
    assert not wm.wanted(cfg, _meta("guide", watermark=False), "documents")
    off = config.deep_merge(cfg, {"watermark": {"documents": False}})
    assert not wm.wanted(off, _meta("guide"), "documents") and wm.wanted(off, _meta("guide"), "slides")


# ---------------------------------------------------------------- the picture

def test_the_logo_is_never_stretched_and_keeps_its_colours(cfg):
    whole = wm.drawing(cfg)
    assert whole.size == (881, 301), "only the empty border is cut off"
    faint = wm.pale(cfg)
    assert faint.size == whole.size and faint.getpixel((150, 150))[:3] == BLUE
    assert faint.getpixel((150, 150))[3] == round(255 * 0.13)
    x, y, w, h = wm.spot(whole, 210, 297, wm.DOCUMENT_WIDTH, wm.DOCUMENT_AT)
    assert w / h == pytest.approx(whole.width / whole.height, rel=1e-6) and 0 <= x and y + h <= 297
    tall = Image.new("RGBA", (300, 900))
    x, y, w, h = wm.spot(tall, 13.3, 7.5, 0.8, (0.9, 0.9))
    assert w / h == pytest.approx(1 / 3, rel=1e-6) and x + w <= 13.3 + 1e-9 and y + h <= 7.5 + 1e-9


def test_the_plate_in_a_video_shows_the_whole_logo_in_full_colour(cfg):
    p = wm.plate(cfg, SIZE)
    assert p.size == wm.plate_size(cfg, SIZE) and p.width == 176 and p.width % 2 == p.height % 2 == 0
    assert p.getpixel((0, 0))[3] < 128 and p.getpixel((p.width // 2, 2)) == (250, 251, 253, 255), "round corners, solid plate"
    flat = Image.new("RGB", p.size, (250, 251, 253))
    flat.paste(p, (0, 0), p)
    ink = flat.point(lambda v: 0 if v > 200 else 255).convert("L").getbbox()
    w, h = ink[2] - ink[0], ink[3] - ink[1]
    assert w / h == pytest.approx(881 / 301, rel=0.04), "not stretched"
    assert min(ink[0], ink[1], p.width - ink[2], p.height - ink[3]) >= p.width * 0.06, "clear space on every side"
    bare = config.deep_merge(cfg, {"watermark": {"video_plate": ""}})
    assert wm.plate(bare, SIZE).getpixel((p.width // 2, 2))[3] == 0


@pytest.mark.parametrize("size", [(1280, 720), (1920, 1080), (1080, 1920)])
def test_the_plate_sits_in_its_corner_inside_the_frame(cfg, size):
    w, h = wm.plate_size(cfg, size)
    right, top = wm.place(size, (w, h), "top-right")
    left, _ = wm.place(size, (w, h), "top-left")
    assert 0 < left < size[0] * 0.02 and size[0] - right - w == left and 0 < top < size[1] * 0.02
    assert right % 2 == left % 2 == top % 2 == 0, "sharp edges need even places"
    assert wm.place(size, (w, h), "top-right", down=44)[1] == top + 44


# ---------------------------------------------------------------- Word, PDF, slides

def test_word_shows_the_logo_behind_the_text_of_every_page(cfg, tmp_path):
    from docx import Document

    L = docbuild.labels("en")
    plain = docx_render.render(_meta(), BLOCKS, config.DEFAULTS, L, tmp_path / "plain.docx")
    out = docx_render.render(_meta(), BLOCKS, cfg, L, tmp_path / "g.docx")
    d = Document(str(out))
    anchors = list(d.sections[0].header._element.iter(W_NS + "anchor"))
    assert len(anchors) == 1 and anchors[0].get("behindDoc") == "1"
    assert anchors[0].find(W_NS + "wrapNone") is not None, "the text does not move"
    assert not list(d.element.body.iter(W_NS + "anchor")), "it is in the page header, so every page has it"
    ext = anchors[0].find(W_NS + "extent")
    assert int(ext.get("cx")) / int(ext.get("cy")) == pytest.approx(881 / 301, rel=0.001)
    assert "Example Forum logo" in anchors[0].find(W_NS + "docPr").get("descr")
    assert docx_render.text_of(out) == docx_render.text_of(plain), "not one word is different"
    with zipfile.ZipFile(out) as z:
        assert len([n for n in z.namelist() if n.startswith("word/media/")]) == 1


def test_a_word_section_with_its_own_header_gets_the_logo_too(cfg):
    from docx import Document

    d = Document()
    d.add_section()                              # shows the first one's header
    own = d.add_section()
    own.header.is_linked_to_previous = False
    wm.on_docx(d, cfg)
    assert [len(list(s.header._element.iter(W_NS + "anchor"))) for s in (d.sections[0], d.sections[2])] == [1, 1]
    assert d.sections[1].header.is_linked_to_previous


def test_the_pdf_draws_the_logo_first_on_every_page_and_holds_it_once(cfg, tmp_path):
    from pypdf import PdfReader

    L = docbuild.labels("en")
    plain, _ = pdf_render.render(_meta(), BLOCKS, config.DEFAULTS, L, tmp_path / "plain.pdf")
    out, _ = pdf_render.render(_meta(), BLOCKS, cfg, L, tmp_path / "g.pdf")
    a, b = PdfReader(str(plain)), PdfReader(str(out))
    assert len(a.pages) == len(b.pages) >= 2, "no page is added"
    assert pdf_render.text_of(plain) == pdf_render.text_of(out)
    names = set()
    for p in b.pages:
        code = p.get_contents().get_data()
        assert b" Do" in code and code.index(b" Do") < code.index(b"Tj"), "the logo is behind the text"
        names |= {str(x.get_object().indirect_reference) for x in p["/Resources"]["/XObject"].values()}
    assert len(names) == 1, "one picture for the whole file"
    assert pdf_render.unembedded_fonts(out) == pdf_render.unembedded_fonts(plain)


def test_the_same_pdf_comes_out_twice(cfg, tmp_path):
    L = docbuild.labels("en")
    a, _ = pdf_render.render(_meta(), BLOCKS, cfg, L, tmp_path / "a.pdf")
    b, _ = pdf_render.render(_meta(), BLOCKS, cfg, L, tmp_path / "b.pdf")
    assert a.read_bytes() == b.read_bytes()


def test_a_template_has_no_logo_in_word_or_pdf(cfg, tmp_path):
    L = docbuild.labels("en")
    d = docx_render.render(_meta("template"), BLOCKS[:3], cfg, L, tmp_path / "t.docx")
    p, _ = pdf_render.render(_meta("template"), BLOCKS[:3], cfg, L, tmp_path / "t.pdf")
    with zipfile.ZipFile(d) as z:
        assert not [n for n in z.namelist() if n.startswith("word/media/")]
    assert b"/Subtype /Image" not in p.read_bytes()


SLIDES = [{"t": "slide", "layout": "bullets", "title": "Ask first", "bullets": ["Write to the department."], "notes": "n"},
          {"t": "slide", "layout": "summary", "title": "Done", "text": "You asked.", "notes": "n"}]


def _deck(cfg, path):
    pptx_render.render(_meta("slides"), SLIDES, cfg, docbuild.labels("en"), path)
    from pptx import Presentation

    return Presentation(str(path))


def test_the_logo_is_on_the_slide_master_behind_every_slide(cfg, tmp_path):
    prs = _deck(cfg, tmp_path / "d.pptx")
    pics = [s for s in prs.slide_master.shapes if s.shape_type == 13]
    assert len(pics) == 1 and pics[0].width / pics[0].height == pytest.approx(881 / 301, rel=0.001)
    assert prs.slide_master.shapes._spTree.index(pics[0]._element) == 2, "behind everything else"
    assert pics[0].left > prs.slide_width / 2 and pics[0].top > prs.slide_height / 2, "lower right"
    assert not [s for slide in prs.slides for s in slide.shapes if s.shape_type == 13], "nothing to move by accident"
    assert len({s.shape_id for s in prs.slide_master.shapes}) == len(list(prs.slide_master.shapes)), "ids stay unique"
    assert not [s for s in _deck(config.DEFAULTS, tmp_path / "e.pptx").slide_master.shapes if s.shape_type == 13]


# ---------------------------------------------------------------- video pages and cards

def _scene(layout, kind="slide", position=None, **kw):
    return {"id": "SC1", "layout": layout, "visual": {"kind": kind}, "narration": "Check it.",
            **({"avatar": {"position": position}} if position else {}), **kw}


def test_a_scene_can_move_the_logo_or_go_without_it(cfg):
    assert wm.corner_of(cfg, _scene(3)) == "top-right"
    assert wm.corner_of(cfg, _scene(3, logo="top-left")) == "top-left"
    assert wm.corner_of(cfg, _scene(3, logo="none")) is None


def test_the_logo_takes_room_only_where_it_is(cfg):
    beside = _scene(2, position="right")                       # the presenter is under the logo, not the slide
    assert wm.room(cfg, beside, cp.free_region(beside, SIZE), SIZE) is None
    left = _scene(2, position="left")
    for sc in (left, _scene(3)):
        side, across, down = wm.room(cfg, sc, cp.free_region(sc, SIZE), SIZE)
        w, h = wm.plate_size(cfg, SIZE)
        assert side == "right" and w < across < w + 40 and h < down < h + 40
    assert wm.room(cfg, _scene(3, logo="none"), (0, 0, *SIZE), SIZE) is None


@pytest.mark.parametrize("corner", ["top-right", "top-left"])
def test_a_video_pages_heading_stays_out_of_the_logos_corner(cfg, tmp_path, corner):
    from pptx import Presentation

    title = "Ask the graduate coordinator about the fee before you apply to the school this autumn"
    sc = _scene(3, logo=corner)
    need = pages.Need("SC1", {**SLIDES[0], "title": title}, (0, 0, *SIZE), 0, wm.room(cfg, sc, (0, 0, *SIZE), SIZE)[:2])
    (page, group), = pages._groups([need], SIZE).items()
    sb = {"title": "T", "lesson_id": "L-09-09", "lesson_version": 1, "language": "en"}
    note = pages._lay_out(page, group, sb, cfg, SIZE, tmp_path / "p.pptx")["SC1"]
    assert note["problems"] == []
    prs = Presentation(str(tmp_path / "p.pptx"))
    t = prs.slides[0].shapes.title
    px = prs.slide_width / SIZE[0]
    w, h = wm.plate_size(cfg, SIZE)
    x, y = wm.place(SIZE, (w, h), corner)
    assert t.left / px >= x + w or (t.left + t.width) / px <= x, "the heading ran under the logo"
    assert not [s for s in prs.slide_master.shapes if s.shape_type == 13], "no pale logo as well: the video has its own"


def test_a_full_card_starts_below_the_logo(cfg, tmp_path):
    from PIL import ImageChops

    card = {"title": "Write to the department and ask about the graduate application fee waiver now.",
            "lines": ["Ask whether they waive the application fee for students from your own country."] * 5}
    down = wm.room(cfg, _scene(6, "card"), (0, 0, *SIZE), SIZE)[2]
    note = cp.card_png(card, cfg["brand"], SIZE, tmp_path / "c.png", (0, 0, *SIZE), 300, down)
    im = Image.open(tmp_path / "c.png").convert("RGB")
    top = ImageChops.difference(im, Image.new("RGB", SIZE, cfg["brand"]["background"])).getbbox()[1]
    assert note["problems"] == [] and top >= down


def test_the_overlay_follows_the_scenes(cfg, tmp_path):
    on, off, left = _scene(3), _scene(7, "recording", logo="none"), _scene(3, logo="top-left")
    whole, = wm.overlays(cfg, [(on, 0, 4), (on, 4, 9)], SIZE, tmp_path)
    assert whole["when"] == "" and whole["file"].is_file()
    part, = wm.overlays(cfg, [(on, 0, 4), (off, 4, 9), (on, 9, 12)], SIZE, tmp_path)
    assert part["when"] == "gte(t,0.000)*lt(t,4.000)+gte(t,9.000)*lt(t,12.000)"
    two = wm.overlays(cfg, [(on, 0, 4), (left, 4, 9)], SIZE, tmp_path)
    assert [m["x"] < 100 for m in two] == [True, False] and all(m["when"] for m in two)
    chain = wm.overlay_chain(two, "v0", 2, "v")
    assert chain[0].startswith("[v0][2:v]overlay=") and chain[1].endswith("[v]") and "[3:v]" in chain[1]
    assert wm.overlays(cfg, [(off, 0, 4)], SIZE, tmp_path) == []


def test_times_without_the_logo_are_read_and_checked():
    assert wm.spans(["74-82.5", " 3 - 4 "]) == [(3.0, 4.0), (74.0, 82.5)]
    for bad in ("82-74", "74", "a-b", "-3-4", "5-5"):
        with pytest.raises(wm.LogoError, match="seconds from-to"):
            wm.spans([bad])


def test_a_png_is_read_without_pillow(tmp_path):
    f = io.BytesIO()
    Image.new("LA", (700, 200)).save(f, "PNG")
    (tmp_path / "g.png").write_bytes(f.getvalue())
    assert wm.png_info(tmp_path / "g.png") == (700, 200, True)
    Image.new("L", (700, 200)).save(tmp_path / "h.png")
    assert wm.png_info(tmp_path / "h.png") == (700, 200, False)
