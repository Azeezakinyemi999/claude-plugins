"""Assessments: items grounded in an approved lesson, versioned and approved,
built as a student quiz, an answer key and a CSV item bank."""
from __future__ import annotations

import copy
import csv
import io
import json
import os
import shutil

import pytest
from conftest import advance, run_gv
from docx import Document
from docx.oxml.ns import qn

from gvlib import assessbuild, demo, docbuild, docx_render, pdf_render
from gvlib.manifest import Workspace

QUIZ = "deliverables/L-01-01/en/L-01-01-quiz-v1-a1"
KEY = "deliverables/L-01-01/en/L-01-01-answer-key-v1-a1"
BANK = "deliverables/L-01-01/en/L-01-01-item-bank-v1-a1.csv"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    base = tmp_path_factory.mktemp("assess")
    old = os.environ.get("GRADVAULT_CONFIG_HOME")
    os.environ["GRADVAULT_CONFIG_HOME"] = str(base / "_cfg")
    try:
        run_gv("demo", base / "ws", "--stage", "assessment", "--no-activate", check=True)
        run_gv("-w", base / "ws", "assess", "build", "L-01-01", check=True)
    finally:
        if old is not None:
            os.environ["GRADVAULT_CONFIG_HOME"] = old
    return base / "ws"


@pytest.fixture
def ws(built, tmp_path):
    dst = tmp_path / "ws"
    shutil.copytree(built, dst, symlinks=True)
    return dst


def _manifest(ws):
    return json.loads((ws / ".gradvault/manifest.json").read_text())


# ---------------------------------------------------------------- build

def test_five_outputs_built_checked_and_tied_to_the_assessment(built):
    m = _manifest(built)
    recs = {k: v for k, v in m["deliverables"].items() if v["family"] == "assessments"}
    assert set(recs) == {"D-L-01-01-quiz-en-docx", "D-L-01-01-quiz-en-pdf", "D-L-01-01-answer-key-en-docx",
                         "D-L-01-01-answer-key-en-pdf", "D-L-01-01-item-bank-en-csv"}
    for r in recs.values():
        assert r["qa"]["automated"] == "pass", r
        assert r["assessment"]["version"] == 1 and len(r["assessment"]["sha256"]) == 64
    assert m["assessments"]["L-01-01"]["versions"]["1"]["status"] == "approved"


def test_the_student_quiz_shows_questions_but_no_answers(built):
    a = demo.assessment(Workspace(built))
    for text in (docx_render.text_of(built / f"{QUIZ}.docx"), pdf_render.text_of(built / f"{QUIZ}.pdf")):
        flat = " ".join(text.split())
        for it in a["items"]:
            assert " ".join(it["stem"].split()) in flat
            for secret in (it.get("model_answer"), it.get("explanation"), *it.get("rubric", [])):
                if secret:
                    assert secret not in flat, secret
        assert "SYNTHETIC TEST MATERIAL" in flat and "Built from L-01-01 v1, assessment v1" in flat


def test_the_answer_key_has_answers_rubrics_and_sources(built):
    text = " ".join(pdf_render.text_of(built / f"{KEY}.pdf").split())
    assert "Answer: b. Why you, why this program and why now" in text
    assert "Answer: False" in text
    assert "Model answer: Opening, fit, evidence, close." in text
    assert "names fit and evidence" in text and "No single right answer." in text
    assert "sop-notes.md, line 5" in text, "claims are traced to their sources"


def test_leak_check_catches_an_answer_on_the_student_copy():
    a = {"items": [{"id": "Q1", "stem": "Name the parts.", "model_answer": "Opening, fit, evidence, close.",
                    "rubric": ["names the opening and the close"]}]}
    assert assessbuild._leaks("Q1 Name the parts.", a) == []
    leaks = assessbuild._leaks("Q1 Name the parts. Hint: opening, fit, evidence, close.", a)
    assert leaks and "Q1" in leaks[0]
    # words that the question itself shows are not a leak
    a["items"][0]["stem"] = "Is it opening, fit, evidence, close?"
    assert assessbuild._leaks("Is it opening, fit, evidence, close?", a) == []


