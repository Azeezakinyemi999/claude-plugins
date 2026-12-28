"""Slides: editable decks with native diagrams, speaker notes and fit checks."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest
from conftest import run_gv
from pptx import Presentation
from pptx.oxml.ns import qn

from gvlib import deckbuild, docbuild, pptx_render
from gvlib.config import DEFAULTS, deep_merge
from gvlib.env import soffice_path

needs_office = pytest.mark.skipif(not soffice_path(), reason="LibreOffice is needed")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    base = tmp_path_factory.mktemp("slides")
    old = os.environ.get("GRADVAULT_CONFIG_HOME")
    os.environ["GRADVAULT_CONFIG_HOME"] = str(base / "_cfg")
    try:
        run_gv("demo", base / "ws", "--stage", "lesson", "--no-activate", check=True)
        run_gv("-w", base / "ws", "slides", "build", "L-01-01", check=True)
    finally:
        if old is not None:
            os.environ["GRADVAULT_CONFIG_HOME"] = old
    return base / "ws"


@pytest.fixture
def ws(built, tmp_path):
    dst = tmp_path / "ws"
    shutil.copytree(built, dst, symlinks=True)
    return dst


DECK = "deliverables/L-01-01/en/L-01-01-slides-v1.pptx"


def test_deck_is_built_checked_and_recorded(built):
    rec = json.loads((built / ".gradvault/manifest.json").read_text())["deliverables"]["D-L-01-01-slides-en-pptx"]
    assert rec["qa"]["automated"] == "pass" and rec["family"] == "slides" and rec["pages"] == 11
    prs = Presentation(str(built / DECK))
    titles = [s.shapes.title.text for s in prs.slides]
    assert titles[0] == "What a statement of purpose is for", "a real title placeholder, for outline view"
    assert titles[1:4] == ["What you will learn", "Key concepts", "What the statement is for"]
    assert titles[-2:] == ["Summary", "Sources"]


def test_slide_points_on_slide_and_full_wording_in_the_notes(built):
    prs = Presentation(str(built / DECK))
    s = next(s for s in prs.slides if s.shapes.title.text == "What the statement is for")
    on_slide = " ".join(sh.text_frame.text for sh in s.shapes if sh.has_text_frame)
    assert "Why this program?" in on_slide and "Committees use it to judge fit" not in on_slide
    notes = s.notes_slide.notes_text_frame.text
    assert "Committees use it to judge fit: how your goals line up with what the program does well." in notes
    assert "sop-notes.md, line" in notes, "notes name the sources"
    assert all(sl.has_notes_slide and sl.notes_slide.notes_text_frame.text.strip() for sl in prs.slides)


def test_nothing_unverified_anywhere_including_notes(built):
    assert "December 1, 2021" not in pptx_render.text_of(built / DECK, notes=True)


def test_diagram_is_native_shapes_joined_by_arrows(built):
    prs = Presentation(str(built / DECK))
    s = next(s for s in prs.slides if s.shapes.title.text == "Four-part structure")
    connectors = [sh for sh in s.shapes if sh._element.tag.endswith("cxnSp")]
    assert len(connectors) == 3
    for c in connectors:
        assert c._element.find(".//" + qn("a:tailEnd")) is not None
    labels = " ".join(sh.text_frame.text for sh in s.shapes if sh.has_text_frame)
    assert all(w in labels for w in ("Opening", "Fit", "Evidence", "Close"))


def test_summary_points_to_the_next_lesson(built):
    prs = Presentation(str(built / DECK))
    s = next(s for s in prs.slides if s.shapes.title.text == "Summary")
    assert "Next: L-01-02 Avoiding common statement mistakes" in " ".join(
        sh.text_frame.text for sh in s.shapes if sh.has_text_frame)


def test_without_slide_points_long_lines_are_warned_not_cut(ws):
    r = run_gv("-w", ws, "slides", "build", "L-01-02", "--json", check=True)
    res = json.loads(r.stdout)[0]
    assert res["qa"] == "pass"
    assert any("add sections[].slide_points" in w for w in res["warnings"])
    text = pptx_render.text_of(ws / res["path"], notes=False)
    assert "Instead of general praise, name two or three faculty and say how their work connects." in text


def test_unchanged_deck_is_skipped_and_outdated_after_reapproval(ws, tmp_path):
    from gvlib import demo
    from gvlib.manifest import Workspace

    r = json.loads(run_gv("-w", ws, "slides", "build", "L-01-01", "--json", check=True).stdout)
    assert r[0]["action"] == "skip"
    data = demo.master_lesson(Workspace(ws))
    data["sections"][0]["slide_points"] = ["Why you?", "Why this program?", "Why now?"]
    p = tmp_path / "v2.json"
    p.write_text(json.dumps(data))
    run_gv("-w", ws, "lesson", "save", p, "--note", "fewer points", check=True)
    run_gv("-w", ws, "lesson", "approve", "L-01-01", "--version", "2", "--note", "synthetic yes", check=True)
    stale = json.loads(run_gv("-w", ws, "deliverables", "stale", "--json").stdout)
    assert [x["id"] for x in stale] == ["D-L-01-01-slides-en-pptx"]
    r = json.loads(run_gv("-w", ws, "slides", "build", "L-01-01", "--json", check=True).stdout)
    assert r[0]["path"].endswith("slides-v2.pptx")


# ---------------------------------------------------------------- renderer units

def _meta(**kw):
    return {"kind": "slides", "kind_label": "Slides", "title": "T", "language": "en", "audience": "a",
            "synthetic": True, "lesson_id": "L-09-09", "built_from": "Built from L-09-09 v1", "brand": "B",
            "footer": "B", **kw}


def _render(tmp_path, slides, cfg=None):
    cfg = cfg or DEFAULTS
    out = tmp_path / "d.pptx"
    problems, warnings = pptx_render.render(_meta(), slides, cfg, docbuild.labels("en"), out)
    return out, problems, warnings


@pytest.mark.parametrize("kind,edges", [("process", 7), ("cycle", 5), ("hierarchy", 4)])
def test_every_diagram_type_draws(tmp_path, kind, edges):
    nodes = [{"id": f"n{i}", "label": f"Step {i}", "detail": "detail text"} for i in range(5)]
    if kind == "process":
        nodes = [{"id": f"n{i}", "label": f"Step {i}"} for i in range(8)]  # two rows
    if kind == "hierarchy":
        for i, n in enumerate(nodes[1:], 1):
            n["parent"] = "n0" if i < 3 else "n1"
    d = {"id": "D1", "type": kind, "title": "Diagram", "nodes": nodes}
    out, problems, _ = _render(tmp_path, [{"t": "slide", "layout": "diagram", "title": "Diagram", "diagram": d,
                                           "notes": "n"}])
    assert problems == []
    s = Presentation(str(out)).slides[0]
    assert sum(1 for sh in s.shapes if sh._element.tag.endswith("cxnSp")) == edges


def test_overflow_is_a_failure_never_a_cut(tmp_path):
    huge = ["word " * 120] * 6
    out, problems, _ = _render(tmp_path, [{"t": "slide", "layout": "bullets", "title": "Too much", "bullets": huge,
                                           "notes": "n"}])
    assert any("does not fit" in p for p in problems)
    assert ("word " * 120).strip() in pptx_render.text_of(out, notes=False)


def test_missing_notes_are_reported_and_4_3_works(tmp_path):
    cfg = deep_merge(DEFAULTS, {"slides": {"aspect": "4:3"}})
    out, problems, _ = _render(tmp_path, [{"t": "slide", "layout": "bullets", "title": "x", "bullets": ["a"]}], cfg)
    assert any("no speaker notes" in p for p in problems)
    prs = Presentation(str(out))
    assert round(prs.slide_width / 914400, 2) == 10.0


def test_long_bullet_lists_continue_on_another_slide():
    lesson = {"id": "L-09-09", "title": "t", "language": "en", "audience": "a", "summary": "s" * 30,
              "objectives": [{"id": f"LO-09-09-{i}", "text": f"objective {i}"} for i in range(1, 8)],
              "key_concepts": [], "sections": [], "examples": [], "common_mistakes": [], "recommendations": [],
              "claims": [], "limitations": [], "version": 1}
    _, slides = deckbuild.build_deck(lesson, DEFAULTS, docbuild.labels("en"), {})
    obj = [s for s in slides if s["title"].startswith("What you will learn")]
    assert [s["title"] for s in obj] == ["What you will learn (1/2)", "What you will learn (2/2)"]
    assert sum(len(s["bullets"]) for s in obj) == 7


def test_slides_are_checked_without_their_notes_and_the_notes_on_their_own(built, tmp_path):
    """The reviewer's case: visible slide text deleted while the notes still
    carry the same words. Read with the notes, it passed."""
    from gvlib import docqa, documents, slides as sl
    from gvlib.config import load
    from gvlib.manifest import Workspace

    w = Workspace(built)
    cfg = load(built / "gradvault.toml")
    lesson, _ = documents.ready_lesson(w, "L-01-01")
    meta, S = deckbuild.build_deck(lesson, cfg, docbuild.labels("en"), w.load()["sources"], None)
    blocks = deckbuild.qa_blocks(S)
    assert docqa.check(pptx_render.text_of(built / DECK, notes=False), meta, blocks, [lesson]) == []
    assert sl.notes_problems(built / DECK, S, cfg) == []
    prs = Presentation(str(built / DECK))
    cut = 0
    for slide in prs.slides:
        for shape in list(slide.shapes):
            if shape.has_text_frame and shape != slide.shapes.title and "two pages" in shape.text_frame.text:
                shape._element.getparent().remove(shape._element)
                cut += 1
    prs.slides[2].notes_slide.notes_text_frame.text = "Notes replaced by hand."
    out = tmp_path / "cut.pptx"
    prs.save(str(out))
    assert cut
    assert docqa.check(pptx_render.text_of(out, notes=True), meta, blocks, [lesson]) == [], "notes hid the cut"
    assert any("did not make it" in p for p in docqa.check(pptx_render.text_of(out, notes=False), meta, blocks,
                                                            [lesson]))
    assert any("slide(s) 3" in p for p in sl.notes_problems(out, S, cfg))


def test_wide_characters_count_as_wide_in_the_fit_check(tmp_path):
    """A Chinese character is about 1 em wide, twice the average Latin
    letter: the same number of characters needs about twice the lines."""
    zh = "请写出两到三位教授的名字，他们已发表的研究工作与您的研究问题直接相关，并说明具体的联系方式和原因。" * 4
    latin = "x" * len(zh)
    tall = pptx_render.estimate_height([(zh, 20, False, None, False)], 6, 20)
    assert tall > 1.8 * pptx_render.estimate_height([(latin, 20, False, None, False)], 6, 20)

    def deck(text):
        return [{"t": "slide", "layout": "bullets", "title": "Points", "bullets": [text] * 6, "notes": "n"},
                {"t": "slide", "layout": "table", "title": "Table", "columns": ["A", "B"], "widths": [0.45, 0.55],
                 "rows": [[text[:150], text[:150]]] * 4, "notes": "n"}]

    _, problems, _ = _render(tmp_path, deck(zh))
    assert any("'Points'" in p and "does not fit" in p for p in problems), problems
    assert any("'Table'" in p and "table does not fit" in p for p in problems), problems
    _, problems, _ = _render(tmp_path, deck(latin))
    assert problems == [], "the same number of Latin letters fits"


def test_a_table_of_many_short_rows_is_measured_at_its_row_heights(tmp_path):
    rows = [[f"Row {i}", "short"] for i in range(10)]
    out, problems, _ = _render(tmp_path, [{"t": "slide", "layout": "table", "title": "Many rows",
                                           "columns": ["A", "B"], "rows": rows, "notes": "n"}])
    assert any("table does not fit" in p for p in problems), problems
    out, problems, _ = _render(tmp_path, [{"t": "slide", "layout": "table", "title": "Few rows",
                                           "columns": ["A", "B"], "rows": rows[:6], "notes": "n"}])
    assert problems == []


@needs_office
@pytest.mark.office
def test_pdf_of_the_deck_via_libreoffice(ws):
    r = json.loads(run_gv("-w", ws, "slides", "build", "L-01-01", "--formats", "pdf", "--json", check=True).stdout)
    assert r[0]["engine"] == "libreoffice" and r[0]["pages"] == 11 and r[0]["qa"] == "pass"
