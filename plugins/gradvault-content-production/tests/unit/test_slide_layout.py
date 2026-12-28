"""Where on-screen text lands: cards and slides that share the frame with the
presenter, step diagrams, and examples too long for one slide.

Every test here is a fault seen in a review cut on 2026-12-25, when the
checks reported no problem. Nothing needs LibreOffice, FFmpeg or a
workspace: positions are read back from the PPTX or the picture."""
from __future__ import annotations

import pytest
from pptx import Presentation
from pptx.oxml.ns import qn

from gvlib import compose as cp
from gvlib import deckbuild, docbuild, pages, pptx_render
from gvlib.config import DEFAULTS

EMU = 914400
WIDE, TALL = (1280, 720), (720, 1280)
STEPS = [("Type your search", "Country, degree and course"), ("Open a result", "It will most likely show a list of schools"),
         ("Check it", "Is this what you put in?"), ("Copy the names", "Names only, into a sheet"),
         ("Search each school", "Go to its graduate section"), ("Record the requirements", "Tests, fees and documents"),
         ("Contact the department", "Ask what the page leaves out"), ("Choose your schools", "Keep the ones that fit"),
         ("Apply early", "Ahead of the deadline")]


def _sentence(n: int) -> str:
    return ("Write to the department and ask about the application fee waiver before you apply. " * 4)[:n].rstrip()


def _steps(n: int, detail: bool = True) -> dict:
    return {"id": "D1", "type": "process", "title": "From one search to a list of schools",
            "nodes": [{"id": f"n{i}", "label": f"{i + 1}. {a}", **({"detail": b} if detail else {})}
                      for i, (a, b) in enumerate(STEPS[:n])]}


def _scene(layout: int, kind: str = "card", position: str | None = None) -> dict:
    return {"id": "SC1", "layout": layout, "visual": {"kind": kind}, "narration": "Check it.",
            **({"avatar": {"position": position}} if position else {})}


def _deck(tmp_path, slides, lang="en"):
    meta = {"kind": "slides", "kind_label": "Slides", "title": "T", "language": lang, "audience": "a", "synthetic": True,
            "lesson_id": "L-09-09", "built_from": "Built from L-09-09 v1", "brand": "B", "footer": "B"}
    out = tmp_path / "deck.pptx"
    problems, _ = pptx_render.render(meta, [{"t": "slide", "notes": "n", **s} for s in slides], DEFAULTS,
                                     docbuild.labels("en"), out)
    return Presentation(str(out)), problems


def _page(tmp_path, scene, slide, size=WIDE):
    """One video page, laid out as pages.draw does: (presentation, its note, page tuple)."""
    region = cp.free_region(scene, size)
    need = pages.Need("SC1", slide, region, cp.caption_space(region, size, True))
    (page, group), = pages._groups([need], size).items()
    sb = {"title": "T", "lesson_id": "L-09-09", "lesson_version": 1, "language": "en", "synthetic": True}
    note = pages._lay_out(page, group, sb, DEFAULTS, size, tmp_path / "page.pptx")["SC1"]
    return Presentation(str(tmp_path / "page.pptx")), note, page[:3]


def _box(shape):
    return tuple(v / EMU for v in (shape.left, shape.top, shape.left + shape.width, shape.top + shape.height))


def _nodes(slide):
    return [s for s in slide.shapes if s.has_text_frame and s.text_frame.text[:2].rstrip(".").isdigit()]


def _overlap(a, b, gap=0.0):
    return a[0] < b[2] + gap and b[0] < a[2] + gap and a[1] < b[3] + gap and b[1] < a[3] + gap