def test_each_question_is_kept_together_in_the_docx(built):
    paras = []
    for e in Document(str(built / f"{QUIZ}.docx")).element.body:
        for p in ([e] if e.tag == qn("w:p") else list(e.iter(qn("w:p")))):
            ppr = p.find(qn("w:pPr"))
            paras.append(("".join(t.text or "" for t in p.iter(qn("w:t"))),
                          ppr is not None and ppr.find(qn("w:keepNext")) is not None))
    i = next(n for n, (t, _) in enumerate(paras) if t.startswith("Question 4"))
    j = next(n for n, (t, _) in enumerate(paras) if t.startswith("Question 5"))
    assert all(k for _, k in paras[i:j - 1]), "heading, scenario, stem and lines keep with the next"
    assert not paras[j - 1][1], "the question's last paragraph lets the page break"
    assert not paras[0][1], "the title block is not chained to the questions"


def test_item_bank_csv_has_a_bom_one_row_per_item_and_a_synthetic_column(built):
    raw = (built / BANK).read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf"), "UTF-8 BOM so spreadsheet apps read the accents"
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    assert [r["id"] for r in rows] == ["Q1", "Q2", "Q3", "Q4", "Q5"]
    assert all(r["synthetic"] == docbuild.SYNTHETIC_MARK for r in rows)
    assert rows[0]["answer"] == "b" and rows[1]["answer"] == "false"
    assert rows[2]["rubric"].count("|") == 2 or ";" in rows[2]["rubric"]


def test_csv_check_catches_a_lost_row_and_a_missing_marker(built):
    w = Workspace(built)
    a, lesson = demo.assessment(w), demo.master_lesson(w)
    text = (built / BANK).read_bytes().decode("utf-8-sig")
    assert assessbuild.csv_problems(text, a, lesson) == []
    lines = text.splitlines(keepends=True)
    assert any("rows for" in p for p in assessbuild.csv_problems("".join(lines[:-1]), a, lesson))
    unmarked = text.replace(docbuild.SYNTHETIC_MARK, "")
    assert any("synthetic" in p for p in assessbuild.csv_problems(unmarked, a, lesson))


def test_item_bank_cells_are_never_run_as_formulas(built):
    """A cell starting with = + - @ (or a tab or CR) gets a leading apostrophe."""
    w = Workspace(built)
    a, lesson = copy.deepcopy(demo.assessment(w)), demo.master_lesson(w)
    q = a["items"][0]
    q["options"][3]["text"] = '=HYPERLINK("http://example.invalid","Who pays")'
    q["options"][2]["text"] = "-2 points: grades and scores"
    q["stem"] = "@SUM(1,1) " + q["stem"]
    a["items"][2]["model_answer"] = "+1 Opening, fit, evidence, close."
    text = assessbuild.item_bank(a, lesson, docbuild.labels("en"), w.load()["sources"])
    rows = list(csv.DictReader(io.StringIO(text)))
    assert rows[0]["option_d"].startswith("'=HYPERLINK") and rows[0]["option_c"] == "'-2 points: grades and scores"
    assert rows[0]["stem"].startswith("'@SUM") and rows[2]["model_answer"].startswith("'+1")
    assert assessbuild.csv_problems(text, a, lesson) == [], "the questions still match once unescaped"
    raw = text.replace("'=HYPERLINK", "=HYPERLINK")
    assert any("run as a formula" in p for p in assessbuild.csv_problems(raw, a, lesson))
    assert assessbuild.cell("Plain text") == "Plain text" and assessbuild.uncell("'=1") == "=1"


def test_rebuild_is_skipped_when_nothing_changed(built):
    r = run_gv("-w", built, "assess", "build", "L-01-01", "--json", check=True)
    assert {x["action"] for x in json.loads(r.stdout)} == {"skip"}


# ---------------------------------------------------------------- checker

