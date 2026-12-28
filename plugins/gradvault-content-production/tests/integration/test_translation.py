"""Multilingual production on the synthetic demo: glossary, translations of
the lesson, assessment, storyboard and captions, localized documents,
slides, quizzes and videos, outdated detection, and the dubbing request
and its guard. No HeyGen call: renders are conftest.fake_render, and the
translations are the demo's fixed synthetic French and Spanish
(gvlib.demo_i18n) or a fixed synthetic Yoruba phrase that keeps the
numbers and names (`_yo`), approved by a clearly synthetic reviewer name."""
from __future__ import annotations

import json
import os
import shutil

import pytest
from conftest import (VIDEO_SCRIPTS, advance, fake_render, needs_ffmpeg, probe, run_gv, run_hook, run_py)

from gvlib import demo, demo_i18n, timing
from gvlib.manifest import Workspace

LEDGER = VIDEO_SCRIPTS / "ledger.py"
REVIEWER = demo_i18n.DEMO_REVIEWER
OK = ["--reviewer", REVIEWER, "--note", "synthetic test approval"]


def _with_cfg(base, fn):
    old = os.environ.get("GRADVAULT_CONFIG_HOME")
    os.environ["GRADVAULT_CONFIG_HOME"] = str(base / "_cfg")
    try:
        return fn()
    finally:
        if old is not None:
            os.environ["GRADVAULT_CONFIG_HOME"] = old


def _copy(src, tmp_path):
    dst = tmp_path / "ws"
    shutil.copytree(src, dst, symlinks=True)
    return dst


def _m(ws):
    return json.loads((ws / ".gradvault/manifest.json").read_text())


def _rows(ws):
    return {x["id"]: x for x in json.loads(run_gv("-w", ws, "deliverables", "list", "--json", check=True).stdout)}


def _status(ws):
    out = json.loads(run_gv("-w", ws, "translate", "status", "--json", check=True).stdout)
    return {(r["kind"], r["language"]): r for r in out}


def _docx_text(path):
    from docx import Document

    d = Document(str(path))
    parts = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            parts += [c.text for c in row.cells]
    return "\n".join(parts)


def _pptx_text(path):
    from pptx import Presentation

    return "\n".join(sh.text_frame.text for s in Presentation(str(path)).slides for sh in s.shapes
                     if sh.has_text_frame)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    base = tmp_path_factory.mktemp("i18n")
    _with_cfg(base, lambda: run_gv("demo", base / "ws", "--stage", "translate", "--no-activate", check=True))
    return base / "ws"


@pytest.fixture
def ws(built, tmp_path):
    return _copy(built, tmp_path)


YO_HEAD = "Àpẹẹrẹ ọ̀rọ̀ Yorùbá fún ìdánwò"
NAMES = ("TheGradVault", "The Grad Vault")


def _yo(en):
    """Synthetic 'Yoruba' for tests: a fixed phrase plus the source's numbers
    and names, so the checks pass. Not a translation of anything."""
    import re

    keep = re.findall(r"\d+(?:[.,]\d+)*", en) + [n for n in NAMES if n in en and not (n == "The Grad Vault" and
                                                                                      "TheGradVault" in en)]
    return YO_HEAD + (" " + " ".join(keep) if keep else "") + "."


def _yo_captions(root, tmp_path):
    p = tmp_path / "yo-captions.json"
    run_gv("-w", root, "translate", "new", "captions", "L-01-01", "--lang", "yo", "--out", p, check=True)
    d = json.loads(p.read_text())
    for c in d["cues"]:
        c["text"] = _yo(c["text"])
    p.write_text(json.dumps(d, ensure_ascii=False))
    run_gv("-w", root, "translate", "save", p, "--drafted-by", "test prefix", check=True)
    run_gv("-w", root, "translate", "approve", "captions", "L-01-01", "--lang", "yo", *OK, check=True)