def _path(connector):
    """The arrow's own segments (x1, y1, x2, y2), in inches."""
    if "bentConnector" not in connector._element.find(".//" + qn("a:prstGeom")).get("prst"):
        return [(connector.begin_x / EMU, connector.begin_y / EMU, connector.end_x / EMU, connector.end_y / EMU)]
    xfrm = connector._element.spPr.find(qn("a:xfrm"))
    assert xfrm.get("rot") == "5400000", "turned a quarter, so that it leaves its box downwards"
    x0, y0, x1, y1 = _box(connector)                       # before the turn: length down x distance across
    cx, cy, across, down = (x0 + x1) / 2, (y0 + y1) / 2, y1 - y0, x1 - x0
    left, right, top, bottom = cx - across / 2, cx + across / 2, cy - down / 2, cy + down / 2
    a, b = (left, right) if xfrm.get("flipV") == "1" else (right, left)
    return [(a, top, a, cy), (a, cy, b, cy), (b, cy, b, bottom)]


# ---------------------------------------------------------------- beside the presenter

@pytest.mark.parametrize("size", [WIDE, TALL], ids=["16:9", "9:16"])
@pytest.mark.parametrize("layout,position", [(2, "right"), (2, "left"), (2, "bottom"), (2, "top"), (4, "top-left"),
                                             (4, "top-right"), (4, "bottom-left"), (4, "bottom-right"), (7, "top-right")])
def test_the_free_part_of_the_frame_never_meets_the_presenter(size, layout, position):
    if layout == 2 and position not in (("right", "left") if size == WIDE else ("bottom", "top")):
        pytest.skip("not a position in this shape of frame")
    scene = _scene(layout, position=position)
    x, y, w, h = cp.avatar_box(scene, size)
    fx, fy, fw, fh = cp.free_region(scene, size)
    assert not _overlap((x, y, x + w, y + h), (fx, fy, fx + fw, fy + fh))
    assert 0 <= fx and 0 <= fy and fx + fw <= size[0] and fy + fh <= size[1]
    assert fw * fh > 0.45 * size[0] * size[1], "room enough to read"


@pytest.mark.parametrize("layout,position", [(2, "right"), (2, "left"), (4, "bottom-right"), (6, None)])
def test_a_long_card_stays_clear_of_the_presenter_and_the_captions(tmp_path, layout, position):
    from PIL import Image, ImageChops

    scene = _scene(layout, position=position)
    region = cp.free_region(scene, WIDE)
    note = cp.card_png({"eyebrow": "Do this today before you apply anywhere", "title": _sentence(80), "lines": [_sentence(90)] * 3}, DEFAULTS["brand"],
                       WIDE, tmp_path / "card.png", region, cp.caption_space(region, WIDE, True))
    assert note["problems"] == [] and note["smallest"] >= cp.MIN_TEXT * 720
    im = Image.open(tmp_path / "card.png").convert("RGB")
    x0, y0, x1, y1 = ImageChops.difference(im, Image.new("RGB", WIDE, DEFAULTS["brand"]["background"])).getbbox()
    assert region[0] <= x0 and x1 <= region[0] + region[2], "the card ran behind the presenter"
    assert y1 <= cp.caption_top(WIDE), "the captions covered the card's last lines"


@pytest.mark.parametrize("layout,position,beside", [
    (1, None, False), (3, None, False), (7, None, False), (4, "top-right", False), (7, "top-left", False),
    (2, "right", True), (2, "left", True), (4, "bottom-right", True), (4, "bottom-left", True), (7, "bottom-right", True)])
def test_captions_are_centred_beside_a_presenter_who_reaches_down_to_them(layout, position, beside):
    scene = _scene(layout, position=position)
    x, w = cp.caption_area(scene, WIDE)
    if beside:
        left, _, width, _ = cp.avatar_box(scene, WIDE)
        assert (x == 0 and w <= left) or (x >= left + width and x + w == WIDE[0]), "the captions ran onto the presenter"
        assert w > 0.6 * WIDE[0], "room for two lines"
    else:
        assert (x, w) == (0, WIDE[0]), "nothing is in the way, so they stay in the middle"
    assert cp.caption_area(scene, TALL) == (0, TALL[0])


