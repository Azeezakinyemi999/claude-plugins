"""Operations and QA on the synthetic demo: stale, update (selective and in
dependency order), module, batch (resumable, failure-tolerant), recover,
the QA audit with automated checks and the human checklist kept apart, and
status. No HeyGen call; nothing here can spend."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest
from conftest import VIDEO_SCRIPTS, run_gv, run_py

from gvlib import demo
from gvlib.manifest import Workspace

LEDGER = VIDEO_SCRIPTS / "ledger.py"


def _with_cfg(base, fn):
    old = os.environ.get("GRADVAULT_CONFIG_HOME")
    os.environ["GRADVAULT_CONFIG_HOME"] = str(base / "_cfg")
    try:
        return fn()
    finally:
        if old is not None:
            os.environ["GRADVAULT_CONFIG_HOME"] = old


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """The demo with lesson, assessment, storyboard and translations approved,
    and the lesson's documents, slides and quiz built."""
    base = tmp_path_factory.mktemp("ops")
    root = base / "ws"
    _with_cfg(base, lambda: run_gv("demo", root, "--stage", "translate", "--no-activate", check=True))
    run_gv("-w", root, "docs", "build", "L-01-01", "--kinds", "guide,checklist", "--formats", "docx,pdf", check=True)
    run_gv("-w", root, "slides", "build", "L-01-01", check=True)
    run_gv("-w", root, "assess", "build", "L-01-01", "--kinds", "quiz", "--formats", "docx", check=True)
    return root


@pytest.fixture
def ws(built, tmp_path):
    dst = tmp_path / "ws"
    shutil.copytree(built, dst, symlinks=True)
    return dst


def _m(ws):
    return json.loads((ws / ".gradvault/manifest.json").read_text())


def _j(ws, *args):
    r = run_gv("-w", ws, *args, "--json")
    assert r.stdout.strip(), r.stderr
    return r.returncode, json.loads(r.stdout)


def _rebrand(ws, colour="#7A1F5C"):
    toml = ws / "gradvault.toml"
    lines = toml.read_text().splitlines()
    toml.write_text("\n".join(f'primary = "{colour}"' if l.startswith("primary =") else l for l in lines) + "\n")


# ---------------------------------------------------------------- stale and update

def test_nothing_is_stale_after_a_fresh_build(built):
    rc, items = _j(built, "stale")
    assert rc == 0 and items == []


def test_stale_says_why_and_what_comes_next(ws):
    _rebrand(ws)
    (ws / "deliverables/L-01-01/en/L-01-01-guide-v1.docx").unlink()
    p = ws / "deliverables/L-01-01/en/L-01-01-checklist-v1.pdf"
    p.write_bytes(p.read_bytes() + b"\n%hand edit\n")
    _, items = _j(ws, "stale")
    by = {x["id"]: x for x in items}
    assert by["D-L-01-01-guide-en-docx"]["state"] == "missing" and by["D-L-01-01-guide-en-docx"]["auto"]
    assert any("brand or output settings changed" in r for r in by["D-L-01-01-slides-en-pptx"]["reasons"])
    edited = by["D-L-01-01-checklist-en-pdf"]
    assert edited["state"] == "modified" and not edited["auto"] and "--force" in edited["next"]


def test_update_rebuilds_only_what_needs_no_decision(ws):
    _rebrand(ws)
    p = ws / "deliverables/L-01-01/en/L-01-01-checklist-v1.pdf"
    p.write_bytes(p.read_bytes() + b"\n%hand edit\n")
    before = p.read_bytes()
    rc, res = _j(ws, "update")
    assert rc == 0 and not res["failed"]
    rebuilt = {r["id"] for x in res["rebuilt"] for r in x["results"]}
    assert "D-L-01-01-slides-en-pptx" in rebuilt and "D-L-01-01-guide-en-pdf" in rebuilt
    assert [x["id"] for x in res["waiting"]] == ["D-L-01-01-checklist-en-pdf"]
    assert p.read_bytes() == before, "a hand-edited file is never replaced without --force"
    _, items = _j(ws, "stale")
    assert [x["id"] for x in items] == ["D-L-01-01-checklist-en-pdf"]