@pytest.fixture(scope="module")
def videos(built, tmp_path_factory):
    """English and French renders (fake), both finals composed, Yoruba captions approved and built."""
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        pytest.skip("ffmpeg/ffprobe not installed")
    base = tmp_path_factory.mktemp("i18n-video")
    dst = _copy(built, base)
    run_gv("-w", dst, "video", "request", "L-01-01", check=True)
    run_gv("-w", dst, "video", "request", "L-01-01", "--lang", "fr", check=True)
    fake_render(dst, video_id="fakevid-en")
    fake_render(dst, lang="fr", video_id="fakevid-fr")
    run_gv("-w", dst, "video", "compose", "L-01-01", "--final", check=True)
    run_gv("-w", dst, "video", "compose", "L-01-01", "--lang", "fr", "--final", check=True)
    _yo_captions(dst, base)
    run_gv("-w", dst, "video", "subtitles", "L-01-01", "--lang", "yo", check=True)
    return dst


# ---------------------------------------------------------------- the demo's translations

def test_demo_translations_are_approved_by_a_named_reviewer(built):
    st = _status(built)
    for key in [("lesson", "fr"), ("lesson", "es"), ("assessment", "fr"), ("storyboard", "fr"),
                ("labels", "fr"), ("labels", "es")]:
        assert st[key]["approved"], key
        assert st[key]["reviewer"] == REVIEWER and st[key]["outdated"] == [], key
    m = _m(built)
    rec = m["translations"]["lesson"]["L-01-01"]["fr"]["versions"]["1.1"]
    assert rec["translated_from"]["language"] == "en" and rec["approval"]["reviewer"] == REVIEWER
    sheet = (built / rec["review_sheet"]).read_text()
    assert "needs a fluent reviewer" in sheet and "| Field | Source | fr |" in sheet


def test_glossary_holds_approved_terms_and_brand_names(built):
    r = json.loads(run_gv("-w", built, "glossary", "show", "--lang", "fr", "--json", check=True).stdout)
    assert "TheGradVault" in r["do_not_translate"]
    terms = {t["id"]: t for t in r["terms"]}
    assert terms["T001"]["state"] == "approved" and terms["T001"]["approved"]["text"] == "lettre de motivation"
    assert run_gv("-w", built, "glossary", "validate", check=True).returncode == 0


def test_language_routes_follow_the_recorded_heygen_lists(built):
    rows = {r["language"]: r for r in
            json.loads(run_gv("-w", built, "translate", "languages", "--json", check=True).stdout)}
    assert rows["fr"]["voice"]["supported"] and rows["fr"]["dubbing"]["on_plan"]
    assert not rows["yo"]["voice"]["supported"] and not rows["yo"]["dubbing"]["on_plan"]
    assert any("captions" in x for x in rows["yo"]["routes"])


def test_a_language_not_enabled_is_refused(ws):
    r = run_gv("-w", ws, "translate", "new", "lesson", "L-01-01", "--lang", "de")
    assert r.returncode == 1 and "languages.enabled" in r.stderr
    r = run_gv("-w", ws, "translate", "new", "lesson", "L-01-01", "--lang", "en")
    assert r.returncode == 1 and "source language" in r.stderr


# ---------------------------------------------------------------- checks on save and approval

def _fr_lesson(ws):
    rec = _m(ws)["translations"]["lesson"]["L-01-01"]["fr"]["versions"]["1.1"]
    d = json.loads((ws / rec["path"]).read_text())
    return {k: v for k, v in d.items() if k not in ("version", "status", "revision")}


def test_a_changed_quote_or_claim_is_refused(ws, tmp_path):
    d = _fr_lesson(ws)
    claim = d["claims"][0]
    claim["refs"][0]["quote"] = "une citation traduite"
    p = tmp_path / "bad.json"
    p.write_text(json.dumps(d, ensure_ascii=False))
    r = run_gv("-w", ws, "translate", "check", p)
    assert r.returncode == 1 and "quote" in (r.stdout + r.stderr) and "only wording is translated" in (r.stdout + r.stderr)
    r = run_gv("-w", ws, "translate", "save", p)
    assert r.returncode == 1 and "has errors" in r.stderr
    assert not (ws / "lessons/L-01-01/v1/fr/r2.json").exists()


def test_an_untranslated_draft_is_refused(ws, tmp_path):
    p = tmp_path / "es-assessment.json"
    run_gv("-w", ws, "translate", "new", "assessment", "L-01-01", "--lang", "es", "--out", p, check=True)
    r = run_gv("-w", ws, "translate", "save", p)
    assert r.returncode == 1 and "still in the source language" in r.stderr