def test_a_card_with_more_text_than_fits_is_reported_with_what_to_do(tmp_path):
    card = {"title": _sentence(80), "lines": [_sentence(90)] * 5}       # the longest card the format allows
    for layout, fits in ((6, True), (2, False)):
        scene = _scene(layout)
        region = cp.free_region(scene, WIDE)
        note = cp.card_png(card, DEFAULTS["brand"], WIDE, tmp_path / "c.png", region, cp.caption_space(region, WIDE, True))
        problems, _ = cp.text_notes(scene, note["problems"], note["smallest"], 720)
        assert (problems == []) == fits
    assert "SC1: the card has more text than fits; show it full screen" in problems[0]


def test_small_text_is_a_warning_and_the_advice_fits_the_layout():
    assert cp.text_notes(_scene(2), [], 24, 720) == ([], [])
    problems, warnings = cp.text_notes(_scene(2), [], 20, 720)
    assert problems == [] and "about 20 pixels high" in warnings[0] and "show it full screen" in warnings[0]
    _, warnings = cp.text_notes(_scene(3), [], 30, 1080)
    assert "about 20 pixels high on a 720p frame" in warnings[0] and "two scenes" in warnings[0]


@pytest.mark.parametrize("layout", [2, 3, 4])
def test_a_slide_in_a_video_is_laid_out_again_for_its_place(tmp_path, layout):
    slide = {"layout": "bullets", "title": "Who to ask when the website can't answer",
             "bullets": ["Your point person for the application", "Up-to-date answers on fees, tests and deadlines",
                         "They can refer you to someone else"]}
    scene = _scene(layout, "slide")
    prs, note, (w, h, _) = _page(tmp_path, scene, slide)
    region = cp.free_region(scene, WIDE)
    assert w / h == pytest.approx(region[2] / region[3], rel=0.01), "drawn for the shape of its place, so never shrunk"
    assert note["problems"] == [] and note["smallest"] >= cp.MIN_TEXT * 720
    texts = [s.text_frame.text for s in prs.slides[0].shapes if s.has_text_frame and s.text_frame.text]
    assert len(texts) == 2 and all(b in texts[1] for b in slide["bullets"]), "no footer and no page number"
    assert not prs.slides[0].has_notes_slide
    captions = (cp.caption_top(WIDE) - region[1]) / region[3] * h
    assert max(_box(s)[3] for s in prs.slides[0].shapes) <= captions + 0.01, "the captions' space is left empty"
    assert max(_box(s)[2] for s in prs.slides[0].shapes) <= w


def test_the_sources_and_every_other_slide_layout_have_a_video_page(tmp_path):
    lesson = {"id": "L-09-09", "title": "Searching for graduate schools", "language": "en", "audience": "applicants",
              "summary": _sentence(140), "objectives": [{"id": "LO-09-09-1", "text": _sentence(70)}],
              "key_concepts": [{"term": "Search", "definition": _sentence(80), "claims": []}], "sections": [],
              "examples": [], "common_mistakes": [{"mistake": _sentence(50), "fix": _sentence(60), "claims": []}],
              "recommendations": [{"text": _sentence(60), "claims": []}], "claims": [], "limitations": [], "version": 1,
              "diagrams": [_steps(4)]}
    _, slides = deckbuild.build_deck(lesson, DEFAULTS, docbuild.labels("en"), {})
    slides.append({"layout": "sources", "title": "Sources", "items": ["1. " + _sentence(80)] * 4})
    assert {s["layout"] for s in slides} == {"title", "bullets", "cards", "table", "diagram", "summary", "sources"}
    for s in slides:
        _, note, _ = _page(tmp_path, _scene(3, "slide"), {k: v for k, v in s.items() if k != "notes"})
        assert note["problems"] == [], s["title"]


def test_a_comparison_diagram_is_a_table_in_a_video(tmp_path):
    d = {"id": "D2", "type": "comparison", "title": "Three kinds of transcript", "columns": ["Transcript", "Who sends it"],
         "rows": [["Official", "Your school"], ["Unofficial", "You upload it"]], "nodes": []}
    lesson = {"diagrams": [d]}
    sb = {"scenes": [{**_scene(5), "visual": {"kind": "diagram", "diagram": "D2"}}]}
    need, = pages.needs(sb, lesson, [], WIDE)
    assert need.slide["layout"] == "table" and need.region == (0, 0, *WIDE) and need.clear == 720 - cp.caption_top(WIDE)
    prs, note, _ = _page(tmp_path, sb["scenes"][0], need.slide)
    assert note["problems"] == []
    table = next(s.table for s in prs.slides[0].shapes if s.has_table)
    assert [c.text for c in table.rows[1].cells] == ["Official", "Your school"]