def test_update_force_keeps_the_hand_edited_copy(ws):
    p = ws / "deliverables/L-01-01/en/L-01-01-checklist-v1.pdf"
    p.write_bytes(p.read_bytes() + b"\n%hand edit\n")
    rc, res = _j(ws, "update", "--force")
    assert rc == 0 and [r["id"] for x in res["rebuilt"] for r in x["results"]] == ["D-L-01-01-checklist-en-pdf"]
    kept = list(p.parent.glob("L-01-01-checklist-v1.edited-*.pdf"))
    assert len(kept) == 1 and kept[0].read_bytes().endswith(b"%hand edit\n")


def test_update_only_selects_by_kind_or_id_and_dry_run_writes_nothing(ws):
    _rebrand(ws)
    before = _m(ws)["deliverables"]
    rc, res = _j(ws, "update", "--only", "slides", "--dry-run")
    assert rc == 0 and {x["id"] for x in res["would_rebuild"]} == {"D-L-01-01-slides-en-pptx",
                                                                  "D-L-01-01-slides-fr-pptx"}
    assert _m(ws)["deliverables"] == before
    rc, res = _j(ws, "update", "--only", "slides,fr", "--dry-run")         # sorts combine
    assert {x["id"] for x in res["would_rebuild"]} == {"D-L-01-01-slides-fr-pptx"}
    rc, res = _j(ws, "update", "--only", "guide,checklist,pdf", "--dry-run")
    ids = {x["id"] for x in res["would_rebuild"]}
    assert ids and all(i.endswith("-pdf") and ("-guide-" in i or "-checklist-" in i) for i in ids)
    rc, res = _j(ws, "update", "--only", "D-L-01-01-guide-en-docx")
    assert [r["id"] for x in res["rebuilt"] for r in x["results"]] == ["D-L-01-01-guide-en-docx"]
    rc, res = _j(ws, "update", "--max", "1")
    assert len(res["rebuilt"]) == 1 and any("not reached" in x["next"] for x in res["waiting"])


def test_a_new_lesson_version_needs_you_before_any_rebuild(ws, tmp_path):
    data = demo.master_lesson(Workspace(ws))
    data["summary"] += " Version two (synthetic)."
    p = tmp_path / "v2.json"
    p.write_text(json.dumps(data))
    run_gv("-w", ws, "lesson", "save", p, "--note", "v2", check=True)
    run_gv("-w", ws, "lesson", "approve", "L-01-01", "--version", "2", "--note", "synthetic yes", check=True)
    _, items = _j(ws, "stale")
    what = {x["what"] for x in items}
    assert "assessment" in what, "the assessment must be revised and approved again"
    quiz = next(x for x in items if x["id"] == "D-L-01-01-quiz-en-docx")
    assert not quiz["auto"] and "blocked" in quiz["next"]
    assert next(x for x in items if x["id"] == "D-L-01-01-slides-en-pptx")["auto"]
    rc, res = _j(ws, "update")
    assert "D-L-01-01-slides-en-pptx" in {r["id"] for x in res["rebuilt"] for r in x["results"]}
    assert any(x["what"] == "assessment" for x in res["other_outdated"])


# ---------------------------------------------------------------- module and batch

def test_module_builds_what_it_can_and_lists_what_waits(ws):
    rc, res = _j(ws, "module", "M-01")
    rows = {r["lesson"]: r for r in res["lessons"]}
    assert rows["L-01-01"]["status"] == "ok"
    assert rows["L-01-02"]["parts"]["assess"]["status"] == "waiting"
    assert any("no master lesson L-01-03" in n for n in rows["L-01-03"]["needs"])
    assert res["handbook"]["status"] == "ok" and res["handbook"]["files"]
    assert "render not requested" in rows["L-01-01"]["video"] or "storyboard" in rows["L-01-01"]["video"]
    assert not _m(ws)["videos"], "a module run never prepares a render request"