def test_saving_the_same_text_is_a_no_op_and_revisions_are_immutable(ws, tmp_path):
    p = tmp_path / "same.json"
    p.write_text(json.dumps(_fr_lesson(ws), ensure_ascii=False))
    r = run_gv("-w", ws, "translate", "save", p, check=True)
    assert "unchanged" in r.stdout
    r1 = ws / "lessons/L-01-01/v1/fr/r1.json"
    r1.write_text(r1.read_text().replace("lettre de motivation", "lettre", 1))
    r = run_gv("-w", ws, "docs", "build", "L-01-01", "--lang", "fr", "--kinds", "guide", "--formats", "docx")
    assert r.returncode == 1 and "edited after it was saved" in r.stderr


def test_only_a_named_fluent_person_can_approve(ws, tmp_path):
    p = tmp_path / "es-assessment.json"
    run_gv("-w", ws, "translate", "new", "assessment", "L-01-01", "--lang", "es", "--out", p, check=True)
    d = demo_i18n.localize(json.loads(p.read_text()), "es", "assessment")
    p.write_text(json.dumps(d, ensure_ascii=False))
    run_gv("-w", ws, "translate", "save", p, check=True)
    r = run_gv("-w", ws, "assess", "build", "L-01-01", "--lang", "es", "--kinds", "quiz", "--formats", "docx")
    assert r.returncode == 1 and "needs a fluent reviewer's approval" in r.stderr
    for who in ("Claude", "assistant", ""):
        r = run_gv("-w", ws, "translate", "approve", "assessment", "L-01-01", "--lang", "es", "--reviewer", who,
                   "--note", "yes")
        assert r.returncode == 1 and "reviewer" in r.stderr, who
    r = run_gv("-w", ws, "translate", "approve", "assessment", "L-01-01", "--lang", "es", "--reviewer", REVIEWER)
    assert r.returncode == 1 and "--note" in r.stderr
    run_gv("-w", ws, "translate", "approve", "assessment", "L-01-01", "--lang", "es", *OK, check=True)
    run_gv("-w", ws, "assess", "build", "L-01-01", "--lang", "es", "--kinds", "quiz", "--formats", "docx", check=True)
    text = _docx_text(ws / "deliverables/L-01-01/es/L-01-01-quiz-v1-a1.docx")
    assert "declaración de propósito" in text


def _set_register(ws, line):
    """Set one language's register line, replacing the demo's own entry
    for that language if it has one."""
    import re

    toml = ws / "gradvault.toml"
    text = toml.read_text()
    lang = line.split("=")[0].strip()
    text = re.sub(rf"(?m)^{re.escape(lang)} = \[.*\]\n", "", text)
    if "[languages.reviewers]" not in text:
        text = text.rstrip("\n") + "\n\n[languages.reviewers]\n"
    toml.write_text(text.replace("[languages.reviewers]\n", "[languages.reviewers]\n" + line + "\n", 1))


def test_a_reviewer_register_limits_who_may_approve(ws, tmp_path):
    p = tmp_path / "es-assessment.json"
    run_gv("-w", ws, "translate", "new", "assessment", "L-01-01", "--lang", "es", "--out", p, check=True)
    p.write_text(json.dumps(demo_i18n.localize(json.loads(p.read_text()), "es", "assessment"), ensure_ascii=False))
    run_gv("-w", ws, "translate", "save", p, check=True)
    _set_register(ws, 'es = ["Lucía Fernández"]')
    r = run_gv("-w", ws, "translate", "approve", "assessment", "L-01-01", "--lang", "es", *OK)
    assert r.returncode == 1 and "not on the es reviewer register" in r.stderr
    r = run_gv("-w", ws, "glossary", "approve", "--lang", "es", "--all", *OK)
    assert r.returncode == 1 and "not on the es reviewer register" in r.stderr
    run_gv("-w", ws, "translate", "approve", "assessment", "L-01-01", "--lang", "es", "--reviewer",
           "Luci\u0301a  Fernández", "--note", "synthetic test approval", check=True)
    assert _status(ws)[("assessment", "es")]["reviewer"] == "Lucía Fernández", "recorded as normalised"
    _set_register(ws, 'fr = ["Claude"]')
    r = run_gv("-w", ws, "translate", "status")
    assert r.returncode == 1 and "languages.reviewers.fr" in r.stderr, "a register lists people only"