def test_no_space_is_kept_for_captions_that_are_not_shown():
    sb = {"scenes": [{**_scene(5), "visual": {"kind": "diagram", "diagram": "D1"}}], "captions": {"burn": False}}
    need, = pages.needs(sb, {"diagrams": [_steps(3)]}, [], WIDE)
    assert need.clear == 0


# ---------------------------------------------------------------- step diagrams

@pytest.mark.parametrize("n", range(2, 10))
@pytest.mark.parametrize("where", ["deck", "full screen", "beside"])
def test_steps_are_readable_whole_words_and_no_arrow_crosses_a_box(tmp_path, n, where):
    from PIL import ImageFont

    from gvlib.pdf_render import ttf_path

    slide = {"layout": "diagram", "title": _steps(n)["title"], "diagram": _steps(n, detail=where != "beside")}
    if where == "deck":
        prs, problems = _deck(tmp_path, [slide])
    else:
        prs, note, _ = _page(tmp_path, _scene(5 if where == "full screen" else 2, "diagram"), slide)
        problems = note["problems"]
    if where == "beside" and n > 6:
        assert problems == [] or all("does not fit" in p or "wider than its box" in p for p in problems)
        if problems:
            return                                              # too much for half a frame: said, not hidden
    assert problems == []
    page = prs.slides[0]
    nodes = _nodes(page)
    boxes = [_box(s) for s in nodes]
    assert len(nodes) == n
    assert not any(_overlap(a, b, 0.2) for i, a in enumerate(boxes) for b in boxes[i + 1:])
    assert all(b[0] >= 0.55 and b[2] <= prs.slide_width / EMU - 0.55 for b in boxes), "inside the margins"
    ttf = ttf_path(DEFAULTS["brand"]["body_font"], True) or ttf_path("Arial", True)
    for shape, box in zip(nodes, boxes):
        runs = [r for p in shape.text_frame.paragraphs for r in p.runs]
        label = runs[0].font.size.pt
        assert label >= (18 if where == "deck" else 16), "readable"
        if ttf:                                                 # measured here, not with the renderer's own function
            face = ImageFont.truetype(ttf, 100)
            widest = max(face.getlength(w) for w in runs[0].text.split()) / 100 * label / 72
            assert widest <= box[2] - box[0] - 0.2, f"a word of {runs[0].text!r} was split"
    # rows read left to right, then down; each arrow joins two neighbours and touches no other box
    order = sorted(range(n), key=lambda i: (round(boxes[i][1], 2), boxes[i][0]))
    assert order == list(range(n))
    arrows = [s for s in page.shapes if s._element.tag.endswith("cxnSp")]
    assert len(arrows) == n - 1
    for i, arrow in enumerate(arrows):
        for x1, y1, x2, y2 in _path(arrow):
            seg = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
            for j, b in enumerate(boxes):
                inside = (b[0] + 0.02, b[1] + 0.02, b[2] - 0.02, b[3] - 0.02)
                assert not _overlap(seg, inside), f"arrow {i + 1} runs through box {j + 1}"
        (x1, y1, *_), (*_, x2, y2) = _path(arrow)[0], _path(arrow)[-1]
        a, b = boxes[i], boxes[i + 1]
        assert min(abs(x1 - a[2]), abs(y1 - a[3])) < 0.02 and min(abs(x2 - b[0]), abs(y2 - b[1])) < 0.02