def test_batch_is_resumable_and_capped(ws):
    rc, res = _j(ws, "batch", "--ready", "--max", "1")
    assert [r["lesson"] for r in res["lessons"]] == ["L-01-01"] and res["not_reached"] == ["L-01-02"]
    rc, res = _j(ws, "batch", "--ready")
    l1 = next(r for r in res["lessons"] if r["lesson"] == "L-01-01")
    assert l1["parts"]["docs"]["built"] == 0 and l1["parts"]["docs"]["unchanged"] > 0, "resumed, not redone"
    l2 = next(r for r in res["lessons"] if r["lesson"] == "L-01-02")
    assert l2["parts"]["docs"]["built"] > 0


def test_batch_goes_on_after_a_lesson_fails(ws):
    p = ws / "lessons/L-01-01/v1/lesson.json"
    p.write_text(p.read_text().replace("statement", "STATEMENT", 1))      # a saved version edited by hand
    rc, res = _j(ws, "batch", "--lessons", "L-01-01,L-01-02", "--parts", "docs")
    rows = {r["lesson"]: r for r in res["lessons"]}
    assert rows["L-01-01"]["status"] == "waiting" and rows["L-01-01"]["needs"]
    assert rows["L-01-02"]["status"] == "ok"


def test_batch_needs_a_selection(ws):
    r = run_gv("-w", ws, "batch")
    assert r.returncode == 1 and "--ready" in r.stderr


# ---------------------------------------------------------------- recover

def test_recover_reports_what_an_interruption_left(ws):
    rc, res = _j(ws, "recover")
    assert rc == 0 and res["ok"]
    tmp = ws / "deliverables/L-01-01/en/.L-01-01-guide-v1.pdf.k3x9_q2a.tmp"   # an atomic write cut short
    tmp.write_text("half written")
    theirs = [ws / "sources/.my-notes.ab12cd34.tmp", ws / "deliverables/L-01-01/en/.kept.tmp"]
    for t in [tmp, *theirs]:
        t.parent.mkdir(parents=True, exist_ok=True)
        t.write_text("x")
        os.utime(t, (1, 1))
    (ws / "deliverables/L-01-01/en/L-01-01-slides-v1.pptx").unlink()
    orphan = ws / "lessons/L-01-01/v9/lesson.json"       # a save cut short before the manifest commit
    orphan.parent.mkdir(parents=True)
    orphan.write_text("{}")
    rc, res = _j(ws, "recover")
    assert rc == 1 and not res["ok"]
    assert [t["path"] for t in res["temp_files"]] == ["deliverables/L-01-01/en/.L-01-01-guide-v1.pdf.k3x9_q2a.tmp"]
    assert res["files"][0]["id"] == "D-L-01-01-slides-en-pptx" and res["files"][0]["problem"] == "missing"
    unrec = [v for v in res["versions"] if v["what"] == "unrecorded version file"]
    assert [v["path"] for v in unrec] == ["lessons/L-01-01/v9/lesson.json"] and "save again" in unrec[0]["next"]
    fresh = ws / "lessons/L-01-01/.draft.json.zz9_ab12.tmp"   # a write that may still be under way
    fresh.write_text("{}")
    rc, res = _j(ws, "recover", "--clean-temp")
    assert not tmp.exists() and res["temp_files"][0]["removed"]
    assert fresh.exists(), "a temp file younger than ten minutes is left alone"
    assert all(t.exists() for t in theirs), "files the skill did not write are never removed"


def test_recover_tells_how_to_reconcile_an_interrupted_render(ws):
    run_gv("-w", ws, "video", "request", "L-01-01", check=True)
    rec = _m(ws)["videos"]["L-01-01"]["1"]
    run = ws / rec["run"]
    run_py(LEDGER, "approve", run, rec["key"], "--note", "synthetic test approval", check=True)
    run_py(LEDGER, "mark", run, rec["key"], "--status", "submitting", check=True)
    rc, res = _j(ws, "recover")
    job = res["jobs"][0]
    assert job["status"] == "submitting" and "lookup_videos" in job["next"] and "never resubmit" in job["next"]
    run_py(LEDGER, "mark", run, rec["key"], "--status", "submitted", "--video-id", "v-9", check=True)
    _, res = _j(ws, "recover")
    assert "get_video" in res["jobs"][0]["next"] and "never resubmit" in res["jobs"][0]["next"]


# ---------------------------------------------------------------- QA