def test_the_demo_writes_a_reviewer_register(tmp_path):
    from gvlib import config

    text = demo_i18n.enable_languages(config.EXAMPLE.read_text())
    cfg = config.deep_merge(config.DEFAULTS, config.parse_toml(text))
    assert cfg["languages"]["enabled"] == ["en", "fr", "es", "yo"]
    assert cfg["languages"]["reviewers"] == {"fr": [REVIEWER], "es": [REVIEWER]}
    assert config.problems(cfg) == [] and config.schema_problems(cfg) == []


def test_approved_glossary_terms_hold_whatever_the_file_says(ws, tmp_path):
    g = ws / "glossary/terminology.json"
    d = json.loads(g.read_text())
    t = next(x for x in d["terms"] if x["term"] == "statement of purpose")
    fr = _fr_lesson(ws)
    p = tmp_path / "fr.json"
    p.write_text(json.dumps(fr, ensure_ascii=False).replace("lettre de motivation", "exposé d'intention")
                 .replace("lettres de motivation", "exposés d'intention"), encoding="utf-8")
    # edited in the file: still the approved wording until it is approved again
    t["translations"]["fr"]["text"] = "exposé d'intention"
    g.write_text(json.dumps(d, ensure_ascii=False))
    r = run_gv("-w", ws, "translate", "check", p)
    assert r.returncode == 1 and "approved 'lettre de motivation'" in r.stdout
    assert "edited in the file since" in r.stdout
    # removed from the file: an error in the glossary, and still enforced
    d["terms"] = [x for x in d["terms"] if x["id"] != t["id"]]
    g.write_text(json.dumps(d, ensure_ascii=False))
    r = run_gv("-w", ws, "glossary", "validate")
    assert r.returncode == 1 and "gone from the file" in r.stdout
    r = run_gv("-w", ws, "translate", "check", p)
    assert r.returncode == 1 and "approved 'lettre de motivation'" in r.stdout
    r = run_gv("-w", ws, "glossary", "approve", "--lang", "fr", "--all", *OK)
    assert r.returncode == 1 and "gone from the file" in r.stderr
    # renamed under the same id: an error too
    t["term"] = "purpose statement"
    d["terms"].append(t)
    g.write_text(json.dumps(d, ensure_ascii=False))
    r = run_gv("-w", ws, "glossary", "validate")
    assert r.returncode == 1 and "the file now says 'purpose statement'" in r.stdout


def test_an_interrupted_save_is_adopted_or_stepped_over(ws, tmp_path):
    d = _fr_lesson(ws)
    d["summary"] = d["summary"] + " Révision de test."
    p = tmp_path / "fr.json"
    p.write_text(json.dumps(d, ensure_ascii=False))
    folder = ws / "lessons/L-01-01/v1/fr"
    # a save that wrote r2.json and stopped before recording it
    (folder / "r2.json").write_text(json.dumps({**d, "version": 1, "revision": 2, "status": "draft"},
                                               ensure_ascii=False))
    run_gv("-w", ws, "translate", "save", p, check=True)
    rec = _m(ws)["translations"]["lesson"]["L-01-01"]["fr"]["versions"]
    assert "1.2" in rec and rec["1.2"]["status"] == "draft", "the same text is adopted, not refused"
    # a leftover file with other text is kept and stepped over
    (folder / "r3.json").write_text('{"left": "by a crash"}')
    d["summary"] += " Encore."
    p.write_text(json.dumps(d, ensure_ascii=False))
    r = run_gv("-w", ws, "translate", "save", p, check=True)
    assert "r3.json" in r.stdout and "this is r4" in r.stdout
    assert json.loads((folder / "r3.json").read_text()) == {"left": "by a crash"}
    assert "1.4" in _m(ws)["translations"]["lesson"]["L-01-01"]["fr"]["versions"]


def test_labels_must_be_translated_and_approved(ws):
    run_gv("-w", ws, "translate", "new", "labels", "--lang", "yo", check=True)
    r = run_gv("-w", ws, "translate", "approve", "labels", "--lang", "yo", *OK)
    assert r.returncode == 1 and "still in the source language" in r.stderr