def test_steps_read_from_the_right_in_a_right_to_left_language(tmp_path):
    prs, problems = _deck(tmp_path, [{"layout": "diagram", "title": "x", "diagram": _steps(7)}], lang="ar")
    page = prs.slides[0]
    boxes = [_box(s) for s in _nodes(page)]
    assert problems == [] and len({round(b[1], 2) for b in boxes}) == 2, "two rows"
    assert sorted(range(7), key=lambda i: (round(boxes[i][1], 2), -boxes[i][0])) == list(range(7))
    turn = next(s for s in page.shapes if s._element.tag.endswith("cxnSp") and len(_path(s)) == 3)
    k = next(i for i in range(6) if boxes[i + 1][1] > boxes[i][1] + 0.1)
    (x1, y1, *_), (*_, x2, y2) = _path(turn)[0], _path(turn)[-1]
    assert abs(y1 - boxes[k][3]) < 0.02 and abs(y2 - boxes[k + 1][1]) < 0.02
    assert boxes[k][0] < x1 < boxes[k][2] and boxes[k + 1][0] < x2 < boxes[k + 1][2], "from the last box to the first"
    assert boxes[k][3] < _path(turn)[1][1] < boxes[k + 1][1], "across between the rows"


def test_steps_use_the_space_instead_of_a_thin_strip(tmp_path):
    """Five steps were once a strip across the middle (or a narrow column)
    with text about 18 pixels high."""
    slide = {"layout": "diagram", "title": "Five steps", "diagram": _steps(5)}
    prs, problems = _deck(tmp_path, [slide])
    page, note, (_, h, reserve) = _page(tmp_path, _scene(5, "diagram"), slide)
    assert problems == [] and note["problems"] == []
    for deck, least, tall in ((prs, 20, 1.5), (page, 24, 0.6 * (h * (1 - reserve) - 1.5))):
        nodes = _nodes(deck.slides[0])
        boxes = [_box(s) for s in nodes]
        assert nodes[0].text_frame.paragraphs[0].runs[0].font.size.pt >= least
        assert max(b[3] for b in boxes) - min(b[1] for b in boxes) > tall
        assert max(b[2] for b in boxes) - min(b[0] for b in boxes) > 0.85 * deck.slide_width / EMU


def test_a_word_wider_than_its_box_is_reported_not_split_in_silence(tmp_path):
    d = _steps(8)
    d["nodes"][3]["label"] = "Counterrevolutionaryschoolname"
    prs, problems = _deck(tmp_path, [{"layout": "diagram", "title": "x", "diagram": d}])
    wide = next(s for s in prs.slides[0].shapes if s.has_text_frame and s.text_frame.text.startswith("Counter"))
    assert problems == [] and _box(wide)[2] - _box(wide)[0] > 3.5, "a full slide makes its boxes wide enough"
    _, note, _ = _page(tmp_path, _scene(2, "diagram"), {"layout": "diagram", "title": "x", "diagram": d})
    assert any("wider than its box" in p for p in note["problems"]), note
    table = {"layout": "table", "title": "x", "columns": ["A", "B", "C", "D", "E"],
             "rows": [["Counterrevolutionaryschools"] * 5]}
    _, note, _ = _page(tmp_path, _scene(2, "slide"), table)
    assert any("is wider than its column" in p for p in note["problems"]), note


@pytest.mark.parametrize("kind,n", [("cycle", 3), ("cycle", 4), ("cycle", 5), ("cycle", 6), ("hierarchy", 5)])
@pytest.mark.parametrize("layout", [2, 5])
def test_cycles_and_trees_have_no_boxes_on_top_of_each_other(tmp_path, kind, n, layout):
    d = {**_steps(n, detail=False), "type": kind}
    if kind == "hierarchy":
        for i, x in enumerate(d["nodes"][1:], 1):
            x["parent"] = "n0" if i < 3 else "n1"
    prs, note, _ = _page(tmp_path, _scene(layout, "diagram"), {"layout": "diagram", "title": "x", "diagram": d})
    boxes = [_box(s) for s in _nodes(prs.slides[0])]
    assert len(boxes) == n and not any(_overlap(a, b) for i, a in enumerate(boxes) for b in boxes[i + 1:])
    assert not any("too many" in p for p in note["problems"])