def test_qa_keeps_automated_and_human_checks_apart(ws):
    rc, res = _j(ws, "qa", "run", "L-01-01", "--write")
    assert rc == 0 and res["automated"]["summary"]["fail"] == 0
    checks = {r["check"] for r in res["automated"]["results"]}
    assert {"manifest", "lesson sources and structure", "lesson current", "file current",
            "opens and matches its record", "assessment checks and alignment"} <= checks
    items = {i["id"]: i for i in res["human"]["items"]}
    assert items["accuracy:L-01-01:v1"]["state"] == "done", "recorded by the user's lesson approval"
    assert items["signoff:D-L-01-01-slides-en-pptx"]["state"] == "pending"
    assert items["brand:workspace"]["state"] == "pending"
    assert all(i["state"] != "done" or i["decided"] for i in res["human"]["items"]), \
        "a human item is done only with a recorded decision"
    md = (ws / res["report"]).read_text()
    assert "## Automated checks" in md and "## Human review checklist" in md
    assert "scripts never mark them done" in md
    from gvlib.schemas import problems
    saved = json.loads((ws / res["report"]).with_suffix(".json").read_text())
    assert problems("qa-report", saved) == []


def test_qa_finds_a_broken_file_and_an_unembedded_font(ws):
    p = ws / "deliverables/L-01-01/en/L-01-01-slides-v1.pptx"
    p.write_bytes(b"not a deck")
    from gvlib import jsonio

    with Workspace(ws).transaction() as m:      # pretend the record matches, as after a disk fault
        m["deliverables"]["D-L-01-01-slides-en-pptx"]["sha256"] = jsonio.sha256_file(p)
    rc, res = _j(ws, "qa", "run", "L-01-01")
    assert rc == 1
    bad = [r for r in res["automated"]["results"] if r["status"] == "fail"]
    assert any(r["subject"] == "D-L-01-01-slides-en-pptx" and "could not be opened" in r["detail"][0] for r in bad)
    pdfs = [r for r in res["automated"]["results"] if r["check"] == "opens and matches its record"
            and r["subject"].endswith("-pdf")]
    assert pdfs and all(r["status"] == "pass" for r in pdfs), "every font is embedded in the built PDFs"


def test_qa_record_is_tied_to_what_was_reviewed(ws):
    r = run_gv("-w", ws, "qa", "record", "accuracy:L-01-01:v1", "--decision", "pass", "--note", "fine")
    assert r.returncode == 1 and "its own command" in r.stderr
    r = run_gv("-w", ws, "qa", "record", "brand:workspace", "--decision", "pass")
    assert r.returncode == 1 and "--note" in r.stderr
    run_gv("-w", ws, "qa", "record", "brand:workspace", "--decision", "pass", "--note", "looks like us",
           check=True)
    _, res = _j(ws, "qa", "run", "L-01-01")
    item = next(i for i in res["human"]["items"] if i["id"] == "brand:workspace")
    assert item["state"] == "done" and item["decided"]["note"] == "looks like us"
    _rebrand(ws)
    _, res = _j(ws, "qa", "run", "L-01-01")
    item = next(i for i in res["human"]["items"] if i["id"] == "brand:workspace")
    assert item["state"] == "outdated", "a new brand needs a new look"


def test_deliverable_signoff_lapses_when_the_file_changes(ws):
    run_gv("-w", ws, "deliverables", "review", "D-L-01-01-slides-en-pptx", "--decision", "approved",
           "--note", "slides look right", check=True)
    _, res = _j(ws, "qa", "run", "L-01-01")
    assert next(i for i in res["human"]["items"] if i["id"] == "signoff:D-L-01-01-slides-en-pptx")["state"] == "done"
    _rebrand(ws)
    run_gv("-w", ws, "update", "--only", "slides", check=True)
    _, res = _j(ws, "qa", "run", "L-01-01")
    assert next(i for i in res["human"]["items"]
                if i["id"] == "signoff:D-L-01-01-slides-en-pptx")["state"] == "outdated"


def test_status_shows_the_last_qa_run_and_translation_counts(ws):
    run_gv("-w", ws, "qa", "run", "--write", check=True)
    _, s = _j(ws, "status")
    assert s["last_qa"]["scope"] == "all" and "pass" in s["last_qa"]["automated"]
    assert set(s["translations"]) == {"approved", "awaiting_fluent_review", "outdated"}
    assert s["spend"] == {"renders_sent": 0, "credits_recorded": 0, "renders_without_a_cost": 0}
    assert s["published"] == []