def test_edited_labels_block_builds_until_approved_again(ws):
    p = ws / "glossary/labels.fr.json"
    d = json.loads(p.read_text())
    first = next(k for k in d if not k.startswith("_"))
    d[first] = d[first] + " (modifié)"
    p.write_text(json.dumps(d, ensure_ascii=False))
    r = run_gv("-w", ws, "docs", "build", "L-01-01", "--lang", "fr", "--kinds", "guide", "--formats", "docx")
    assert r.returncode == 1 and "changed since it was approved" in r.stderr
    assert _rows(ws)["D-L-01-01-slides-fr-pptx"]["state"] == "outdated"
    run_gv("-w", ws, "translate", "approve", "labels", "--lang", "fr", *OK, check=True)
    run_gv("-w", ws, "docs", "build", "L-01-01", "--lang", "fr", "--kinds", "guide", "--formats", "docx", check=True)


# ---------------------------------------------------------------- localized builds

def test_french_documents_are_french_with_english_source_quotes(ws):
    run_gv("-w", ws, "docs", "build", "L-01-01", "--lang", "fr", "--kinds", "guide", "--formats", "docx,pdf",
           check=True)
    text = _docx_text(ws / "deliverables/L-01-01/fr/L-01-01-guide-v1.docx")
    assert "À quoi sert une lettre de motivation" in text
    assert ", ligne " in text or ", lignes " in text, "citations use the French labels"
    rec = _m(ws)["deliverables"]["D-L-01-01-guide-fr-docx"]
    assert rec["translations"][0]["language"] == "fr" and rec["translations"][0]["revision"] == 1
    assert any("labels.fr.json" in k or "labels.fr.json" in str(v) for k, v in rec["input_files"].items())
    assert (ws / "deliverables/L-01-01/fr/L-01-01-guide-v1.pdf").stat().st_size > 1000


def test_spanish_slides_are_spanish(ws):
    run_gv("-w", ws, "slides", "build", "L-01-01", "--lang", "es", check=True)
    text = _pptx_text(ws / "deliverables/L-01-01/es/L-01-01-slides-v1.pptx")
    assert "declaración de propósito" in text.lower()
    assert _rows(ws)["D-L-01-01-slides-es-pptx"]["state"] == "current"
    assert _rows(ws)["D-L-01-01-slides-en-pptx"]["path"] != _rows(ws)["D-L-01-01-slides-es-pptx"]["path"]


def test_french_quiz_builds_and_spanish_needs_its_own_translation(ws):
    run_gv("-w", ws, "assess", "build", "L-01-01", "--lang", "fr", "--kinds", "quiz,answer-key",
           "--formats", "docx", check=True)
    assert "lettre de motivation" in _docx_text(ws / "deliverables/L-01-01/fr/L-01-01-quiz-v1-a1.docx")
    r = run_gv("-w", ws, "assess", "build", "L-01-01", "--lang", "es")
    assert r.returncode == 1 and "no approved es assessment translation" in r.stderr


# ---------------------------------------------------------------- other scripts (rendering only)

def _mechanical(d, lang, kind):
    """A synthetic 'translation' for rendering tests only: target-script text
    in every text field, keeping numbers, names, placeholders and bullets so
    the checks pass. Not a translation of anything."""
    import re

    from gvlib import translation as tr

    head = {"yo": "Ẹ̀kọ́ àdánwò ọ̀rọ̀ Yorùbá", "ar": "نص عربي تجريبي للاختبار فقط"}[lang]

    def conv(en):
        bullet = en.startswith("- ")
        body = en[2:] if bullet else en
        keep = (re.findall(r"\d+(?:[.,]\d+)*", body) + [n for n in ("TheGradVault", "The Grad Vault") if n in body]
                + re.findall(r"\{[a-z_]+\}", body))
        out = head + (" " + " ".join(keep) if keep else "") + "."
        return ("- " if bullet else "") + out

    if kind == "labels":
        return {k: (v if k.startswith("_") else conv(v)) for k, v in d.items()}
    keys = tr.TRANSLATABLE[kind]

    def walk(x, intext=False):
        if isinstance(x, dict):
            return {k: (v if k in ("quote", "translated_from", "language") else walk(v, intext or k in keys))
                    for k, v in x.items()}
        if isinstance(x, list):
            return [walk(v, intext) for v in x]
        return conv(x) if isinstance(x, str) and intext and x.strip() else x

    return walk(d)