def test_a_circle_with_too_many_steps_is_reported(tmp_path):
    nodes = [{"id": f"n{i}", "label": f"{i + 1}. Step"} for i in range(12)]
    d = {"id": "D1", "type": "cycle", "title": "Round and round", "nodes": nodes}
    prs, note, _ = _page(tmp_path, _scene(2, "diagram"), {"layout": "diagram", "title": "x", "diagram": d})
    boxes = [_box(s) for s in _nodes(prs.slides[0])]
    assert any(_overlap(a, b) for i, a in enumerate(boxes) for b in boxes[i + 1:])
    assert any("12 steps are too many for a circle this size" in p for p in note["problems"]), note


# ---------------------------------------------------------------- cards and examples in the deck

def _lesson(examples):
    return {"id": "L-09-09", "title": "t", "language": "en", "audience": "a", "summary": "s" * 30, "objectives": [],
            "key_concepts": [], "sections": [], "examples": examples, "common_mistakes": [], "recommendations": [],
            "claims": [], "limitations": [], "version": 1}


def test_a_long_example_continues_on_more_slides_and_loses_nothing(tmp_path):
    email = [f"Paragraph {i}. " + _sentence(170) for i in range(1, 12)]
    examples = [{"title": "A first line", "body": [_sentence(90)], "claims": []},
                {"title": "A second line", "body": [_sentence(80)], "claims": []},
                {"title": "A complete email", "body": email, "claims": []}]
    _, slides = deckbuild.build_deck(_lesson(examples), DEFAULTS, docbuild.labels("en"), {})
    shown = [s for s in slides if s["layout"] == "cards"]
    assert [c["title"] for c in shown[0]["cards"]] == ["A first line", "A second line"], "two short ones share a slide"
    parts = [s["cards"][0] for s in shown[1:]]
    assert len(parts) > 1 and all(len(s["cards"]) == 1 for s in shown[1:])
    assert [p["title"] for p in parts] == [f"A complete email ({i}/{len(parts)})" for i in range(1, len(parts) + 1)]
    assert [x for p in parts for x in p["body"]] == email, "every paragraph once, whole and in order"
    assert [s["title"] for s in shown] == [f"Examples ({i}/{len(shown)})" for i in range(1, len(shown) + 1)]
    _, problems = _deck(tmp_path, shown)
    assert problems == []
    for s in shown:                                            # and each one is readable full screen in a video
        _, note, _ = _page(tmp_path, _scene(3, "slide"), {k: v for k, v in s.items() if k != "notes"})
        assert note["problems"] == [] and note["smallest"] >= cp.MIN_TEXT * 720


@pytest.mark.parametrize("why, body, slides", [
    ("a whole list is worth one more slide", ["a a a a a", "1. b", "2. b", "3. b", "c c c c c"], [1, 3, 1]),
    ("a closing keeps the name under it", ["a a a a", "Yours,", "[Name]", "b b b b b"], [3, 1]),
    ("no slide is left with one short line", ["a a a", "b b b", "c c c", "d"], [2, 2]),
    ("no more slides than needed", ["a a a a", "b b b b", "c c c c", "d d d d"], [2, 2]),
    ("one too long for any slide is shown on its own", ["a", "b " * 12, "c"], [1, 1, 1]),
    ("bullets are a list too", ["a a a a a", "- b", "\u2022 b", "- b", "c c c c c"], [1, 3, 1]),
    ("a year is not a list item", ["a a a a", "2027 b", "2028 b", "c c c c"], [2, 2]),
    ("nothing to split", [], [0]),
])
def test_how_an_example_is_split(why, body, slides):
    """Here a paragraph is as tall as it has words, and a slide holds nine."""
    def height(paras):
        n = sum(len(x.split()) for x in paras)
        return float(n) if n <= 9 else None

    parts = deckbuild._split(body, height)
    assert [x for p in parts for x in p] == body
    assert [len(p) for p in parts] == slides, why


def _example_slides(body):
    """An example's paragraphs as the deck splits them, and its slides."""
    _, slides = deckbuild.build_deck(_lesson([{"title": "A complete email", "body": body, "claims": []}]), DEFAULTS,
                                     docbuild.labels("en"), {})
    shown = [s for s in slides if s["layout"] == "cards"]
    return [s["cards"][0]["body"] for s in shown], shown