def _bad(ws):
    a = demo.assessment(Workspace(ws))
    unverified = demo.master_lesson(Workspace(ws))["unverified_claims"][0]["text"]
    q1, q2, q3, q4, q5 = a["items"]
    q1["answer"] = ["e"]  # a well-formed option id that is not among the options
    q2["answer"] = ["a"]
    q2["claims"] = []
    del q3["rubric"]
    q3["claims"] = ["c99"]
    del q4["scenario"]
    q4["objective"] = "LO-01-01-9"
    q5["answer"] = True
    extra = copy.deepcopy(q1)
    twice = copy.deepcopy(q1)
    twice.update(id="Q9", stem="Which part names the faculty whose work connects? (synthetic)", answer=["b", "b"])
    a["items"].append(twice)
    extra.update(id="Q1", stem=f"TODO: ask about {unverified}", answer=["a"])
    a["items"].append(extra)
    return a


def test_validate_reports_every_rule_it_breaks(ws, tmp_path):
    p = tmp_path / "bad.json"
    p.write_text(json.dumps(_bad(ws)))
    r = run_gv("-w", ws, "assess", "validate", p)
    assert r.returncode == 1
    out = r.stdout
    for msg in ("duplicate item id(s): Q1", "answer must list option ids", "a true/false answer must be true or false",
                "must rest on at least one lesson claim", "claim c99 is not in L-01-01 v1", "needs a rubric",
                "objective LO-01-01-9 is not one of", "a scenario item needs the scenario text",
                "a reflection has no answer or options", "placeholder text", "uses an unverified claim",
                "Q9: the answer lists an option more than once"):
        assert msg in out, msg
    r = run_gv("-w", ws, "assess", "save", p, "--note", "x")
    assert r.returncode == 1 and "has errors" in r.stderr


def test_schema_errors_come_first(ws, tmp_path):
    a = demo.assessment(Workspace(ws))
    a["items"][0]["answer"] = ["z"]
    a["items"][1]["type"] = "essay"
    p = tmp_path / "bad.json"
    p.write_text(json.dumps(a))
    r = run_gv("-w", ws, "assess", "validate", p)
    assert r.returncode == 1 and "items/0/answer" in r.stdout and "items/1/type" in r.stdout


def test_a_disabled_item_type_is_refused(ws, tmp_path):
    cfg = ws / "gradvault.toml"
    text = cfg.read_text()
    assert 'kinds = ["mcq", "true_false", "short_answer", "scenario", "reflection"]' in text
    cfg.write_text(text.replace('kinds = ["mcq", "true_false", "short_answer", "scenario", "reflection"]',
                                'kinds = ["mcq", "true_false"]'))
    p = tmp_path / "a.json"
    p.write_text(json.dumps(demo.assessment(Workspace(ws))))
    r = run_gv("-w", ws, "assess", "validate", p)
    assert r.returncode == 1 and "type short_answer is not enabled" in r.stdout, r.stdout + r.stderr


def test_thin_objective_coverage_is_a_warning_not_an_error(ws, tmp_path):
    p = tmp_path / "a.json"
    p.write_text(json.dumps(demo.assessment(Workspace(ws))))
    r = run_gv("-w", ws, "assess", "validate", p)
    assert r.returncode == 0 and "OK" in r.stdout


# ---------------------------------------------------------------- versions and approval

def test_saving_identical_items_is_a_no_op_and_versions_are_immutable(ws, tmp_path):
    p = tmp_path / "a.json"
    p.write_text(json.dumps(demo.assessment(Workspace(ws))))
    r = run_gv("-w", ws, "assess", "save", p, "--note", "again", check=True)
    assert "unchanged: identical to v1" in r.stdout
    v1 = ws / "lessons/L-01-01/assessments/v1/assessment.json"
    data = json.loads(v1.read_text())
    data["title"] += " (edited by hand)"
    v1.write_text(json.dumps(data))
    r = run_gv("-w", ws, "assess", "show", "L-01-01", "--version", "1")
    assert r.returncode == 1 and "edited after it was saved" in r.stderr