def _mechanical_lesson(ws, tmp_path, lang):
    toml = ws / "gradvault.toml"
    toml.write_text(toml.read_text().replace('enabled = ["en", "fr", "es", "yo"]',
                                             'enabled = ["en", "fr", "es", "yo", "ar"]'))
    p = tmp_path / f"{lang}.json"
    run_gv("-w", ws, "translate", "new", "lesson", "L-01-01", "--lang", lang, "--out", p, check=True)
    p.write_text(json.dumps(_mechanical(json.loads(p.read_text()), lang, "lesson"), ensure_ascii=False))
    run_gv("-w", ws, "translate", "save", p, "--drafted-by", "mechanical rendering test", check=True)
    run_gv("-w", ws, "translate", "approve", "lesson", "L-01-01", "--lang", lang, *OK, check=True)
    run_gv("-w", ws, "translate", "new", "labels", "--lang", lang, check=True)
    lp = ws / f"glossary/labels.{lang}.json"
    lp.write_text(json.dumps(_mechanical(json.loads(lp.read_text()), lang, "labels"), ensure_ascii=False))
    run_gv("-w", ws, "translate", "approve", "labels", "--lang", lang, *OK, check=True)


needs_office = pytest.mark.skipif(not __import__("gvlib.env", fromlist=["soffice_path"]).soffice_path(),
                                  reason="LibreOffice is needed")


@needs_office
@pytest.mark.office
def test_yoruba_tone_marks_send_the_pdf_through_libreoffice(ws, tmp_path):
    _mechanical_lesson(ws, tmp_path, "yo")
    r = run_gv("-w", ws, "docs", "build", "L-01-01", "--lang", "yo", "--kinds", "guide", "--formats", "pdf",
               check=True)
    assert "[libreoffice" in r.stdout and "QA pass" in r.stdout


@needs_office
@pytest.mark.office
def test_arabic_documents_and_slides_run_right_to_left(ws, tmp_path):
    import zipfile

    _mechanical_lesson(ws, tmp_path, "ar")
    run_gv("-w", ws, "docs", "build", "L-01-01", "--lang", "ar", "--kinds", "guide", "--formats", "docx,pdf",
           check=True)
    run_gv("-w", ws, "slides", "build", "L-01-01", "--lang", "ar", check=True)
    xml = zipfile.ZipFile(ws / "deliverables/L-01-01/ar/L-01-01-guide-v1.docx").read("word/document.xml").decode()
    assert xml.count("<w:p>") + xml.count("<w:p ") <= xml.count("<w:bidi/>") + 1   # every paragraph (and the section)
    assert "<w:bidiVisual/>" in xml and "<w:rtl/>" in xml
    from docx import Document

    Document(str(ws / "deliverables/L-01-01/ar/L-01-01-guide-v1.docx"))      # still opens
    deck = zipfile.ZipFile(ws / "deliverables/L-01-01/ar/L-01-01-slides-v1.pptx")
    s2 = deck.read("ppt/slides/slide2.xml").decode()
    assert 'rtl="1"' in s2 and 'lang="ar"' in s2
    assert _m(ws)["deliverables"]["D-L-01-01-guide-ar-pdf"]["qa"]["automated"] == "pass"


# ---------------------------------------------------------------- outdated detection

def test_a_new_english_version_outdates_translations_and_their_files(ws, tmp_path):
    data = demo.master_lesson(Workspace(ws))
    data["summary"] += " Version two adds nothing new (synthetic)."
    p = tmp_path / "v2.json"
    p.write_text(json.dumps(data))
    run_gv("-w", ws, "lesson", "save", p, "--note", "v2", check=True)
    run_gv("-w", ws, "lesson", "approve", "L-01-01", "--version", "2", "--note", "synthetic yes", check=True)
    st = _status(ws)
    assert any("v2 has been approved since" in x for x in st[("lesson", "fr")]["outdated"])
    assert _rows(ws)["D-L-01-01-slides-fr-pptx"]["state"] == "outdated"
    r = run_gv("-w", ws, "slides", "build", "L-01-01", "--lang", "fr")
    assert r.returncode == 1 and "fr" in r.stderr
    r = run_gv("-w", ws, "translate", "approve", "lesson", "L-01-01", "--lang", "fr", "--version", "1", *OK)
    assert r.returncode == 1