@pytest.mark.parametrize("opening", range(80, 321, 60))
@pytest.mark.parametrize("ending", range(80, 321, 60))
def test_a_split_email_keeps_its_questions_and_its_closing_on_one_slide(tmp_path, opening, ending):
    """Once each slide was filled in turn: one held only "[Your name]", and
    question 3 came a slide after questions 1 and 2."""
    greeting, closing, name = "Dear Professor [surname],", "Best regards,", "[Your name]"
    questions = [f"{i}. " + _sentence(70) for i in (1, 2, 3)]
    first = "Who I am. " + _sentence(opening)
    email = ["Subject: a question about your recent paper", greeting, first, *questions, "My plan. " + _sentence(230),
             "My research. " + _sentence(ending), "Thank you for your time and consideration.", closing, name]
    parts, shown = _example_slides(email)
    assert len(parts) > 1 and [x for p in parts for x in p] == email, "every paragraph once, whole and in order"
    on = [next(i for i, p in enumerate(parts) if x in p) for x in (*questions, closing, name, greeting, first)]
    assert on[0] == on[1] == on[2], "the questions"
    assert on[3] == on[4], "the closing and the name"
    assert on[5] == on[6], "the greeting and the first paragraph"
    assert _deck(tmp_path, shown)[1] == []


def test_a_list_too_long_for_one_slide_is_parted_as_little_as_possible(tmp_path):
    items = [f"{i}. " + _sentence(150) for i in range(1, 10)]
    parts, shown = _example_slides(["Before you write, answer these:", *items, "Then write."])
    assert [x for p in parts for x in p if x in items] == items and _deck(tmp_path, shown)[1] == []
    holding = [p for p in parts if any(x in items for x in p)]
    most = max(n for n in range(1, 10) if len(_example_slides(items[:n])[0]) == 1)      # as many as one slide holds
    assert 1 < len(holding) == -(-len(items) // most)


def test_a_last_line_is_not_left_alone_on_a_slide():
    """Three paragraphs fill a slide, and a short one follows them."""
    note = "Notice what is not there."
    tried = [[_sentence(n)] * 3 for n in range(120, 330, 10)]
    full = next(b for b in tried if len(_example_slides(b)[0]) == 1 and len(_example_slides(b + [note])[0]) == 2)
    assert _example_slides(full + [note])[0] == [full[:2], [full[2], note]]


def test_the_room_the_deck_plans_for_a_video_is_the_room_a_video_has():
    region = cp.free_region(_scene(3), WIDE)
    page = pages._groups([pages.Need("SC1", {}, region, cp.caption_space(region, WIDE, True))], WIDE)
    (w, h, reserve, _), = page
    r = pptx_render.DeckRenderer({"title": "T", "language": "en"}, DEFAULTS, {}, page=(w, h), reserve=reserve)
    room = r.base - 2.6 + r.up
    assert deckbuild.VIDEO_CARDS[0] == pytest.approx(w, abs=0.01)
    assert room - 0.1 <= deckbuild.VIDEO_CARDS[1] <= room


@pytest.mark.parametrize("count", [1, 2, 3])
def test_cards_that_fit_are_not_reported_and_cards_that_do_not_are(tmp_path, count):
    """The height was once measured with one margin and drawn with another,
    so cards that fitted were reported as overflowing."""
    reported = []
    for n in range(120, 1660, 110):
        cards = [{"title": "A title", "body": [(_sentence(300) + " ") * 6]} for _ in range(count)]
        for c in cards:
            c["body"] = [c["body"][0][:n].rstrip()]
        fits = pptx_render.card_layout(pptx_render._card_paras(cards), 13.333, 7.5 - 2.6)[1]
        _, problems = _deck(tmp_path, [{"layout": "cards", "title": "x", "cards": cards}])
        assert not (fits and problems), (n, problems)
        reported.append(bool(problems))
    assert reported == sorted(reported) and {True, False} == set(reported), "longer text never fits better"