def test_approval_needs_the_users_words_and_only_drafts_are_decided(ws, tmp_path):
    a = demo.assessment(Workspace(ws))
    a["items"][0]["explanation"] += " (v2)"
    p = tmp_path / "a2.json"
    p.write_text(json.dumps(a))
    run_gv("-w", ws, "assess", "save", p, "--note", "v2", check=True)
    r = run_gv("-w", ws, "assess", "approve", "L-01-01", "--version", "2")
    assert r.returncode == 1 and "--note" in r.stderr
    r = run_gv("-w", ws, "assess", "approve", "L-01-01", "--version", "1", "--note", "yes")
    assert r.returncode == 1 and "only drafts can be decided" in r.stderr
    run_gv("-w", ws, "assess", "approve", "L-01-01", "--version", "2", "--note", "synthetic yes", check=True)
    vs = _manifest(ws)["assessments"]["L-01-01"]["versions"]
    assert vs["1"]["status"] == "superseded" and vs["2"]["status"] == "approved"
    rows = {x["id"]: x for x in json.loads(run_gv("-w", ws, "deliverables", "list", "--json", check=True).stdout)}
    assert rows["D-L-01-01-quiz-en-pdf"]["state"] == "outdated"
    res = json.loads(run_gv("-w", ws, "assess", "build", "L-01-01", "--kinds", "quiz", "--formats", "pdf",
                            "--json", check=True).stdout)
    assert res[0]["path"] == "deliverables/L-01-01/en/L-01-01-quiz-v1-a2.pdf"
    assert (ws / f"{QUIZ}.pdf").exists(), "the old file stays"


def test_build_refuses_without_an_approved_assessment(ws):
    r = run_gv("-w", ws, "assess", "build", "L-01-02")
    assert r.returncode == 1 and "no assessment for L-01-02" in r.stderr


# ---------------------------------------------------------------- staleness and phase

def _approve_lesson_v2(ws, tmp_path):
    data = demo.master_lesson(Workspace(ws))
    data["summary"] += " Version two adds nothing new (synthetic)."
    p = tmp_path / "v2.json"
    p.write_text(json.dumps(data))
    run_gv("-w", ws, "lesson", "save", p, "--note", "v2", check=True)
    run_gv("-w", ws, "lesson", "approve", "L-01-01", "--version", "2", "--note", "synthetic yes", check=True)


def test_a_newly_approved_lesson_makes_the_assessment_outdated(ws, tmp_path):
    _approve_lesson_v2(ws, tmp_path)
    r = run_gv("-w", ws, "assess", "list", check=True)
    assert "OUTDATED" in r.stdout
    r = run_gv("-w", ws, "assess", "build", "L-01-01")
    assert r.returncode == 1 and "outdated" in r.stderr and "v2 has been approved" in r.stderr
    rows = {x["id"]: x for x in json.loads(run_gv("-w", ws, "deliverables", "list", "--json", check=True).stdout)}
    assert rows["D-L-01-01-item-bank-en-csv"]["state"] == "outdated"
    # a draft written against v1 cannot be approved now
    a = demo.assessment(Workspace(ws))
    a["items"][0]["explanation"] += " (draft)"
    p = tmp_path / "a.json"
    p.write_text(json.dumps(a))
    run_gv("-w", ws, "assess", "save", p, "--note", "draft", check=True)
    r = run_gv("-w", ws, "assess", "approve", "L-01-01", "--version", "2", "--note", "yes")
    assert r.returncode == 1 and "outdated" in r.stderr


def test_onboarding_phase_refuses_assessment_work(ws, tmp_path):
    advance(ws, "onboarding")
    p = tmp_path / "a.json"
    a = demo.assessment(Workspace(ws))
    a["items"][0]["explanation"] += " (x)"
    p.write_text(json.dumps(a))
    r = run_gv("-w", ws, "assess", "save", p, "--note", "x")
    assert r.returncode == 1 and "onboarding phase" in r.stderr
    r = run_gv("-w", ws, "assess", "build", "L-01-01", "--force")
    assert r.returncode == 1 and "onboarding phase" in r.stderr


def test_new_writes_a_skeleton_from_the_approved_lesson(ws):
    r = run_gv("-w", ws, "assess", "new", "L-01-02", check=True)
    sk = json.loads((ws / "lessons/L-01-02/assessments/draft.json").read_text())
    assert sk["lesson_id"] == "L-01-02" and sk["lesson_version"] == 1 and sk["synthetic"] is True
    assert "draft.json" in r.stdout
    r = run_gv("-w", ws, "assess", "new", "L-01-02")
    assert r.returncode == 1 and "exists" in r.stderr