def test_a_glossary_term_approved_later_outdates_text_that_breaks_it(ws):
    g = ws / "glossary/terminology.json"
    d = json.loads(g.read_text())
    t = next(x for x in d["terms"] if x["term"] == "fit")
    t["translations"]["fr"] = {"text": "compatibilité", "variants": [], "note": "synthetic change"}
    g.write_text(json.dumps(d, ensure_ascii=False))
    run_gv("-w", ws, "glossary", "approve", "--lang", "fr", "--terms", t["id"], *OK, check=True)
    reasons = _status(ws)[("lesson", "fr")]["outdated"]
    assert any(x.startswith("glossary:") and "compatibilité" in x for x in reasons)
    assert _rows(ws)["D-L-01-01-slides-fr-pptx"]["state"] == "outdated"
    assert _status(ws)[("lesson", "es")]["outdated"] == [], "other languages are not affected"


# ---------------------------------------------------------------- video in another language

def test_yoruba_has_no_own_voice_route(ws):
    r = run_gv("-w", ws, "video", "request", "L-01-01", "--lang", "yo")
    assert r.returncode == 1 and "no heygen_voice voice for yo" in r.stderr and "captions" in r.stderr


@needs_ffmpeg
def test_french_render_request_uses_the_same_presenter_and_french_words(videos):
    vids = _m(videos)["videos"]["L-01-01"]
    en = json.loads((videos / vids["1"]["request"]).read_text())["input"]
    fr = json.loads((videos / vids["1-fr"]["request"]).read_text())["input"]
    assert fr["avatarId"] == en["avatarId"] and fr["voiceId"] == en["voiceId"], "your own presenter and voice"
    assert fr["title"].startswith(vids["1-fr"]["key"] + " ") and vids["1-fr"]["key"] != vids["1"]["key"]
    assert "Vous avez du mal à commencer" in fr["script"] and "Staring at a blank page" not in fr["script"]
    assert "Staring at a blank page" in en["script"]


@needs_ffmpeg
def test_french_final_video_is_composed_from_the_french_render(videos):
    rows = _rows(videos)
    assert rows["D-L-01-01-video-fr-mp4"]["state"] == "current"
    rec = _m(videos)["deliverables"]["D-L-01-01-video-fr-mp4"]
    assert rec["translations"][0]["kind"] == "storyboard" and rec["translations"][0]["language"] == "fr"
    srt = (videos / rec["sidecar"]["path"]).read_text()
    assert "Vous avez du mal" in srt and "Staring at" not in srt
    assert (videos / "reports/video/L-01-01/L-01-01-video-v1-s1-fr-frames/sheet.png").exists()
    assert (videos / "reports/video/L-01-01/L-01-01-video-v1-s1-en-frames/sheet.png").exists()


@needs_ffmpeg
def test_translated_captions_keep_every_cue_and_timing(videos):
    m = _m(videos)
    en = timing.parse_srt((videos / m["deliverables"]["D-L-01-01-video-en-mp4"]["sidecar"]["path"]).read_text())
    yo = timing.parse_srt((videos / m["deliverables"]["D-L-01-01-captions-yo-srt"]["path"]).read_text())
    assert len(yo) == len(en)
    for a, b in zip(en, yo):
        assert (round(a.start, 3), round(a.end, 3)) == (round(b.start, 3), round(b.end, 3))
        assert b.text == _yo(a.text)


@needs_ffmpeg
def test_burned_subtitles_make_a_separate_video(videos, tmp_path):
    ws = _copy(videos, tmp_path)
    run_gv("-w", ws, "video", "subtitles", "L-01-01", "--lang", "yo", "--burn", check=True)
    rows = _rows(ws)
    sub = rows["D-L-01-01-video-subtitled-yo-mp4"]
    assert sub["state"] == "current" and sub["path"].endswith(".subtitled.mp4")
    a = float(probe(ws / rows["D-L-01-01-video-en-mp4"]["path"])["format"]["duration"])
    b = float(probe(ws / sub["path"])["format"]["duration"])
    assert abs(a - b) < 0.2
    assert (ws / "reports/video/L-01-01/L-01-01-video-v1-s1.subtitled-yo-frames/sheet.png").exists()


@needs_ffmpeg
def test_subtitles_need_approved_captions(videos, tmp_path):
    ws = _copy(videos, tmp_path)
    r = run_gv("-w", ws, "video", "subtitles", "L-01-01", "--lang", "fr")
    assert r.returncode == 1 and "no approved fr captions translation" in r.stderr


# ---------------------------------------------------------------- dubbing request and guard