# ---------------------------------------------------------------- publication bookkeeping

def test_posting_is_recorded_only_after_sign_off_and_tracked_through_rebuilds(ws):
    did = "D-L-01-01-guide-en-pdf"
    pub = lambda *a, **k: run_gv("-w", ws, "deliverables", *a, **k)
    r = pub("published", did, "--where", "course site", "--note", "I posted it")
    assert r.returncode == 1 and "no sign-off" in r.stderr
    run_gv("-w", ws, "deliverables", "review", did, "--decision", "approved", "--note", "looks right", check=True)
    r = pub("published", did, "--where", "course site", "--note", "")
    assert r.returncode == 1 and "own words" in r.stderr
    r = pub("published", did, "--where", "course site", "--url", "https://x.test/f.pdf?X-Amz-Signature=abc",
            "--note", "posted")
    assert r.returncode == 1 and "signed" in r.stderr
    pub("published", did, "--where", "course site", "--url", "https://x.test/guide", "--note", "posted it today",
        check=True)
    _, s = _j(ws, "status")
    assert s["published"] == [did]
    # a rebuild: the posted copy is now an earlier build, and stale says so
    _rebrand(ws)
    _, items = _j(ws, "stale")
    row = next(x for x in items if x["id"] == did)
    assert any("you posted it (course site)" in w for w in row["reasons"])
    run_gv("-w", ws, "update", "--only", did, check=True)
    _, rows = _j(ws, "deliverables", "list")
    p = next(x for x in rows if x["id"] == did)["publication"]
    assert p["status"] == "published" and p["where"][0]["current"] is False
    # taking it down is recorded the same way; nothing is ever posted by the skill
    pub("withdrawn", did, "--where", "Course site", "--note", "took it down", check=True)
    _, s = _j(ws, "status")
    assert s["published"] == []
    assert pub("withdrawn", did, "--where", "course site", "--note", "again").returncode == 1


def test_a_failed_build_stays_failed_on_resume_and_signing_it_off_needs_a_reason(ws):
    did = "D-L-01-01-guide-en-pdf"
    m = _m(ws)
    m["deliverables"][did]["qa"].update(automated="fail", problems=["synthetic: a claim is missing from the PDF"])
    (ws / ".gradvault/manifest.json").write_text(json.dumps(m, indent=2))
    rc, res = _j(ws, "batch", "--lessons", "L-01-01", "--parts", "docs")
    row = res["lessons"][0]
    assert row["status"] == "failed" and row["parts"]["docs"]["status"] == "failed", "resumed, still failed"
    r = run_gv("-w", ws, "deliverables", "review", did, "--decision", "approved", "--note", "looks fine")
    assert r.returncode == 1 and "failed its automated checks" in r.stderr and "--accept-failed-checks" in r.stderr
    run_gv("-w", ws, "deliverables", "review", did, "--decision", "approved", "--note", "looks fine",
           "--accept-failed-checks", "the claim is on page 2; the checker misread a hyphen", check=True)
    hr = _m(ws)["deliverables"][did]["human_review"]
    assert hr["decision"] == "approved" and "misread" in hr["accepted_failed_checks"]


def test_update_refuses_an_unknown_only_term(ws):
    r = run_gv("-w", ws, "update", "--only", "guides")
    assert r.returncode == 1 and "'guides' is not a deliverable id" in r.stderr and "guide" in r.stderr


def test_a_busy_workspace_lock_is_explained(ws):
    import fcntl

    with open(ws / ".gradvault/lock", "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        env = dict(os.environ, GRADVAULT_LOCK_TIMEOUT_S="1")
        import subprocess, sys
        from conftest import GV
        r = subprocess.run([sys.executable, str(GV), "-w", str(ws), "issues", "add", "--kind", "question", "--summary", "x"],
                           capture_output=True, text=True, env=env, timeout=120)
    assert r.returncode == 1 and "another gv.py command is still working" in r.stderr, r.stderr
