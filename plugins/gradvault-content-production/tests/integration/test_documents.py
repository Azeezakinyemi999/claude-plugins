"""Documents: approved lesson -> DOCX and PDF, with checks, records and staleness."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import advance, run_gv

from gvlib import deliverables as dl
from gvlib import lesson, demo, diagrams, docbuild, docqa, docx_render, pdf_render
from gvlib.env import soffice_path
from gvlib.manifest import Workspace

UNVERIFIED = "December 1, 2021"
needs_office = pytest.mark.skipif(not (soffice_path() and shutil.which("pdftoppm")),
                                  reason="LibreOffice and poppler are needed")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    base = tmp_path_factory.mktemp("docs")
    old = os.environ.get("GRADVAULT_CONFIG_HOME")
    os.environ["GRADVAULT_CONFIG_HOME"] = str(base / "_cfg")
    try:
        run_gv("demo", base / "ws", "--stage", "lesson", "--no-activate", check=True)
    finally:
        if old is not None:
            os.environ["GRADVAULT_CONFIG_HOME"] = old
    return base / "ws"


@pytest.fixture
def ws(built, tmp_path):
    dst = tmp_path / "ws"
    shutil.copytree(built, dst, symlinks=True)
    return dst


def _build(ws, *args, check=True):
    return run_gv("-w", ws, "docs", "build", *args, "--json", check=check)


def _res(r):
    return json.loads(r.stdout)


def _m(ws):
    return Workspace(ws).load()


# ---------------------------------------------------------------- building

def test_builds_every_kind_in_both_formats_and_checks_the_written_files(ws):
    res = _res(_build(ws, "L-01-01"))
    built = [r for r in res if r["action"] == "built"]
    assert {(r["kind"], r["format"]) for r in built} == {(k, f) for k in docbuild.LESSON_KINDS for f in ("docx", "pdf")}
    assert all(r["qa"] == "pass" and not r["problems"] for r in built)
    for r in built:
        p = ws / r["path"]
        assert p.stat().st_size > 2000
        text = docx_render.text_of(p) if p.suffix == ".docx" else pdf_render.text_of(p)
        assert "SYNTHETIC TEST MATERIAL" in text
        assert "Built from L-01-01 v1" in " ".join(text.split())
        assert UNVERIFIED not in text, "unverified claims never reach a deliverable"
    m = _m(ws)
    rec = m["deliverables"]["D-L-01-01-guide-en-pdf"]
    approved, _ = lesson.load_version(Workspace(ws), "L-01-01", 1, approved_only=True)
    assert rec["lessons"] == [{"id": "L-01-01", "version": 1,
                               "sha256": lesson.content_sha(approved), "language": "en"}]
    assert rec["engine"] == "reportlab" and rec["pages"] >= 1 and rec["qa"]["automated"] == "pass"
    assert rec["path"] == "deliverables/L-01-01/en/L-01-01-guide-v1.pdf"


def test_guide_pdf_embeds_its_fonts_when_truetype_is_installed(ws):
    _build(ws, "L-01-01", "--kinds", "guide", "--formats", "pdf")
    names, fam, _ = pdf_render.resolve_font("Helvetica")
    if fam is None:
        pytest.skip("no TrueType sans font installed")
    from pypdf import PdfReader

    fonts = set()
    for page in PdfReader(str(ws / "deliverables/L-01-01/en/L-01-01-guide-v1.pdf")).pages:
        for f in page["/Resources"]["/Font"].values():
            f = f.get_object()
            if f.get("/FontDescriptor") and "/FontFile2" in f["/FontDescriptor"].get_object():
                fonts.add(str(f["/BaseFont"]))
    assert any("Bold" in f for f in fonts) and len(fonts) >= 2


def test_guide_carries_the_sources_appendix_with_verbatim_quotes(ws):
    _build(ws, "L-01-01", "--kinds", "guide", "--formats", "docx")
    text = docx_render.text_of(ws / "deliverables/L-01-01/en/L-01-01-guide-v1.docx")
    assert "sop-notes.md, line" in text
    assert "\u201cKeep the statement to about two pages unless the program says otherwise.\u201d" in text


def test_unchanged_inputs_are_skipped_and_force_rebuilds(ws):
    _build(ws, "L-01-01", "--kinds", "checklist")
    again = _res(_build(ws, "L-01-01", "--kinds", "checklist"))
    assert {r["action"] for r in again} == {"skip"}
    forced = _res(_build(ws, "L-01-01", "--kinds", "checklist", "--force"))
    assert {r["action"] for r in forced} == {"built"}
    rec = _m(ws)["deliverables"]["D-L-01-01-checklist-en-docx"]
    assert len(rec["history"]) == 1


def test_dry_run_writes_nothing(ws):
    res = _res(_build(ws, "L-01-01", "--dry-run"))
    assert {r["action"] for r in res} == {"would-build"}
    assert not (ws / "deliverables" / "L-01-01" / "en").exists()
    assert _m(ws)["deliverables"] == {}


def test_a_hand_edited_file_is_never_overwritten_silently(ws):
    _build(ws, "L-01-01", "--kinds", "faq", "--formats", "docx")
    p = ws / "deliverables/L-01-01/en/L-01-01-faq-v1.docx"
    p.write_bytes(p.read_bytes() + b"\0edit")
    st, why = dl.state(Workspace(ws), _m(ws)["deliverables"]["D-L-01-01-faq-en-docx"])
    assert st == "modified"
    r = _build(ws, "L-01-01", "--kinds", "faq", "--formats", "docx", check=False)
    assert r.returncode == 1 and _res(r)[0]["action"] == "refuse"
    forced = _res(_build(ws, "L-01-01", "--kinds", "faq", "--formats", "docx", "--force"))
    kept = ws / forced[0]["kept_edited_copy"]
    assert kept.exists() and kept.read_bytes().endswith(b"\0edit")


def test_kinds_that_do_not_apply_are_reported_not_faked(ws):
    res = _res(_build(ws, "L-01-02"))
    faq = [r for r in res if r["kind"] == "faq"]
    assert faq and faq[0]["action"] == "not-applicable"
    asked = _build(ws, "L-01-02", "--kinds", "faq", check=False)
    assert asked.returncode == 1, "asking for a kind that cannot be built is an error"
    tpl = docx_render.text_of(ws / "deliverables/L-01-02/en/L-01-02-template-v1.docx")
    assert "Three mistakes to look for" in tpl, "without a diagram the template follows the sections"


def test_handbook_has_approved_lessons_only_and_one_numbered_source_list(ws):
    res = _res(run_gv("-w", ws, "docs", "build", "--module", "M-01", "--json", check=True))
    assert {r["action"] for r in res} == {"built"} and all(r["qa"] == "pass" for r in res)
    rec = _m(ws)["deliverables"]["D-M-01-handbook-en-pdf"]
    assert [l["id"] for l in rec["lessons"]] == ["L-01-01", "L-01-02"] and rec["module"] == "M-01"
    text = pdf_render.text_of(ws / rec["path"])
    assert "L-01-03 Getting strong recommendation letters" in " ".join(text.split())  # listed as not included
    assert "13." in text and UNVERIFIED not in text
    assert run_gv("-w", ws, "docs", "build", "--module", "M-02").returncode == 1, "no approved lessons"


# ---------------------------------------------------------------- refusals

def test_only_approved_current_clean_lessons_are_built(ws):
    r = run_gv("-w", ws, "docs", "build", "L-01-03")
    assert r.returncode == 1 and "no master lesson" in r.stderr
    run_gv("-w", ws, "issues", "add", "--kind", "contradiction", "--summary", "synthetic conflict on L-01-01",
           "--lesson", "L-01-01", check=True)
    r = run_gv("-w", ws, "docs", "build", "L-01-01")
    assert r.returncode == 1 and "open issues" in r.stderr


def test_phase_gate_onboarding_never_produces(ws):
    advance(ws, "onboarding")
    r = run_gv("-w", ws, "docs", "build", "L-01-01")
    assert r.returncode == 1 and "onboarding phase" in r.stderr
    r = run_gv("-w", ws, "lesson", "new", "L-01-03")
    assert r.returncode == 1 and "onboarding phase" in r.stderr


def test_development_phase_accepts_synthetic_material_only(ws, tmp_path):
    data = demo.master_lesson(Workspace(ws))
    data.pop("synthetic")
    data["summary"] += " (edited)"
    p = tmp_path / "real.json"
    p.write_text(json.dumps(data))
    r = run_gv("-w", ws, "lesson", "save", p, "--note", "test")
    assert r.returncode == 1 and "development phase" in r.stderr
    cur = demo.curriculum()
    cur.pop("synthetic")
    cur["title"] = "Real curriculum"
    c = tmp_path / "cur.json"
    c.write_text(json.dumps(cur))
    r = run_gv("-w", ws, "curriculum", "import", c, "--note", "test")
    assert r.returncode == 1 and "development phase" in r.stderr


def test_readiness_phase_needs_an_approved_curriculum_for_real_lessons(ws, tmp_path):
    advance(ws, "readiness")
    data = demo.master_lesson(Workspace(ws))
    data.pop("synthetic")
    p = tmp_path / "real.json"
    p.write_text(json.dumps(data))
    r = run_gv("-w", ws, "lesson", "save", p, "--note", "test")
    assert r.returncode == 1 and "approved curriculum" in r.stderr
    run_gv("-w", ws, "curriculum", "approve", "--note", "synthetic yes", check=True)
    run_gv("-w", ws, "lesson", "save", p, "--note", "test", check=True)
    run_gv("-w", ws, "lesson", "approve", "L-01-01", "--version", "2", "--note", "synthetic yes", check=True)
    res = _res(_build(ws, "L-01-01", "--kinds", "guide", "--formats", "docx"))
    assert res[0]["action"] == "built" and res[0]["qa"] == "pass", "no SYNTHETIC marker on a real lesson"
    text = docx_render.text_of(ws / res[0]["path"])
    assert "SYNTHETIC TEST MATERIAL" not in text


# ---------------------------------------------------------------- staleness

def _approve_v2(ws, tmp_path):
    data = demo.master_lesson(Workspace(ws))
    data["summary"] += " Version two adds nothing new (synthetic)."
    p = tmp_path / "v2.json"
    p.write_text(json.dumps(data))
    run_gv("-w", ws, "lesson", "save", p, "--note", "v2", check=True)
    run_gv("-w", ws, "lesson", "approve", "L-01-01", "--version", "2", "--note", "synthetic yes", check=True)


def test_new_approved_version_marks_deliverables_outdated_and_keeps_the_old_files(ws, tmp_path):
    _build(ws, "L-01-01", "--kinds", "guide")
    run_gv("-w", ws, "docs", "build", "--module", "M-01", check=True)
    _approve_v2(ws, tmp_path)
    stale = run_gv("-w", ws, "deliverables", "stale", "--json")
    assert stale.returncode == 1
    rows = {r["id"]: r for r in json.loads(stale.stdout)}
    assert rows["D-L-01-01-guide-en-pdf"]["state"] == "outdated"
    assert any("v2 has been approved" in w for w in rows["D-M-01-handbook-en-docx"]["reasons"])
    res = _res(_build(ws, "L-01-01", "--kinds", "guide"))
    assert {r["path"] for r in res} == {"deliverables/L-01-01/en/L-01-01-guide-v2.docx",
                                        "deliverables/L-01-01/en/L-01-01-guide-v2.pdf"}
    assert (ws / "deliverables/L-01-01/en/L-01-01-guide-v1.pdf").exists(), "old builds stay on disk"
    rec = _m(ws)["deliverables"]["D-L-01-01-guide-en-pdf"]
    assert rec["history"][-1]["path"].endswith("guide-v1.pdf")
    assert dl.state(Workspace(ws), rec)[0] == "current"


def test_a_changed_source_blocks_building_until_the_lesson_is_updated(ws):
    _build(ws, "L-01-01", "--kinds", "guide", "--formats", "docx")
    notes = ws / "sources" / "sop-notes.md"
    notes.write_text(notes.read_text().replace("about two pages", "about three pages"))
    run_gv("-w", ws, "ingest", ws / "sources", check=True)
    r = run_gv("-w", ws, "docs", "build", "L-01-01")
    assert r.returncode == 1 and "outdated" in r.stderr
    st, why = dl.state(Workspace(ws), _m(ws)["deliverables"]["D-L-01-01-guide-en-docx"])
    assert st == "outdated" and any("changed" in w for w in why)


def test_a_cited_source_edited_on_disk_blocks_building_before_any_re_ingest(ws):
    notes = ws / "sources" / "sop-notes.md"
    notes.write_text(notes.read_text().replace("about two pages", "about ten pages"))
    r = run_gv("-w", ws, "docs", "build", "L-01-01", "--kinds", "guide")
    assert r.returncode == 1 and "changed on disk" in r.stderr and "sources/sop-notes.md" in r.stderr
    assert run_gv("-w", ws, "slides", "build", "L-01-01").returncode == 1
    assert not (ws / "deliverables" / "L-01-01").exists()


def test_settings_change_marks_outdated(ws):
    _build(ws, "L-01-01", "--kinds", "guide", "--formats", "docx")
    cfgp = ws / "gradvault.toml"
    cfgp.write_text(cfgp.read_text().replace('primary = "#203d63"', 'primary = "#114477"'))
    rows = json.loads(run_gv("-w", ws, "deliverables", "stale", "--json").stdout)
    assert rows and "settings changed" in rows[0]["reasons"][0]


def test_review_is_recorded_against_the_file_hash(ws):
    _build(ws, "L-01-01", "--kinds", "guide", "--formats", "docx")
    r = run_gv("-w", ws, "deliverables", "review", "D-L-01-01-guide-en-docx", "--decision", "approved")
    assert r.returncode == 1, "a review needs the user's words"
    run_gv("-w", ws, "deliverables", "review", "D-L-01-01-guide-en-docx", "--decision", "approved",
           "--note", "looks right (synthetic)", check=True)
    rows = json.loads(run_gv("-w", ws, "deliverables", "list", "--json", check=True).stdout)
    assert rows[0]["review"] == "approved"


# ---------------------------------------------------------------- units

def test_docqa_catches_dropped_content_unverified_text_and_markers():
    meta = {"title": "T one", "synthetic": True, "built_from": "Built from L-01-01 v1"}
    blocks = [{"t": "heading", "level": 2, "text": "Alpha section"}, {"t": "bullets", "items": ["beta item"]}]
    lesson = {"id": "L-01-01", "unverified_claims": [{"text": "The deadline is December 1, 2021 for everyone.",
                                                       "why": "dated"}]}
    good = "SYNTHETIC TEST MATERIAL\nT one\nAlpha\nsection\nbeta item\nBuilt from L-01-01 v1"
    assert docqa.check(good, meta, blocks, [lesson]) == []
    bad = good.replace("beta item", "") + "\nThe deadline is December 1, 2021 for everyone. TODO"
    probs = " | ".join(docqa.check(bad, meta, blocks, [lesson]))
    assert "unverified" in probs and "placeholder" in probs and "did not make it" in probs
    assert docqa.check(good.replace("SYNTHETIC TEST MATERIAL", ""), meta, blocks, [lesson])
    assert docqa.check(good, {**meta, "synthetic": False}, blocks, [lesson]), "marker on real material"


def test_docqa_needs_every_piece_whole_including_leads_and_quotes(ws):
    """The reviewer's case: a summary cut after 115 characters, the FAQ
    question (a bold lead) and every source quote dropped. The old check
    compared 80-character prefixes and skipped leads and quotes."""
    from gvlib import documents

    w = Workspace(ws)
    lesson, _ = documents.ready_lesson(w, "L-01-01")
    L = documents.labels(w, "en")
    meta, blocks = docbuild.build_guide(lesson, demo_cfg(ws), ws / "deliverables/L-01-01/_assets", L,
                                        _m(ws)["sources"])
    full = docbuild.model_text(meta, blocks) + "\n" + meta["built_from"] + "\n" + docbuild.SYNTHETIC_MARK
    assert docqa.check(full, meta, blocks, [lesson]) == []
    cut = full.replace(lesson["summary"], lesson["summary"][:115])
    assert any("did not make it into the file whole" in p for p in docqa.check(cut, meta, blocks, [lesson]))
    assert docqa.check(full.replace("How long should it be?", ""), meta, blocks, [lesson])
    quotes = [r["quote"] for b in blocks if b["t"] == "sources" for it in b["items"] for r in it["refs"]]
    no_quotes = full
    for q in quotes:
        no_quotes = no_quotes.replace(q, "")
    assert docqa.check(no_quotes, meta, blocks, [lesson])


def test_docqa_reads_a_paragraph_across_a_page_break():
    meta = {"title": "T one", "synthetic": True, "built_from": "Built from L-01-01 v1", "brand": "TheGradVault",
            "kind_label": "Guide", "footer": "thegradvault.example", "page_label": "Page {n} of {total}"}
    para = "A long paragraph that runs over the foot of one page and carries on at the top of the next one."
    blocks = [{"t": "para", "text": para}]
    page1 = f"T one\n{para[:40]}\nSYNTHETIC TEST MATERIAL - NOT REAL GUIDANCE\nTheGradVault · Guide\n" \
            f"Built from L-01-01 v1 · thegradvault.example\nPage 1 of 2"
    page2 = f"{para[40:]}\nSYNTHETIC TEST MATERIAL - NOT REAL GUIDANCE\nTheGradVault · Guide\n" \
            f"Built from L-01-01 v1 · thegradvault.example\nPage 2 of 2"
    assert docqa.check(page1 + "\n" + page2, meta, blocks, []) == []
    assert docqa.check(page1 + "\n" + page2.replace("next one", "next"), meta, blocks, [])


def demo_cfg(ws):
    from gvlib.config import load

    return load(ws / "gradvault.toml")


def test_a_pdf_without_embedded_fonts_fails_qa(ws, tmp_path, monkeypatch):
    from reportlab.pdfgen import canvas
    from gvlib import documents

    plain = tmp_path / "plain.pdf"
    c = canvas.Canvas(str(plain))
    c.drawString(72, 720, "Helvetica is not embedded")
    c.save()
    assert pdf_render.unembedded_fonts(plain) == ["Helvetica"]
    assert documents.font_problems(plain) and "not embedded" in documents.font_problems(plain)[0]
    # with no usable font installed, the guide falls back to built-in Helvetica and the build fails QA
    monkeypatch.setattr(pdf_render, "_installed", lambda: {})
    pdf_render.resolve_font.cache_clear()
    try:
        w = Workspace(ws)
        lesson, _ = documents.ready_lesson(w, "L-01-01")
        L = documents.labels(w, "en")
        cfg = demo_cfg(ws)
        meta, blocks = docbuild.build_guide(lesson, cfg, tmp_path / "_assets", L, _m(ws)["sources"])
        res = documents._write("pdf", meta, blocks, cfg, L, tmp_path / "guide.pdf")
        assert any("not embedded" in p for p in res["problems"]), res
    finally:
        pdf_render.resolve_font.cache_clear()
    built = _res(_build(ws, "L-01-01", "--kinds", "faq", "--formats", "pdf"))
    assert built[0]["qa"] == "pass" or pdf_render.resolve_font("Helvetica")[1] is None


def test_font_search_finds_otf_files_and_skips_ones_reportlab_cannot_embed(tmp_path, monkeypatch):
    fonts = tmp_path / "fonts"
    fonts.mkdir()
    (fonts / "BrandSans-Regular.otf").write_bytes(b"not really a font")
    monkeypatch.setattr(pdf_render, "font_dirs", lambda: [fonts])
    pdf_render._installed.cache_clear()
    pdf_render.resolve_font.cache_clear()
    try:
        assert "brandsans-regular.otf" in pdf_render._installed()
        assert pdf_render._family_files("BrandSans")[0].endswith("BrandSans-Regular.otf")
        names, fam, warn = pdf_render.resolve_font("BrandSans")   # unreadable: falls through, never crashes
        assert fam is None and "not embedded" in warn
    finally:
        pdf_render._installed.cache_clear()
        pdf_render.resolve_font.cache_clear()


def test_pdf_engine_routes_scripts_reportlab_cannot_shape():
    assert pdf_render.simple_script("Café, naïve, Ελληνικά, Русский")
    for text in ("مرحبا", "שלום", "नमस्ते", "统计", "こんにちは"):
        assert not pdf_render.simple_script(text)
        assert not pdf_render.can_draw(text, "Helvetica", "Helvetica")


def test_diagram_falls_back_to_pillow_without_graphviz(tmp_path, monkeypatch):
    monkeypatch.setattr(diagrams.shutil, "which", lambda name: None)
    from gvlib.config import DEFAULTS

    d = {"id": "D1", "type": "hierarchy", "title": "t", "nodes": [{"id": "a", "label": "Root"},
                                                                 {"id": "b", "label": "Child", "parent": "a"}]}
    p = diagrams.png(d, DEFAULTS["brand"], tmp_path)
    assert p.exists() and diagrams.size(p)[0] > 500
    assert diagrams.png({**d, "type": "comparison"}, DEFAULTS["brand"], tmp_path) is None


STEPS = [("Type your search", "Country, degree and course"), ("Open a result", "It will most likely show a list of schools"),
         ("Check it", "Is this what you put in?"), ("Copy the names", "Names only, into a sheet"),
         ("Search each school", "Go to its graduate section"), ("Record the requirements", "Tests, fees and documents"),
         ("Contact the department", "Ask what the page leaves out"), ("Choose your schools", "Keep the ones that fit"),
         ("Apply early", "Ahead of the deadline")]
needs_graphviz = pytest.mark.skipif(not shutil.which("dot"), reason="Graphviz is needed")


def _diagram(kind, n):
    nodes = [{"id": f"n{i}", "label": a, "detail": b} for i, (a, b) in enumerate(STEPS[:n])]
    if kind == "hierarchy":
        for x in nodes[1:]:
            x["parent"] = "n0"
    return {"id": "D1", "type": kind, "title": "From one search to a list", "nodes": nodes}


@needs_graphviz
@pytest.mark.parametrize("kind,n", [("process", n) for n in range(2, 10)] + [("cycle", n) for n in (3, 4, 5, 6)] +
                         [("hierarchy", n) for n in (3, 4, 5, 8)])
def test_a_guide_diagram_has_readable_text_and_fits_its_page(tmp_path, kind, n):
    """Seen on 2026-12-25: the small text of a five-step diagram was about
    5 pt on the page, and in Word a tall one could run off it."""
    from docx import Document
    from gvlib.config import DEFAULTS

    L = docbuild.labels("en")
    lesson = {"id": "L-09-09", "title": "T", "language": "en", "audience": "a", "version": 1, "diagrams": [_diagram(kind, n)]}
    blocks = docbuild._diagram_blocks(lesson, "D1", DEFAULTS, tmp_path, L)
    out = docx_render.render(docbuild._meta("guide", L, lesson, DEFAULTS, "T", "v1"), blocks, DEFAULTS, L, tmp_path / "g.docx")
    doc = Document(str(out))
    picture, page = doc.inline_shapes[0], doc.sections[0]
    drawn_at = diagrams.size(Path(blocks[0]["path"]))[0] / diagrams.DPI              # its width in inches at full size
    assert 11 * picture.width.inches / drawn_at >= 8, "the small text is 11 pt at full size"
    assert picture.width <= page.page_width - page.left_margin - page.right_margin
    assert picture.height <= page.page_height * 0.46, "room for the text around it"
    assert picture._inline.get("distL") == picture._inline.get("distR") == "0", "LibreOffice adds a margin otherwise"


@needs_graphviz
@pytest.mark.parametrize("rtl", [False, True], ids=["left to right", "right to left"])
def test_steps_in_rows_read_in_order_and_line_up(rtl):
    from gvlib.config import DEFAULTS

    src = diagrams.dot_source(_diagram("process", 7), DEFAULTS["brand"], rtl)
    plain = subprocess.run(["dot", "-Tplain"], input=src, text=True, capture_output=True, check=True).stdout
    at = [tuple(map(float, l.split()[2:4])) for l in plain.splitlines() if l.startswith("node ")]
    at = [(-x if rtl else x, y) for x, y in at]                                       # y grows upwards
    for row in (at[0:3], at[3:6]):
        assert row[0][0] < row[1][0] < row[2][0] and max(y for _, y in row) - min(y for _, y in row) < 0.02
    assert at[0][1] > at[3][1] > at[6][1]
    assert abs(at[0][0] - at[3][0]) < 0.3 and abs(at[3][0] - at[6][0]) < 0.3, "a new row starts under the first step"


def test_other_languages_need_a_reviewed_label_file(tmp_path):
    with pytest.raises(docbuild.BuildError):
        docbuild.labels("fr", tmp_path)
    (tmp_path / "labels.fr.json").write_text(json.dumps({"sources": "Sources (fr)", "key_concepts": ""}))
    L = docbuild.labels("fr", tmp_path)
    assert L["sources"] == "Sources (fr)" and L["key_concepts"] == "Key concepts", "blank keys fall back"


# ---------------------------------------------------------------- LibreOffice

@needs_office
@pytest.mark.office
def test_libreoffice_pdf_engine_and_preview(ws):
    cfgp = ws / "gradvault.toml"
    cfgp.write_text(re.sub(r'pdf_engine = "auto"', 'pdf_engine = "libreoffice"', cfgp.read_text()))
    res = _res(_build(ws, "L-01-01", "--kinds", "checklist", "--formats", "pdf"))
    assert res[0]["engine"] == "libreoffice" and res[0]["qa"] == "pass"
    _build(ws, "L-01-01", "--kinds", "guide", "--formats", "docx")
    r = run_gv("-w", ws, "preview", "D-L-01-01-guide-en-docx", check=True)
    sheet = ws / "reports/previews/L-01-01-guide-v1-en-docx/sheet.png"
    assert sheet.exists() and "page(s)" in r.stdout
    out = subprocess.run(["pdfinfo", str(ws / "reports/previews/L-01-01-guide-v1-en-docx/L-01-01-guide-v1.pdf")],
                         capture_output=True, text=True).stdout if shutil.which("pdfinfo") else "Pages: 2"
    assert int(re.search(r"Pages:\s+(\d+)", out).group(1)) >= 1