def _hook(ws, inp, session="S1", tool="create_video_translation"):
    return run_hook({"tool_name": f"mcp__heygen__{tool}", "tool_input": inp, "session_id": session,
                     "cwd": str(ws), "hook_event_name": "PreToolUse"})


def _denied(res):
    code, decision, _ = res
    return code == 0 and decision and decision["hookSpecificOutput"]["permissionDecision"] == "deny"


@needs_ffmpeg
def test_dub_request_is_registered_once_and_never_sent_in_development(videos, tmp_path):
    ws = _copy(videos, tmp_path)
    r = run_gv("-w", ws, "video", "dub", "L-01-01", "--lang", "fr")
    assert r.returncode == 1 and "--asset-id" in r.stderr
    res = json.loads(run_gv("-w", ws, "video", "dub", "L-01-01", "--lang", "fr", "--asset-id", "asset_test_1",
                            "--json", check=True).stdout)
    req = json.loads((ws / res["request"]).read_text())
    assert req["tool"] == "create_video_translation"
    assert req["input"]["outputLanguages"] == ["French"] and req["input"]["title"].startswith(res["key"] + " ")
    assert req["input"]["video"] == {"type": "asset_id", "asset_id": "asset_test_1"}
    again = json.loads(run_gv("-w", ws, "video", "dub", "L-01-01", "--lang", "fr", "--asset-id", "asset_test_1",
                              "--json", check=True).stdout)
    assert again["key"] == res["key"] and again["request_sha256"] == res["request_sha256"]
    jobs = json.loads((ws / res["run"] / "jobs.json").read_text())["jobs"]
    assert list(jobs) == [res["key"]] and jobs[res["key"]]["status"] == "planned"
    dec = _hook(ws, req["input"])
    assert _denied(dec) and "development phase" in dec[1]["hookSpecificOutput"]["permissionDecisionReason"]


@needs_ffmpeg
def test_dub_submits_once_after_a_bound_yes_in_production(videos, tmp_path):
    ws = _copy(videos, tmp_path)
    res = json.loads(run_gv("-w", ws, "video", "dub", "L-01-01", "--lang", "fr", "--asset-id", "asset_test_1",
                            "--json", check=True).stdout)
    inp = json.loads((ws / res["request"]).read_text())["input"]
    advance(ws, "production", "S1")
    assert _denied(_hook(ws, inp)), "no approval yet"
    run_py(LEDGER, "approve", ws / res["run"], res["key"], "--request", ws / res["request"], "--session", "S1",
           "--note", "synthetic yes", check=True)
    assert _denied(_hook(ws, dict(inp, mode="precision"))), "another mode is a different request"
    first = _hook(ws, inp)
    assert first[1] is None or first[1]["hookSpecificOutput"]["permissionDecision"] != "deny"
    second = _hook(ws, inp)
    assert _denied(second), "one approval, one submission"


@needs_ffmpeg
@pytest.mark.parametrize("args,needle", [
    (["--lang", "de", "--asset-id", "a"], "languages.enabled"),
    (["--lang", "yo", "--asset-id", "a"], "no yo dubbing language was on the plan"),
    (["--lang", "sw", "--asset-id", "a"], "no sw dubbing language was on the plan"),
    (["--lang", "sw", "--dub-language", "Swahili (Kenya)", "--asset-id", "a"], "was not available on the plan"),
    (["--lang", "yo", "--dub-language", "Yoruba", "--asset-id", "a"], "did not list 'Yoruba'"),
    (["--lang", "yo", "--dub-language", "French", "--asset-id", "a"], "is a dubbing language for fr, not yo"),
    (["--lang", "es", "--dub-language", "French", "--asset-id", "a"], "is a dubbing language for fr, not es"),
    (["--lang", "fr", "--asset-id", "a", "--url", "https://example.org/x.mp4"], "--asset-id ID"),
])
def test_dub_refusals(videos, tmp_path, args, needle):
    ws = _copy(videos, tmp_path)
    toml = ws / "gradvault.toml"
    toml.write_text(toml.read_text().replace('enabled = ["en", "fr", "es", "yo"]', 'enabled = ["en", "fr", "es", "yo", "sw"]'))
    r = run_gv("-w", ws, "video", "dub", "L-01-01", *args)
    assert r.returncode == 1 and needle in r.stderr, r.stderr
